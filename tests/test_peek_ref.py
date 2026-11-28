# -*- coding: utf-8 -*-
"""双击参考图槽 → 中间大图区临时看这张（r322 方案 B）的状态机测试。

只测**逻辑层能测的部分**：进入/切换/退出/作废这四步对画布那六个值
（`bmp_result` `bmp_sent` `mode` `zoom` `off_x/off_y` `split`）做了什么，
以及"退出必须还原成进入前那份"。双击收不收得到、图糊不糊，只有 C4D 里能验。

跑法：`python tests/test_peek_ref.py`（不连网、不开 C4D）。
前提与 `test_hist_scroll.py` 相同：`c4d` 是 `tests/stub` 的假模块，`ai_imggen.pyp`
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

import c4d  # noqa: E402,F401  （假模块；本文件不依赖具体常量值）

_TMP = tempfile.mkdtemp(prefix="peekref_")
_src = io.open(os.path.join(ROOT, "ai_imggen.pyp"), encoding="utf-8").read()
M = types.ModuleType("ai_imggen_under_test")
M.__file__ = os.path.join(_TMP, "ai_imggen.pyp")
sys.modules[M.__name__] = M
exec(compile(_src, M.__file__, "exec"), M.__dict__)

MainDialog = M.MainDialog


class Bmp(object):
    """假位图：只要 GetBw/GetBh 有数、能比身份就够。"""

    def __init__(self, tag, w=100, h=80):
        self.tag, self._w, self._h = tag, w, h

    def GetBw(self):
        return self._w

    def GetBh(self):
        return self._h

    def __repr__(self):
        return "<%s>" % self.tag


class Fake(object):
    """只填 `_peek_ref` / `_peek_exit` / `_peek_drop` 真正碰到的那几个属性，
    方法用 MainDialog 的**未绑定函数**跑，所以测的就是生产那一份逻辑。"""

    def __init__(self):
        A = Bmp("sent白膜", 64, 64)
        B = Bmp("result结果", 128, 96)
        self.bmp_sent = A
        self.bmp_result = B
        self.mode = 0
        self.zoom = 2.0
        self.off_x, self.off_y = 11.0, 22.0
        self.split = 0.37
        self._zoom_b = {"z": 2.0, "d": "100"}
        self._dbl_state = "100"
        self.busy = False
        self._peek = None          # 与 MainDialog.__init__ 保持一致（r322 起显式初始化）
        self.ref_bmps = [Bmp("槽1", 40, 40), None, Bmp("槽3", 50, 50),
                         Bmp("槽4", 60, 60), None, None]
        self.statuses = []
        self.redraws = []
        self.modepicker = 0
        self.center_area = types.SimpleNamespace(
            Redraw=lambda: self.redraws.append("canvas"))

    # —— 被调到的三个"控件动作"，记数即可 ——
    def status(self, s):
        self.statuses.append(s)

    def _redraw_modepicker(self):
        self.modepicker += 1

    def _redraw_slots(self):
        self.redraws.append("slots")

    # 被测的三个方法**直接用 MainDialog 那一份**（方法内部还会互相调用，
    # 所以绑成方法而不是每次传未绑定函数，免得 self._peek_exit 这类内部调用找不到人）。
    _peek_ref = MainDialog._peek_ref
    _peek_exit = MainDialog._peek_exit
    _peek_drop = MainDialog._peek_drop


def call(obj, name, *a):
    return getattr(obj, name)(*a)


N = [0]


def check(cond, what):
    if not cond:
        raise AssertionError("FAIL: " + what)
    N[0] += 1
    print("  OK %s" % what)


try:
    # 1) 空格子：不进 peek，只给一句话
    f = Fake()
    check(call(f, "_peek_ref", 1) is None and f._peek is None,
          "双击空格子不进入 peek（槽2 是空的）")
    check("空的" in f.statuses[-1] and "槽 2" in f.statuses[-1],
          "空格子那句提示说清了是哪一格：%r" % f.statuses[-1])
    check(f.bmp_result.tag == "result结果" and f.mode == 0,
          "空格子不许动画布")
    # 越界同样不许抛
    call(f, "_peek_ref", 99)
    check(True, "槽号越界不抛异常")

    # 2) 进入：画布换成那张，且只留 result（白膜一起清，避免 vis_bmp/导航器按错尺寸）
    f = Fake()
    sent_before, res_before = f.bmp_sent, f.bmp_result
    call(f, "_peek_ref", 0)
    check(f._peek is not None and f._peek["idx"] == 0, "进入 peek 并记住看的是槽1")
    check(f.bmp_result.tag == "槽1" and f.bmp_sent is None,
          "画布只剩参考图（白膜被清掉）")
    check(f.mode == 1 and f.zoom is None and f._zoom_b is None and f._dbl_state == "fit",
          "切到只看 B + 自适应起步")
    check(f._peek["bmp_sent"] is sent_before and f._peek["bmp_result"] is res_before,
          "快照存的是进入前那两张（同一对象，不是复制）")
    check(f._peek["mode"] == 0 and f._peek["zoom"] == 2.0 and abs(f._peek["split"] - 0.37) < 1e-9,
          "模式/倍率/分栏线都进了快照")
    check(f.redraws.count("canvas") == 1 and f.modepicker == 1,
          "进入时刷一次画布和档位按钮")
    check("再双击这一格返回" in f.statuses[-1], "状态栏说清了怎么退出")

    # 3) 再双击同一格 = 退出，六项全部还原
    call(f, "_peek_ref", 0)
    check(f._peek is None, "再双击同一格退出")
    check(f.bmp_sent is sent_before and f.bmp_result is res_before,
          "两张图还原成进入前那两份")
    check((f.mode, f.zoom, f.off_x, f.off_y, f.split) == (0, 2.0, 11.0, 22.0, 0.37)
          and f._zoom_b == {"z": 2.0, "d": "100"} and f._dbl_state == "100",
          "模式/倍率/平移/分栏/双击档位全部还原")

    # 4) 双击另一格 = 换一张看，但快照仍是第一次那份（退出去的是原 A/B，不是第二格）
    f = Fake()
    s0, r0 = f.bmp_sent, f.bmp_result
    call(f, "_peek_ref", 0)
    call(f, "_peek_ref", 2)
    check(f.bmp_result.tag == "槽3" and f._peek["idx"] == 2, "切到槽3 那张")
    check(f._peek["bmp_sent"] is s0 and f._peek["bmp_result"] is r0,
          "切换不覆盖快照（退出去仍回到最初那份）")
    call(f, "_peek_ref", 0)
    check(f.bmp_result.tag == "槽1" and f._peek["idx"] == 0,
          "双击槽1：它不是当前正在看的那格，所以是切过去、不是退出")
    call(f, "_peek_ref", 0)
    check(f._peek is None and f.bmp_result is r0, "再双击一次才退出")

    # 5) 作废：点历史记录 / 开新单之后，退出必须是空操作（不许把参考图盖回结果图）
    f = Fake()
    call(f, "_peek_ref", 3)
    new_result = Bmp("新记录的结果")
    f.bmp_result = new_result                     # 模拟 _show_entry 已把画布换成别的
    call(f, "_peek_drop", "点历史记录")
    check(f._peek is None, "作废把快照清掉")
    before = (f.mode, f.bmp_result)
    call(f, "_peek_exit", "补一次退出")
    check((f.mode, f.bmp_result) == before, "作废之后退出是空操作，不动画布")

    # 6) 没进入过时退出/作废都不许炸
    f2 = Fake()
    call(f2, "_peek_exit", "没进过")
    call(f2, "_peek_drop", "没进过")
    check(f2.bmp_result.tag == "result结果" and f2.mode == 0, "没进入过就退出：画布原样")

    # 7) 三连点（进入→退出→再进入）不留残留
    f = Fake()
    call(f, "_peek_ref", 0)
    call(f, "_peek_ref", 0)
    call(f, "_peek_ref", 0)
    check(f._peek is not None and f.bmp_result.tag == "槽1", "第三次点击重新进入，状态干净")
    call(f, "_peek_exit", "收尾")
    check(f.bmp_result.tag == "result结果" and f.bmp_sent.tag == "sent白膜",
          "收尾退出还原成最初那份")

    print("ALL DONE  双击看图 %d 组断言全过（空格子 / 进入 / 退出 / 切换 / 作废 / 幂等）" % N[0])
finally:
    shutil.rmtree(_TMP, ignore_errors=True)
