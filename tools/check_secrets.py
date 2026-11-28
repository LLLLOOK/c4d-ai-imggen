#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提交前扫一遍：仓库里有没有混进真实密钥 / 个人数据。

用法（仓库根目录）：
    python tools/check_secrets.py

有命中就打印「文件:行号: 打码后的内容」并返回退出码 1。
命中不一定是真密钥（文档里的示例值也会命中），自己看一眼再决定。
"""

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PATTERNS = [
    ("疑似 API Key", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}")),
    ("疑似 GitHub Token", re.compile(r"\b(ghp_|gho_|ghs_|github_pat_)[A-Za-z0-9_]{20,}")),
    ("疑似 AWS Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("配置里的 Key 有值", re.compile(r'"api_key"\s*:\s*"((?!sk-填你自己的Key|your|xxx|\$)[^"]{12,})"')),
]

SKIP_DIRS = {".git", "__pycache__", "dist", "build", "history", "refs",
             ".codebuddy", ".workbuddy", ".qoder", "node_modules"}
SKIP_FILES = {"config.json", "debug.log"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".psd", ".zip",
              ".pyc", ".bmp", ".ico", ".exe", ".dll"}


def mask(s):
    s = s.strip()
    if len(s) <= 12:
        return s[:4] + "***"
    return s[:6] + "..." + s[-4:]


def tracked_files():
    """优先用 git 的已跟踪列表；没有 git 就遍历目录。"""
    try:
        out = subprocess.run(
            ["git", "-c", "core.quotepath=false", "ls-files", "--cached"],
            cwd=ROOT, capture_output=True, check=True).stdout
        files = [f for f in out.decode("utf-8", "ignore").splitlines() if f.strip()]
        if files:
            return files
    except Exception:
        pass
    found = []
    for d, dirs, fs in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for f in fs:
            found.append(os.path.relpath(os.path.join(d, f), ROOT))
    return found


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    hits = 0
    for rel in tracked_files():
        base = os.path.basename(rel)
        if base in SKIP_FILES:
            print("[跳过个人文件] %s" % rel)
            hits += 1
            continue
        if os.path.splitext(rel)[1].lower() in BINARY_EXT:
            continue
        path = os.path.join(ROOT, rel.replace("/", os.sep))
        try:
            raw = open(path, "rb").read()
        except OSError:
            continue
        if b"\x00" in raw[:2048]:
            continue
        text = raw.decode("utf-8", "ignore")
        for i, line in enumerate(text.splitlines(), 1):
            for label, pat in PATTERNS:
                m = pat.search(line)
                if m:
                    print("%s:%d  [%s] %s" % (rel, i, label, mask(m.group(0))))
                    hits += 1

    print("")
    if hits:
        print("发现 %d 处可疑内容。确认不是真密钥再提交；是的话删掉并换 Key。" % hits)
        return 1
    print("干净：没发现密钥或个人数据。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
