# -*- coding: utf-8 -*-
"""换保存目录那一段的离线测试：`SettingsDialog._migrate_data` / `_count_data`。

为什么单独一个文件（r338 补的账）：它是本项目里**唯一会把整个目录删掉**的代码路径
（先把 `history/` 与 `refs/` 复制过去，核对数量全成才 `rmtree` 源），
而在此之前十一个离线测试没有一个碰过它 —— 第二次体检报告里那条"`_migrate_data` 全部行为无测试"。

跑法：`python tests/test_migrate.py`（不连网、不开 C4D，全绿打印 ALL DONE）。
`.pyp` 在临时目录里 exec：它导入期那句 `dbg("=== import rNN ===")` 会写进临时 `debug.log`，
**不污染项目根那一条**（那条是"C4D 当前加载了哪一版"的唯一凭据）。
"""
import io
import os
import shutil
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(HERE, "stub"))
sys.path.insert(0, ROOT)
try:    # Windows 控制台默认 GBK，print 中文会直接崩
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import api  # noqa: E402

_TMP = tempfile.mkdtemp(prefix="migrate_")
_src = io.open(os.path.join(ROOT, "ai_imggen.pyp"), encoding="utf-8").read()
M = types.ModuleType("ai_imggen_under_test")
M.__file__ = os.path.join(_TMP, "ai_imggen.pyp")
sys.modules[M.__name__] = M
exec(compile(_src, M.__file__, "exec"), M.__dict__)


class Host(object):
    """只借那两个真方法，不建对话框（它们不碰任何控件）。"""
    _migrate_data = M.SettingsDialog._migrate_data
    _count_data = M.SettingsDialog._count_data


def check(cond, what):
    if not cond:
        raise AssertionError(what)


def make_root(name, files, entries=None):
    """造一个数据根目录。`files` 的键用 `history/a.jpg` 这种正斜杠写法。"""
    root = os.path.join(_TMP, name)
    for rel, blob in files.items():
        p = os.path.join(root, *rel.split("/"))
        d = os.path.dirname(p)
        if not os.path.isdir(d):
            os.makedirs(d)
        with open(p, "wb") as f:
            f.write(blob)
    if entries is not None:
        api.save_history(root, entries)
    return root


def read(path):
    with open(path, "rb") as f:
        return f.read()


def put(path, blob):
    d = os.path.dirname(path)
    if not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "wb") as f:
        f.write(blob)


H = Host()

# 1) 正常搬：文件到齐、历史里的绝对路径换成新目录、源目录删掉
a_img = os.path.join(_TMP, "A", "history", "a.jpg")
a_ref = os.path.join(_TMP, "A", "refs", "r1.png")
A = make_root("A", {"history/a.jpg": b"x" * 10, "refs/r1.png": b"y" * 5},
              [{"results": [a_img], "sent": a_ref}])
B = os.path.join(_TMP, "B")
os.makedirs(B)
n, size = H._count_data(A)
check(n == 3, "`_count_data` 要数到 图 + 参考图 + history.json = 3，得 %d" % n)
check(size == 15 + os.path.getsize(api.history_path(A)),
      "字节数要含 history.json（弹窗上那句 MB 就是从这来的）")
moved, err = H._migrate_data(A, B)
check(err is None, "正常搬不该报错：%s" % (err,))
check(moved == 3, "三个文件都该搬走，实际 %d" % moved)
check(os.path.isfile(os.path.join(B, "history", "a.jpg")), "图没搬过去")
check(os.path.isfile(os.path.join(B, "refs", "r1.png")), "参考图没搬过去")
check(not os.path.isdir(os.path.join(A, "history")), "搬完源 history/ 必须没了（那句'会移走'是这么兑现的）")
check(not os.path.isdir(os.path.join(A, "refs")), "搬完源 refs/ 必须没了")
nb = api.load_history(B)
check(nb and os.path.normpath(nb[0]["results"][0])
      == os.path.normpath(os.path.join(B, "history", "a.jpg")),
      "历史里存的是绝对路径，搬完必须指到新位置：%s" % (nb and nb[0]["results"],))
check(os.path.isfile(nb[0]["results"][0]), "改写后的路径要真在盘上")
print("  1 OK 正常搬：3 个文件到齐、路径改写指向新目录、源目录已删")

# 2) 同名、**大小相同内容不同** -> 立刻停手，源一个不许动
#    （r338 之前这里只比大小，那种情况会被当成同一个文件放行，然后源那份跟着目录一起删掉）
C = make_root("C", {"history/a.jpg": b"1234"})
D = os.path.join(_TMP, "D")
put(os.path.join(D, "history", "a.jpg"), b"abcd")     # 同大小、不同内容
moved, err = H._migrate_data(C, D)
check(err and "内容不同" in err and "a.jpg" in err,
      "同名同大小但内容不同要停手并报出文件名：%s" % (err,))
check(os.path.isdir(os.path.join(C, "history")), "停手时源目录必须原样还在")
check(read(os.path.join(C, "history", "a.jpg")) == b"1234", "源文件内容不许被碰")
print("  2 OK 同名不同内容：停手、报文件名、源完好")

# 3) 同名且**内容相同** -> 视为同一个文件，放行，搬完照样删源
E = make_root("E", {"history/a.jpg": b"1234"})
F = os.path.join(_TMP, "F")
put(os.path.join(F, "history", "a.jpg"), b"1234")
moved, err = H._migrate_data(E, F)
check(err is None, "同名同内容不该被当成冲突：%s" % (err,))
check(not os.path.isdir(os.path.join(E, "history")), "放行之后就该把源删掉")
check(read(os.path.join(F, "history", "a.jpg")) == b"1234", "目标里那份同内容文件不该被改写")
print("  3 OK 同名同内容：放行并删源")

# 4) 旧目录的 history.json 读不出来 -> **绝不许删源**（那份坏文件是唯一能手工救的线索）
G = make_root("G", {"history/a.jpg": b"1"})
put(api.history_path(G), b"{ not json")
Hh = os.path.join(_TMP, "G2")
os.makedirs(Hh)
moved, err = H._migrate_data(G, Hh)
check(err and "读不出来" in err, "坏历史要报'读不出来'：%s" % (err,))
check(os.path.isfile(os.path.join(G, "history", "a.jpg")), "坏历史时源图一个不许删")
check(os.path.isfile(api.history_path(G)), "那份坏 history.json 更是必须留着")
print("  4 OK 坏 history.json：不删源、报清原因")

# 5) 复制中途炸 -> 走最外层 except，源目录同样不许动
I = make_root("I", {"history/a.jpg": b"1", "refs/r.png": b"2"})
J = os.path.join(_TMP, "J")
os.makedirs(J)


def _boom(*a, **k):
    raise RuntimeError("目标盘满了")


_orig_copy2 = shutil.copy2
shutil.copy2 = _boom
try:
    moved, err = H._migrate_data(I, J)
finally:
    shutil.copy2 = _orig_copy2
check(err and "源文件没动" in err, "复制失败要照实说源没动：%s" % (err,))
check(os.path.isfile(os.path.join(I, "history", "a.jpg")), "复制失败时源目录必须完好")
check(os.path.isfile(os.path.join(I, "refs", "r.png")), "另一个源文件也一样")
print("  5 OK 复制中途炸：源完好、错误带原因")

# 6) 没有历史可搬（只有图）：不写空账本、也不许炸
K = make_root("K", {"history/a.jpg": b"1"})
L = os.path.join(_TMP, "L")
os.makedirs(L)
moved, err = H._migrate_data(K, L)
check(err is None, "没有 history.json 时不该报错：%s" % (err,))
check(moved == 1 and os.path.isfile(os.path.join(L, "history", "a.jpg")),
      "只有图也要搬走：moved=%s err=%s" % (moved, err))
check(not os.path.isfile(api.history_path(L)), "没有账本就别凭空造一份空的")
print("  6 OK 只有图没有账本：搬走图、不造空 history.json")

# 7) `_count_data` 只看 history/ 与 refs/，且**子目录里的文件也算字节**
#    （以前按根拼路径 getsize，遇到子目录抛异常被吞 = 弹窗上报的 MB 偏小）
Mm = make_root("M", {"history/a.jpg": b"1" * 100, "history/sub/b.jpg": b"2" * 100,
                     "refs/r.png": b"3" * 100, "config.json": b"4" * 100})
n7, size7 = H._count_data(Mm)
check(n7 == 3, "插件自己的 config.json 不算用户数据，应数到 3，得 %d" % n7)
check(size7 == 300, "子目录里那个也要算进字节，得 %d" % size7)
print("  7 OK _count_data：只数 history/refs、子目录字节也算")

shutil.rmtree(_TMP, ignore_errors=True)
print("ALL DONE  换目录 7 组断言全过（正常搬 / 同名不同内容停手 / 同名同内容放行 / "
      "坏账本不删源 / 复制中途炸 / 没有账本 / 计数口径）")
