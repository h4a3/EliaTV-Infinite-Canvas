# -*- coding: utf-8 -*-
"""AI 无限画布工作台 · 本地服务入口。

启动：  .venv\\Scripts\\python.exe -m backend.app
访问：  http://127.0.0.1:8100
"""
from __future__ import annotations

import os
import asyncio
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .db import init
from .hub_client import register_hub_app
from .hub_manager import ensure_doubao_hub, hub_watchdog
from .log_bus import bridge_hub_logs_inproc, hub_log_forwarder, install_bus_logging, log
from .routers import (canvases, chat, custom_models, deepseek, files, generate, health, hub,
                      logs, refs, settings_api, styles, workflow)
from .task_poller import start_poller

ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "frontend" / "dist"
WEB_HOST = "127.0.0.1"
WEB_PORT = 8100

# ── 豆包 hub 合并进本进程 ────────────────────────────────────────────────
# 以前 hub 是独立进程 + 独立端口（8000），两个都跑着才行，掉一个就用不了。
# 现在直接把 hub 的 FastAPI app 挂进来、并交给 hub_client 走进程内直连，
# 于是对外只剩 8100 一个端口。挂载失败时自动退回「独立进程」老模式。
#
# ⚠️ hub 源码已并入本仓库 `backend/hub/`（2026-10-16，从 E:\doudoudoubao\hub 复制），
#    所以**先试项目内**；万一项目内那份被删了，才回退到旧的 E 盘路径。
_HERE = Path(__file__).resolve().parent
# ⚠️ **不写死盘符**（用户 2026-11-17：「开源，要符合所有电脑」）：
#   仓库内置的 backend/hub 永远排第一；后面是兼容旧部署的自动探测，找不到也无所谓。
HUB_CANDIDATES = [_HERE / "hub"] + [Path(f"{_d}:" + os.sep) / "doudoudoubao" for _d in "CDEFG"]
print(f"[hub] __file__={__file__} 候选=" +
      " | ".join(f"{c}({'有' if c.is_dir() else '无'})" for c in HUB_CANDIDATES))
_hub_app = None
_hub_errors: list[str] = []
for _root in HUB_CANDIDATES:
    if not _root.is_dir():
        _hub_errors.append(f"{_root}（不存在）")
        continue
    try:
        # 注入到 sys.path 尾部：**不能 insert(0)** —— 否则项目内自己的
        # `backend` 包可能被顶掉（hub 里也有同名模块）。已存在则不再重复插。
        _rs = str(_root)
        if _rs not in sys.path:
            sys.path.append(_rs)
        # ⚠️ 这里的坑（2026-10-16 排了半天）：上面刚执行过
        #    `from .routers import (..., hub, ...)`，它把 `backend.routers.hub`
        #    塞进了 sys.modules。于是本行 `from hub.server import …` 里的 `hub`
        #    会被解析成**当前包的子模块**（backend.routers.hub），而不是顶层包
        #    —— 报 `No module named 'hub'`。项目内的 backend/hub 因此被跳过，
        #    悄悄退回 E 盘那份旧源码（改这边完全不生效）。
        #
        # 对策：先把顶层 `hub` 这个**名字**占住，而且必须是**真包**
        # （带 __path__，否则 `hub.server` 这种子模块导入仍然失败）。
        # ⚠️ 不要 `sys.modules.pop("backend.routers.hub")` —— 该模块对象已被
        #    routers 持有引用，pop 掉会让别处 `routers.hub.xxx` 访问炸掉。
        import importlib as _il
        import types as _il_types
        # 失败重试时上一个候选可能已经占了 `hub` 这个名字 → 先清掉
        # （只清顶层 hub，**不动** backend.routers.hub：那个模块对象已被 routers
        #   持有引用，pop 掉会让别处访问炸掉）
        sys.modules.pop("hub", None)
        # 声明为**真包**（带 __path__），否则 `hub.server` 这种子模块导入会失败
        _pkg = _il_types.ModuleType("hub")
        _pkg.__path__ = [str(_root)]
        _pkg.__package__ = "hub"
        sys.modules["hub"] = _pkg
        _hub_mod = _il.import_module("hub.server")
        _hub_app = _hub_mod.app  # type: ignore[assignment]
        register_hub_app(_hub_app)
        # 打印实际加载的是哪一份 —— sys.path 有多个候选时，光看循环变量会误判。
        # ⚠️ `sys.modules["hub"]` 是我们自己造的占位模块，**没有 __file__**，
        #    所以要从 `hub.server.__file__` 反推（server.py 就在 hub 包里）。
        try:
            _loaded = Path(_hub_mod.__file__).resolve().parent.parent
        except Exception:
            _loaded = _root
        print(f"[hub] 进程内挂载成功（候选 {_root} → 实际加载 {_loaded}）")
        break
    except Exception as _exc:  # noqa: BLE001
        # ⚠️ 这里以前**只记进 _hub_errors、不打印** —— 候选存在却加载失败时
        # 日志里什么都看不到，只会觉得「怎么还在用老路径」。必须打出来。
        import traceback as _tb
        print(f"[hub] 候选 {_root} 加载失败：{_exc}")
        _tb.print_exc()
        _hub_errors.append(f"{_root}：{_exc}")
else:
    print(f"[hub] 进程内挂载失败，回退独立进程模式 → {'; '.join(_hub_errors)}")



def hub_inproc() -> bool:
    return _hub_app is not None

app = FastAPI(title="AI 无限画布工作台", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])

# ⚠️⚠️ 把 hub 也**挂到 8100 上**（路径前缀 /hub）。
# 用户 2026-10-21：「检查还有没有连接 8000 端口的，全部改成 8100」。
#   合并之后 hub 的代码就在本进程里，但它的路由只通过 ASGITransport 内部可达，
#   外部（调试脚本 / 设置里显示的地址 / 回退用的 SSE 转发）仍然写着 8000 ——
#   那个端口早就没人监听了，连上去必然 10061。
#   挂上之后 `http://127.0.0.1:8100/hub/api/tasks` 这类地址是**真的能用**的，
#   全项目就只剩 8100 一个端口。
# ⚠️ 必须放在 `app = FastAPI(...)` **之后**、且在所有 `app.mount("/", ...)` 之前。
if _hub_app is not None:
    try:
        app.mount("/hub", _hub_app)
        # 告诉 hub「你现在其实住在 8100/hub」，让它启动横幅别再报 8000
        try:
            _hub_mod.SERVED_AT = f"http://127.0.0.1:{WEB_PORT}/hub"
        except Exception:  # noqa: BLE001
            pass
        print(f"[hub] 已挂到 8100 → http://127.0.0.1:{WEB_PORT}/hub/api/state")
        # ⚠️ 打印**逆向库实际加载的是哪一份** + 关键本地补丁在不在。
        #   （用户 2026-11-12 连续两次报「671010000 params invalid」，
        #    根因都是换包时把 locale/model 补丁覆盖了；
        #    有这行日志，下次一眼就能看出加载的是 vendor 还是 E://doudoudoubao、
        #    以及补丁是否在位，不用再靠猜。）
        try:
            from hub.config import DOUBAO2API_DIR as _D2A
            _cj = Path(_D2A) / "doubao2api" / "client.py"
            _bj = Path(_D2A) / "doubao2api" / "browser_client.py"
            _c_src = _cj.read_text(encoding="utf-8") if _cj.exists() else ""
            _b_src = _bj.read_text(encoding="utf-8") if _bj.exists() else ""
            print(f"[hub] 逆向库 = {_D2A}")
            print(f"[hub]   client.py locale 补丁: "
                  f"{'有' if 'params[\"locale\"]' in _c_src else '★缺失★'}"
                  f" | model 补丁: {'有' if 'model: Optional[str] = None' in _c_src else '★缺失★'}")
            print(f"[hub]   browser_client.py locale 补丁: "
                  f"{'有' if 'query_params[\"locale\"]' in _b_src else '★缺失★'}")
        except Exception as _e:  # noqa: BLE001
            print(f"[hub] 逆向库自检失败（不影响启动）：{_e}")
    except Exception as _exc:  # noqa: BLE001
        print(f"[hub] 挂载到 /hub 失败（仅影响外部访问，内部直连仍可用）：{_exc}")


app.include_router(canvases.router)
app.include_router(files.router)
app.include_router(settings_api.router)
app.include_router(hub.router)
app.include_router(generate.router)
app.include_router(deepseek.router)
app.include_router(logs.router)
app.include_router(workflow.router)
app.include_router(styles.router)
app.include_router(refs.router)   # 参考图鉴（RuiC-PoseAtlas：姿态 + 衣装）
app.include_router(custom_models.router)
# AI 对话栏的流式对话（SSE）与测速。与 deepseek.router 并列，不动那条老通道。
app.include_router(chat.router)
# 配置自检（设置页「配置检查」）：一次点清节点能不能用、本地服务通不通。
app.include_router(health.router)


@app.on_event("startup")
async def _startup() -> None:
    install_bus_logging()   # 把访问/错误日志接进前端日志面板
    log.info("工作台启动 · hub 进程内合并 · 访问日志已接入")
    init()
    # 预设素材（首尾帧生成视频用）：把随包的两张图复制进 FILES_DIR 并以**固定 id** 登记。
    # ⚠️ 必须固定 id —— 前端引导页的预设按钮要直接引用它们。
    # ⚠️ 幂等：已存在就跳过，重启不会重复插入，也不会覆盖用户改过的记录。
    try:
        _seed_preset_frames()
    except Exception as _exc:  # noqa: BLE001
        log.warning(f"预设素材初始化失败（不影响主功能）：{_exc}")
    if _hub_app is not None:
        # hub 已在本进程内：手动跑它的 startup（挂载不会自动触发子应用的 startup）
        try:
            for _fn in _hub_app.router.on_startup:
                _r = _fn()
                if asyncio.iscoroutine(_r):
                    await _r
        except Exception as _exc:  # noqa: BLE001
            print(f"[hub] hub startup 执行异常（不影响主服务）：{_exc}")
        # ⚠️⚠️ 进程内模式必须**直接**把 hub 日志灌进统一日志总线（用户 2026-10-21
        #    「实时日志根本没有返回豆包发送的参数」）。
        #    原来唯一的通路是 `hub_log_forwarder()`：它用 httpx 去连
        #    `hub_base()`（默认 http://127.0.0.1:8000）的 /api/events SSE ——
        #    可合并之后根本没有 8000 端口，那个循环就每 5 秒静默失败一次，
        #    **豆包侧的所有日志一条都到不了前端**：
        #      · 发给豆包的完整参数看不到 → 没法核对「我填的」和「发出去的」
        #      · 「视频生成参数确认」清单看不到 → 它下面的「核对参数并提交」按钮也永远不出现
        _OK_LOGS = bridge_hub_logs_inproc()
    else:
        # 回退模式：拉起独立的 hub 进程，并挂看门狗保证掉线自愈
        await ensure_doubao_hub()
        asyncio.create_task(hub_watchdog())
    await start_poller()
    asyncio.create_task(hub_log_forwarder())
    # 自动重试已按用户要求移除：失败的任务不再被周期性重新提交，
    # 否则「hub 中未找到该任务」这类失败会被反复重投，造成重复创建节点。
    # （原实现见 backend/auto_recover.py，保留文件以便需要时手动恢复）
    print(f"AI 无限画布工作台已启动 → http://{WEB_HOST}:{WEB_PORT}")


@app.get("/api/health")
async def health():
    return {"ok": True, "app": "infinite-canvas-workbench"}


@app.get("/api/version")
async def version():
    """返回前端构建版本（dist/index.html 修改时间）。浏览器轮询此接口实现自动刷新。"""
    try:
        mtime = DIST_DIR.joinpath("index.html").stat().st_mtime
        return {"version": str(int(mtime))}
    except OSError:
        return {"version": "dev"}


# 风格库封面色（本地风格包用；必须在 "/" 之前挂载，否则会被前端静态目录吃掉）
STYLE_COVERS = ROOT / "backend" / "data" / "style_covers"
if STYLE_COVERS.exists():
    app.mount("/style-covers", StaticFiles(directory=str(STYLE_COVERS)), name="style-covers")

if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="frontend")
else:
    # ⚠️ 开源友好：别人 `git clone` 后第一次启动，dist 还没构建。
    #   原来这里什么都不挂 → 打开 http://127.0.0.1:8100 只有一个 404，
    #   完全看不出要做什么（用户 2026-12-05 要求「别的电脑也能正常用」）。
    #   ✅ 给一个自解释的提示页，把命令直接写出来。
    @app.get("/")
    async def _frontend_not_built():
        from fastapi.responses import HTMLResponse
        return HTMLResponse("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>前端还没构建</title>
<style>
 body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
      font:15px/1.7 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#fafaf9;color:#1c1917}
 .box{max-width:620px;padding:40px 44px;background:#fff;border:1px solid #e7e5e4;border-radius:16px}
 h1{margin:0 0 6px;font-size:19px}
 p{color:#57534e;margin:14px 0}
 pre{background:#f5f5f4;border:1px solid #e7e5e4;border-radius:10px;padding:14px 16px;
     font:13px/1.8 ui-monospace,Consolas,monospace;overflow-x:auto}
 .tip{font-size:13px;color:#78716c;margin-top:18px}
</style></head><body><div class="box">
<h1>后端已启动，但前端还没构建</h1>
<p>这是正常现象 —— 从源码运行时需要先编译一次前端。在项目根目录执行：</p>
<pre>cd frontend
npm install
npm run build</pre>
<p>完成后<b>刷新本页</b>即可使用。</p>
<p class="tip">如果你不想碰命令行，可以去 Releases 页面下载打包好的桌面版，双击即用。</p>
</div></body></html>""", status_code=200)

    @app.middleware("http")
    async def _no_cache_static(request, call_next):
        """开发期禁掉静态资源缓存。

        StaticFiles 默认会发 ETag/Cache-Control，浏览器可能一直用缓存里的旧 bundle ——
        表现为「我明明改了代码，页面却还是老样子/白屏」。
        这里对 assets 与 index.html 强制 no-store，保证每次刷新都拿到最新构建。
        """
        resp = await call_next(request)
        path = request.url.path
        if path.startswith("/assets") or path in ("/", "/index.html"):
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        return resp


if __name__ == "__main__":
    uvicorn.run(app, host=WEB_HOST, port=WEB_PORT, log_level="info")


# ── 预设素材：首尾帧生成视频用的两张参考图（用户 2026-10-20）──────────────────
PRESET_FRAMES = {
    "preset-frame-start": "frame_start.jpg",
    "preset-frame-end": "frame_end.jpg",
}


def _seed_preset_frames() -> None:
    """把 backend/assets/presets 里的两张图登记成可访问的 file 记录。

    固定 id 前端才能引用；重复启动只补缺失的那一份。
    """
    from pathlib import Path as _P

    from .db import FILES_DIR, execute, query_one, now

    src_dir = _P(__file__).resolve().parent / "assets" / "presets"
    if not src_dir.is_dir():
        return
    for fid, fname in PRESET_FRAMES.items():
        src = src_dir / fname
        if not src.is_file():
            continue
        dest = FILES_DIR / f"{fid}.jpg"
        row = query_one("SELECT id FROM files WHERE id=?", (fid,))
        if row and dest.is_file():
            # 已有记录且磁盘上也有文件 → 跳过。
            # ⚠️ 但素材包更新过时要覆盖：记录在、文件在，内容却是旧的。
            #   （实测踩到：换成海岸素材后，预设缩略图还是旧的森林/隧道图。）
            if dest.stat().st_size == src.stat().st_size:
                continue
        dest.write_bytes(src.read_bytes())
        execute(
            "INSERT OR IGNORE INTO files(id,name,mime,kind,size,path,created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (fid, fname, "image/jpeg", "image", dest.stat().st_size, str(dest), now()),
        )
        # 覆盖过文件时同步 size（INSERT OR IGNORE 不会更新已存在的行）
        execute("UPDATE files SET size=?, path=? WHERE id=?",
                (dest.stat().st_size, str(dest), fid))
