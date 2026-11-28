# -*- coding: utf-8 -*-
"""离线守卫：`dbg` 的去重必须**仍在累加计数**，且第 4/8/16… 次要补一条带次数的汇总。

来历（`docs/audit-2026-09-27.md` 的 A8 + `docs/_archive/progress/r285-r320.md` 的 r319）：
`Command id=2050`、`Timer process kind=done` 这类**文本恒定**的里程碑行，
在"每条最多 3 次"的规则下第 4 次起完全隐形 —— 而这两句恰恰是"点了到底有没有接到"的唯一凭据。
r319 改成"前 3 次逐条 + 之后在 2 的幂那一次补 `[累计第 N 次]`"。

这道测试是我**自己踩出来的**：第一版把 `_LOGGED[msg] = count` 写在了提前 `return` 之后，
于是计数永远停在 4，"第 8 次补一条"一次都没走到，现象和改之前几乎一样 ——
`py_compile` 绿、日志也确实在第 4 次打了一句，看上去完全正常。
所以这里断言的不只是"打过第 4 次"，还包括**第 8/16 次必须出现、第 5/6/7 次必须不出现**。

不需要 C4D：直接从 `uiutil.py` 里抠出 `dbg` 那一段在隔离命名空间里 exec。
（r341 拆分第 1 刀前抠的是 `.pyp`；门牌随 `dbg` 本人迁到 uiutil.py，END 锚点跟着换成
uiutil 里 dbg 段之后的第一行 `ID_CMD = 1062001`——该串在 uiutil.py 内唯一。）
"""
import io
import os
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
SRC = os.path.join(ROOT, "uiutil.py")

START = "_LOGGED = {}"
END = "ID_CMD = 1062001"


def load_dbg(log_path):
    text = io.open(SRC, encoding="utf-8").read()
    i = text.index(START)
    j = text.index(END, i)
    seg = text[i:j]
    ns = {"time": time, "os": os, "LOG_PATH": log_path, "_LOGGED": {}, "_LOG_MAX": 3}
    exec(compile(seg, "dbg_seg", "exec"), ns)
    return ns["dbg"]


def read_msgs(log_path):
    lines = [l for l in io.open(log_path, encoding="utf-8").read().split("\n") if l.strip()]
    return [l.split(" ", 1)[1] for l in lines]        # 去掉时戳，只留消息


def run(n, log_path):
    dbg = load_dbg(log_path)
    for _ in range(n):
        dbg("Command id=2050")
    return read_msgs(log_path)


def main():
    tmpdir = tempfile.mkdtemp()
    bad = []

    # 1) 前 3 次逐条、第 4 次补汇总
    p = os.path.join(tmpdir, "a.log")
    got = run(4, p)
    if len(got) != 4 or "[累计第 4 次]" not in got[-1]:
        bad.append("4 次调用应写出 4 条且末条带[累计第 4 次]，实际 %d 条：%r" % (len(got), got))

    # 2) 关键：计数必须继续往上走 —— 第 8 次要出现，5/6/7 次不许出现
    p = os.path.join(tmpdir, "b.log")
    got = run(8, p)
    if len(got) != 5 or "[累计第 8 次]" not in got[-1]:
        bad.append("8 次调用应写出 5 条(1/2/3/4/8)且末条带[累计第 8 次]，实际 %d 条：%r"
                   % (len(got), got))

    # 3) 16 次那一站也要到
    p = os.path.join(tmpdir, "c.log")
    got = run(16, p)
    if not any("[累计第 16 次]" in g for g in got):
        bad.append("16 次调用里没有[累计第 16 次]：%r" % (got,))

    # 4) 不是 2 的幂的那些次不许刷屏
    p = os.path.join(tmpdir, "d.log")
    got = run(7, p)
    if len(got) != 4:
        bad.append("7 次调用应还是 4 条(第 5/6/7 次静默)，实际 %d 条：%r" % (len(got), got))

    # 5) 不同文本各算各的（去重键是消息全文，带坐标的那类不能互相顶掉）
    p = os.path.join(tmpdir, "e.log")
    dbg = load_dbg(p)
    for _ in range(3):
        dbg("pos x=1")
        dbg("pos x=2")
    got = read_msgs(p)
    if len(got) != 6:
        bad.append("两种文本各 3 次应写 6 条，实际 %d 条：%r" % (len(got), got))

    print("dbg 去重 5 组断言%s" % ("全过" if not bad else "有问题"))
    if bad:
        for b in bad:
            print("   FAIL", b)
        return 1
    print("   OK 前 3 次逐条 / 第 4 次汇总 / 计数继续走到 8 与 16 / 非 2 的幂静默 / 不同文本互不顶替")
    return 0


if __name__ == "__main__":
    sys.exit(main())
