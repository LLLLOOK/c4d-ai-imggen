# -*- coding: utf-8 -*-
"""大图预览窗（类 OC 渲染器窗口）：标题行+前后切换+滑动对比下拉+三个打开按钮，
中间 AB 对比拉线/滚轮缩放/拖动查看/双击复位，底部状态行显示缩放百分比。"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c4d
from c4d import gui, bitmaps
import guihelp

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug.log")


def dbg2(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
    except Exception:
        pass


# r341 拆分第 1 刀：`_USE_OFFSCREEN`/`_use_offscreen`/`_ovpen`/`_ovtext` 四份平行副本删除，
# 与主文件共用 `uiutil` 那一份（调用点 `_ovpen(`→`_pen(`；`_ovtext(area,s,x,y)`→`_text(area,x,y,s)`，
# **参数序不同别照抄**）。`_text` 全失败会 dbg 一条——比旧 `_ovtext` 的静默 pass 更合「except 必须显式打日志」。
from uiutil import _pen, _text, _use_offscreen, SizedArea





# r209：缩放模型改「以原始像素为基准」。o.zoom = 相对原图的显示倍率
#   1.0 = 100% = 原图 1:1；None = 自适应（整图缩到刚好铺满窗口，每次绘制按画布尺寸现算）。
ZOOM_MIN = 0.10     # 10%
ZOOM_MAX = 16.0     # 1600%

# r316 曾凑过"1.5px"（主线实色 + 右边一列半像素色），领导 09-26 看完不要，回到**整 2px**。
# 本 build 没有线宽 API，2px 只能照导航器视口框 r272 那招：同一条边并排画两根 1px、往里长。
# 要改粗细就改这里 + 下面画第二根的那个 `+1`。颜色 115 是 r316 按"深一点点"从 140 挪下来的，保留。
SPLIT_LINE_RGB = (115, 115, 115)


def fit_scale(bmp, w, h):
    """把整张图缩到刚好铺满 w×h 画布的倍率（相对原始像素）。"""
    try:
        bw, bh = bmp.GetBw(), bmp.GetBh()
    except Exception:
        return 1.0
    if bw < 1 or bh < 1 or w < 1 or h < 1:
        return 1.0
    return min(float(w) / bw, float(h) / bh)


def eff_scale(o, bmp, w, h):
    """当前**有效**显示倍率（相对原始像素）。o.zoom=None → 自适应现算。"""
    if getattr(o, "zoom", None) is None:
        return fit_scale(bmp, w, h) if bmp is not None else 1.0
    return o.zoom


def vis_bmp(o):
    """画布里**当前实际看到**的那张图：`mode==2`（只看 A/sent）→ sent，其余（对比、只看 B）→ result。
    以前各处一律写 `bmp_result or bmp_sent`，于是单看 A 时百分比、平移夹框都按 B 的尺寸算——
    两张分辨率不同就错（r259 起 A 有了自己换算出来的倍率，这个错会直接显形）。"""
    if getattr(o, "mode", 0) == 2 and getattr(o, "bmp_sent", None) is not None:
        return o.bmp_sent
    return getattr(o, "bmp_result", None) or getattr(o, "bmp_sent", None)


def canvas_wh(o):
    """大图画布的宽高（主面板叫 center_area、大图窗叫 area；拿不到就退 1×1 让调用方自己判）。"""
    ca = getattr(o, "center_area", None)
    if ca is None:
        ca = getattr(o, "area", None)
    try:
        w, h = ca.GetWidth(), ca.GetHeight()
        return max(1, int(w)), max(1, int(h))
    except Exception:
        return 1, 1


def match_zoom(o, side, ref):
    """把 `side` 的倍率换算成「显示宽 = `ref` 此刻的显示宽」，算不了返回 None（调用方保持原值）。
    领导要的语义：B 在 100% 时切到 A，A 应自动显示成 120% 之类，两张看上去一样大。
    只对齐**宽**（两张比例不同时长图的高度本来就不可能同时对齐，跟对比模式的共框同一个取舍）。"""
    try:
        sw, sh = side.GetBw(), side.GetBh()
        rw, rh = ref.GetBw(), ref.GetBh()
    except Exception:
        return None
    if sw < 1 or rw < 1:
        return None
    w, h = canvas_wh(o)
    # ref 的有效倍率：o.zoom 是数值时就是它；None（自适应）时按画布现算
    ref_eff = eff_scale(o, ref, w, h)
    z = ref_eff * float(rw) / float(sw)
    return round(max(ZOOM_MIN, min(ZOOM_MAX, z)), 4)


def zoom_step(z):
    """滚轮步进：<100% 走 10%，100–500% 走 25%，500–1000% 走 50%，≥1000% 走 100%。"""
    if z < 1.0:
        return 0.10
    if z < 5.0:
        return 0.25
    if z < 10.0:
        return 0.50
    return 1.00


# r209：本 build 不派发 BFM_INPUT_DOUBLE（debug.log 实证：双击=两条同坐标 ch=1 事件），
# 只能自己按"两次左键按下间隔<0.5s 且位置相近"判定双击。
DBL_GAP = 0.5        # 秒
DBL_DIST = 24        # 像素


def toggle_fit_100(o):
    """100%(原始像素) ↔ 自适应(整图铺满) 来回切，都居中 off。"""
    if getattr(o, "_dbl_state", "fit") == "fit":
        o.zoom = 1.0
        o._dbl_state = "100"
    else:
        o.zoom = None
        o._dbl_state = "fit"
    o.off_x = o.off_y = 0.0
    o.update_status()


def is_double(area, lx, ly):
    """判断本次左键按下是否构成双击：与本区上次按下时间<DBL_GAP 且距离<DBL_DIST。
    命中则清空上次记录（防三连击连续触发），返回 True；否则记录本次并返回 False。"""
    now = time.time()
    prev = getattr(area, "_last_click", None)
    if prev is not None and (now - prev[0]) < DBL_GAP \
            and abs(lx - prev[1]) < DBL_DIST and abs(ly - prev[2]) < DBL_DIST:
        area._last_click = None
        return True
    area._last_click = (now, lx, ly)
    return False


def clamp_off(o, w, h):
    """r212：把平移偏移夹到「图片不出框」——领导"图像要一直在大图窗口中间，
    不能把图片移出画面外"。图片显示尺寸(bw*eff)比窗口小 → 强制居中 off=0（拖不动）；
    比窗口大 → off 夹到 ±(显示尺寸-窗口)/2，最多让图片边缘贴住窗口边，不露空白也拖不出去。"""
    bmp = vis_bmp(o)     # r259：按**当前看到的那张**夹（以前一律 result，单看 A 时夹错尺寸）
    if bmp is None or w < 1 or h < 1:
        return
    try:
        bw, bh = bmp.GetBw(), bmp.GetBh()
    except Exception:
        return
    if bw < 1 or bh < 1:
        return
    eff = eff_scale(o, bmp, w, h)
    lim_x = (bw * eff - w) / 2.0
    lim_y = (bh * eff - h) / 2.0
    if lim_x > 0:
        o.off_x = max(-lim_x, min(lim_x, o.off_x))
    else:
        o.off_x = 0.0
    if lim_y > 0:
        o.off_y = max(-lim_y, min(lim_y, o.off_y))
    else:
        o.off_y = 0.0


# r49：浮层绘制核心提成模块级函数，供 PreviewArea 浮层与 NavPanelArea 共用。
# area 是 GeUserArea 实例；w/h 是主画布宽高（用于视口框映射），cw/ch 是缩略图区宽高。
def draw_overlay_hist(area, o, ox, oy, cw, ch, oy2):
    bins = getattr(o, "hist_bins", None)
    if not bins:
        try:
            # r91：同"暂无图"——文字背景 (60,60,65)→(43,43,43) 对齐面板底色，去白底块
            area.DrawSetTextCol(c4d.Vector(0.45, 0.45, 0.45),
                                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception:
            pass
        _text(area, ox + 8, oy + 8, "暂无直方图")
        return
    mx = max(bins) or 1
    n = len(bins)
    usable_h = ch - 12
    if usable_h < 4:
        return
    _pen(area, (150, 150, 160))
    for i in range(n):
        bx = ox + 4 + i * (cw - 8) // n
        hh = int(bins[i] * usable_h / mx)
        if hh > 0:
            area.DrawLine(bx, oy2 - 5, bx, oy2 - 5 - hh)


def draw_overlay_nav(area, o, w, h, ox, oy, cw, ch, zoom=None):
    # r209：视口框用**有效倍率**（o.zoom=None 时现算自适应），与大图实际显示一致。
    # r326（体检报告 B3）：这里以前写 `o.bmp_result or o.bmp_sent` —— 「只看 A」时导航器画的是 B、
    # 倍率基准也是 B，点它给 A 定位，两张尺寸不同时步进档位整个是错的。r259 已经为此写了
    # `vis_bmp()`，主面板那处早换了，这几处漏了。
    bmp = vis_bmp(o)
    if bmp is None:
        try:
            # r91：文字背景色 (60,60,65)→(43,43,43) 对齐 NavPanelArea 实际底色——
            # (60,60,65) 比面板 (43,43,43) 亮，DrawText 背景画出来像"白底块"（领导反馈）。
            # 前景 (0.45,0.45,0.45) 与左侧"暂无图片"一致，保持不变。
            area.DrawSetTextCol(c4d.Vector(0.45, 0.45, 0.45),
                                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception:
            pass
        _text(area, ox + 8, oy + 8, "暂无图")
        return
    bw, bh = bmp.GetBw(), bmp.GetBh()
    if bw < 1 or bh < 1:
        return
    s = min(float(cw - 8) / bw, float(ch - 8) / bh)
    dw, dh = int(bw * s), int(bh * s)
    if dw < 1 or dh < 1:
        return
    tx = ox + (cw - dw) // 2
    ty = oy + (ch - dh) // 2
    try:
        area.DrawBitmap(bmp, tx, ty, dw, dh, 0, 0, bw, bh,
                        c4d.BMP_NORMALSCALED)
    except Exception:
        pass
    # 视口指示矩形：画布可见区映射到缩略图（大图有效倍率 eff，None=自适应现算）
    eff = eff_scale(o, bmp, w, h)
    fdw = bw * eff
    fdh = bh * eff
    fdx = (w - fdw) / 2.0 + o.off_x
    fdy = (h - fdh) / 2.0 + o.off_y
    if fdw < 1 or fdh < 1:
        return
    vx1 = max(0.0, fdx)
    vy1 = max(0.0, fdy)
    vx2 = min(float(w), fdx + fdw)
    vy2 = min(float(h), fdy + fdh)
    if vx2 - vx1 < 1 or vy2 - vy1 < 1:
        return
    rx1 = tx + int((vx1 - fdx) * dw / fdw)
    ry1 = ty + int((vy1 - fdy) * dh / fdh)
    rx2 = tx + int((vx2 - fdx) * dw / fdw)
    ry2 = ty + int((vy2 - fdy) * dh / fdh)
    _pen(area, (102, 102, 102))   # r211：视口框对齐 PV——领导给 PV 截图，采样其视口矩形=中性灰(102,102,102)（原(170,170,170)偏亮）
    # r272：加粗到 2px（领导"导航框再粗 1px"）。本 build 没有线宽 API，只能同一条边并排画两根 1px；
    # **往里长**（外边界 rx1/ry1/rx2-1/ry2-1 一根不动，第二根往里 1px），这样框的位置和大小看着没变。
    for k in (0, 1):
        area.DrawLine(rx1, ry1 + k, rx2 - 1, ry1 + k)            # 上
        area.DrawLine(rx1, ry2 - 1 - k, rx2 - 1, ry2 - 1 - k)    # 下
        area.DrawLine(rx1 + k, ry1, rx1 + k, ry2 - 1)            # 左
        area.DrawLine(rx2 - 1 - k, ry1, rx2 - 1 - k, ry2 - 1)    # 右


class PreviewArea(gui.GeUserArea):
    # 类属性兜底：离线 stub 的 GeUserArea 带 `__getattr__`，缺属性返回假函数（恒真），
    # 只有写成类属性才能让"只报一次"那条分支真的走进去。
    _sz_logged = False
    _draw_n = 0

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner

    def GetMinSize(self, *args):
        # r117：200×150→120×80，降低最小尺寸让窗口能对角缩得更小（领导"所有都拉小"）。
        # 之前 r103 回退的是"面板不跟窗口缩"的方向问题；这里只是放开可缩小的下限。
        return 120, 80

    def Sized(self, w, h):
        # r211 起就想修"拖动分隔条/拉大窗口后新露出的条带露白底"，但那三次挂的都是
        # `Resize` —— **`GeUserArea` 没有这个方法**，真名是 `Sized(self, w, h)`（SDK 2026.1）。
        # r288 改名，并加一行取证：本区是主画布，它到底有没有被调到，是这一族问题的总开关。
        try:
            gui.GeUserArea.Sized(self, w, h)
        except Exception:
            pass
        try:
            clamp_off(self.owner, w, h)
        except Exception:
            pass
        try:
            self.Redraw()
        except Exception:
            pass
        if not getattr(self, "_sz_logged", False):
            self._sz_logged = True
            try:
                dbg2("PreviewArea.Sized(%dx%d) -> 已强制整区 Redraw" % (w, h))
            except Exception:
                pass

    def DrawMsg(self, *args):
        o = self.owner
        w, h = self.GetWidth(), self.GetHeight()
        if not getattr(self, "_logged", False):
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
        # r289 取证（前 6 次）：09-23 那张截图里工具条那一行残留的是**本区的画面**
        # （浅灰 229 = 白模图底色，中间还有半个人偶头），所以本区被调几次、脏矩形是什么，
        # 和 `ToolBarFiller` 的日志对起来才能定"谁把画布画到那一行上"。
        _dn = getattr(self, "_draw_n", 0)
        if _dn < 6:
            self._draw_n = _dn + 1
            dbg2("PreviewArea.DrawMsg#%d 区=%dx%d rect=%s" % (self._draw_n, w, h, args))
        try:
            self.DrawSetPen(c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception:
            try:
                self.DrawSetPen((43, 43, 43))
            except Exception:
                pass
        # r216：横向仍超刷挡右侧残留；r244：纵向收到 h-1——和 r242 的 NavPanelArea 同一个雷，
        # 过刷会糊掉本区下方的组边框（症状时有时无，取决于缓冲实际尺寸）。
        self.DrawRectangle(0, 0, w + 2000, h - 1)
        if o.bmp_result is None and o.bmp_sent is None:
            try:
                self.DrawSetTextCol(c4d.Vector(0.45, 0.45, 0.45),
                                    c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
            except Exception:
                pass
            try:
                self.DrawText("暂无图片", 10, 10)
            except Exception:
                try:
                    self.DrawText(10, 10, "暂无图片")
                except Exception:
                    pass
            return
        both = o.bmp_sent is not None and o.bmp_result is not None
        show_split = o.mode == 0 and both
        if o.mode == 2 and o.bmp_sent is not None:
            self._draw_zoomed(o.bmp_sent, 0, w)
        elif o.bmp_result is not None:
            if show_split:
                # r208：对比模式两张图用**同一个显示矩形**（以 result 为准），
                # 白膜(sent)即使比例不同也拉伸进该矩形 → 左右半屏竖向严格对齐，
                # 消除"图像卡在上面灰色区/接缝错位"（旧版各画各的 _fit，比例不同就错开）。
                rdx, rdy, rdw, rdh = self._fit_rect(o.bmp_result)
                ix, iy, iw, ih = int(rdx), int(rdy), int(rdw), int(rdh)
                split_px = ix + int(max(0.0, min(1.0, o.split)) * max(1, iw))
                # r315：右界传浮点 `rdx + rdw`，不传 `ix + iw`（两个 int 相加会比真实右界少 1px，
                # 同一族小数问题）
                self._draw_rect(o.bmp_result, rdx, rdy, rdw, rdh, split_px, rdx + rdw)
                self._draw_rect(o.bmp_sent, rdx, rdy, rdw, rdh, ix, split_px)
                # r195：分隔线只画在图片竖向范围内（不跑到图片外空白），灰线
                # r293：分隔线同样夹进本区（`iy` 放大后是负数，线会画到工具条那一行上）
                _ly1 = max(0, iy)
                _ly2 = min(self.GetHeight(), iy + max(1, ih))
                if _ly2 - _ly1 > 1:
                    # r316 试过"1.5px"（第二根用半像素色），领导 09-26 说"还是用 2px 吧"
                    # → 两根同色并排，宽度恒定、与缩放无关（线宽本来就不随缩放变，见 r315 那条漏缝）。
                    try:
                        _pen(self, SPLIT_LINE_RGB)
                        self.DrawLine(split_px, _ly1, split_px, _ly2 - 1)
                        if split_px + 1 < self.GetWidth():
                            self.DrawLine(split_px + 1, _ly1, split_px + 1, _ly2 - 1)
                    except Exception as e:
                        dbg2("PA 分隔线 ERR %s: %s" % (type(e).__name__, e))
                # r200：A/B 用亮绿字、无底色块（背景=画布 43，顶部深色处看不出底）
                try:
                    self.DrawSetTextCol(c4d.Vector(0.55, 0.85, 0.55),
                                        c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
                except Exception:
                    pass
                for _ch, _cx in (("A", max(2, split_px - 16)), ("B", split_px + 6)):
                    for _dx, _dy in ((0, 0), (1, 0), (0, 1)):
                        try:
                            self.DrawText(_ch, _cx + _dx, 2 + _dy)
                        except Exception:
                            try:
                                self.DrawText(_cx + _dx, 2 + _dy, _ch)
                            except Exception:
                                pass
            else:
                self._draw_zoomed(o.bmp_result, 0, w)

    def _fit_rect(self, bmp):
        """某图在当前 zoom/off 下的浮点显示矩形 (dx, dy, dw, dh)。
        r209：以原始像素为基准——dw=bw*eff（eff=o.zoom，None 时现算自适应铺满）。"""
        o = self.owner
        w, h = self.GetWidth(), self.GetHeight()
        try:
            bw, bh = bmp.GetBw(), bmp.GetBh()
        except Exception:
            return 0.0, 0.0, float(w), float(h)
        if bw < 1 or bh < 1:
            return 0.0, 0.0, float(w), float(h)
        eff = eff_scale(o, bmp, w, h)
        dw = bw * eff
        dh = bh * eff
        dx = (w - dw) / 2.0 + o.off_x
        dy = (h - dh) / 2.0 + o.off_y
        return dx, dy, dw, dh

    def _draw_rect(self, bmp, dx, dy, dw, dh, clip_left, clip_right):
        """把 bmp 画进指定显示矩形 (dx,dy,dw,dh)，横向裁剪到 [clip_left, clip_right]。
        对比模式两张图传同一矩形 → 竖向严格对齐（比例不同则白膜被拉伸进结果框）。"""
        try:
            bw, bh = bmp.GetBw(), bmp.GetBh()
        except Exception:
            return
        if bw < 1 or bh < 1 or dw < 1 or dh < 1:
            return
        # r293：**纵向也裁进本区，横向的上限也不能只信 `clip_right`**。
        # 放大时 `_fit_rect` 给的 `dy` 是负的、`dh` 比区高还大，而这里以前**只裁横、纵向一行没裁**
        # → 图片上半截画到工具条那一行上（09-23 截图里那条浅灰带中嵌着"半个人偶头"就是它）、
        # 下半截画到下面几行。溢出像素只能等邻区自己重绘才盖得掉，
        # 这就是领导说的"滚轮放大后四周卡着、缩小到装得下再拉一下就恢复"——根因在这里，不在重绘时序。
        aw, ah = self.GetWidth(), self.GetHeight()
        # r315：**先把四条边各自取整，再由取整后的边算宽**。
        # 原来起点用 `int(vx1)`、宽用 `int(vx2 - vx1)`，两处各截一次小数——非 100% 缩放时
        # 显示矩形是浮点（例 dx=12.4、右界 143），左半就少画一列，两半之间漏出一条
        # 画布底色 (43,43,43) 的缝，紧贴着那根 1px 灰线 → 领导看到的"分隔线随缩放变粗"。
        vx1 = int(round(max(dx, clip_left, 0)))
        vx2 = int(round(min(dx + dw, clip_right, aw)))
        vy1 = int(round(max(dy, 0)))
        vy2 = int(round(min(dy + dh, ah)))
        if vx2 - vx1 < 1 or vy2 - vy1 < 1:
            return
        s1 = int((vx1 - dx) * bw / dw)
        s2 = int((vx2 - dx) * bw / dw)
        t1 = int((vy1 - dy) * bh / dh)
        t2 = int((vy2 - dy) * bh / dh)
        s1 = max(0, min(bw, s1))
        s2 = max(0, min(bw, s2))
        t1 = max(0, min(bh, t1))
        t2 = max(0, min(bh, t2))
        if s2 - s1 < 1 or t2 - t1 < 1:
            return
        try:
            self.DrawBitmap(bmp, vx1, vy1, vx2 - vx1, vy2 - vy1,
                            s1, t1, s2 - s1, t2 - t1, c4d.BMP_NORMALSCALED)
        except Exception as e:
            # 原来只有 `traceback.print_exc()`——它不进 debug.log（本页红线），
            # 出图路真炸了就是"画布空白且查不到原因"。
            dbg2("_draw_rect DrawBitmap ERR %s: %s" % (type(e).__name__, e))

    def _draw_zoomed(self, bmp, clip_left, clip_right):
        dx, dy, dw, dh = self._fit_rect(bmp)
        self._draw_rect(bmp, dx, dy, dw, dh, clip_left, clip_right)

    def _img_rect(self, bmp):
        """某图在当前 zoom/off 下于画布中的显示矩形 (ix, iy, iw, ih)。
        r209：直接取 _fit_rect 的整数版（同一套 eff+off 算法），供对比线/抓取判定。"""
        dx, dy, dw, dh = self._fit_rect(bmp)
        return int(dx), int(dy), int(dw), int(dh)

    def _set_drag_cursor(self, on):
        """拖分隔线时切换鼠标光标（左右调整）。本 build 若无对应常量就退回默认。
        r319：`dir(c4d)` 全量扫描撤了（红线：全量扫描不许进消息回调，r283 就是代价实测过的那次），
        只留"这个 API 在不在"这一句结论——取证目的早已达成（`c4d-api-reality.md`：本 build 没有）。"""
        mp = getattr(self, "SetMousePointer", None)
        if not getattr(self, "_mp_logged", False):
            self._mp_logged = True
            dbg2("PA SetMousePointer=%s" % (mp is not None,))
        if mp is None:
            return
        try:
            if on:
                for nm in ("MOUSE_LEFTRIGHT", "MOUSE_LR", "SPECIAL_POINTER_LEFTRIGHT",
                           "ARROWLEFTRIGHT", "MOUSE_ARROWLEFTRIGHT"):
                    v = getattr(c4d, nm, None)
                    if v is not None:
                        mp(v)
                        return
                # 没找到左右光标常量，退回默认
                mp(0)
            else:
                mp(0)
        except Exception:
            pass

    def CheckCursor(self, x, y):
        """悬停到分隔线附近→左右调整光标。CheckCursor 是 C4D 的 hover 光标回调
        （与不派发的 MouseMove 不同），x/y 已是本区局部坐标，直接和 split_px 比。"""
        o = self.owner
        try:
            if (o.mode == 0 and o.bmp_result is not None
                    and o.bmp_sent is not None):
                ix, iy, iw, ih = self._img_rect(o.bmp_result)
                split_px = ix + o.split * max(1, iw)
                if abs(x - split_px) < 8:
                    if not getattr(self, "_cur_probed", False):
                        self._cur_probed = True
                        # r319：这里原来还要 `dir(c4d)` 全扫一遍候选常量名（回调里的全量扫描 = 红线）。
                        # 留着这一句一次性日志只为回答"CheckCursor 到底会不会被调"，够用了。
                        dbg2("PA CheckCursor 命中 x=%d y=%d SPECIAL_POINTER_LEFTRIGHT=%s"
                             % (x, y, getattr(c4d, "SPECIAL_POINTER_LEFTRIGHT", None)))
                    return getattr(c4d, "SPECIAL_POINTER_LEFTRIGHT", 0)
        except Exception:
            pass
        return 0

    # r50：移除画布右上角浮层（_ovl_rect/_tab_widths/_draw_overlay/_draw_overlay_hist/_draw_overlay_nav 已删）。
    # 缩略图/直方图全部走右侧 NavPanelArea（draw_overlay_nav/_hist 模块函数保留供 NavPanelArea 用）。
    def _redraw(self):
        """Redraw 本画布 + 右侧 NavPanelArea（zoom/off 变化时视口框需同步）。"""
        self.Redraw()
        np = getattr(self.owner, "nav_panel", None)
        if np is not None:
            try:
                np.Redraw()
            except Exception:
                pass

    @staticmethod
    def _as_xy(v):
        import re as _re
        m = _re.findall(r"-?\d+\.?\d*", str(v))
        if len(m) >= 2:
            return int(float(m[0])), int(float(m[1]))
        return 0, 0

    def _to_local(self, rawx, rawy):
        """对话框坐标 → 本区局部（r185，同 HistColumnArea 的 s2l_origin 法）。
        本区原点(对话坐标) = (−ax−dx2, −ay−dy2)。失败则原样返回。"""
        try:
            ax, ay = self._as_xy(self.Screen2Local())
            d = self.GetDialog()
            dx2, dy2 = self._as_xy(d.Local2Screen())
            ox, oy = -ax - dx2, -ay - dy2
            return rawx - ox, rawy - oy
        except Exception:
            return rawx, rawy

    def GetInputSensitivity(self):
        # r191：C4D 里 GeUserArea 需返回 True 才会收到鼠标输入（大图区此前收不到事件）
        return True

    def InputEvent(self, *args):
        msg = args[0] if args else None
        if msg is None:
            return False
        o = self.owner
        try:
            dev = msg.GetInt32(c4d.BFM_INPUT_DEVICE)
            ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            if not getattr(self, "_const_logged", False):
                self._const_logged = True
                dbg2("PA consts MOUSE=%d MOUSELEFT=%d MOUSERIGHT=%d MOUSEWHEEL=%d"
                     % (c4d.BFM_INPUT_MOUSE, c4d.BFM_INPUT_MOUSELEFT,
                        c4d.BFM_INPUT_MOUSERIGHT, c4d.BFM_INPUT_MOUSEWHEEL))
            _n = getattr(self, "_ie_n", 0)
            if _n < 40:
                self._ie_n = _n + 1
                dbg2("PA InputEvent dev=%d ch=%d val=%d x=%d y=%d"
                    % (dev, ch, msg.GetInt32(c4d.BFM_INPUT_VALUE),
                       msg.GetInt32(c4d.BFM_INPUT_X),
                       msg.GetInt32(c4d.BFM_INPUT_Y)))
            if dev == c4d.BFM_INPUT_KEYBOARD:
                # r323：键盘转给 owner 取证 + 处理 Esc（键码常量在 ai_imggen.pyp 那边，
                # 本模块不 import 它，所以走 owner 方法）。owner 没有这个方法时什么都不做。
                fn = getattr(o, "_on_key", None)
                if fn is not None:
                    try:
                        return bool(fn(msg, "canvas"))
                    except Exception as e:
                        dbg2("PA 按键转 owner ERR %s: %s" % (type(e).__name__, e))
                return False
            if dev != c4d.BFM_INPUT_MOUSE:
                return False
            if ch == c4d.BFM_INPUT_MOUSEWHEEL:
                v = msg.GetInt32(c4d.BFM_INPUT_VALUE)
                # r209：以原始像素为基准步进——<100% 10%、100–500% 25%、500–1000% 50%、
                # ≥1000% 100%，最高 1600%。自适应(None)时先按当前有效倍率落地再步进。
                # r326（B3）：基准必须是**当前看到的那张**（以前一律 result，「只看 A」时
                # 第一下滚会按 B 的尺寸算档位 → 跳一下，领导报的就是这个）。
                bmp = vis_bmp(o)
                cur = eff_scale(o, bmp, self.GetWidth(), self.GetHeight())
                step = zoom_step(cur)
                # r214：结果吸附到阶梯网格（对齐 Picture Viewer——领导"不会出现非梯度之外的数值"）。
                # 自适应基准常是非整的（如 78.17%），旧版 cur±step 会滚出 88/68 脏值；
                # 现就近取整到 step 的整数倍：78.17% 上滚→90%、下滚→70%。int(x+0.5)=四舍五入(避开银行家舍入)。
                nz = cur + step if v > 0 else cur - step
                nz = step * int(nz / step + 0.5)
                o.zoom = round(max(ZOOM_MIN, min(ZOOM_MAX, nz)), 4)
                o._dbl_state = "100" if abs(o.zoom - 1.0) < 1e-6 else "fit"
                clamp_off(o, self.GetWidth(), self.GetHeight())
                o.update_status()
                self._redraw()
                return True
            _mid = getattr(c4d, "BFM_INPUT_MOUSEMIDDLE", None)
            if _mid is not None and ch == _mid:
                # r201：中键按住拖动 = 平移画面（任意模式，含对比模式）
                gis = getattr(c4d.gui, "GetInputState", None)
                if gis is None:
                    return True
                import time as _t
                st = c4d.BaseContainer()
                px = py = None
                idle = 0
                while True:
                    if not gis(c4d.BFM_INPUT_MOUSE, _mid, st):
                        _t.sleep(0.01)
                        idle += 1
                        if idle > 3000:
                            break
                        continue
                    idle = 0
                    if st.GetInt32(c4d.BFM_INPUT_VALUE) == 0:
                        break
                    mx = st.GetInt32(c4d.BFM_INPUT_X)
                    my = st.GetInt32(c4d.BFM_INPUT_Y)
                    if px is None:
                        px, py = mx, my
                        continue
                    # r326（体检报告 B2）：成功分支以前**一次都不 sleep**，鼠标按住不动时
                    # 这一圈是零延时狂转 + 每圈 `_redraw()` → 主线程空转、Timer 停摆
                    # （r164 起就记成已知未改）。现在：没动就不刷，每圈让出 2ms。
                    if mx != px or my != py:
                        o.off_x += mx - px
                        o.off_y += my - py
                        clamp_off(o, self.GetWidth(), self.GetHeight())
                        px, py = mx, my
                        self._redraw()
                    _t.sleep(0.002)
                return True
            if ch == c4d.BFM_INPUT_MOUSELEFT:
                x = msg.GetInt32(c4d.BFM_INPUT_X)
                y = msg.GetInt32(c4d.BFM_INPUT_Y)
                lx0, _ly0 = self._to_local(x, y)   # msg 是对话框坐标，_to_local 对它可靠
                # r209：本 build 不派发 BFM_INPUT_DOUBLE（debug.log 实证），用"两次左键
                # 按下<0.5s 且位置相近"自判双击 → 100%(原图)↔自适应来回切。
                _dbl = getattr(c4d, "BFM_INPUT_DOUBLE", None)
                if (_dbl is not None and msg.GetInt32(_dbl)) or is_double(self, lx0, _ly0):
                    toggle_fit_100(o)
                    self._redraw()
                    return True
                both = o.bmp_sent is not None and o.bmp_result is not None
                w = max(1, self.GetWidth())
                # r198：拖分隔线用"位移增量"（不依赖 _to_local，避免大偏移）
                # r200：按在分隔线附近(±10px)才拖线；否则对比模式下拖动=平移观察画面
                _ix, _iy, _iw, _ih = self._img_rect(o.bmp_result)
                _split0 = _ix + o.split * max(1, _iw)
                drag_split = both and o.mode == 0 and abs(lx0 - _split0) < 10
                start_split = o.split
                _iw = max(1, _iw)
                dbg2("PA click raw=(%d,%d) local=%d split0=%d mode=%d drag_split=%s"
                    % (x, y, lx0, _split0, o.mode, drag_split))
                if drag_split:
                    self._set_drag_cursor(True)
                gis = getattr(c4d.gui, "GetInputState", None)
                if gis is None:
                    return True
                import time as _t
                st = c4d.BaseContainer()
                # 全程只用 GetInputState 同源坐标：首帧仅定基准，避免与按下消息坐标系混用致跳/漂
                px = py = ref = None
                acc = 0.0
                idle = 0
                while True:
                    if not gis(c4d.BFM_INPUT_MOUSE, c4d.BFM_INPUT_MOUSELEFT, st):
                        _t.sleep(0.01)
                        idle += 1
                        if idle > 3000:      # ~30s 保险丝
                            break
                        continue
                    idle = 0
                    if st.GetInt32(c4d.BFM_INPUT_VALUE) == 0:
                        break                # 左键松开
                    mx = st.GetInt32(c4d.BFM_INPUT_X)
                    my = st.GetInt32(c4d.BFM_INPUT_Y)
                    if px is None:           # 首帧只作基准，不施加（防跳变）
                        px, py, ref = mx, my, mx
                        continue
                    # r326（体检报告 B2）：同中键那圈 —— 没动就不刷、每圈让出 2ms
                    if mx == px and my == py:
                        _t.sleep(0.002)
                        continue
                    if drag_split:
                        acc += mx - ref
                        ref = mx
                        o.split = max(0.0, min(1.0, start_split + acc / float(_iw)))
                        fn = getattr(o, "sync_split", None)
                        if fn:
                            fn()
                    else:
                        o.off_x += mx - px
                        o.off_y += my - py
                        clamp_off(o, self.GetWidth(), self.GetHeight())
                    px, py = mx, my
                    self._redraw()
                    _t.sleep(0.002)
                self._set_drag_cursor(False)
                return True
        except Exception as e:
            dbg2("PA InputEvent EXC %r" % e)
            traceback.print_exc()
        return False


class NavPanelArea(SizedArea):
    """右侧 PV 导航器面板（r49）：tab 条 [导航器|柱状图] + 内容区（缩略图/直方图）。
    与画布右上角浮层共用 draw_overlay_nav/draw_overlay_hist，但状态独立
    （self._mode，不共享 owner.nav_mode）。r341：基类从 gui.GeUserArea 换成 uiutil.SizedArea，
    手写的那份 `Sized` 副本删除（它当年存在只是因为"跨模块没法挂 ai_imggen.SizedArea"）。"""

    TAB_H = 0  # r75：删"导航器"/"柱状图"tab 头——TAB_H 设 0（不占空间）

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner
        self._mode = 0  # 0=导航器 1=柱状图
        self._logged = False

    def GetMinSize(self, *args):
        # r120：80→44，再压低最小高，让框1 上下拖分隔条能缩得更小才卡住（领导"拖一段就停"）。
        return 100, 44

    def _tab_width(self, i, label):
        try:
            return self.DrawGetTextWidth(label) + 24
        except Exception:
            return len(label) * 12 + 24

    def DrawMsg(self, *args):
        o = self.owner
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            dbg2("NavPanel.DrawMsg %dx%d" % (w, h))
        # r85：NavPanelArea 背景改 (43,43,43)（领导要的"大输入框背景 43 灰"）——和主画布同色，
        # 纯灰 R=G=B 严格相等（r84 曾改 (60,60,60)，现在按领导要求改 (43,43,43)）。
        _pen(self, (43, 43, 43))
        # r77：恢复 NavPanelArea 背景矩形——r76 删后 NavPanelArea 透明，C4D 系统
        # panel 默认色比 (43,43,43) 更深（领导反馈"直接黑底了"）。恢复 (43,43,43) 背景。
        # r216：横向刷到远超缓冲——拖分隔条时 GetWidth 比离屏缓冲窄几十像素，w+1 盖不住→右侧残留上一帧图片条。
        # r242：**纵向收回到 h-1**。r216 注释里"多刷会被裁到 area 自身范围"这个假设不成立——
        # 缓冲确实比区域宽（所以横向要超刷），但也比区域高几像素，于是把 框1 底边框（区域下方约 5px）一起刷掉，
        # 表现就是"导航器下面那根线时有时无"（r241 截图实测：区域底边到 框1 底线之间整段是 43 灰，线没了）。
        # 残留条的症状本来就只出现在**右侧**，所以只收纵向、横向保持超刷。
        # **r294：横向也收回到 `w - 1`，超刷撤掉。** 领导报"导航器右边那条线不见了"——
        # 那个框用的是原生包围框 `GroupBorderNoTitle(BORDER_GROUP_IN)`（`ai_imggen.pyp:2738`），
        # 往右多刷 2000 像素正好把它的右边框盖掉（本页「切勿过刷会盖住组边框」那条老规矩，
        # 症状"时有时无"是因为只有缓冲比区域宽的那几次才盖得到）。
        # 当年留超刷是为了挡"拖分隔条时右侧残留上一帧图片条"——**那个残留的真因已在 r293 修掉**
        # （`_draw_rect` 纵向没裁剪，图片画到区外），所以补丁该跟着撤。
        # 若导航器右侧重新出现旧画面条，说明超刷还担着别的事，那就改成"刷到 w 但把右边框自己画回来"。
        self.DrawRectangle(0, 0, w - 1, h - 1)
        th = self.TAB_H
        # r75：删"导航器"/"柱状图"tab 文字——不再画 tab 头（th=0，tab 区域不占空间）
        # 内容区直接占满 NavPanelArea（th=0 起点）。
        # tab 选中/未选中的视觉效果也一起删——只剩缩略图/直方图。
        # r66/r74 历史保留（不要 tab 下方分隔线、不要选中背景矩形）。
        # 内容区
        if self._mode == 1:
            draw_overlay_hist(self, o, 0, th, w, h - th, h)
        else:
            ca = getattr(o, "center_area", None)
            mw = ca.GetWidth() if ca is not None else w
            mh = ca.GetHeight() if ca is not None else h
            mw = max(1, mw)
            mh = max(1, mh)
            # r86：删 zoom=o.nav_zoom（nav_zoom 已合并入 o.zoom，默认 None 即用 o.zoom）
            draw_overlay_nav(self, o, mw, mh, 0, th, w, h - th)
        # r74：删 NavPanel 4 周 31 灰 1px 边框——31 灰和背景差 12 色阶、深色下不显眼，
        # 且用户确认不要。

    def _as_xy(self, v):
        import re as _re
        m = _re.findall(r"-?\d+\.?\d*", str(v))
        if len(m) >= 2:
            return int(float(m[0])), int(float(m[1]))
        return 0, 0

    def _to_local(self, rawx, rawy):
        try:
            ax, ay = self._as_xy(self.Screen2Local())
            d = self.GetDialog()
            dx2, dy2 = self._as_xy(d.Local2Screen())
            return rawx - (-ax - dx2), rawy - (-ay - dy2)
        except Exception:
            return rawx, rawy

    def _nav_geom(self):
        """导航器缩略图几何：返回 (bw, bh, tx, ty, dw, dh) 或 None。
        tx/ty=缩略图左上（本区局部），dw/dh=缩略图显示宽高。"""
        o = self.owner
        bmp = vis_bmp(o)      # r326（B3）：导航器画的就是"当前看到的那张"，不能再偏 B
        if bmp is None:
            return None
        try:
            bw, bh = bmp.GetBw(), bmp.GetBh()
        except Exception:
            return None
        if bw < 1 or bh < 1:
            return None
        nw, nh = self.GetWidth(), self.GetHeight()
        th = self.TAB_H
        s = min(float(nw - 8) / bw, float(nh - th - 8) / bh)
        dw, dh = int(bw * s), int(bh * s)
        if dw < 1 or dh < 1:
            return None
        tx = (nw - dw) // 2
        ty = th + (nh - th - dh) // 2
        return bw, bh, tx, ty, dw, dh

    def _nav_apply(self, rx, ry):
        """把导航器**本区局部**坐标 (rx, ry) 映射成大图 off_x/off_y（让该处居中）。"""
        o = self.owner
        g = self._nav_geom()
        if g is None:
            return
        bw, bh, tx, ty, dw, dh = g
        fx = max(0.0, min(1.0, (rx - tx) / float(dw)))
        fy = max(0.0, min(1.0, (ry - ty) / float(dh)))
        ca = getattr(o, "center_area", None)
        nw, nh = self.GetWidth(), self.GetHeight()
        cw = ca.GetWidth() if ca is not None else nw
        chh = ca.GetHeight() if ca is not None else nh
        # r326（B3）：基准跟 `_nav_geom` 用同一张，否则"点的位置"和"看到的图"对不上
        eff = eff_scale(o, vis_bmp(o), max(1, cw), max(1, chh))
        fdw = bw * eff
        fdh = bh * eff
        o.off_x = fdw * (0.5 - fx)
        o.off_y = fdh * (0.5 - fy)
        clamp_off(o, max(1, cw), max(1, chh))
        o.update_status()
        if ca is not None:
            try:
                ca.Redraw()
            except Exception:
                pass
        self.Redraw()

    def InputEvent(self, *args):
        msg = args[0] if args else None
        if msg is None:
            return False
        o = self.owner
        try:
            dev = msg.GetInt32(c4d.BFM_INPUT_DEVICE)
            ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            if dev != c4d.BFM_INPUT_MOUSE or ch != c4d.BFM_INPUT_MOUSELEFT:
                return False
            # r326（B3）：判"有没有图可看"用 `vis_bmp` —— 它的语义就是"当前看到的那张"，
            # 与下面 `_nav_geom()` 用的是同一个值，两边不可能一个说有、一个算出 None。
            if vis_bmp(o) is None:
                return True
            # 按下：msg 是对话框坐标，_to_local 对它可靠 → 得本区局部基准点。
            rx, ry = self._to_local(msg.GetInt32(c4d.BFM_INPUT_X),
                                     msg.GetInt32(c4d.BFM_INPUT_Y))
            # r209：双击导航器 = 与大图同款 100%(原图)↔自适应 切换；本 build 无
            # BFM_INPUT_DOUBLE，同样用"两次左键<0.5s 且同处"自判（领导"双击逻辑同样适配导航器"）。
            _dbl = getattr(c4d, "BFM_INPUT_DOUBLE", None)
            if (_dbl is not None and msg.GetInt32(_dbl)) or is_double(self, rx, ry):
                toggle_fit_100(o)
                ca = getattr(o, "center_area", None)
                if ca is not None:
                    try:
                        ca.Redraw()
                    except Exception:
                        pass
                self.Redraw()
                return True
            self._nav_apply(rx, ry)
            gis = getattr(c4d.gui, "GetInputState", None)
            if gis is None:
                return True
            import time as _t
            st = c4d.BaseContainer()
            # 拖动：只用 GetInputState 的**逐帧位移增量**累加到局部 rx/ry（同源、对坐标系偏移免疫），
            # 绝不把 st 的绝对坐标再丢进 _to_local（那是给 msg 对话框坐标校准的，混用会算飞→卡角）。
            px = py = None
            idle = 0
            while True:
                if not gis(c4d.BFM_INPUT_MOUSE, c4d.BFM_INPUT_MOUSELEFT, st):
                    _t.sleep(0.01)
                    idle += 1
                    if idle > 1000:
                        break
                    continue
                idle = 0
                if st.GetInt32(c4d.BFM_INPUT_VALUE) == 0:
                    break
                mx = st.GetInt32(c4d.BFM_INPUT_X)
                my = st.GetInt32(c4d.BFM_INPUT_Y)
                if px is None:
                    px, py = mx, my
                    continue
                # r326（体检报告 B2）：没动就不重算、每圈让出 2ms（大图区那两圈同一套理由）
                if mx == px and my == py:
                    _t.sleep(0.002)
                    continue
                rx += mx - px
                ry += my - py
                px, py = mx, my
                self._nav_apply(rx, ry)
                _t.sleep(0.002)
            return True
        except Exception as e:
            # r326：这条以前只有 `traceback.print_exc()` —— 它不进 `debug.log`（本页红线），
            # 于是"点导航器没反应"既看不见也查不到。
            dbg2("Nav InputEvent EXC %s: %r" % (type(e).__name__, e))
            traceback.print_exc()
        return False
