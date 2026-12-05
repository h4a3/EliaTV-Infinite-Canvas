#!/usr/bin/env bash
# EliaTV 桌面端完整打包流程（三步）
#
# 为什么不用一条 `electron-builder --win` 搞定：
#   electron-builder 靠 winCodeSign 里的 rcedit 改 exe 图标/版本信息，
#   但它解压 winCodeSign 时要建符号链接（darwin/lib 里的 .dylib 链接），
#   非开发者模式/非管理员 → "Cannot create symbolic link" → 解压失败 →
#   要么整个打包失败，要么（关掉 signAndEditExecutable）**图标不生效**。
#
# 所以拆成三步：
#   ① electron-builder --dir --win          生成 win-unpacked（不碰 winCodeSign）
#   ② rcedit 手动写 exe 图标 + 版本信息       （用缓存里已解压好的 rcedit-x64.exe）
#   ③ electron-builder --prepackaged ...     用改好的目录打 NSIS 安装包
#
# 用法：bash desktop/build-release.sh
set -e
cd "$(dirname "$0")"

export ELECTRON_MIRROR="${ELECTRON_MIRROR:-https://registry.npmmirror.com/-/binary/electron/}"
export ELECTRON_BUILDER_BINARIES_MIRROR="${ELECTRON_BUILDER_BINARIES_MIRROR:-https://registry.npmmirror.com/-/binary/electron-builder-binaries/}"

echo "▸ ⓪ 清理上次的残留"
# NSIS 打包会在 win-unpacked 里留一个 EliaTV.exe.lnk，
# 下次 --dir 要清空该目录时删它会报 "Access is denied" → 整个打包失败。
rm -f release/win-unpacked/*.lnk 2>/dev/null || true

echo "▸ ① 生成 win-unpacked"
npx electron-builder --dir --win

echo "▸ ② 写入 exe 图标与版本信息"
RCEDIT=$(find "${LOCALAPPDATA:-$HOME/AppData/Local}/electron-builder/Cache/winCodeSign" -name "rcedit-x64.exe" 2>/dev/null | head -1)
if [ -z "$RCEDIT" ]; then
  echo "❌ 找不到 rcedit-x64.exe（electron-builder 缓存里）" >&2
  exit 1
fi
echo "   rcedit: $RCEDIT"
BEFORE=$(stat -c %s release/win-unpacked/EliaTV.exe)
"$RCEDIT" release/win-unpacked/EliaTV.exe \
  --set-icon build/icon.ico \
  --set-file-version 1.0.0 --set-product-version 1.0.0 \
  --set-version-string FileDescription "EliaTV · AI 无限画布工作台" \
  --set-version-string ProductName "EliaTV" \
  --set-version-string CompanyName "EliaTV" \
  --set-version-string InternalName "EliaTV" \
  --set-version-string OriginalFilename "EliaTV.exe"
AFTER=$(stat -c %s release/win-unpacked/EliaTV.exe)
echo "   ✅ exe $BEFORE → $AFTER 字节（图标资源 +$((AFTER-BEFORE))）"

echo "▸ ②b 修正 RT_GROUP_ICON 的 size 字段"
# ⚠️ rcedit 的 bug：对 ≥128 的尺寸，它写进 RT_GROUP_ICON 的 size 字段是错的
#    （实测 128 写成 2088、256 写成 8232，实际应为 67624 / 270376）。
#    Windows 按这个 size 截断资源 → 图标只显示一半 / 纯白（用户 2026-10-25 实测）。
#    这里用脚本把每个条目的 size 改成对应 RT_ICON 的真实字节数。
python3 ../tools/fix_exe_icon.py release/win-unpacked/EliaTV.exe

echo "▸ ③ 打 NSIS 安装包"
npx electron-builder --prepackaged release/win-unpacked --win --x64

echo "✅ 完成："
ls -lh release/*.exe
