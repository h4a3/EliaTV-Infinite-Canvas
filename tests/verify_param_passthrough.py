# -*- coding: utf-8 -*-
"""链路体检：节点参数胶囊的每一项，是否真的从界面传到了豆包。

用户口径（2026-10-17）：
    「图片节点视频节点参数胶囊选中的参数是多少，传给豆包的参数就多少」

参数要穿过 5 层，任何一层漏掉都等于「选了不生效」，而界面上看不出来：

    节点胶囊 (nodes.tsx)
      → POST /api/generate/video | /api/generate/image  (routers/)
        → hub Form (hub/server.py)
          → runner.Task.extra (hub/runner.py)
            → 豆包 payload / 文本 (hub/video_v2.py | 生图 prompt)

这里是**源码级断言**（比跑到真机上点一遍快，而且能定位到具体哪一层丢了）。
真机验证另见 tests/verify_video_params_ui.py。
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ok = True


def need(path, *snippets):
    """断言某个文件里同时出现这些片段（按出现顺序无关）。"""
    global ok
    src = (ROOT / path).read_text(encoding="utf-8")
    miss = [s for s in snippets if s not in src]
    if miss:
        ok = False
        print(f"  ✗ {path}")
        for m in miss:
            print(f"      缺少: {m}")
    else:
        print(f"  ✓ {path}（{len(snippets)} 项齐全）")


print("=== 视频：清晰度 / 音频 / 数量 ===")
need("frontend/src/components/nodes.tsx",
     "clarity: vidClarity, audio: vidAudio, count: vidCount",
     "genClarity: vidClarity",
     "genAudio: vidAudio",
     "genCount: vidCount")

need("backend/routers/generate.py",
     "clarity: str = \"\"",
     "audio: bool = True",
     "count: int = 1",
     '"clarity": body.clarity or ""',
     '"audio": "true" if body.audio else "false"',
     '"count": str(max(1, min(4, int(body.count or 1))))',
     "from ..hub.config import RATIO_CHOICES")

need("backend/hub/server.py",
     'clarity: str = Form("")',
     'audio: str = Form("true")',
     "count: int = Form(1)",
     "extra={\"clarity\": (clarity or \"\").strip(), \"audio\": audio_bool,",
     "RATIO_CHOICES")

need("backend/hub/runner.py",
     "extra: dict = field(default_factory=dict)",
     "extra=dict(extra or {})",
     "extra=task.extra",
     "extra: Optional[dict] = None",
     "extra=extra")

need("backend/hub/video_v2.py",
     "clarity = str(extra.get(\"clarity\") or \"\").strip()",
     'if isinstance(audio, bool):',
     "extra=extra")

print("\n=== 视频：比例白名单（前端能选 4:3/3:4/21:9/Auto）===")
need("backend/hub/config.py",
     'RATIO_CHOICES = ("auto", "16:9", "4:3", "1:1", "3:4", "9:16", "21:9")')

print("\n=== 图片：画质 / 清晰度 / 背景 / 数量 ===")
need("backend/routers/hub.py",
     '"quality": body.quality or ""',
     '"clarity": body.clarity or ""',
     '"background": body.background or ""',
     '"count": str(max(1, min(4, int(body.count or 1))))')

need("backend/hub/server.py",
     'quality: str = Form("")',
     'background: str = Form("")',
     "生图参数已并入提示词")

print("\n=== 不允许的写法（会把参数丢掉）===")
# 生图 form 里如果还是只有这三个键，就又回到「收下就扔」
gen = (ROOT / "backend/routers/hub.py").read_text(encoding="utf-8")
bad = 'form = {"prompt": body.prompt, "ratio": body.ratio, "model": body.model}'
if bad in gen:
    ok = False
    print("  ✗ routers/hub.py 的 form 又变成只传 prompt/ratio/model 了")
else:
    print("  ✓ 生图 form 已携带参数组")

print("\n结果：" + ("全部通过" if ok else "有丢失点"))
sys.exit(0 if ok else 1)
