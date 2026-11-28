# -*- coding: utf-8 -*-
"""删除确认框的新锚点（r323：跟着"当前选中的那一行历史"走）的几何测试。

只算得动坐标：`_popup_xy_hist_row()` 是个纯公式 —— 拿历史区在对话框内的原点、
表头高 HDR、行高 ROW、右侧永久留白 SB_W、当前选中行 `hist_sel` 与滚动偏移 `hist_scroll`，
算出弹窗左上角的**屏幕**坐标。位置好不好看得在 C4D 里看，但下面这些是硬错，能离线挡住：
选中行被滚出可视区要夹回来、不许压在滚动条那条留白上、拿不到锚点要退回通用位置。

跑法：`python tests/test_popup_anchor.py`（不连网、不开 C4D）。
`ai_imggen.pyp` 在临时目录里 exec（不污染项目根的 `debug.log`，那条是"加载了哪一版"的唯一凭据）。
r342（拆分第 2 刀）：被测的 `_popup_xy*` 一族与偏移常量搬进了 `dialogs.py`，门牌号跟着迁——
调用与打补丁（`_area_org` / 退回用的 `_popup_xy`）一律落在 `dialogs` 模块上；`AiCmd`/`HistColumnArea`
仍取 exec 出来的 M（dialogs 靠宿主登记的 globals 现取，正是这条接线要被本测试守住）。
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

import c4d  # noqa: E402,F401  （假模块）

_TMP = tempfile.mkdtemp(prefix="popanchor_")
_src = io.open(os.path.join(ROOT, "ai_imggen.pyp"), encoding="utf-8").read()
M = types.ModuleType("ai_imggen_anchor_test")
M.__file__ = os.path.join(_TMP, "ai_imggen.pyp")
sys.modules[M.__name__] = M
exec(compile(_src, M.__file__, "exec"), M.__dict__)
import dialogs as D  # noqa: E402  r342：被测函数与常量的现住址（M exec 时已 import 并登记宿主）

HDR, ROW, SBW = M.HistColumnArea.HDR, M.HistColumnArea.ROW, M.HistColumnArea.SB_W
PANEL = (1000, 200)          # 假装面板左上角在屏幕 (1000,200)
ORG = (660, 120)           # 历史区在对话框内的原点（默认值，个别用例改它）


class Area(object):
    """假的历史列表区：生产里它是 `HistColumnArea`，`SB_W` 是它的类属性，这里照给。"""

    SB_W = M.HistColumnArea.SB_W

    def __init__(self, x, y, w, h):
        self._x, self._y, self._w, self._h = x, y, w, h

    def GetWidth(self):
        return self._w

    def GetHeight(self):
        return self._h


class Dlg(object):
    def __init__(self, hist_col, sel, scroll):
        self.hist_col = hist_col
        self.hist_sel = sel
        self.hist_scroll = scroll


def setup(sel=0, scroll=0, ah=294, aw=312, org=ORG, panel=PANEL, with_hc=True):
    hc = Area(0, 0, aw, ah) if with_hc else None
    d = Dlg(hc, sel, scroll) if with_hc else Dlg(None, sel, scroll)
    M.AiCmd.dlg = d
    M.AiCmd.last_pos = panel
    # 历史区在对话框内的原点由 _area_org 给出 —— 直接把它换成常量，测的是公式不是取原点那步
    # r342：_area_org 是 dialogs 模块的全局引用，补丁要打在新门牌上（打 M 上 = 打空 = 假绿）
    D._area_org = lambda area, _o=org: (_o[0], _o[1])
    return d


N = [0]


def check(cond, what):
    if not cond:
        raise AssertionError("FAIL: " + what)
    N[0] += 1
    print("  OK %s" % what)


W, H = 300, 118        # 与 DeleteDialog.ask 里那对尺寸一致


def anchor(w=W, h=H):
    return D._popup_xy_hist_row(w, h)


try:
    # 1) 选中第 0 行：竖直落在第一行中心，水平落在"扣掉留白后"的内容中心
    setup(sel=0, scroll=0)
    x, y = anchor()
    check(y == PANEL[1] + ORG[1] + HDR + ROW // 2 - H // 2,
          "选中第 0 行 -> 竖直对准第一行中心（HDR+%d-高/2）" % (ROW // 2))
    check(x == PANEL[0] + ORG[0] + (312 - SBW) // 2 - W // 2,
          "水平用内容中心：整宽扣掉右侧永久留白 %d，不压在滚动条上" % SBW)

    # 2) 选中第 3 行（都在可视区内）
    setup(sel=3, scroll=0)
    check(anchor()[1] == PANEL[1] + ORG[1] + HDR + 3 * ROW + ROW // 2 - H // 2,
          "选中第 3 行 -> 往下三行")

    # 3) 滚动之后：可视位置 = sel - scroll
    setup(sel=8, scroll=5)
    check(anchor()[1] == PANEL[1] + ORG[1] + HDR + 3 * ROW + ROW // 2 - H // 2,
          "偏移 5、选中 8 -> 它是可视第 3 行")

    # 4) 夹取：选中行滚到视口上方 / 下方
    setup(sel=1, scroll=6)                     # sel - scroll = -5 -> 夹到 0
    top = PANEL[1] + ORG[1] + HDR + ROW // 2 - H // 2
    check(anchor()[1] == top, "选中行滚出视口上方 -> 夹到看得见的第一行")
    vis = (294 - HDR) // ROW
    setup(sel=200, scroll=0)                   # 远超可视行数 -> 夹到最后一行
    want = PANEL[1] + ORG[1] + HDR + (vis - 1) * ROW + ROW // 2 - H // 2
    check(anchor()[1] == want, "选中行滚出视口下方 -> 夹到可见的最后一行（可视 %d 行）" % vis)

    # 5) 区域很矮（只剩一行都不到）也不能炸、也不能算出负可视行
    setup(sel=4, scroll=0, ah=HDR + ROW // 2)
    check(anchor()[1] == top, "区域矮到装不下一整行 -> 仍夹在第一行")

    # 6) 退回通用锚点：拿不到 hist_col / 原点 / 面板位置
    sentinel = (7, 9)
    D._popup_xy = lambda w, h: sentinel   # r342：退回目标也搬了家，补丁打 D 不打 M
    setup(with_hc=False)
    check(anchor() == sentinel, "没有 hist_col -> 退回右栏通用锚点")
    setup()
    D._area_org = lambda area: None
    check(anchor() == sentinel, "取不到控件原点 -> 退回通用锚点")
    setup()
    M.AiCmd.last_pos = None
    check(anchor() == sentinel, "面板位置还没记到 -> 退回通用锚点")

    # 7) 公式里不许把弹窗推到屏幕外：负坐标至少要有日志看得见（这里只验不抛）
    setup(sel=0, scroll=0, org=(-5000, -5000))
    check(isinstance(anchor(), tuple) and len(anchor()) == 2, "极端原点也不抛异常")

    # 8) r334 新增：整张表的动作（「清空历史」）锚在**整块列表正中**，不是某一行
    def anchor_list(w=W, h=H):
        return D._popup_xy_hist_list(w, h)

    DX, DY = D._POPUP_HIST_LIST_DXY      # r336：他把框拖到满意位置后量出来的偏移
    setup(sel=0, scroll=0, ah=294)
    x2, y2 = anchor_list()
    check(y2 == PANEL[1] + ORG[1] + 294 // 2 - H // 2 + DY,
          "清空框竖直 = 历史区正中再加偏移 DY=%d（09-30 他拖出来的那个位置）" % DY)
    check(x2 == PANEL[0] + ORG[0] + (312 - SBW) // 2 - W // 2 + DX,
          "清空框水平 = 删除框那根中心线再加偏移 DX=%d" % DX)
    setup(sel=5, scroll=3, ah=120)
    _x3, y3 = anchor_list()
    check(y3 == PANEL[1] + ORG[1] + 120 // 2 - H // 2 + DY,
          "列表被拖矮了也落在正中（+同一个偏移），且不跟着选中行跑（那是删除框的活）")
    setup(with_hc=False)
    check(anchor_list() == sentinel, "清空框拿不到历史区 -> 退回右栏通用锚点")
    setup()
    M.AiCmd.last_pos = None
    check(anchor_list() == sentinel, "面板位置没记到 -> 清空框也退回通用锚点")

    print("ALL DONE  弹窗锚点 %d 组断言全过（删除框对准选中行 / 滚动换算 / 上下夹取 / 不压留白 / 清空框落在列表正中 / 退回通用锚点）" % N[0])
finally:
    shutil.rmtree(_TMP, ignore_errors=True)
