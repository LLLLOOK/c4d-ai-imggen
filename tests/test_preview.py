# -*- coding: utf-8 -*-
"""AB 尺寸匹配的离线测试（`preview.py` 的 `vis_bmp` / `match_zoom` / `clamp_off`）。
不连 C4D、不读真图：假 bmp 只要 GetBw/GetBh，假 owner 只要 mode/zoom/center_area。
跑法：`python tests/test_preview.py`（全绿打印 ALL DONE，任何断言失败即非零退出）。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "stub"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:    # Windows 控制台默认 GBK，print 中文会直接崩
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import preview as P  # noqa: E402


class Bmp(object):
    def __init__(self, w, h):
        self._w, self._h = w, h

    def GetBw(self):
        return self._w

    def GetBh(self):
        return self._h


class Canvas(object):
    def __init__(self, w, h):
        self._w, self._h = w, h

    def GetWidth(self):
        return self._w

    def GetHeight(self):
        return self._h


class O(object):
    """够用的 MainDialog 替身：preview.py 里那几个模块函数只读这些属性。"""

    def __init__(self, result=None, sent=None, zoom=None, mode=0, cw=800, ch=600):
        self.bmp_result = result
        self.bmp_sent = sent
        self.zoom = zoom
        self.mode = mode
        self.center_area = Canvas(cw, ch)
        self.off_x = 0.0
        self.off_y = 0.0


def disp_w(o, bmp):
    """某图此刻的显示宽（像素）。"""
    w, h = P.canvas_wh(o)
    return bmp.GetBw() * P.eff_scale(o, bmp, w, h)


print("--- 1 vis_bmp：只看 A 时返回 sent，其余返回 result ---")
b, a = Bmp(2048, 2048), Bmp(1707, 1707)
for mode, want in ((0, b), (1, b), (2, a)):
    assert P.vis_bmp(O(result=b, sent=a, mode=mode)) is want, mode
assert P.vis_bmp(O(result=b, sent=None, mode=2)) is b      # 没有 A 就退回 B，不能返回 None
assert P.vis_bmp(O(result=None, sent=a, mode=1)) is a      # 失败行只有白膜
print("  OK 三种 mode 都取对")

print("--- 2 match_zoom：B 在 100%，A 换算成'显示宽等于 B'的百分比 ---")
# 注意：`o.zoom` 是**当前可见那张**的倍率（切回 B 时由 .pyp 里的 _zoom_b 还原），
# 所以这里比的是"A 换算后的显示宽 == B 在它自己那个倍率下的显示宽"，不能拿改完 zoom 后的 B 来比。
o = O(result=b, sent=a, zoom=1.0, mode=1)
target = b.GetBw() * o.zoom          # B 在 100% 时的显示宽 = 2048
z = P.match_zoom(o, a, b)
assert abs(z - 1.2) < 0.005, z            # 2048/1707 = 1.1998 → A 要 120%
o.mode, o.zoom = 2, z
assert abs(disp_w(o, a) - target) < 1.0, (disp_w(o, a), target)
print("  OK A=%d%% 时显示宽 %.1f px == B 的 %.1f px" % (round(z * 100), disp_w(o, a), target))

print("--- 3 match_zoom：B 在自适应（zoom=None）也要能算 ---")
big, small = Bmp(2000, 1500), Bmp(1000, 1000)
o = O(result=big, sent=small, zoom=None, mode=1, cw=800, ch=600)
z = P.match_zoom(o, small, big)
assert z is not None and abs(z - 0.8) < 1e-6, z   # B 自适应 0.4 → 显示宽 800；small 要 0.8
o.zoom = z
assert abs(disp_w(o, small) - 800.0) < 1.0, disp_w(o, small)
print("  OK 自适应基准下 small 换算成 %d%%、显示宽 %.0f px" % (round(z * 100), disp_w(o, small)))

print("--- 4 上下限：极端比例差夹到 10%~1600%，不许溢出 ---")
o = O(result=Bmp(4000, 4000), sent=Bmp(10, 10), zoom=1.0, mode=1)
assert P.match_zoom(o, o.bmp_sent, o.bmp_result) == P.ZOOM_MAX
o = O(result=Bmp(10, 10), sent=Bmp(4000, 4000), zoom=1.0, mode=1)
assert P.match_zoom(o, o.bmp_sent, o.bmp_result) == P.ZOOM_MIN
print("  OK 夹在 [%s, %s]" % (P.ZOOM_MIN, P.ZOOM_MAX))

print("--- 5 异常输入返回 None（调用方保持原倍率，不乱跳）---")
o = O(result=b, sent=a, zoom=1.0, mode=1)
assert P.match_zoom(o, None, b) is None
assert P.match_zoom(o, a, None) is None
assert P.match_zoom(o, Bmp(0, 0), b) is None
print("  OK 缺图 / 零尺寸都不抛")

print("--- 6 clamp_off 按**当前看到的那张**夹（r259 改前一律按 B，A 会被拖出画面）---")
tiny = Bmp(200, 200)                       # 画布 800x600：A 显示宽 200 < 窗口 → 必须居中锁死
o = O(result=Bmp(4000, 4000), sent=tiny, zoom=1.0, mode=2)
o.off_x = o.off_y = 5000.0
P.clamp_off(o, 800, 600)
assert o.off_x == 0.0 and o.off_y == 0.0, (o.off_x, o.off_y)
o.mode = 1                                 # 同一份 off 给 B（4000px 比窗口大）→ 应夹到 ±1600
o.off_x = o.off_y = 5000.0                 # 上一轮已被归 0，重新塞回去才测得出这一轮的夹取
P.clamp_off(o, 800, 600)
assert o.off_x == 1600.0, o.off_x
print("  OK A 锁居中、B 夹到 ±(显示-窗口)/2")

print("--- 7 对比模式左右两半必须**无缝相接**（r315：分隔线看着随缩放变粗的根因）---")
# 截图逐像素量出来是两列：x=142 是画布底色 (43,43,43)、x=143 才是灰线 (140,140,140)
# —— 左半张少画一列，露出底色。根因：`_draw_rect` 里目标矩形是浮点（38% 缩放时 dx=12.4），
# 起点 `int(vx1)` 与宽 `int(vx2-vx1)` 各自截断，右边缘就少一列；整数缩放（100%）时不出现，
# 所以"线随缩放变粗"。修法=先把两条边各自取整，再由取整后的边算宽。
class SeamArea(object):
    def __init__(self, w, h):
        self._w, self._h = w, h
        self.dests = []

    def GetWidth(self):
        return self._w

    def GetHeight(self):
        return self._h

    def DrawBitmap(self, bmp, x, y, w, h, sx, sy, sw, sh, flag):
        self.dests.append((x, y, w, h))


img = Bmp(2048, 2048)
ar = SeamArea(368, 785)
dx, dy, dw, dh = 12.4, 8.6, 300.6, 700.4     # 38% 缩放下的浮点显示矩形
SPLIT = 143                                   # 分隔线所在整数列
P.PreviewArea._draw_rect(ar, img, dx, dy, dw, dh, int(dx), SPLIT)      # 左半
P.PreviewArea._draw_rect(ar, img, dx, dy, dw, dh, SPLIT, dx + dw)      # 右半
assert len(ar.dests) == 2, ar.dests
(lx, _ly, lw, _lh), (rx, _ry, rw, _rh) = ar.dests[0], ar.dests[1]
assert lx + lw == rx, ("左右两半之间漏了一列底色（分隔线看着变粗）", ar.dests)
assert rx + rw >= int(dx + dw), ("右半没画到图边", ar.dests)
# 整数缩放（dx 也是整数）时行为不变，别把老情况改坏
ar2 = SeamArea(368, 785)
P.PreviewArea._draw_rect(ar2, img, 12.0, 8.0, 300.0, 700.0, 12, 143)
P.PreviewArea._draw_rect(ar2, img, 12.0, 8.0, 300.0, 700.0, 143, 312.0)
assert ar2.dests[0][0] + ar2.dests[0][2] == ar2.dests[1][0], ("整数缩放反而漏缝", ar2.dests)
print("  OK 两半相接：左 [%d..%d] 右 [%d..%d]" % (lx, lx + lw - 1, rx, rx + rw - 1))

print("ALL DONE")
