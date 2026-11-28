# -*- coding: utf-8 -*-
"""静态守卫：`clip.py` 里每个 `windll.<dll>.<符号>` 都必须在本机真能解析到。

来历（`docs/audit-2026-09-27.md` 的 S1）：r319 之前那句写的是
`windll.ole32.SHGetPathFromIDListW`，而这个导出在 **shell32**、ole32 里没有。
`ctypes` 的属性是**调用时才解析**的，所以 `py_compile` 照过、导入照过，
直到用户点「浏览…」、选完文件夹，它才抛 `AttributeError`，
又被外层 `except Exception: return None` 咽掉 —— 现象是"对话框正常、路径框空白"，
与"用户按了取消"完全同形，日志里一个字都没有。

这道检查就是把"写错 DLL / 拼错导出名"从**运行时**提前到**离线**：
它不需要 C4D、不需要真点对话框，一条 `python tests/test_clip_dll_symbols.py` 就红。
"""
import ctypes
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SOURCES = ["clip.py"]

# 只认 `windll.user32.GetClip` 这种直接写法（本项目 ctypes 调用全是这个形式）。
PATTERN = re.compile(r"\bwindll\.(\w+)\.(\w+)")


def main():
    if not hasattr(ctypes, "windll"):
        print("SKIP 本机没有 ctypes.windll（非 Windows），这道检查无从做起")
        return 0
    refs = []
    for fn in SOURCES:
        path = os.path.join(ROOT, fn)
        text = io.open(path, encoding="utf-8").read()
        # 注释行里的名字不是真调用，跳过（否则这条注释自己会把测试点红）
        for line in text.split("\n"):
            if line.lstrip().startswith("#"):
                continue
            for m in PATTERN.finditer(line):
                refs.append((fn, m.group(1), m.group(2)))
    if not refs:
        print("FAIL %s 里一个 windll 调用都没扫到 —— 多半是正则或文件名写错了" % SOURCES)
        return 1
    bad = []
    for fn, dll, sym in refs:
        try:
            getattr(getattr(ctypes.windll, dll), sym)
        except AttributeError as e:
            bad.append("%s  windll.%s.%s  ->  %s" % (fn, dll, sym, e))
        except Exception as e:
            bad.append("%s  windll.%s.%s  ->  %s: %s" % (fn, dll, sym, type(e).__name__, e))
    print("windll 调用点共 %d 处" % len(refs))
    if bad:
        print("以下符号在本机解析不到（运行时才炸 = 静默失灵）：")
        for b in bad:
            print("   ", b)
        return 1
    for fn, dll, sym in refs:
        print("    OK windll.%s.%s" % (dll, sym))
    return 0


if __name__ == "__main__":
    sys.exit(main())
