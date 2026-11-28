# -*- coding: utf-8 -*-
"""参考图槽这一族的逻辑层测试（r330 起）。两件事：

**一、按键路由**（`_on_key()` 的分发，不是剪贴板本身——那在 `clip.py`，另有测试）。
三条最容易写坏、坏了最难查的：
① 裸 V **不许**粘贴（那是在打字，不是粘贴）；
② `BFM_INPUT_MODIFIERS` 读不到时（代码里是 -1）**不许**粘贴 —— 真机凭据只证明
   "裸 Z=0 / Ctrl+Z=258"，258=256+2 里哪一位是 Ctrl 仍没反例，所以判据只能是"有没有修饰键"；
   写成"非零即粘贴"就会把读失败(-1)当成按了 Ctrl。
③ 裸 Z 与 Ctrl+Z **都要**放行（09-30 定案后特意保留的，别"顺手"收紧成只认 Ctrl）。

**二、「还有人要用」的引用集合**（`_ref_keep_set()`，r331 起）。两个清理入口
（撤下时的 `_reclaim_paste`、设置窗那颗「清理」的 `_sweep_refs`）共用它，
所以它漏一条来源 = 直接把「原样重跑」还要用的图、或撤销栈等着接回去的图送进回收站。
`_sweep_refs` 本身**不在这里跑** —— 它一路走到 `api.recycle_paths`，那是真往回收站里送。

跑法：`python tests/test_slot_key.py`（不连网、不开 C4D）。
前提与 `test_peek_ref.py` 相同：`c4d` 是 `tests/stub` 的假模块，`ai_imggen.pyp`
在**临时目录**里 exec，所以导入期那句 `dbg("=== import rNN ===")` 不会污染项目根的 `debug.log`。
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

import c4d  # noqa: E402  （假模块；下面把三个字段 id 改成互不相同的值）

# 桩模块的 `__getattr__` 对任何未知名字都回 0 → 三个 BFM_INPUT_* 会撞成同一个 0，
# 那样 `msg.GetInt32(id)` 根本分不出读的是哪个字段。所以先钉成三个不同的数。
c4d.BFM_INPUT_CHANNEL = 101
c4d.BFM_INPUT_VALUE = 102
c4d.BFM_INPUT_MODIFIERS = 103

_TMP = tempfile.mkdtemp(prefix="slotkey_")
_src = io.open(os.path.join(ROOT, "ai_imggen.pyp"), encoding="utf-8").read()
M = types.ModuleType("ai_imggen_under_test")
M.__file__ = os.path.join(_TMP, "ai_imggen.pyp")
sys.modules[M.__name__] = M
exec(compile(_src, M.__file__, "exec"), M.__dict__)

MainDialog = M.MainDialog

Z, V, A = 90, 86, 65          # ASCII 大写：字母键在 BFM_INPUT_CHANNEL 里给大写（真机凭据）
MOD_CTRL = 258                # 09-30 真机 Ctrl+Z / Ctrl+V 实测值


class Msg(object):
    def __init__(self, ch, val=1, mods=0, mods_ok=True):
        self.d = {c4d.BFM_INPUT_CHANNEL: ch, c4d.BFM_INPUT_VALUE: val}
        if mods_ok:
            self.d[c4d.BFM_INPUT_MODIFIERS] = mods

    def GetInt32(self, i):
        if i not in self.d:
            raise ValueError("stub 没给字段 id=%r" % i)
        return self.d[i]


class Fake(object):
    """只填 `_on_key` 真正碰到的那几个属性；被测方法直接用 MainDialog 那一份。"""

    _Z_CHANS = MainDialog._Z_CHANS
    _V_CHANS = MainDialog._V_CHANS

    def __init__(self):
        self.ref_sel = 2
        self._peek = None
        self._ref_undo = []
        self.pastes = []
        self.undos = []

    def _paste_ref(self):
        self.pastes.append(1)

    def _undo_ref(self):
        self.undos.append(1)

    _on_key = MainDialog._on_key


N = [0]


def check(cond, what):
    if not cond:
        raise AssertionError("FAIL: " + what)
    N[0] += 1
    print("  OK %s" % what)


try:
    # 1) Ctrl+V 粘贴
    f = Fake()
    r = f._on_key(Msg(V, 1, MOD_CTRL), "slot2")
    check(r is True and len(f.pastes) == 1, "Ctrl+V 走一次粘贴并吃掉事件")
    check(not f.undos, "Ctrl+V 不该顺带触发撤回")

    # 2) 裸 V 不粘贴
    f = Fake()
    r = f._on_key(Msg(V, 1, 0), "slot2")
    check(r is False and not f.pastes, "不带修饰键的 V 不粘贴（那是在打字）")

    # 3) 修饰键读不到 -> 不粘贴（-1 是"读失败"，不是"按了 Ctrl"）
    f = Fake()
    r = f._on_key(Msg(V, 1, mods_ok=False), "slot2")
    check(r is False and not f.pastes, "MODIFIERS 字段读不到时不粘贴")

    # 4) 抬起键不算
    f = Fake()
    r = f._on_key(Msg(V, 0, MOD_CTRL), "slot2")
    check(r is False and not f.pastes, "val=0（松开）不触发粘贴")

    # 5) 别的字母带 Ctrl 也不该被当成粘贴
    f = Fake()
    r = f._on_key(Msg(A, 1, MOD_CTRL), "slot2")
    check(r is False and not f.pastes and not f.undos, "Ctrl+A 既不粘贴也不撤回")

    # 6) Z 两种都放行（09-30 定案后特意保留）
    for mods, tag in ((0, "裸 Z"), (MOD_CTRL, "Ctrl+Z")):
        f = Fake()
        r = f._on_key(Msg(Z, 1, mods), "slot0")
        check(r is True and len(f.undos) == 1 and not f.pastes,
              "%s 触发撤回一次" % tag)

    # 7) 撤回与粘贴的键码表不许互相撞上
    check(not set(MainDialog._Z_CHANS) & set(MainDialog._V_CHANS),
          "_Z_CHANS 与 _V_CHANS 无交集")
    check(86 in MainDialog._V_CHANS and 90 in MainDialog._Z_CHANS,
          "两张表里确实是 V=86 / Z=90（真机 ASCII 大写那套）")

    # 8) 「还有人要用」的引用集合：三条来源一条都不能少（r331）
    class Keep(object):
        _ref_keep_set = MainDialog._ref_keep_set

        def __init__(self, slots, history, undo):
            self.ref_paths = slots
            self.history = history
            self._undo = undo

        def _undo_paths(self):
            return set(self._undo)

    k = Keep(["S1", None, "S3", None, None, None],
             [{"refs": ["H1", None, "H2"], "sent": "SENT1"},
              {"refs": []},
              {}],
             ["U1"])
    got = k._ref_keep_set()
    check(got == {"S1", "S3", "H1", "H2", "SENT1", "U1"},
          "keep = 槽 + 历史 refs/sent + 撤销栈，正好这六个：%s" % sorted(got))
    check("NOPE" not in got, "没引用过的路径不许混进来")

    # 9) 空/缺字段不许抛（历史里老条目没有 refs 键，撤销栈还没建过）
    k2 = Keep([None] * 6, None, [])
    check(k2._ref_keep_set() == set(), "全空 = 空集合，不是 None、也不抛")
    k3 = Keep([None] * 6, [{"no_such_keys": 1}], [])
    check(k3._ref_keep_set() == set(), "历史条目缺 refs/sent 键也不许抛")

    print("ALL DONE  槽位逻辑层 %d 条断言全过（按键路由 + 引用集合）" % N[0])
finally:
    shutil.rmtree(_TMP, ignore_errors=True)
