#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键打包「AI 生图工作台」给别人用。

用法（在本仓库根目录执行）：
    python tools/build_release.py
    python tools/build_release.py --version 1.0.0
    python tools/build_release.py --out D:\\somewhere\\else

产物：
    <out>/ai_imggen/                     ← 解压后就是这个目录，整个拖进 C4D 的 plugins 目录即可
    <out>/ai-imggen-c4d-v1.0.0.zip       ← 发给别人 / 上传 GitHub Release 用
    <out>/ai-imggen-c4d-v1.0.0.zip.sha256

⚠ 默认输出到仓库**外面**（%USERPROFILE%/WorkBuddy/ai-imggen-dist），
   因为 C4D 会递归扫描 plugins 目录，放在插件目录里的第二份 .pyp 会被重复注册。
   只有在 CI（没装 C4D）里才用 --out dist。
"""

import argparse
import glob
import hashlib
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = "ai_imggen.pyp"

# 运行时必需的模块（少一个插件就 import 失败）
MODULES = [
    "api.py",
    "clip.py",
    "guihelp.py",
    "preview.py",
    "uiutil.py",
    "dialogs.py",
    "areas_simple.py",
    "hist_area.py",
]

# 这些文件名/目录永远不许进发布包
FORBIDDEN = ("config.json", "debug.log", ".psd", ".pyc", "__pycache__",
             "history", "refs", ".psd")


def read_build_no():
    """从 .pyp 里读 rNNN 构建号（SetTitle 那行）。"""
    try:
        with open(os.path.join(ROOT, MAIN), "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return ""
    m = re.search(r"SetTitle\(\"AI 生图工作台\s+(r\d+)\"\)", text)
    return m.group(1) if m else ""


def collect():
    """返回 [(相对插件根路径, 绝对路径)]。"""
    items = []
    for name in [MAIN] + MODULES:
        p = os.path.join(ROOT, name)
        if not os.path.isfile(p):
            raise SystemExit("缺少运行时文件：%s" % name)
        items.append((name, p))

    res_dir = os.path.join(ROOT, "resources")
    if not os.path.isdir(res_dir):
        raise SystemExit("缺少 resources/ 目录")

    # 图标：所有 .tif + dot_*.png + dim/*.tif。排除 PSD、对标参考图、生成脚本。
    picked = sorted(glob.glob(os.path.join(res_dir, "*.tif")))
    picked += sorted(glob.glob(os.path.join(res_dir, "dot_*.png")))
    picked += sorted(glob.glob(os.path.join(res_dir, "dim", "*.tif")))
    for p in picked:
        rel = os.path.relpath(p, ROOT).replace("\\", "/")
        items.append((rel, p))

    return items


def write_install_note(dst_dir, version, build_no):
    note = u"""AI 生图工作台 · Cinema 4D 插件  v%s（build %s）
====================================================

【安装】三步
1. 把整个 ai_imggen 文件夹，放进 C4D 的插件目录：
     C4D 菜单「编辑 / 设置」→ 打开配置文件夹 → plugins
     Windows 一般是：
     %%APPDATA%%\\Maxon\\C4D 20XX.X.X_XXXXXX\\plugins\\
2. 完全退出 C4D，再重新打开（插件只在启动时加载）。
3. 顶部菜单「扩展 / 扩展插件」→「AI 生图」。

【首次配置】
点界面右上角的齿轮「设置」：
 · 中转站地址：填你用的 OpenAI 兼容服务地址（例如 https://ai.comfly.chat）
 · Key：填你的 API Key
 · 保存后关掉设置窗即可。
Key 只存在本机这个文件夹的 config.json 里，不会上传到任何第三方。

【最常用的一步】
把 C4D 视口调成白模（素模）→ 截一张图 → 拖进第 1 个参考槽
→ 写一句你要什么 → 点「生成」。

【注意】
· 本插件只支持 Windows（剪贴板取图走 Win32）。
· 生成一旦提交就开始计费，插件内没有取消按钮，请确认参数再点。
· 想换出图保存位置：设置 →「出图保存」→ 浏览… → 选目录。

出问题先看插件目录里的 debug.log，再到 GitHub 提 Issue（记得先把 Key 删掉）。
"""
    p = os.path.join(dst_dir, u"安装说明.txt")
    with open(p, "w", encoding="utf-8-sig") as f:
        f.write(note % (version, build_no or "-"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="1.0.0", help="对外版本号，默认 1.0.0")
    ap.add_argument("--out", default=os.path.join(os.path.expanduser("~"),
                                                  "WorkBuddy", "ai-imggen-dist"),
                    help="输出目录（默认放在仓库外，避免 C4D 重复扫描）")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    version = args.version.lstrip("v")
    build_no = read_build_no()
    out_root = os.path.abspath(args.out)
    stage = os.path.join(out_root, "ai_imggen")

    if os.path.isdir(stage):
        shutil.rmtree(stage)
    os.makedirs(stage)

    items = collect()
    for rel, src in items:
        dst = os.path.join(stage, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

    # 给使用者的配置样例（插件不会读它，只是方便对照）
    ex = os.path.join(ROOT, "config.example.json")
    if os.path.isfile(ex):
        shutil.copy2(ex, os.path.join(stage, "config.example.json"))

    write_install_note(stage, version, build_no)

    # ---- 自检：不许混进个人数据 ----
    bad = []
    for dirpath, dirnames, filenames in os.walk(stage):
        for fn in filenames:
            rel = os.path.relpath(os.path.join(dirpath, fn), stage).replace("\\", "/")
            low = rel.lower()
            if fn == "config.json" or low.endswith((".psd", ".pyc")):
                bad.append(rel)
            if low.startswith("history/") or low.startswith("refs/"):
                bad.append(rel)
    if bad:
        raise SystemExit("发布包里混进了不该有的文件：%s" % bad)

    # ---- 打 zip ----
    zip_name = "ai-imggen-c4d-v%s.zip" % version
    zip_path = os.path.join(out_root, zip_name)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for dirpath, _dirnames, filenames in os.walk(stage):
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, stage)
                # 顶层目录固定叫 ai_imggen，解压即用
                z.write(full, os.path.join("ai_imggen", rel))

    with open(zip_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(zip_path + ".sha256", "w", encoding="utf-8") as f:
        f.write("%s  %s\n" % (digest, zip_name))

    total = sum(os.path.getsize(os.path.join(d, f))
                for d, _n, fs in os.walk(stage) for f in fs)

    print("构建号: %s" % (build_no or "?"))
    print("版本  : v%s" % version)
    print("文件  : %d 个, %.2f MB" % (sum(len(fs) for _d, _n, fs in os.walk(stage)),
                                     total / 1024.0 / 1024.0))
    print("目录  : %s" % stage)
    print("压缩包: %s" % zip_path)
    print("SHA256: %s" % digest)
    print("")
    print("下一步：把 ai_imggen 文件夹整体拖进 C4D 的 plugins 目录，重启 C4D。")


if __name__ == "__main__":
    main()
