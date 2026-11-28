# -*- coding: utf-8 -*-
"""历史列表滚动的离线测试（r307 滚轮偏移 + 自绘胶囊；r309 起右侧**永久留 SB_W 空位**）。

只测**算得动的几何与映射**——滚动条好不好看、滚轮收不收得到，只有 C4D 里能验。
跑法：`python tests/test_hist_scroll.py`（不连网、不开 C4D、全绿打印 ALL DONE）。

两处与真机不同的前提，别当 bug 查：
- `c4d` 是 `tests/stub` 的假模块，它对任何常量返回 0 → 左右键与滚轮会全撞成同一个值，
  所以本文件**手工把用到的几个 channel 赋成互不相同的值**（真 build 里 MOUSEWHEEL=100 实测过）。
- `ai_imggen.pyp` 是在临时目录里 exec 的：它的 `PLUGIN_DIR` 取自 `__file__`，
  这样导入期那句 `dbg("=== import rNN ===")` 写进临时 debug.log，**不会污染项目根那条**
  （那条是"当前 C4D 加载了哪一版"的唯一凭据）。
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

import c4d  # noqa: E402  （假模块，下面覆盖几个必须互不相同的常量）

for _n, _v in (("BFM_INPUT_DEVICE", 1), ("BFM_INPUT_KEYBOARD", 2),
               ("BFM_INPUT_MOUSE", 3), ("BFM_INPUT_CHANNEL", 4),
               ("BFM_INPUT_VALUE", 5), ("BFM_INPUT_X", 6), ("BFM_INPUT_Y", 7),
               ("BFM_INPUT_MOUSELEFT", 8), ("BFM_INPUT_MOUSERIGHT", 9),
               ("BFM_INPUT_MOUSEWHEEL", 100)):
    setattr(c4d, _n, _v)

_TMP = tempfile.mkdtemp(prefix="histscroll_")
_src = io.open(os.path.join(ROOT, "ai_imggen.pyp"), encoding="utf-8").read()
M = types.ModuleType("ai_imggen_under_test")
M.__file__ = os.path.join(_TMP, "ai_imggen.pyp")
sys.modules[M.__name__] = M
exec(compile(_src, M.__file__, "exec"), M.__dict__)

HDR, ROW = M.HistColumnArea.HDR, M.HistColumnArea.ROW


class Owner(object):
    """只填 `HistColumnArea` 真正读的那几个属性。"""

    def __init__(self, n_rows):
        # 名字里编进行号：显示名 = 0924_HH:MM.jpg，每行唯一（组 11 要靠它认出画的是哪几条）
        self.history = [{"name": "20260924_%02d%02d00_r0.jpg" % (i // 6, (i % 6) * 10),
                         "time": "09-24 10:%02d" % (i % 60),
                         "dur": 12.3, "ok": True,
                         "results": ["x/%d.jpg" % i]} for i in range(n_rows)]
        self.hist_bmps = {}
        self.hist_dims = {}          # r327：真实像素另记一份（缩略图已降到 16px）
        self.hist_sel = 0
        self.hist_child = 0
        self.hist_kind = "item"
        self.hist_scroll = 0
        self.hist_col_auto = False
        self.hist_colw = (0.4006, 0.4647, 0.6442, 0.7019)
        self.clicked = []
        self.renamed = []

    def _row_clicked(self, r, lx=None):
        self.clicked.append(r)
        self.clicked_lx = lx            # r327：组行"点箭头才折叠"要验这个值传得对不对

    def _rename_group(self, i):
        self.renamed.append(i)


class Area(M.HistColumnArea):
    def __init__(self, owner, w, h):
        M.HistColumnArea.__init__(self, owner)
        self._w, self._h = w, h
        self.lines = []          # 抓 `_capsule` 真正画出去的每一根线
        self.texts = []          # 抓 DrawMsg 画出去的每段文字 (s, x, y)
        self.bmps = []           # 抓缩略图 DrawBitmap（r311：验半行时有没有裁切到底边之内）
        self.rects = []          # 抓所有实心填充（r311：验有没有画到区域外面糊掉父组下边框）
        self.clips = []          # 抓 SetClippingRegion 的调用参数（r314：验裁切区真的设上了）
        self.clears = 0          # 抓 ClearClippingRegion 调用次数（每帧开头与行循环后各一次）
        # stub 的 `__getattr__` 对缺失属性返回假函数（本文件顶部注过），`_dot_bmp` 里
        # `getattr(self,"_dot_cache",None)` 就会拿到一个函数再去 `in` 它 → TypeError。
        # 真 C4D 里这是 None、走懒加载；测试先塞个真空 dict（圆点图本来也不参与本测试）。
        self._dot_cache = {}

    def GetWidth(self):
        return self._w

    def GetHeight(self):
        return self._h

    def DrawLine(self, x1, y1, x2, y2):
        self.lines.append((x1, y1, x2, y2))

    def DrawText(self, *a):
        self.texts.append(a)

    def DrawBitmap(self, *a):
        self.bmps.append(a)

    def DrawRectangle(self, *a):
        self.rects.append(a)

    def SetClippingRegion(self, *a):
        self.clips.append(a)

    def ClearClippingRegion(self):
        self.clears += 1


class Msg(object):
    """假 BFM_INPUT 消息。值写成字符串时按常量名解析（`CHANNEL="MOUSEWHEEL"` → 100）。"""

    def __init__(self, **kw):
        self.k = {c4d.BFM_INPUT_DEVICE: c4d.BFM_INPUT_MOUSE,
                  c4d.BFM_INPUT_CHANNEL: 0, c4d.BFM_INPUT_VALUE: 0,
                  c4d.BFM_INPUT_X: 0, c4d.BFM_INPUT_Y: 0}
        for name, v in kw.items():
            if isinstance(v, str):
                v = getattr(c4d, "BFM_INPUT_" + v)
            self.k[getattr(c4d, "BFM_INPUT_" + name.upper())] = v

    def GetInt32(self, key):
        return self.k.get(key, 0)


def mk(n_rows, rows_visible=5, w=312):
    """造一个刚好装得下 rows_visible 行的区域。"""
    o = Owner(n_rows)
    return o, Area(o, w, HDR + ROW * rows_visible)


def check(cond, what):
    if not cond:
        raise AssertionError(what)


# 1) 溢出判定：装得下不出条；装不下出条但**列宽一分不变**（r307 追加：覆盖式）
o, a = mk(5, 5)
check(a._max_scroll() == 0, "5 行装 5 行不该可滚，得 %d" % a._max_scroll())
check(a._content_w(312) == 312 - M.HistColumnArea.SB_W, "空位是永久留的，装得下也扣")
check(not a._sb_shown(), "装得下不该判成有滚动条")
check(a._sb_geom(312, a.GetHeight()) is None, "没溢出不该有滚动条几何")
o, a = mk(20, 5)
check(a._max_scroll() == 15, "20 行装 5 行应可滚 15，得 %d" % a._max_scroll())
check(a._content_w(312) == mk(5, 5)[1]._content_w(312), "预算宽不该随溢出变（列因此永不挪）")
check(a._sb_shown(), "20 行装 5 行该出滚动条")

# 2) 永久空位：出不出滚动条，四条分隔线的位置必须**一模一样**
#    （r307 是"装不下才扣"→ 一出现整排往左挤；r309 改成永远扣着，于是永不挪）
seps_nosb = mk(5, 5)[1]._seps(312)
seps_sb = a._seps(312)
check(seps_sb == seps_nosb, "出滚动条后列宽动了：%s vs %s" % (seps_sb, seps_nosb))
check(max(seps_sb) <= a._content_w(312), "分隔线钻进了滚动条空位：%s cw=%d" % (seps_sb, a._content_w(312)))

# 3) 胶囊几何：贴顶/贴底、随偏移单调下行、不许超出轨道
g0 = a._sb_geom(312, a.GetHeight())
check(g0["th1"] == g0["ty1"], "偏移 0 时胶囊顶到轨道顶 %d!=%d" % (g0["th1"], g0["ty1"]))
a._set_scroll(15)
g1 = a._sb_geom(312, a.GetHeight())
check(g1["th2"] == g1["ty2"], "滚到底时胶囊底贴轨道底 %d!=%d" % (g1["th2"], g1["ty2"]))
check(g1["th1"] > g0["th1"], "偏移变大胶囊该下行")
prev = g0["th1"]
for s in range(1, 16):
    a._set_scroll(s)
    th = a._sb_geom(312, a.GetHeight())["th1"]
    check(th >= prev, "偏移 %d 时胶囊跳回去了 %d<%d" % (s, th, prev))
    check(g1["ty1"] <= th, "胶囊越出轨道顶")
    prev = th
a._set_scroll(0)
check(a._sb_geom(312, a.GetHeight())["thumb_h"] >= 12, "胶囊矮到没法按了")

# 4) 夹取：偏移越界后画与点必须回到同一个值（删除/折叠就是这种情况）
a._set_scroll(999)
check(a._scroll() == 15, "越界没夹住：%d" % a._scroll())
check(o.hist_scroll == 15, "夹完没回写 owner：%d" % o.hist_scroll)
o.history = o.history[10:]          # 模拟删掉 10 条
check(a._max_scroll() == 5, "删完该行还能滚 5：%d" % a._max_scroll())
check(a._scroll() == 5, "删完偏移没跟着夹：%d" % a._scroll())
check(a._sb_geom(312, a.GetHeight()) is not None, "还剩 5 行可滚，滚动条不该消失")
o.history = o.history[:5]           # 删到刚好装满
check(a._max_scroll() == 0 and a._scroll() == 0 and not a._sb_shown(),
      "缩回一屏内该把滚动条收掉")

# 5) 滚轮：上滚=往前、下滚=往后，两端夹住不外溢
o, a = mk(40, 5)          # max_scroll = 35
for _ in range(3):
    a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSEWHEEL", VALUE=120))
check(a._scroll() == 0, "顶端继续上滚该停在 0：%d" % a._scroll())
for _ in range(20):
    a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSEWHEEL", VALUE=-120))
check(a._scroll() == 35, "下滚 20 格（每格 3 行）该到底 35：%d" % a._scroll())
a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSEWHEEL", VALUE=120))
check(a._scroll() == 32, "从 35 上滚一格该到 32：%d" % a._scroll())

# 6) 点击命中：屏上行号 + 偏移 = _rows() 绝对下标（点第 3 行、列表已滚 10 行 → 第 13 条）
o, a = mk(40, 5)
a._set_scroll(10)
a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSELEFT", X=60, Y=HDR + ROW * 2 + 6))
check(o.clicked == [12], "滚 10 行后点屏上第 3 行该命中第 13 条（下标 12），得 %s" % o.clicked)
o.clicked = []
a._set_scroll(0)
a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSELEFT", X=60, Y=HDR + 4))
check(o.clicked == [0], "没滚时点第一行该命中 0，得 %s" % o.clicked)

# 7) 最右 SB_W 是永久空位：谁都不占（没滚动条时点它也不选中行）
g = a._sb_geom(312, a.GetHeight())
a._set_scroll(20)
g = a._sb_geom(312, a.GetHeight())
o.clicked = []
band_x = (g["x1"] + g["x2"]) // 2
a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSELEFT", X=band_x, Y=g["th1"] + 1))
check(o.clicked == [], "按在胶囊上不该走行点击")
o.clicked = []
a.InputEvent(Msg(DEVICE="MOUSE", CHANNEL="MOUSELEFT", X=band_x, Y=g["ty2"]))
check(o.clicked == [], "按在轨道空白处也不该走行点击")
check(a._scroll() == 25, "在胶囊下方按轨道 = 往下翻一页（20+5），得 %d" % a._scroll())
o2, a2 = mk(4, 5)                       # 4 行装 5 行：没有滚动条，但空位照样留着
o2.clicked = []
a2.InputEvent(Msg(CHANNEL="MOUSELEFT", X=a2._content_w(312) + 3, Y=HDR + 4))
check(o2.clicked == [], "点在永久空位里不该选中行（列本来就止于 cw）")
o2.clicked = []
a2.InputEvent(Msg(CHANNEL="MOUSELEFT", X=a2._content_w(312) - 3, Y=HDR + 4))
check(o2.clicked == [0], "空位左边一格该照常选中第一行，得 %s" % o2.clicked)

# 8) 列头分隔线拖拽的预算宽与绘制一致：`_drag_sep` 里 sep_pos = frac*w 必须等于 _seps 的值
o, a = mk(40, 5)
seps = a._seps(312)
cwa = 312
for i, frac in enumerate(o.hist_colw):
    check(abs(int(max(0.02, min(0.98, frac)) * cwa) - seps[i]) <= 8,
          "第 %d 根线：拖拽用的宽与绘制用的宽对不上 %s vs %s" % (i, seps, o.hist_colw))

# 9) 空历史不崩、也不出滚动条
o, a = mk(0, 5)
check(a._max_scroll() == 0 and a._sb_geom(312, a.GetHeight()) is None, "空历史不该出滚动条")
check(not a._sb_shown(), "空历史不该出滚动条")

# 10) 胶囊真画出来的形状：左右对称、不超带宽、两端收圆（不是方头）
o, a = mk(40, 8)                 # 区域高一点，轨道才有形状可言
a.lines = []
a._draw_scrollbar(312, a.GetHeight())
check(a.lines, "胶囊一根线都没画")
g = a._sb_geom(312, a.GetHeight())
band_c = (g["x1"] + g["x2"]) / 2.0
widths = {}
for x1, y, x2, y2 in a.lines:
    check(y == y2, "胶囊该是一根根水平线，得 %s" % str(a.lines[:3]))
    widths[y] = x2 - x1 + 1
    check(abs((x1 + x2) / 2.0 - band_c) <= 0.6, "第 %d 行没在带子里居中" % y)
    check(x1 >= g["x1"] - 1 and x2 <= g["x2"] + 1, "第 %d 行越出 10px 带子：=%d..%d" % (y, x1, x2))
ys = sorted(widths)
mid = widths[ys[len(ys) // 2]]
check(widths[ys[0]] < mid, "顶头没收圆，画出来就是方头")
check(widths[ys[-1]] < mid, "底头没收圆")
check(max(widths.values()) <= M.HistColumnArea.SB_W, "胶囊宽超过带子宽")
print("胶囊：宽 %d、高 %d、轨道 %d..%d" % (mid, len(ys), g["ty1"], g["ty2"]))
if os.environ.get("SHOW_CAPSULE"):        # 想看实际画出来的形状时用（默认不打，测试输出别刷屏）
    lo = min(x1 for x1, _y, x2, _y2 in a.lines)
    hi = max(x2 for _x1, _y, x2, _y2 in a.lines)
    for y in ys:
        row = ["."] * (hi - lo + 1)
        for x1, _yy, x2, _y2 in a.lines:
            if _yy != y:
                continue
            for x in range(x1, x2 + 1):
                row[x - lo] = "#"
        print("".join(row))


# 11) 整条 DrawMsg 走一遍：滚动后**画出去的行**必须与点击命中的行号同一套
#     （本文件第 6 组验的是命中侧，这组验绘制侧；两边同源才是"点的就是画的"）
def drawn_names(area):
    """跑一整帧 `DrawMsg`，把每行的名称文字抠成 [(名字, y)]。"""
    area.texts = []
    area.DrawMsg(0, 0, area.GetWidth(), area.GetHeight())
    return [(t[0], t[2]) for t in area.texts
            if len(t) == 3 and isinstance(t[0], str) and t[0].endswith(".jpg")]


o, a = mk(40, 5)
names0 = drawn_names(a)
check(len(names0) == 5, "一屏 5 行该画 5 个名字，得 %d" % len(names0))
check([s for s, y in names0] == [a._disp_name(e) for e in o.history[:5]],
      "偏移 0 时画出来的不是前 5 条：%s" % names0)
check(names0[0][1] == HDR + 5 and names0[1][1] == HDR + ROW + 5,
      "行距/首行 y 不对：%s" % names0)
o.hist_scroll = 10
names10 = drawn_names(a)
check([s for s, y in names10] == [a._disp_name(e) for e in o.history[10:15]],
      "滚 10 行后画的还是前 5 条：%s" % names10)
check([y for s, y in names10] == [y for s, y in names0],
      "滚动后行的屏幕位置不该变（只是换了内容）：%s vs %s" % (names10, names0))
# 与命中侧对齐：屏上第 3 行的名字，必须就是左键点该行时 _row_clicked 收到的那条
a.texts = []
o.clicked = []
a.InputEvent(Msg(CHANNEL="MOUSELEFT", X=60, Y=HDR + ROW * 2 + 6))
row_of_click = o.clicked[0]
check(a._disp_name(o.history[row_of_click]) == names10[2][0],
      "点击命中的第 %d 条与屏上第 3 行画的名字不是一条（%s vs %s）"
      % (row_of_click, a._disp_name(o.history[row_of_click]), names10[2][0]))
# 同一帧里胶囊也必须真的被画出去（空位 [cw..w] 内的水平线只可能来自 `_capsule`）
a.lines = []                       # 单独跑一帧干净的（前面几帧的线要清零才数得准）
a.DrawMsg(0, 0, a.GetWidth(), a.GetHeight())
cw_in_frame = a._content_w(312)
g = a._sb_geom(312, a.GetHeight())
band_lines = [(x1, y, x2, y2) for x1, y, x2, y2 in a.lines if x1 >= cw_in_frame]
check(len(band_lines) == g["thumb_h"],
      "带子里该有 %d 根线（=胶囊高），实得 %d" % (g["thumb_h"], len(band_lines)))
check(all(y >= g["ty1"] and y <= g["ty2"] for _x1, y, _x2, _y2 in band_lines),
      "胶囊画到轨道外了")
# 12) 列头那条带子不许跟着让位（r309 的 bug：横线只画到 cw → 右端断 10px，领导 09-25 报）
hdr_line = [l for l in a.lines if l[1] == HDR and l[3] == HDR]
check(any(l[2] >= 311 for l in hdr_line),
      "表头下横线没通到最右，右端会缺一截：%s" % str(hdr_line))
check(all(l[1] > HDR for l in band_lines),
      "胶囊侵入列头带子了（它该从 HDR+SB_PAD 起）：%s" % str(band_lines[:3]))

# 13) 最后一行被区域底边切到时，实心填充/缩略图/线条都不许画到底边之外
#     （r311：越界那几像素正好糊掉父组 ID_GRP_HISTBOX 的 1px 下边框 = 领导报的"下框线消失"）
class FakeBmp(object):
    def __init__(self, w=64, h=64):     # r327：默认仍是 64x64，让测试能造"降过尺寸的小图"
        self._w, self._h = w, h

    def GetBw(self):
        return self._w

    def GetBh(self):
        return self._h


o, a = mk(20, 5)
a._h = HDR + ROW * 3 + 10            # 高度刻意不是 ROW 的整数倍 → 第 4 行只露出 10px
for i in range(len(o.history)):
    o.hist_bmps["x/%d.jpg" % i] = FakeBmp()      # r327：缓存键换成文件路径
o.hist_sel = 3                       # 让选中行底色也走一遍（它就是那种实心填充）
o.hist_kind = "item"
a.rects, a.bmps, a.lines = [], [], []
a.DrawMsg(0, 0, a.GetWidth(), a.GetHeight())
hh = a.GetHeight()
check(any(b[4] < 16 for b in a.bmps),
      "被切那行的缩略图该裁短（dh<16）才是真裁切，实际 %s" % [b[4] for b in a.bmps])
over = [r for r in a.rects if r[3] > hh - 1]
check(not over, "实心填充画到底边之外了，会糊掉父组下边框：%s h=%d" % (over[:3], hh))
over_b = [b for b in a.bmps if b[2] + b[4] - 1 > hh - 1]
check(not over_b, "缩略图越界：%s h=%d" % (str(over_b[:2]), hh))
check(not [l for l in a.lines if l[3] > hh - 1], "有线条越过区域底边")

# 14) 两条路都验（r314）：真机上 `SetClippingRegion` 在、`ClipRegion` 不在，所以两条都得对
class AreaNoClip(Area):
    """模拟**没有**裁切原语的 build（`getattr(self,"SetClippingRegion",None)` 拿到 None 就是这个情形）。"""
    SetClippingRegion = None


o, a = mk(20, 5)
a._h = HDR + ROW * 3 + 10            # 第 4 行只露 10px
o.hist_bmps = {"x/%d.jpg" % i: FakeBmp() for i in range(20)}
n_clip = len(drawn_names(a))
check(a._clip_ok is True, "stub 有假 ClipRegion，该走裁切路，得 %r" % (a._clip_ok,))
check(n_clip == 4, "有裁切时半行该照画（由 C4D 齐边切断），画了 %d 行" % n_clip)
check((0, HDR, 311, a.GetHeight() - 1) in a.clips,
      "裁切区没按列表区设上，半行文字不会被切：%s" % a.clips)
check(a.clears >= 2, "每帧该先复位再收尾，ClearClippingRegion 只调了 %d 次" % a.clears)
o2, _tmp = mk(20, 5)
o2.hist_bmps = {"x/%d.jpg" % i: FakeBmp() for i in range(20)}
b = AreaNoClip(o2, 312, HDR + ROW * 3 + 10)
n_no = len(drawn_names(b))
check(b._clip_ok is False, "没原语时该走整行对齐路，得 %r" % (b._clip_ok,))
check(n_no == 3, "没裁切原语时半行的文字该不画（画出去会糊框底边），画了 %d 行文字" % n_no)
check(any(b[4] < 16 for b in b.bmps),
      "但那一行的缩略图该照画、只是被切断（r313），实际 %s" % [b[4] for b in b.bmps])
check(bool(b.lines), "半行的圆点/胶囊一条线都没画，说明整行被跳过了")
hh = b.GetHeight()
check(not [r for r in b.rects if r[3] > hh - 1], "整行对齐模式下仍有实心填充越界")
check(not [l for l in b.lines if l[3] > hh - 1], "整行对齐模式下仍有线条越界")
# 整行对齐不该影响命中：屏上第 3 行仍是第 3 条（不是"半行也算一行"）
o2.clicked = []
b.InputEvent(Msg(CHANNEL="MOUSELEFT", X=60, Y=HDR + ROW * 2 + 6))
check(o2.clicked == [2], "整行对齐下点击行号错位，得 %s" % o2.clicked)

# 15) 缩略图按需解码（r318）+ 缓存键是**文件路径**（r327，改这条是为了不再每帧重解）
o, a = mk(6, 3)
a._h = HDR + ROW * 3
o.hist_bmps = {}
got = a._thumb(2, 0)
k2 = "x/2.jpg"
check(k2 in o.hist_bmps, "_thumb 没按**路径**把结果写进缓存：%s" % sorted(o.hist_bmps))
check("x/0.jpg" not in o.hist_bmps,
      "没画到的行不该被顺手解码：%s" % sorted(o.hist_bmps))
o.hist_bmps[k2] = "哨兵"
check(a._thumb(2, 0) == "哨兵", "缓存命中时不该再去解盘")
check(a._thumb(99, 0) is None, "行号越界不该抛异常")
# 顺序变了也不该指错条目（r326 以前键是 (行号,第几张)，新单插到最前就全体错位、只能整表清空）
o.history.insert(0, {"name": "new.jpg", "time": "09-29 16:00", "ok": True,
                     "results": ["x/2.jpg"]})
check(a._thumb(0, 0) == "哨兵", "同一张文件换到别的行号上，缓存该照样命中（键是路径不是行号）")
check(a._thumb(1, 0) is None, "第 1 行现在指的是 x/0.jpg，不该拿到 x/2.jpg 的缓存")

# 16) 历史落盘失败标记（r326，体检报告·结构性 2）：
#     "内存历史 == 盘上历史"这条不变式一旦破了，此后**不许**再用盘上那份覆盖内存。
class HistHost(object):
    """只借 `MainDialog` 那几个真方法，其余属性手工补齐（不建真对话框）。
    r333：`_load_history_ui` 末尾多了一次 `_scan_missing()`（扫"记录在、图已被本地删掉"），
    假宿主必须跟着借过来 —— 不然这里报的是"缺属性"，看着像生产代码炸了，其实是双份没补齐。"""
    _save_hist = M.MainDialog._save_hist
    _load_history_ui = M.MainDialog._load_history_ui
    _scan_missing = M.MainDialog._scan_missing
    _miss_idx = M.MainDialog._miss_idx
    _miss_txt = M.MainDialog._miss_txt

    def __init__(self, root):
        self.root = root
        self.history = []
        self.hist_bmps = {}
        self._hist_bad = False
        self._gen_pid = None
        self.busy = False

    def _data_root(self):
        return self.root


import api as _api                                          # noqa: E402
_r16 = os.path.join(_TMP, "histbad")
os.makedirs(os.path.join(_r16, "history"))
h16 = HistHost(_r16)
h16.history = [{"name": "a.jpg", "ok": True}, {"name": "b.jpg", "ok": True},
               {"name": "c.jpg", "ok": True}]


def _boom(*a, **k):
    raise IOError("被杀毒软件锁住了")


_orig_save = _api.save_history
_api.save_history = _boom
try:
    ok16 = h16._save_hist("测试")
finally:
    _api.save_history = _orig_save
check(ok16 is False, "写失败时 _save_hist 要返回 False")
check(h16._hist_bad is True, "写失败必须留下标记（以前只记一行日志就没事了）")
# 盘上此刻是**旧的一份**（2 条）。带着标记回读，内存那 3 条一条都不能少。
_api.save_history(_r16, [{"name": "盘上1.jpg", "ok": True}, {"name": "盘上2.jpg", "ok": True}])
h16._load_history_ui()
check(len(h16.history) == 3,
      "写失败之后还从盘回读覆盖内存 = 刚出的图从列表消失（剩 %d 条）" % len(h16.history))
check([e["name"] for e in h16.history] == ["a.jpg", "b.jpg", "c.jpg"], "内存那份被盘上的旧表顶掉了")
# 某一次写成功 -> 标记解除 -> 此后允许回读
h16._save_hist("测试恢复")
check(h16._hist_bad is False, "写通了就该解除标记，否则以后永远不回读")
_api.save_history(_r16, [{"name": "新盘上.jpg", "ok": True}])
h16._load_history_ui()
check([e["name"] for e in h16.history] == ["新盘上.jpg"], "解除标记后该照常从盘回读")

# 17) 陈旧占位行对账（r326，体检报告 A2）：C4D 生成中崩掉留下的灰点行不能永久留着
_r17 = os.path.join(_TMP, "recon")
os.makedirs(os.path.join(_r17, "history"))
h17 = HistHost(_r17)
h17.history = [{"time": "上一次的", "pid": "111-1", "ok": None},
               {"time": "本进程在跑的", "pid": "222-1", "ok": None},
               {"time": "正常的", "pid": "333-1", "ok": True}]
_api.save_history(_r17, list(h17.history))
h17._gen_pid = "222-1"
h17._load_history_ui()
by = dict((e["time"], e) for e in h17.history)
check(by["上一次的"]["ok"] is False, "上一次会话留下的占位行必须判已中断")
check(by["上一次的"].get("interrupted") is True, "要留下 interrupted 标记，别只改颜色")
check(by["本进程在跑的"]["ok"] is None, "活线程那一单不许被判掉（`_start_gen` 也会走这里）")
check(by["正常的"]["ok"] is True, "已结算的记录一律不动")

# 18) 列宽分数读盘校验（r326，体检报告 B6）：非递增的存值不该靠绘制里那句 max(prev+8,x) 硬顶
cw, fixed = M._norm_colw(None)
check(cw == M.COLW_DEFAULT and not fixed, "没有这个键 -> 默认值且不算动过（别一开面板就写配置）")
cw, fixed = M._norm_colw([0.4006, 0.4647, 0.6442, 0.7019])
check(cw == M.COLW_DEFAULT and not fixed, "合法值不该被动过")
cw, fixed = M._norm_colw([0.9, 0.1, 0.5, 0.95])
check(list(cw) == sorted(cw) and fixed, "非递增没被修正：%s" % (cw,))
check(min(cw) >= M.COLW_MIN and max(cw) <= M.COLW_MAX, "没夹进 [%.2f,%.2f]：%s"
      % (M.COLW_MIN, M.COLW_MAX, cw))
for i in range(1, 4):
    check(cw[i] > cw[i - 1], "相邻两条线没拉开：%s" % (cw,))
cw, fixed = M._norm_colw([0.5, 0.5, 0.5, 0.5])
check(list(cw) == sorted(cw) and cw[0] < cw[3], "全相等时也要拉开：%s" % (cw,))
cw, fixed = M._norm_colw("abc")
check(cw == M.COLW_DEFAULT and fixed, "类型不对要回默认值并报动过")
cw, fixed = M._norm_colw([0.1, 0.2])
check(cw == M.COLW_DEFAULT and fixed, "长度不对要回默认值")
cw, fixed = M._norm_colw([-5, 0.4, 0.6, 99])
check(cw[0] == M.COLW_MIN and cw[3] == M.COLW_MAX, "越界没夹住：%s" % (cw,))
# 像素级第二道闸：极端分数也不许把分隔线顶出列区（顶出去 `_clip` 就成了反向矩形）
o18, a18 = mk(4, 3)
o18.hist_col_auto = False
o18.hist_colw = (0.9, 0.9, 0.9, 0.9)
seps18 = a18._seps(a18.GetWidth())
cw18 = a18._content_w(a18.GetWidth())
check(all(seps18[i] < seps18[i + 1] for i in range(3)), "分隔线没递增：%s" % (seps18,))
check(max(seps18) <= cw18 - 1, "最后一根线越过列区右界 cw=%d seps=%s" % (cw18, seps18))

# 19) 「历史」标签行的坐标换算（r326，体检报告 B7）：换算一坏就恒判中「清空历史」
class LblOwner(object):
    def __init__(self):
        self.cleared = 0

    def _clear_history(self):
        self.cleared += 1


class LblArea(M.HistLabelArea):
    """把那两个坐标 API 换成可控的假值。"""

    def __init__(self, owner, s2l, l2s, w=260, h=16):
        M.HistLabelArea.__init__(self, owner)
        self._s2l, self._l2s, self._w, self._h = s2l, l2s, w, h

    def Screen2Local(self):
        return self._s2l

    def GetDialog(self):
        return self

    def Local2Screen(self):
        return self._l2s

    def GetWidth(self):
        return self._w

    def GetHeight(self):
        return self._h


# 区域原点在对话框 (3617, 535)（r134 实测值）。换算式：本区原点(对话坐标) = −ax − dx2
#   Screen2Local() = 屏幕(0,0) 在本区局部的位置 = 本区屏幕原点的负值 = (-3617, -535)
#   dialog.Local2Screen() = 对话框(0,0) 的屏幕位置      = (3617, 535)
#   → ox = -(-3617) - 3617 = 0，即 raw 就是局部坐标
lo = LblOwner()
good = LblArea(lo, {"x": -3617, "y": -535}, {"x": 3617, "y": 535}, w=260, h=16)
good._clear_x0 = 206
check(good._to_local(210, 8) == (210, 8), "正常换算就不该报失败")
check(good.InputEvent(Msg(CHANNEL="MOUSELEFT", X=210, Y=8)) is True
      and lo.cleared == 1, "点在「清空历史」那几个字上要命中")
# 换算坏掉（返回值里抠不出两个数）-> 必须当没点到，而不是拿原始坐标去比
lo2 = LblOwner()
bad_area = LblArea(lo2, "None", {"x": 3617, "y": 535}, w=260, h=16)
bad_area._clear_x0 = 206
check(bad_area._to_local(1300, 400) is None, "换算失败要返回 None")
bad_area.InputEvent(Msg(CHANNEL="MOUSELEFT", X=1300, Y=400))
check(lo2.cleared == 0, "换算失败时拿原始对话框坐标去比 = 恒命中清空历史")
# 换算结果落在区域外（原点算飞了）同样不许命中
lo3 = LblOwner()
off = LblArea(lo3, {"x": -9000, "y": -9000}, {"x": 0, "y": 0}, w=260, h=16)
off._clear_x0 = 206
check(off._to_local(300, 400) is None, "换算结果不在本区也算失败")
lo4 = LblOwner()
kbd = LblArea(lo4, {"x": -3617, "y": -535}, {"x": 3617, "y": 535}, w=260, h=16)
kbd._clear_x0 = 206
check(kbd.InputEvent(Msg(DEVICE="KEYBOARD", CHANNEL="MOUSELEFT", X=210, Y=8)) is False
      and lo4.cleared == 0, "键盘事件不该被这个区吃掉（缺 BFM_INPUT_DEVICE 守卫）")


# 20) 分辨率那一列显示的是**真实像素**，不是缩略图的尺寸（r327 自己差点埋的雷）
o, a = mk(3, 3)
o.hist_dims["x/0.jpg"] = (4096, 4096)
check(a._res_txt(o.history[0], "x/0.jpg") == "4096x4096",
      "有记录就直接用记录的真实尺寸：%r" % a._res_txt(o.history[0], "x/0.jpg"))
o.hist_bmps["x/1.jpg"] = FakeBmp(16, 16)          # 缓存里是降过的小图
check(a._res_txt(o.history[1], "x/1.jpg") != "16x16",
      "缩略图已降到 16px，分辨率列绝不能拿它的 GetBw 显示")
check(a._res_txt(o.history[2], "x/不存在.jpg") == "—",
      "既没记录也读不到文件时退回记录里的 size / 破折号")
# r337：图被本地删掉之后那一格该报什么（领导 10-01："这个我删掉的怎么分辨率变成 2K 了"）
o.history[2]["size"] = "2K"                    # 记录里的**请求值** = 下拉框那个 2K
check(a._res_txt(o.history[2], "x/2.jpg") == "—",
      "结果图读不到了不许退回请求值 2K：%r" % a._res_txt(o.history[2], "x/2.jpg"))
o.history[2]["dims"] = [[2048, 2048]]
check(a._res_txt(o.history[2], "x/2.jpg") == "2048x2048",
      "文件没了但出图当场存过真实像素 -> 照报真实像素")
o.history[2]["dims"] = [[], [2048, 2048]]
check(a._res_txt(o.history[2], "x/2.jpg") == "—",
      "dims 里认不出那张写的是空表占位，下标必须与 results 一一对得上")
check(a._res_txt({"results": [], "size": "2K"}, None) == "2K",
      "失败/中断行根本没有结果图，那一格只剩请求值可报（不许跟着改成破折号）")
# 组行：张数进 F 列、只显示数字；分辨率照常显示
o, a = mk(1, 3)
o.history[0]["results"] = ["x/0.jpg", "x/1.jpg", "x/2.jpg"]
o.hist_dims["x/0.jpg"] = (2048, 1152)
a.rects, a.bmps, a.lines, a.texts = [], [], [], []
a.DrawMsg(0, 0, a.GetWidth(), a.GetHeight())
seen = dict((t[0], t[1]) for t in a.texts)
check("3" in seen, "组行的 F 列没有张数，画出去的文字是 %r" % [t[0] for t in a.texts])
check(not any(str(t[0]).endswith("张") for t in a.texts),
      "张数不许带'张'字（领导点名）：%r" % [t[0] for t in a.texts])
check("2048x1152" in seen, "组行的分辨率列没显示真实分辨率：%r" % [t[0] for t in a.texts])
check(any(l[1] == l[3] for l in a.lines), "展开的组行没画出实心三角（该有水平线）")


# 21) 组行的几何与"点箭头才折叠"（r327，全部对着 09-29 量的 PV 数值）
A = M.HistColumnArea
check((A.ARROW_X_DOWN, A.ARROW_X_RIGHT) == (7, 10),
      "箭头横位置和 PV 量的不一致（应为 7 与 10）")
check(A.ARROW_DOWN_W == (8, 6, 4, 2), "▼ 的逐行宽度和 PV 不一致：%s" % (A.ARROW_DOWN_W,))
check(A.ARROW_RIGHT_W == (1, 2, 3, 4, 4, 3, 2, 1),
      "▶ 的逐行宽度和 PV 不一致：%s" % (A.ARROW_RIGHT_W,))
check((A.FOLDER_X, A.FOLDER_W, A.FOLDER_H) == (22, 13, 12),
      "文件夹图标位置/尺寸和 PV 不一致")
check(A.GROUP_NAME_X == 42, "组名起点和 PV 不一致")
# 三个间距：左边线→箭头 7、箭头→图标 8、图标→名字 8
check(A.ARROW_X_DOWN == 7 and A.FOLDER_X - (A.ARROW_X_DOWN + 8) == 7
      and A.GROUP_NAME_X - (A.FOLDER_X + A.FOLDER_W) == 7,
      "三段间距没照量出来的值走（%d/%d/%d）" % (
          A.ARROW_X_DOWN, A.FOLDER_X - (A.ARROW_X_DOWN + 8),
          A.GROUP_NAME_X - (A.FOLDER_X + A.FOLDER_W)))
# 画出来的箭头：展开=▼（4 行、最宽 8）、折叠=▶（8 行、最宽 4）
o, a = mk(1, 3)
o.history[0]["results"] = ["x/0.jpg", "x/1.jpg"]
a.lines = []
a._draw_tri(a.GetHeight() // 2, True, (150, 150, 150), 999)
down_lines = list(a.lines)
a.lines = []
a._draw_tri(a.GetHeight() // 2, False, (150, 150, 150), 999)
right_lines = list(a.lines)
check(len(down_lines) == 4 and max(b - x + 1 for x, _y, b, _y2 in down_lines) == 8,
      "▼ 该是 4 行、最宽 8，实得 %d 行 / 最宽 %d" % (
          len(down_lines), max((b - x + 1) for x, _y, b, _y2 in down_lines) if down_lines else 0))
check(len(right_lines) == 8 and max(b - x + 1 for x, _y, b, _y2 in right_lines) == 4,
      "▶ 该是 8 行、最宽 4，实得 %d 行 / 最宽 %d" % (
          len(right_lines), max((b - x + 1) for x, _y, b, _y2 in right_lines) if right_lines else 0))
# 半行时不许越过区域底边（r311 那一族）
a.lines = []
a._draw_tri(20, True, (150, 150, 150), 21)
check(all(l[1] <= 21 for l in a.lines), "▼ 画到区域底边外面去了：%s" % a.lines)
# 命中：点箭头才切折叠，点名字/图标只选中
o2, a2 = mk(1, 3)
o2.history[0]["results"] = ["x/0.jpg", "x/1.jpg"]
o2.history[0]["collapsed"] = False
hit0, hit1 = A.ARROW_HIT
check(hit0 <= 10 < hit1, "箭头的命中范围没盖住画出来的三角（%s）" % (A.ARROW_HIT,))
check(A.FOLDER_X >= hit1, "命中区盖到文件夹图标上了，点图标会误切折叠：%s vs %d"
      % (A.ARROW_HIT, A.FOLDER_X))
check(A.GROUP_NAME_X >= hit1, "命中区盖到组名上了")

shutil.rmtree(_TMP, ignore_errors=True)
# 22) r333：扫"记录还在、图已被本地删掉"—— 那条保命判定与两句提示
_r22 = os.path.join(_TMP, "miss22")
os.makedirs(_r22)
_ok22 = os.path.join(_r22, "in.jpg")
with open(_ok22, "wb") as f:
    f.write(b"x")
_no22 = os.path.join(_r22, "gone.jpg")
_out22 = os.path.join(_r22, "also_gone.jpg")

h22 = HistHost(_r22)
h22.history = [{"results": [_no22]}, {"results": [_out22]}]
h22._scan_missing()
check(h22._miss_suspect and h22._miss == {},
      "有图的记录**全都缺** -> 判成数据目录没挂上，一条都不许标（这是外接盘那一次的保命闸）")

h22b = HistHost(_r22)
h22b.history = [{"results": [_ok22]}, {"results": [_no22]}]
h22b._scan_missing()
check(not h22b._miss_suspect and h22b._miss == {1: (1, 1)},
      "只要有一条还在，就正常逐条标：%s suspect=%s" % (h22b._miss, h22b._miss_suspect))
check(h22b._miss_txt(h22b.history[1]).startswith(chr(0xff5c)),
      "选中缺图那条要拼一句提示：%r" % h22b._miss_txt(h22b.history[1]))
check("2" not in h22b._miss_txt(h22b.history[0]) and h22b._miss_txt(h22b.history[0]) == "",
      "图都在的那条什么都不该加：%r" % h22b._miss_txt(h22b.history[0]))

h22c = HistHost(_r22)
h22c.history = [{"results": []}, {"results": []}]
h22c._scan_missing()
check(not h22c._miss_suspect and h22c._miss == {},
      "全是失败行/占位行（本来就没图）不算目录可疑，也不标任何一条")

# 两条字段完全相同的记录（同一秒重跑两次）：按值找下标会都落到第一条上，必须按身份找
h22d = HistHost(_r22)
_dup = {"results": [_no22]}
h22d.history = [dict(_dup), _dup]
h22d._scan_missing()
check(h22d._miss_idx(h22d.history[1]) == 1,
      "两条一模一样的记录，下标要按身份找而不是按值找（找到 %s）" % h22d._miss_idx(h22d.history[1]))
check(h22d._miss_idx(h22d.history[0]) == 0, "第一条仍然是 0")

# 23) r337 开面板自动重取：「已中断 + 有任务号」的那条要捞回来，且**不碰 busy**
check(M._unit_cnt([]) == "0 条", "空表也得给一句人话")
check(M._unit_cnt([{"results": ["a"]}, {"results": ["b"]}, {"results": []}]) == "3 条",
      "单张与失败行都算一条")
check(M._unit_cnt([{"results": ["a", "b"]}]) == "1 组", "≥2 张就是一组")
check(M._unit_cnt([{"results": ["a", "b"]}, {"results": ["c"]}]) == "1 组 1 条",
      "混着数时两边都要报")


class FakeQ(object):
    def __init__(self, host):
        self.host = host

    def put(self, item):
        self.host.put.append(item)


class RefetchHost(HistHost):
    """借 `_refetch_interrupted` / `_work_refetch` / `_apply_refetch` 三个真方法。
    线程不起（只记该起哪一单）、`q` 是假队列、`_REFETCH_GAP` 归零（真值 1.5 秒是防撞限流的）。"""
    _refetch_interrupted = M.MainDialog._refetch_interrupted
    _work_refetch = M.MainDialog._work_refetch
    _apply_refetch = M.MainDialog._apply_refetch
    _REFETCH_MAX = M.MainDialog._REFETCH_MAX
    _REFETCH_GAP = 0

    def __init__(self, root):
        HistHost.__init__(self, root)
        self.cfg = {"base_url": "http://x", "api_key": "k"}
        self.hist_sel = 0
        self.statuses = []
        self.redraws = 0
        self.shown = []
        self.put = []
        self.threads = []
        self._refetch_done = False
        self.q = FakeQ(self)

    def status(self, t):
        self.statuses.append(t)

    def _redraw_hist(self):
        self.redraws += 1

    def _show_entry(self, e, c):
        self.shown.append((e.get("time"), c))


_r23 = os.path.join(_TMP, "refetch")
os.makedirs(os.path.join(_r23, "history"), exist_ok=True)
h23 = RefetchHost(_r23)
h23.history = [
    {"time": "09-30 12:01", "pid": "1-1", "ok": False, "interrupted": True,
     "tasks": ["aaa", "bbb"], "results": [], "size": "2K"},
    {"time": "09-29 15:43", "pid": "1-2", "ok": True, "tasks": ["ccc"],
     "results": ["x/1.jpg"]},                       # 已经回填过 -> 不许再动
    {"time": "09-28 10:00", "pid": "1-3", "ok": False, "interrupted": True,
     "tasks": [], "results": []},                   # 没任务号（r326 之前的老记录）-> 不去问
    # 普通**失败**行、但有任务号（例如超时那句）：不在领导划的范围里（"已中断且有任务号"），
    # 它已经弹过框把号报给他了，悄悄翻绿反而吓人 —— 这条断言就是挡"顺手把范围放宽"的
    {"time": "09-27 09:00", "pid": "1-4", "ok": False, "err": "等了 5 分钟还没完成",
     "tasks": ["ddd"], "results": []},
]


class _FakeThread(object):
    def __init__(self, target=None, args=(), daemon=False):
        self.t, self.a = target, args

    def start(self):
        h23.threads.append((self.t, self.a))


_real_threading = M.threading
M.threading = types.SimpleNamespace(Thread=_FakeThread)
try:
    h23._refetch_interrupted()
    h23._refetch_interrupted()          # 第二遍：那道"一个进程只问一遍"的闸
finally:
    M.threading = _real_threading
check(len(h23.threads) == 1, "只该起**一个**后台线程去问站点，得 %d" % len(h23.threads))
_base, _key, jobs, _root = h23.threads[0][1]
check(jobs == [("1-1", ["aaa", "bbb"])],
      "只收集『已中断 + 有任务号 + 一张图都没落上』的那条：%s" % (jobs,))

_P23 = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR"
        + (2048).to_bytes(4, "big") + (1152).to_bytes(4, "big"))


def _fake_refetch(base, key, tid, log=None, timeout=30, deadline=None, cost_out=None):
    if tid == "aaa":
        if cost_out is not None:
            cost_out.append(0.1)
        return [_P23]
    raise _api.ApiError("站点这一单还没有产物（状态=IN_PROGRESS），稍后再取一次")


_orig_refetch = _api.refetch_task
_api.refetch_task = _fake_refetch
try:
    h23._work_refetch(_base, _key, jobs, _root)
finally:
    _api.refetch_task = _orig_refetch
check(len(h23.put) == 1 and h23.put[0][0] == "refetch",
      "一条记录投一次回报，投的是 %s" % ([k for k, _p in h23.put],))
pl = h23.put[0][1]
check(pl["pid"] == "1-1" and len(pl["results"]) == 1 and len(pl["errs"]) == 1,
      "一个号出图、一个号没出图：%s" % ({k: v for k, v in pl.items() if k != "dims"},))
check(pl["dims"] == [[2048, 1152]], "落盘时真实宽高要一起交出去：%s" % (pl["dims"],))
check(os.path.isfile(pl["results"][0]), "图必须已经写在盘上：%s" % (pl["results"],))

h23._apply_refetch(pl)
e0 = h23.history[0]
check(e0["ok"] is True and not e0.get("interrupted") and len(e0["results"]) == 1,
      "捞回来那条要从『已中断』翻回成功：ok=%s interrupted=%s" % (e0.get("ok"), e0.get("interrupted")))
check(e0["cost"] == 0.1, "站点回的花费一起记上（不是新扣的）：%s" % (e0.get("cost"),))
check(e0["dims"] == [[2048, 1152]],
      "捞回来的那张也要把真实宽高写进记录，否则分辨率列还是空的：%s" % (e0.get("dims"),))
check(any("没有再扣钱" in s for s in h23.statuses), "捞回来要在状态栏说一句：%s" % h23.statuses)
check(h23.busy is False, "自动重取绝不许碰 busy")
check(_api.load_history(_r23)[0].get("ok") is True, "回填必须走 `_save_hist` 落到盘上")
check(h23.shown and h23.shown[0][0] == "09-30 12:01",
      "他正看着这条，画布该跟着换成捞回来的图：%s" % h23.shown)

_before = repr(h23.history)
h23._apply_refetch({"pid": "1-3", "results": [], "dims": [], "costs": [], "errs": ["没产物"]})
check(repr(h23.history) == _before, "一张都没捞回来时连一个字节都不许改（那不是失败）")
h23._apply_refetch({"pid": "1-2", "results": ["x/new.jpg"], "dims": [], "costs": [], "errs": []})
check(h23.history[1]["results"] == ["x/1.jpg"],
      "已经有结果的记录不许被重取顶掉（期间他自己又跑了一单）")
h23._apply_refetch({"pid": "nope", "results": ["x/孤儿.jpg"], "dims": [], "costs": [], "errs": []})
check(len(h23.history) == 4, "找不到落点的回报只记日志，不许往表里插新行")

# 后台线程里**没人接的异常会静默死掉**（症状是"什么都没捞回来、日志也一条没有"）——
# 一条记录整条 try 的意义就是"炸了也只丢这一条"。这里故意让第二条在存盘之后炸。
_BAD23 = b"\x89PNG\r\n\x1a\nbroken"
_orig_dims = _api.image_dims


def _dims_that_blow(blob):
    if blob == _BAD23:
        raise RuntimeError("头读不动")
    return (2048, 1152)


def _fake_refetch2(base, key, tid, log=None, timeout=30, deadline=None, cost_out=None):
    return [_P23] if tid == "aaa" else [_BAD23]


_n_put_before = len(h23.put)
_api.image_dims = _dims_that_blow
_api.refetch_task = _fake_refetch2
try:
    h23._work_refetch(_base, _key, [("1-1", ["aaa"]), ("1-5", ["eee"])], _root)
finally:
    _api.refetch_task = _orig_refetch
    _api.image_dims = _orig_dims
check(len(h23.put) == _n_put_before + 1,
      "第二条整条炸了只该丢它自己，第一条的回报必须照投（投了 %d 条）"
      % (len(h23.put) - _n_put_before,))


# 24) 新单落盘那一刻必须把真实宽高写进记录 —— 这是"分辨率"那一列今后的数据源
class GenHost(RefetchHost):
    """再借一个真方法 `_work_gen`（假 `generate_async`，不连网）。"""
    _work_gen = M.MainDialog._work_gen

    def _gen_log(self, msg):
        pass


def _fake_generate_async(*a, **k):
    return [_P23]


_orig_ga = _api.generate_async
_api.generate_async = _fake_generate_async
h24 = GenHost(_r23)
try:
    h24._work_gen({"root": _r23, "base_url": "http://x", "api_key": "k",
                   "model_id": "m", "model_name": "Banana 2", "size": None,
                   "prompt": "p", "sent_prompt": "p", "raw_prompt": "p",
                   "count": 1, "refs": [], "ref_paths": [], "sent": None,
                   "pid": "9-1", "ratio_disp": "1:1", "res_disp": "2K"})
finally:
    _api.generate_async = _orig_ga
check(len(h24.put) == 1 and h24.put[0][0] == "done",
      "假站点回一张图，`_work_gen` 该投一条 done（投的是 %s）" % (h24.put,))
_ent = h24.put[0][1]
check(_ent["dims"] == [[2048, 1152]],
      "新单必须把真实宽高写进记录（不写的话图一删就又变成 2K）：%s" % (_ent.get("dims"),))
check(_ent["results"] and os.path.isfile(_ent["results"][0]),
      "图要已经落在盘上：%s" % (_ent.get("results"),))
check(len(_ent["results"]) == len(_ent["dims"]), "dims 与 results 必须一一对得上")


# 25) Timer 里那一条**跑不了**（无头起不了 GeDialog），所以退一步做结构断言：
#     自动重取的回报必须排在 `_gen_pid` 迟到筛选**之前**，而且那一支不许碰 `busy`。
#     写反了的症状是"图捞回来了但永远不显示"，屏幕上什么都看不出来 —— 正是该由测试挡的那种。
import ast                                       # noqa: E402

_md25 = None                       # MainDialog 那个 ClassDef（下面两条守卫都从它身上找）
for _c25 in ast.parse(_src).body:
    if isinstance(_c25, ast.ClassDef) and _c25.name == "MainDialog":
        _md25 = _c25
check(_md25 is not None, "没找到 MainDialog 类（改名了？那这两条守卫就废了）")
_t25 = next((f for f in _md25.body
             if isinstance(f, ast.FunctionDef) and f.name == "Timer"), None)
check(_t25 is not None, "没在 MainDialog 里找到 Timer（改名了？那这条守卫就废了）")
_L25 = ast.unparse(_t25).splitlines()
_i_ref = next((i for i, L in enumerate(_L25) if "refetch" in L), None)
_i_pid = next((i for i, L in enumerate(_L25) if "_gen_pid" in L), None)
check(_i_ref is not None, "Timer 里根本没有 refetch 那一支 —— 只加了 worker 没加路由 = 永远不显示")
check(_i_pid is None or _i_ref < _i_pid,
      "refetch 必须排在 _gen_pid 迟到筛选之前（它在第%d行，筛选在第%d行）" % (_i_ref, _i_pid))
check(not any("busy" in L for L in _L25[_i_ref:_i_ref + 3]),
      "自动重取那一支不许碰 busy（它没有任何正在跑的单）：%s" % (_L25[_i_ref:_i_ref + 3],))
# 同一族最容易犯的一条（AGENTS：只加按钮不加 Timer 分支 = 点了永远没反应）：
# 方法都写好了但**没人调** —— 症状是"永远不捞、日志也一条没有"，屏幕上看不出来。
_i25 = next((f for f in _md25.body
             if isinstance(f, ast.FunctionDef) and f.name == "InitValues"), None)
check(_i25 is not None, "MainDialog 里没有 InitValues？")
_i25s = ast.unparse(_i25)
check("_refetch_interrupted()" in _i25s, "MainDialog.InitValues 没调用 `_refetch_interrupted` -> 永远不捞")
check(_i25s.index("_load_history_ui()") < _i25s.index("_refetch_interrupted()"),
      "必须排在 `_load_history_ui()` **之后**：任务号是那里挂回记录的，早一步一条候选都收集不到")
check("_backfill_dims()" in _i25s, "InitValues 没调用 `_backfill_dims` -> 老记录宽高永远补不上")
check(_i25s.index("_load_history_ui()") < _i25s.index("_backfill_dims()"),
      "补宽高必须排在 `_load_history_ui()` 之后（历史是那里读进来的）")


# 26) r338 老记录补真实宽高（`_backfill_dims`）+ 量词与计数不许各说一套
class DimHost(HistHost):
    """借真方法 `_backfill_dims`；`_save_hist` 也是真的（要验它确实走唯一写盘出口）。
    ⚠ 配额那个类属性也得搬过来 —— 假宿主不继承 `MainDialog`，漏了它就是 `AttributeError`，
    而 `_backfill_dims` 外层有 try，症状只剩"什么都没补上"（r336 那批测试就栽过同一种漏法）。"""
    _backfill_dims = M.MainDialog._backfill_dims
    _DIMS_FILES = M.MainDialog._DIMS_FILES


_r26 = os.path.join(_TMP, "dims")
os.makedirs(os.path.join(_r26, "history"), exist_ok=True)


def _mkimg(name):
    p = os.path.join(_r26, "history", name)
    with open(p, "wb") as f:
        f.write(_P23)                       # 那张假 PNG 的头里写的就是 2048x1152
    return p


_pa, _pb = _mkimg("a.jpg"), _mkimg("b.jpg")
_gone = os.path.join(_r26, "history", "没了.jpg")
h26 = DimHost(_r26)
h26.history = [
    {"time": "有图没记宽高", "results": [_pa]},
    {"time": "两张都在", "results": [_pa, _pb]},
    {"time": "有一张已被删", "results": [_pa, _gone]},
    {"time": "已经补过", "results": [_pb], "dims": [[2048, 1152]]},
    {"time": "失败行没图", "results": []},
]
h26._backfill_dims()
check(h26.history[0]["dims"] == [[2048, 1152]],
      "单张的老记录该补上：%s" % (h26.history[0].get("dims"),))
check(h26.history[1]["dims"] == [[2048, 1152], [2048, 1152]],
      "两张都要补，顺序与 results 对齐：%s" % (h26.history[1].get("dims"),))
check("dims" not in h26.history[2],
      "有一条量不到就**整条不写** —— 写半份等于把那格永久钉成空格，下次开框也不会再试")
check(h26.history[3]["dims"] == [[2048, 1152]], "已经补过的不许重读")
check("dims" not in h26.history[4], "没有结果图的记录不写 dims")
_disk26 = _api.load_history(_r26)
check(_disk26 and _disk26[0].get("dims") == [[2048, 1152]],
      "补上的必须已经落盘（走 `_save_hist` 唯一出口）：%s" % (_disk26 and _disk26[0],))
h26._backfill_dims()                        # 第二遍：那道"一个进程只跑一遍"的闸
h26.history[0]["dims"] = [[9, 9]]
h26._backfill_dims()                        # 第三遍：仍然不许回头改
check(h26.history[0]["dims"] == [[9, 9]], "`_dims_done` 闸没生效，第二/三遍又动了记录")
h26.history[0]["dims"] = [[2048, 1152]]
# 那道"一个进程只跑一遍"的闸要**可观察**：数文件头被读了几次。
# （光看记录改没改是测不出它的 —— 已补过的记录本来就会被"补过了"那条跳过挡住。）
_reads26 = [0]
_orig_idf = _api.image_dims_file


def _counting_idf(path, *a, **k):
    _reads26[0] += 1
    return _orig_idf(path, *a, **k)


_api.image_dims_file = _counting_idf
try:
    h26c = DimHost(_r26)
    h26c.history = [{"time": "能补的", "results": [_pa]},
                    {"time": "图没了", "results": [_gone]}]
    h26c._backfill_dims()
    check(_reads26[0] == 2, "第一遍该读两个文件头（第二个是量不到的），读了 %d 个" % _reads26[0])
    _n26 = _reads26[0]
    h26c._backfill_dims()
    check(_reads26[0] == _n26 + 1,
          "第二遍只许重试那条量不到的 —— 已补上的靠\"这条已经有 dims\"跳过，"
          "多读了 %d 个" % (_reads26[0] - _n26))
    check(h26c.history[0].get("dims") == [[2048, 1152]] and "dims" not in h26c.history[1],
          "重试不该把已经补上的改掉")
finally:
    _api.image_dims_file = _orig_idf
# 一次最多读多少个文件头那道闸（外接盘上别把开框拖死）
h26b = DimHost(_r26)
h26b._DIMS_FILES = 1
h26b.history = [{"time": "一", "results": [_pa]}, {"time": "二", "results": [_pb]}]
h26b._backfill_dims()
check(h26b.history[0].get("dims") == [[2048, 1152]] and "dims" not in h26b.history[1],
      "配额用完后第二条该留给下次开框：%s / %s"
      % (h26b.history[0].get("dims"), h26b.history[1].get("dims")))

# 量词与计数是**同一条判据**，两处说法不许漂
check(M._unit_word({"results": ["a", "b"]})[0] == "这一组", "≥2 张要说这一组")
check(M._unit_word({"results": ["a"]})[0] == "这条记录", "单张说这条记录")
check(M._unit_word({"results": ["a"]})[1] == "这条", "短式接在时间后面")
check(M._unit_word(None)[0] == "这条记录", "记录都取不到时不许抛")
for _e26 in ([], ["a"], ["a", "b"], ["a", "b", "c"]):
    _r = {"results": list(_e26)}
    check((len(_e26) >= 2) == (M._unit_word(_r)[0] == "这一组")
          == M._unit_cnt([_r]).endswith("组"),
          "量词与计数判据漂了：%d 张 -> %s / %s"
          % (len(_e26), M._unit_word(_r)[0], M._unit_cnt([_r])))

print("ALL DONE  历史列表 26 组断言全过（几何 / 映射 / 绘制与命中同源 / 胶囊形状 / 列头不让位 / "
      "底边不越界 / 两条裁切路 / 缩略图按需 / 落盘失败标记 / 占位行对账 / 列宽校验 / 标签行换算 / "
      "缺图扫描与「目录没挂上」判定 / 分辨率列与「条·组」量词 / 开面板自动重取 / 新单写真实宽高 / "
      "Timer 与 InitValues 路由结构断言 / 老记录补宽高）")


