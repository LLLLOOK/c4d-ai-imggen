# -*- coding: utf-8 -*-
"""历史面板（r344：ai_imggen.pyp 拆分第 4 刀，整块剪切自 .pyp 第 101~1196 行的 HistColumnArea
+ 第 81~87 行的 _DEL_CHANS，逻辑一个字符没改）。
装什么：历史列表自绘区（列头/缩略图行/成组折叠/胶囊滚动条/列宽拖线/Delete 键删行）。
适配说明：与主对话框的双向调用全部走**实例属性**（self.owner.xxx，运行期现取），类定义期
不读宿主任何名字，所以**不需要** dialogs 那样的 _bind_host 登记。唯一从宿主搬来的模块级
常量是 _DEL_CHANS（全项目只有本类的 InputEvent 读它）。
PLUGIN_DIR 按**本文件**所在目录自算一份（与 uiutil/主文件同目录同值；uiutil.__all__ 不含它，
星号导入拿不来）。主文件 from hist_area import * 按文件尾 __all__ 取用。"""
import os
import traceback

import c4d
from c4d import gui, bitmaps

import api
from uiutil import *

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))

# Delete 键在本 build 只出现在 BFM_INPUT_CHANNEL 里（无 BFM_INPUT_KEYCODE）。
# 61823=0xF17F 是实测值：r231 会话 debug.log 18:02:19「点历史行 → 同秒按键」，且 r216/218/220/225
# 每次手测删除时打出的都是这一个。
# r257：**61861(0xF1A5) 已剔除——它是 F6，不是 Delete**。旧文档把它当成"另一个 Delete 值"收了，
# 于是按 F6 会弹删除框。实锤在 debug.log：20:10:29 那条 ch=61861，前后 20:10:40=61860、
# 20:10:41=61862 三个连号，正是 F5/F6/F7（功能键从 61856=0xF1A0=F1 起连排）。
_DEL_CHANS = (61823,)


class HistColumnArea(SizedArea):
    """历史列表（r48）：顶部 16px 列头（名称|AI出图时间|分辨率）+ 缩略图行。
    点击行切换中间对比画布。对齐 Picture Viewer 历史面板。"""

    ROW = 24
    HDR = 16

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner

    def GetMinSize(self, *args):
        # r120：压低最小高，让框2 上下拖分隔条能缩得更小才卡住。
        return 80, 50

    @staticmethod
    def _units(s):
        """粗略文本宽度单位：CJK≈2、半角≈1（本 build 无文本测量 API，用于列宽自动拉开）。"""
        n = 0
        for ch in str(s):
            n += 2 if ord(ch) > 0x2E7F else 1
        return n

    def _auto_fracs(self, o):
        """按内容给 4 条分隔线（名称|R|出图时间|F|分辨率）分配比例，像 PV 自动拉开。
        R/F 各 3 单位（约 18px）——PV 同列实测 15px/13px，已同量级。
        名称 = 文字宽 + 4 单位缩略图缩进(item 行 28px) + 3 单位一个字距（r235 从 6 收回，
        领导："只要到名字最后一个字再多一个字距"）。"""
        wn = max(self._units("名称"), 4) + 4
        # r248：这里一直写的是旧表头"AI出图时间"（5 格），而列头早就改成"出图时间"（4 格）
        # —— 时间列因此天生比需要宽一个字，F 前面那条线就被顶右了（领导"往前走一走"）。
        wt = self._units("出图时间") + 4
        wr = max(self._units("分辨率"), self._units("9999x9999")) + 4
        for e in (o.history or [])[:30]:
            wn = max(wn, self._units(self._disp_name(e)) + 4 + 3)
            wt = max(wt, self._units(self._time_str(e)) + 4)
        uR = uF = 3
        tot = float(wn + uR + wt + uF + wr) or 1.0
        a = wn / tot
        b = (wn + uR) / tot
        c = (wn + uR + wt) / tot
        d = (wn + uR + wt + uF) / tot
        return (a, b, c, d)

    def _seps(self, w):
        """4 条列分隔线像素位置 (s0,s1,s2,s3)=名称|R、R|时间、时间|F、F|分辨率。
        自动按内容拉开；手动用拖拽存的 hist_colw（4 元组）。保证递增、每列留最小宽。
        r309：预算宽走 `_content_w`（永久扣掉那条空位），所以滚动条出来时列不动。"""
        o = self.owner
        if getattr(o, "hist_col_auto", True):
            fr = self._auto_fracs(o)
        else:
            fr = getattr(o, "hist_colw", None) or (0.4006, 0.4647, 0.6442, 0.7019)
        cw = self._content_w(w)
        xs = []
        prev = 0
        for i in range(4):
            # r318：`int()` 是**截断**，而 `_drag_sep` 反算回比例用的是同一个式子，两个截断
            # 不互逆 → 每拖一次线少走 1 像素，反复拖会累积。改四舍五入（同区 `_sb_geom` 本来就是 round）。
            x = int(round(max(0.02, min(0.98, fr[i])) * cw))
            x = max(prev + 8, x)
            # r326（体检报告 B6）：`max(prev+8, …)` 只保证"往右推"，**没人保证别推出列区**。
            # 极端分数（比如手工把 config 改成 0.9/0.9/0.9/0.9）会把第 4 根线顶到 `cw` 之外，
            # `_clip`/`_hclip` 就成了反向矩形（行为未定义）。现在给每条线留够"后面三条各 8px"，
            # 并硬夹在 `cw-1` 以内 —— 读盘那道 `_norm_colw` 是第一道，这是第二道。
            x = min(x, cw - 1 - (3 - i) * 8)
            prev = x
            xs.append(x)
        return tuple(xs)

    # ---- r307：滚动 = 滚轮偏移 + 自绘胶囊滚动条（**覆盖式，不挤列宽**）---------------
    SB_W = 10        # 出滚动条时从右往左扣掉的列宽预算（也就是滚动条带子的宽度）
    SB_PAD = 3       # 胶囊到区域上下边的气口
    SB_MIN = 24      # 胶囊最短高度
    SB_COL = (85, 85, 85)
    SB_COL_DRAG = (120, 120, 120)
    _sb_drag = False    # 拖胶囊时画亮色（_drag_thumb 的 finally 一定复位）

    def _list_h(self):
        """列表区高度 = 整区高 - 16px 列头（列头不参与滚动）。"""
        return max(1, self.GetHeight() - self.HDR)

    def _vis_rows(self):
        return max(1, self._list_h() // self.ROW)

    def _max_scroll(self):
        """可滚的最大行数。删除/折叠会让它变小，所以每次现算，不缓存。"""
        return max(0, len(self._rows()) - self._vis_rows())

    def _sb_shown(self):
        return self._max_scroll() > 0

    def _content_w(self, w):
        """列宽与裁切的预算宽度 = 整区宽**永久**扣掉 `SB_W`（r309）。
        不管滚不滚得动都留着这条空位，滚动条出来时正好落在里头 → 列一次都不挪。
        沿革：r307"装不下才扣"（一出现就往左挤一格，被否）；r308 覆盖式浮在列表上
        （列不挪，但胶囊压住"分辨率"的文字尾巴，还是不要）；r309 定成永久留空位。"""
        return max(1, w - self.SB_W)

    def _scroll(self):
        """当前滚动行数。偏移存在 `owner.hist_scroll`（区域实例重建也不丢）。
        顺手夹到合法区间并回写：绘制与点击都走这里，两边不可能算出不同的行号。"""
        o = self.owner
        try:
            v = int(getattr(o, "hist_scroll", 0) or 0)
        except Exception:
            v = 0
        v = max(0, min(self._max_scroll(), v))
        if v != getattr(o, "hist_scroll", 0):
            o.hist_scroll = v
        return v

    def _set_scroll(self, v):
        self.owner.hist_scroll = max(0, min(self._max_scroll(), int(v)))
        return self.owner.hist_scroll

    def _sb_geom(self, w, h):
        """滚动条几何；没装滚动条时返回 None。
        th1/th2 = 胶囊上下界，travel = 胶囊可走的那段行程（track_h - thumb_h）。"""
        m = self._max_scroll()
        if m <= 0:
            return None
        total = max(1, len(self._rows()))
        vis = self._vis_rows()
        ty1 = self.HDR + self.SB_PAD
        ty2 = max(ty1, h - 1 - self.SB_PAD)
        track_h = ty2 - ty1 + 1
        thumb_h = max(min(self.SB_MIN, track_h),
                      int(round(track_h * float(min(vis, total)) / float(total))))
        travel = max(1, track_h - thumb_h)
        scroll = self._scroll()
        th1 = ty1 + int(round(travel * float(scroll) / float(m)))
        th2 = min(ty2, th1 + thumb_h - 1)
        return {"x1": w - self.SB_W + 2, "x2": w - 3,
                "ty1": ty1, "ty2": ty2, "track_h": track_h,
                "th1": th1, "th2": th2, "thumb_h": th2 - th1 + 1,
                "travel": travel, "max_scroll": m, "scroll": scroll}

    # r314：**真名找到了**——r313 的探测日志打出 `['ClearClippingRegion', 'SetClippingRegion', ...]`，
    # 本 build 的 `GeUserArea` 有这两个，只是**不叫 `ClipRegion`**（那是 C++ 层的名字），
    # 所以 r312 按 `ClipRegion` 去 `getattr` 拿到 None、误判成"没有裁切原语"。
    # 现在：每帧开头 `ClearClippingRegion()` 复位，行循环前把绘制限制在列表区
    # `[0, HDR, w-1, h-1]` → 被底边切到的半行**按像素齐边切断**（文字也切一半，Picture Viewer 那样）。
    # 调用形状 r314 已实测：**四个整数**（12:30:31 日志 `hist 裁切区 ok 形状=xy`）。
    # `rect` 那一路留着当备胎（换 build 万一签名不同，不至于整块失效）。
    # 状态记在**类属性**上：离线 stub 的 `__getattr__` 对缺失属性返回假函数，实例属性兜不住。
    _clip_ok = None
    _clip_shape = None

    def _clip_fail(self, why):
        if self._clip_ok is not False:
            dbg("hist 裁切区不可用（%s）-> 半行文字不画（整行对齐）" % why)
            type(self)._clip_ok = False
        return False

    def _clip_rect(self, x1, y1, x2, y2):
        """设绘制裁切区；返回是否真的设上了（设不上=半行的文字照旧不画）。"""
        fn = getattr(self, "SetClippingRegion", None)
        if fn is None:
            return self._clip_fail("本区没有 SetClippingRegion")
        order = ["xy", "rect"]
        if self._clip_shape in order:          # 上次成的那种先试，免得每帧都抛异常
            order = [self._clip_shape] + [o for o in order if o != self._clip_shape]
        errs = []
        for shape in order:
            try:
                if shape == "xy":
                    fn(x1, y1, x2, y2)
                else:
                    rect = getattr(c4d, "BaseRect2i", None)
                    if rect is None:
                        raise AttributeError("无 c4d.BaseRect2i")
                    r = rect()
                    r.x1, r.y1, r.x2, r.y2 = x1, y1, x2, y2
                    fn(r)
            except Exception as e:
                errs.append("%s: %s: %s" % (shape, type(e).__name__, e))
                continue
            if self._clip_ok is not True:
                dbg("hist 裁切区 ok 形状=%s -> 半行按像素齐边切断" % shape)
                type(self)._clip_ok = True
                type(self)._clip_shape = shape
            return True
        if self._clip_shape is None:
            return self._clip_fail("两种调用形状都失败 %s" % " | ".join(errs))
        return False

    def _clip_clear(self):
        """撤掉裁切区（每帧开头复位用；胶囊画在区外时也不受残留影响）。"""
        fn = getattr(self, "ClearClippingRegion", None)
        if fn is None:
            return
        try:
            fn()
        except Exception as e:
            dbg("hist ClearClippingRegion ERR %s: %s" % (type(e).__name__, e))

    # ---- r327：缩略图缓存（**按文件路径为键** + 真降尺寸）----
    # r326 那版为什么是负的：封顶按估算字节算、只给 24MB，而本 build 的 `BaseBitmap` **没有 `Resize`**
    # （真机日志实锤：`hist 缩略图：本 build 的 BaseBitmap 没有 Resize`），于是缓存里全存原尺寸 ——
    # 24MB 只装得下 **8 张**，一屏都不够，滚动时每一帧都在重解大图
    # （日志 `撤掉最早 1 条，剩 8 条` 累计 512 次）。领导报的"这十几张图滚动就很卡"就是它。
    THUMB_BOX = 16        # 缩略图最长边（行高 24 - 上下各 4）
    THUMB_MB = 192        # 降尺寸成功时这条基本碰不到；万一退回原尺寸它兜底
    THUMB_MAX = 400       # 条数封顶：200 条记录 × 最多 4 张，一轮刷完也不该超
    _shrink_state = None  # None=还没试 / True=能降尺寸 / False=只能存原尺寸（各报一次）

    @classmethod
    def _bmp_bytes(cls, bmp):
        try:
            return max(1, bmp.GetBw()) * max(1, bmp.GetBh()) * 4
        except Exception:
            return 0

    def _shrink(self, bmp, box=None):
        """把原尺寸位图**自己采样**成缩略图尺寸的小位图。
        不赌 API：`Resize` 本 build 没有（见上），但 `Init` / `GetPixel` / `SetPixel` 有 ——
        凭据是 `.workbuddy/tmp/export_pv_icons_v1*.py` 那批**在 C4D 里跑通过**的脚本，
        它们拷像素用的就是这三件套。16×16 = 256 次取点，比解一张 4K 便宜两个数量级。
        任一步抛异常就原样返回（缓存退回存原尺寸，只报一次日志），绝不让缩略图消失。"""
        if bmp is None:
            return None
        box = box or self.THUMB_BOX
        try:
            bw, bh = bmp.GetBw(), bmp.GetBh()
        except Exception:
            return bmp
        if bw <= box and bh <= box:
            return bmp
        nw = max(1, int(round(bw * float(box) / max(bw, bh))))
        nh = max(1, int(round(bh * float(box) / max(bw, bh))))
        try:
            nb = bitmaps.BaseBitmap()
            try:
                nb.Init(nw, nh, bmp.GetBt())
            except Exception:
                nb.Init(nw, nh)
            for y in range(nh):
                sy = min(bh - 1, int((y + 0.5) * bh / nh))
                for x in range(nw):
                    sx = min(bw - 1, int((x + 0.5) * bw / nw))
                    p = bmp.GetPixel(sx, sy)
                    nb.SetPixel(x, y, p[0], p[1], p[2])
            if self._shrink_state is not True:
                type(self)._shrink_state = True
                dbg("hist 缩略图：已按 Init+GetPixel/SetPixel 降到 %dx%d（原 %dx%d）"
                    % (nw, nh, bw, bh))
            return nb
        except Exception as e:
            if self._shrink_state is None:
                type(self)._shrink_state = False
                dbg("hist 缩略图：降尺寸失败(%s: %s) -> 仍按原尺寸缓存，靠 %dMB 封顶"
                    % (type(e).__name__, e, self.THUMB_MB))
            return bmp

    def _cache_put(self, cache, key, bmp):
        """放进缩略图缓存并封顶。**先按条数、再按估算字节**，两条都松到"一屏 + 余量"以上 ——
        封顶封太紧比不封更糟（缓存变成抖动，每帧重解）。"""
        cache[key] = bmp
        tot = sum(self._bmp_bytes(v) for v in cache.values())
        mb_cap = self.THUMB_MB * 1048576
        if len(cache) <= self.THUMB_MAX and tot <= mb_cap:
            return
        keep = max(self.THUMB_MAX, 24)
        evicted = 0
        for k in list(cache.keys()):     # dict 是插入序，最早解的先出去；可见行下一帧就回填
            if len(cache) <= 24 or (len(cache) <= keep and tot <= mb_cap):
                break
            tot -= self._bmp_bytes(cache.pop(k))
            evicted += 1
        if evicted:
            dbg("hist 缩略图缓存封顶 -> 撤最早 %d 条，剩 %d 条 / 约 %dMB"
                % (evicted, len(cache), tot // 1048576))

    def _thumb(self, eidx, child):
        """r318：缩略图按需解码 —— 只解当前画得到的那一行，解过的存住。
        判据与旧 `_load_history_ui` 完全一致：有结果图用结果图，没有（失败行）用发出去的白膜，
        读不到就是 None（绘制端 None 会走"白膜/占位"那支）。
        r327：**缓存键从 `(行号, 第几张)` 换成文件路径**。按行号存有两个毛病：
        ① 记录顺序一变（新单插到最前、删除、折叠）所有键全部指错条目，只能整表清空 ——
        而 `_load_history_ui` 每次开面板/出图/失败都要清一次，等于把缓存白白扔掉；
        ② 同一张图在多个地方出现要解两遍。换成路径后两者都没有，`_load_history_ui` 也不再清表。"""
        o = self.owner
        cache = o.hist_bmps
        try:
            e = o.history[eidx]
        except Exception:
            return None
        res = e.get("results") or []
        path = res[child] if 0 <= child < len(res) else e.get("sent")
        if not path:
            return None
        if path in cache:                 # 命中就不再看盘（`None` 也算命中：坏文件不每帧重探）
            return cache[path]
        bmp = load_bmp(path) if os.path.exists(path) else None
        if bmp is not None:
            # ⚠ **必须在 `_shrink` 之前量尺寸**。r327 缩略图改成存小图（16px），
            # 而"分辨率"那一列以前是直接拿缩略图的 `GetBw()/GetBh()` 显示的 ——
            # 不单独记一份的话那一列会全变成 "16x15"。这条是改降尺寸时顺手埋的雷，
            # 靠 `test_hist_scroll` 第 20 组（组行/子行显示真实分辨率）挡着。
            self._note_dims(o, path, bmp)
            self._cache_put(cache, path, self._shrink(bmp))
        else:
            self._cache_put(cache, path, None)
        return cache[path]

    @staticmethod
    def _note_dims(o, path, bmp):
        try:
            d = getattr(o, "hist_dims", None)
            if d is None:
                d = o.hist_dims = {}
            d[path] = (bmp.GetBw(), bmp.GetBh())
            if len(d) > 600:
                for k in list(d.keys())[:200]:
                    d.pop(k, None)
        except Exception:
            pass

    def _res_txt(self, e, path):
        """某一行的"分辨率"文字：**只报真实像素**，报不到就一个破折号。
        三个来源按顺序：① 本次会话解码缩略图时量到的（`owner.hist_dims`，最全）；
        ② 出图当场写进记录的那个 `dims`（图被删掉之后只剩这一条路）；③ 都没有 → "—"。
        ⚠ **不再退回记录里的 `size`** —— 那是下拉框的**请求值**（"2K"），跟真实像素
        不是一回事。10-01 领导就是撞在这上面："这个我删掉的怎么分辨率变成 2K 了"。
        唯一的例外是失败/中断那几行：它们根本没有结果图，那一格只剩请求值可报。"""
        o = self.owner
        res = e.get("results") or []
        dims = getattr(o, "hist_dims", None) or {}
        wh = dims.get(path) if path else None
        if wh is None and path and path in res and os.path.exists(path):
            self._thumb_by_path(path)
            wh = (getattr(o, "hist_dims", None) or {}).get(path)
        if wh is None and path in res:
            got = e.get("dims") or []
            i = res.index(path)
            if i < len(got) and got[i]:
                wh = tuple(got[i])
        if wh:
            return "%dx%d" % wh
        if path not in res:
            return e.get("size") or "—"
        return "—"

    # ---- r327：组行的文件夹图标与展开箭头（**全部按 09-29 逐像素量的 PV 数值**）----
    # 量的办法：他给的对照截图左半是 Picture Viewer，先按亮像素找出行带，再把
    # 箭头/图标/名字各自的 x 区间抠出来。列表左边线在 x=79，下面全是**相对左边线**的偏移：
    #   ▼（展开）x 7..14，共 4 行，宽 8,6,4,2
    #   ▶（折叠）x 10..13，共 8 行，宽 1,2,3,4,4,3,2,1
    #   文件夹图标 x 22..34（13 宽 x 12 高）    组名 x 42
    # 三个间距就此定死：左边线→箭头 7、箭头→图标 8、图标→名字 8。
    ARROW_X_DOWN = 7
    ARROW_X_RIGHT = 10
    ARROW_DOWN_W = (8, 6, 4, 2)
    ARROW_RIGHT_W = (1, 2, 3, 4, 4, 3, 2, 1)
    FOLDER_X, FOLDER_W, FOLDER_H = 22, 13, 12
    GROUP_NAME_X = 42
    # **只有点在这段横向范围内才算"点箭头"**（PV 就是点箭头才折叠，点行其余地方是选中）
    ARROW_HIT = (2, 19)
    TRI_COL = (150, 150, 150)
    TRI_COL_SEL = (196, 196, 196)
    _folder_bmps = None                  # {(collapsed, selected): 13x12 tile}

    @classmethod
    def _folder_icon(cls, collapsed, selected):
        """组行那个文件夹图标 = **Picture Viewer 原生那一对**：展开=空心、折叠=实心
        （09-29 在他给的对照截图上量的：PV 那两态是同一个轮廓，只是里面填没填）。
        资源不是直接拿的原生图：`tests/make_hist_icons.py` 把
        `pv_native/cropped/RESOURCEIMAGE_TIMELINE_FOLDER2.tif`（空心）/ `FOLDER1.tif`（实心）
        （背景是 PV 自己的 64,64,64）**预合成到我们的两种行底色**再落
        `resources/folder_open_*` / `folder_closed_*` 四张 ——
        本 build 的 `DrawBitmap` 不合成 alpha（r231 那条教训），直接画会带出一块比行底亮的方块。
        拿不到资源就返回 None，那一行退回"只有文字"，不炸。"""
        if cls._folder_bmps is None:
            d = os.path.join(PLUGIN_DIR, "resources")
            cls._folder_bmps = {}
            for _col, pre in ((False, "folder_open"), (True, "folder_closed")):
                for _sel, suf in ((False, "_n.tif"), (True, "_s.tif")):
                    cls._folder_bmps[(_col, _sel)] = load_bmp(os.path.join(d, pre + suf))
        return cls._folder_bmps.get((bool(collapsed), bool(selected)))

    def _draw_tri(self, cy, down, col, bot):
        """组行左边的展开箭头 —— 形状与位置照上面量出来的 PV 数值逐行画。
        没用 PV 的 `RESOURCEIMAGE_ARROWDOWN/ARROWRIGHT`：那两张从 `pv_native` 里翻出来一看
        是"下载 / 下一步"那种**带杆箭头**，不是树形展开的三角。
        本 build 没有填充多边形 API、也没有线宽 API（`c4d-api-reality.md`），所以逐行画横线填。
        纵向夹到 `bot`：半行时不许越过区域底边（r311 那一族）。"""
        _pen(self, col)
        if down:
            top = cy - 2                              # 4 行：cy-2 .. cy+1
            for i, w in enumerate(self.ARROW_DOWN_W):
                y = top + i
                if y > bot:
                    break
                x0 = self.ARROW_X_DOWN + i            # 每行往里收 1px，收成 8,6,4,2
                self.DrawLine(x0, y, x0 + w - 1, y)
        else:
            top = cy - 4                              # 8 行
            for i, w in enumerate(self.ARROW_RIGHT_W):
                y = top + i
                if y > bot:
                    break
                self.DrawLine(self.ARROW_X_RIGHT, y,
                              self.ARROW_X_RIGHT + w - 1, y)

    def _thumb_by_path(self, path):
        """只按路径取缩略图（组行没有"第几张"这个概念时用）。"""
        o = self.owner
        cache = o.hist_bmps
        if path in cache:
            return cache[path]
        bmp = load_bmp(path) if path and os.path.exists(path) else None
        if bmp is not None:
            self._note_dims(o, path, bmp)
            self._cache_put(cache, path, self._shrink(bmp))
        else:
            self._cache_put(cache, path, None)
        return cache[path]

    def _draw_scrollbar(self, w, h):
        g = self._sb_geom(w, h)
        if g is None:
            return
        _capsule(self, g["x1"], g["th1"], g["x2"], g["th2"],
                 self.SB_COL_DRAG if getattr(self, "_sb_drag", False) else self.SB_COL)

    def _rows(self):
        """r218：把 history 摊平成可见行 [(kind, eidx, child)]。
        'folder'=多张组的表头 / 'child'=组内单图 / 'item'=单图或失败行。
        组=一次出多张(results>=2)，折叠(e['collapsed'])时只留表头行。"""
        o = self.owner
        rows = []
        cap = getattr(api, "HIST_CAP", 200)
        for idx, e in enumerate(o.history[:cap]):
            res = e.get("results") or []
            if len(res) >= 2:
                rows.append(("folder", idx, 0))
                if not e.get("collapsed"):
                    for k in range(len(res)):
                        rows.append(("child", idx, k))
            else:
                rows.append(("item", idx, 0))
        return rows

    def _cols(self, w):
        """列布局：名称[s0] | R[s0,s1] | 出图时间[s1,s2] | F[s2,s3] | 分辨率[s3,w]。
        4 条分隔线 s0~s3 均可拖；文本按各自列右边界裁切。
        R/F 的点与字母钉在左分割线右 9px（= 默认列宽一半，默认看着居中，拖右边界不弹）。"""
        s0, s1, s2, s3 = self._seps(w)
        # r236：钉在左分割线右侧 9px。9 = 默认列宽(约 18px)的一半 → 默认看着就是居中的，
        # 但拖本列右边界时点**不会跟着跑**（r235 取列中心就是这里被领导否掉的"左右弹簧"）。
        # 想要"拖宽了还居中"和"拖了不弹"只能二选一，领导选了后者。
        return {"name": 6, "r_dot": s0 + 9, "time": s1 + 4,
                "f_dot": s2 + 9, "res": s3 + 4,
                "s0": s0, "s1": s1, "s2": s2, "s3": s3}

    def _gname(self, e):
        """组名：自定义 gname 优先，否则回落到出图时间。"""
        g = (e.get("gname") or "").strip()
        return g if g else (e.get("time") or "组")

    def _fit(self, text, px):
        """r219：按像素宽截断文本（CJK≈13px、半角≈7px），放不下补省略号——
        名称列随可拖分隔线变窄时文字截断、不溢出到 R 列。"""
        text = text or ""
        if px < 10:
            return ""
        def w1(ch):
            return 13 if ord(ch) > 0x2E7F else 7
        if sum(w1(c) for c in text) <= px:
            return text
        ell = 13
        acc = 0
        out = []
        for c in text:
            if acc + w1(c) + ell > px:
                break
            out.append(c)
            acc += w1(c)
        return "".join(out) + "…"

    def _time_str(self, e):
        """r224：出图时间列 = 点击生成到出图的秒数。生成中→"生成中…"；有 dur→"X.Xs"；
        旧记录无 dur→回退原 time 或"—"。
        r257：单位「秒」改「S」；r258：改小写「s」。"""
        if e.get("ok") is None and not (e.get("results") or []):
            return "生成中…"
        d = e.get("dur")
        if d is not None:
            try:
                return "%.1fs" % float(d)
            except Exception:
                pass
        return e.get("time") or "—"

    def _disp_name(self, e, path=None):
        """r228：短显示名 = 月日 + 时分（去年份、秒），r257 起带图片后缀、r258 起日期与时间用下划线连。
        '20260912_205503_r0.png' → '0912_20:55.png'；解析不了回退 stem+扩展名。
        后缀**按盘上真实文件名取**（不是猜 png）——出图格式跟模型走，同一条历史可能 jpg 也可能 png。"""
        raw = path or e.get("name") or ((e.get("results") or [""])[0]) or ""
        base = os.path.basename(raw)
        if "." in base and not base.startswith("."):
            stem, ext = base.rsplit(".", 1)
            ext = "." + ext          # 真实后缀原样带出：.jpg / .png / .webp / .bmp
        else:
            stem, ext = base, ""
        parts = stem.split("_")
        if (len(parts) >= 2 and len(parts[0]) == 8 and parts[0].isdigit()
                and len(parts[1]) >= 4 and parts[1].isdigit()):
            return "%s_%s:%s%s" % (parts[0][4:], parts[1][:2], parts[1][2:4], ext)  # 0912_20:55.png
        return (stem or "—") + (ext if stem else "")

    def _dot_bmp(self, key, selected):
        """r231：懒加载圆点图片。本 build DrawBitmap 不合成 alpha，透明 PNG
        圆点外会现一圈方框（选中紫底更明显）→ 改用离线预合成到行底色的不透明
        tile：dot_ok|fail|pending_n.png（普通底 43,43,43）/ _s.png（选中底
        60,66,110），按当前行是否选中挑图，普通 DrawBitmap 画即可无缝。"""
        cache = getattr(self, "_dot_cache", None)
        if cache is None:
            cache = self._dot_cache = {}
        ck = (key, bool(selected))
        if ck not in cache:
            fn = "dot_%s_%s.png" % (key, "s" if selected else "n")
            path = os.path.join(PLUGIN_DIR, "resources", fn)
            cache[ck] = load_bmp(path) if os.path.exists(path) else None
        return cache[ck]

    def _draw_dot(self, cx, cy, key, fallback_rgb, selected, y_bot=None):
        """r231：R 状态列画圆点——用预合成到行底色的不透明 tile（无 alpha 依赖，
        不会再有方框边），加载失败回退手画 _dot。"""
        bmp = self._dot_bmp(key, selected)
        if bmp is not None:
            try:
                tw, th = bmp.GetBw(), bmp.GetBh()
                ty0 = cy - th // 2
                bh = th
                # r312：tile 按底边自裁（源图与目标等高缩减 → 半行时看到的是被齐边切断的半个点）
                if y_bot is not None:
                    vis = y_bot - ty0 + 1
                    if vis <= 0:
                        return
                    bh = min(th, vis)
                self.DrawBitmap(bmp, cx - tw // 2, ty0, tw, bh,
                                0, 0, tw, bh,
                                getattr(c4d, "BMP_NORMALSCALED", 0))
                return
            except Exception:
                pass
        _dot(self, cx, cy, 5, fallback_rgb, y_bot)

    def DrawMsg(self, *args):
        o = self.owner
        w, h = self.GetWidth(), self.GetHeight()
        if not getattr(self, "_logged", False):
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            dbg("HistColumnArea.DrawMsg %dx%d" % (w, h))
        # r309：cw = 永久扣掉滚动条空位后的预算宽；scroll = 当前滚动行数
        cw = self._content_w(w)
        scroll = self._scroll()
        # r314：每帧开头先复位裁切区（它可能跨帧保留），行循环前才设成列表区
        self._clip_clear()
        _pen(self, COL_BG)
        # r234：填回 w-1,h-1。r225 填到 w,h 疑正好糊掉 HISTBOX 的 1px 下/右边框
        # （领导"历史下框的线不在了，就是打开大图上面那根"）。
        # 代价：r213 那个"边缘差 1px"可能回来——若回来就只回退纵向（h-1）保留横向（w）。
        self.DrawRectangle(0, 0, w - 1, h - 1)
        # 列头（r218）：名称 | R | AI出图时间 | F | 分辨率 + 右侧"清空历史"
        C = self._cols(w)
        s0, s1, s2, s3 = C["s0"], C["s1"], C["s2"], C["s3"]
        try:
            self.DrawSetTextCol(c4d.Vector(0.65, 0.65, 0.65),
                                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception:
            pass

        def _hclip(x0):
            # 表头标签也裁切：用背景色刷掉本标签超出列右界的部分（竖线最后画，不被盖）。
            # 右界用 w 不用 cw：列头那条带子里没有胶囊（它从 HDR+SB_PAD 才起），别跟着让位。
            _pen(self, COL_BG)
            self.DrawRectangle(x0, 0, w - 1, self.HDR - 1)
        _text(self, C["name"], 1, "名称");        _hclip(s0)
        _text(self, C["r_dot"] - 3, 1, "R");      _hclip(s1)
        _text(self, C["time"], 1, "出图时间");   _hclip(s2)
        _text(self, C["f_dot"] - 3, 1, "F");      _hclip(s3)
        _text(self, C["res"], 1, "分辨率")
        _pen(self, COL_LINE)
        # 表头下横线**照旧通到最右**：空位只属于列表区，胶囊从 `HDR+SB_PAD` 才开始画，
        # 列头这一条带子里没有它 —— 跟着让位就会在右端断一截（r309 就是这个 bug，领导 09-25 报）。
        self.DrawLine(0, self.HDR, w - 1, self.HDR)           # 表头下横线
        self.DrawLine(s0, 0, s0, self.HDR)                    # 名称|R（可拖）
        self.DrawLine(s1, 0, s1, self.HDR)                    # R|时间（可拖）
        self.DrawLine(s2, 0, s2, self.HDR)                    # 时间|F（可拖）
        self.DrawLine(s3, 0, s3, self.HDR)                    # F|分辨率（可拖）
        # r305 曾在这 4 条线上各画一个 3x8 亮块把手（因为本 build 改不了鼠标形状：
        # `hist MouseMove` 0 命中、`CheckCursor` 0 命中、`SetMousePointer` 不存在），
        # 领导看过说"去掉吧，就之前的就行" → 已撤。**别再往这儿加把手**。
        if not o.history:
            try:
                self.DrawSetTextCol(c4d.Vector(0.45, 0.45, 0.45),
                                    c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
            except Exception:
                pass
            _text(self, 8, self.HDR + 8, "暂无历史")
            return
        COL_OK = (108, 229, 130)     # r219：PV 采样绿点色（成功）
        COL_FAIL = (229, 108, 108)   # 亮红（失败）
        COL_PENDING = (150, 150, 150)  # r224：生成中=灰点（对齐 PV）
        # r307：从 scroll 那一行开始画，行号 r 是**绝对可见行号**（与 _rows() 下标、
        # 与 owner._row_clicked 的入参同一套），top 用屏上行号 (r - scroll)。
        # r314：行循环的绘制限制在列表区（列头画在这之前，不受影响）；
        # 设上了才让半行的文字照画（由 C4D 齐边切断），设不上就照旧不画
        clipped = self._clip_rect(0, self.HDR, w - 1, h - 1)
        rows = self._rows()
        for r in range(scroll, len(rows)):
            kind, eidx, child = rows[r]
            top = self.HDR + (r - scroll) * self.ROW
            if top >= h:
                break
            # r311：这一行的所有**实心填充**一律夹到 `h-1`。以前按整行高画（`top+ROW-2`），
            # 最后一行被区域底边切到时就会画到区域外面 → 糊掉父组 `ID_GRP_HISTBOX` 那 1px 下边框
            # （同一族：r225/r234 的底色填充、r242 的 `NavPanelArea` 过刷，见本页「其他」节）。
            # 领导 09-25："把历史框压缩到出现滑动条的时候，名称那个包围框的下面那根线会消失"。
            row_bot = min(top + self.ROW - 2, h - 1)
            e = o.history[eidx]
            res = e.get("results") or []
            hc = getattr(o, "hist_child", 0)
            # r233：高亮严格按 hist_kind 走，一次只亮一行。旧写法 (kind=="item" or child==hc)
            # 会让组表头和它的第 0 张子行同时亮，看不出 Delete 到底删哪条。
            hk = getattr(o, "hist_kind", "item")
            selected = (eidx == o.hist_sel) and (
                (hk == "folder" and kind == "folder") or
                (hk == "item" and kind == "item") or
                (hk == "child" and kind == "child" and child == hc))
            if selected:
                _pen(self, COL_HIST_SEL)
                self.DrawRectangle(1, top + 1, cw - 2, row_bot)
            # r333/r336：这条记录的图是不是**全都不在盘上了**（本地删过文件）。
            # 一次算出来给两处用：文字灰一档 + 状态点从绿改红。放在 try 外面，
            # 免得 `DrawSetTextCol` 抛异常把 `_gone` 一起带走、下面点色就乱了。
            _m = (getattr(o, "_miss", None) or {}).get(eidx)
            _gone = bool(_m and _m[0] >= _m[1])
            try:
                tbg = COL_HIST_SEL if selected else (43, 43, 43)
                # r333：图已被本地删掉的记录，整行文字灰一档（0.72 -> 0.42）。
                # **只改颜色、不动任何坐标** —— 这套行距列位是他 09-29 逐像素定的，
                # 加个小图标或改缩进都要重开一轮真机验收，灰字不需要。
                # 只标"全缺"的：缺一两张的那条还有能看的图，不该看起来像废了。
                self.DrawSetTextCol(c4d.Vector(0.42 if _gone else 0.72,
                                               0.42 if _gone else 0.72,
                                               0.42 if _gone else 0.72),
                                    c4d.Vector(tbg[0] / 255.0, tbg[1] / 255.0,
                                               tbg[2] / 255.0))
            except Exception:
                pass
            ty = top + (self.ROW - 14) // 2
            cy = top + self.ROW // 2
            # r313 以为本 build 没有裁切原语（按 C++ 的名字 `ClipRegion` 找的），r314 查明真名是
            # `SetClippingRegion` → 设上裁切区之后，半行的文字由 C4D 齐边切断，跟 Picture Viewer 一样。
            # 只有设不上的时候才退回这套：缩略图/圆点/行底色照画（它们各自按底边自裁，见 r311/r312），
            # 文字放不进这 14px 就不画 —— 至少是"一行被切断"，不是整行凭空消失。
            text_ok = clipped or ty + 14 <= h - 1

            def _t(x, y, s):
                if text_ok:
                    _text(self, x, y, s)
            # r312：圆点自己按底边裁（tile 与逐行两条路都裁），所以不再需要“画不下就不画”——
            # 半行时看到的是被齐边切断的半个点，跟缩略图一致，且完全不依赖 ClipRegion 在不在。
            dot_ok = True
            s0 = C["s0"]
            s2 = C["s2"]

            def _clip(x0):
                # 用行底色刷掉 [x0..cw] —— 把刚画文字超出列右界的部分"裁"掉（跟手，非省略号）
                # r311：纵向同样夹到 row_bot（半行时不许越过区域底边）
                _pen(self, tbg)
                self.DrawRectangle(x0, top + 1, cw - 1, row_bot)
            _o = e.get("ok", True)
            # r336：图**全**被本地删掉的记录，状态点从绿改红（他 09-30 指名要"绿点变红点"）。
            # 只改本地这一个变量，不写回记录 —— 那一单确实是成功过的，`ok` 不能被他这次删文件改掉。
            # 代价要认：红点本来只表示"这一单生成失败"，现在"成功了但图没了"也用它，
            # 两者靠**选中时状态栏那句**分开（缺图的一定带「图已不在盘上」）。
            if _gone and _o is True:
                _o = False
            okc = COL_OK if _o is True else (COL_FAIL if _o is False else COL_PENDING)
            dotkey = "ok" if _o is True else ("fail" if _o is False else "pending")
            if kind == "folder":
                # r327 组行排版：全部用**量出来的 PV 偏移**（常量在 `_draw_tri` 上面那段）
                #   ▼/▶ 箭头 x7..14 / x10..13、文件夹图标 x22..34、组名 x42。
                # r329：文件夹图标**跟着折叠态换那张**（展开=空心、折叠=实心），PV 就是这样的。
                self._draw_tri(cy, not e.get("collapsed"),
                               self.TRI_COL_SEL if selected else self.TRI_COL, row_bot)
                _fi = self._folder_icon(bool(e.get("collapsed")), selected)
                if _fi is not None:
                    try:
                        _fy = cy - self.FOLDER_H // 2
                        _fh = max(1, min(self.FOLDER_H, row_bot - _fy + 1))
                        self.DrawBitmap(_fi, self.FOLDER_X, _fy,
                                        self.FOLDER_W, _fh, 0, 0,
                                        _fi.GetBw(), _fi.GetBh(), c4d.BMP_NORMALSCALED)
                    except Exception as fe:
                        _err_once("组行文件夹图标", fe)
                _t(self.GROUP_NAME_X, ty, self._gname(e))
                _clip(s0)
                if dot_ok:
                    self._draw_dot(C["r_dot"], cy, dotkey, okc, selected, h - 1)
                _t(C["time"], ty, self._time_str(e))
                _clip(s2)
                # r327：**张数挪到 F 列、只显示数字**（领导："F我是用来放组张数的…不要张字"）。
                # 以前它占着分辨率那一格，把那一列真正该有的信息挤没了。
                _t(C["f_dot"] - 3, ty, "%d" % len(res))
                _clip(s3)
                # 组的分辨率照常显示（一组成员同尺寸，取第一张的真实像素）
                _t(C["res"], ty, self._res_txt(e, res[0] if res else None))
                if cw > s3 and cw < w:
                    _pen(self, tbg)
                    self.DrawRectangle(cw, top + 1, w - 1, row_bot)
                continue
            thumb = self._thumb(eidx, child)
            tx = 20 if kind == "child" else 7
            # r311：缩略图按剩余高度**真裁切**（源图只取上面那一截、缩放比例不变），
            # 所以半行时看到的是被齐边切断的图，而不是画到区域外面去糊住边框。
            if thumb is not None:
                try:
                    tw = self.ROW - 8
                    sbw, sbh = thumb.GetBw(), thumb.GetBh()
                    dh = min(tw, h - 1 - (top + 4))
                    if dh > 0:
                        sh = max(1, int(round(sbh * dh / float(tw))))
                        self.DrawBitmap(thumb, tx, top + 4, tw, dh,
                                        0, 0, sbw, sh, c4d.BMP_NORMALSCALED)
                except Exception:
                    pass
            if kind == "child" and child < len(res):
                name = self._disp_name(e, res[child])
            else:
                name = self._disp_name(e)
            tim = self._time_str(e)
            # r327：分辨率**不能再拿缩略图的 `GetBw()`** —— 缩略图现在存的是降过的小图（16px），
            # 拿它会显示 "16x15"。真实尺寸在解码那一刻单独记了一份（`owner.hist_dims`）。
            _p0 = (res[child] if (kind == "child" and 0 <= child < len(res))
                   else (res[0] if res else e.get("sent")))
            res_txt = self._res_txt(e, _p0)
            nx = tx + (self.ROW - 8) + 5
            _t(nx, ty, name)
            _clip(s0)
            if dot_ok:
                self._draw_dot(C["r_dot"], cy, dotkey, okc, selected, h - 1)
            _t(C["time"], ty, tim)
            _clip(s2)
            _t(C["res"], ty, res_txt)
            # r326（体检报告 B5）：**最后一列以前不进裁切预算**。`_clip(x0)` 只刷到 `cw-1`，
            # 而 `cw = w - SB_W`（r309 定下的那条**永久**空位，滚动胶囊住在里面）。
            # 于是把第 4 根分隔线往右拖、分辨率那串字变长时，字会挤进那条"承诺永远是空的"留白。
            # 补这一刀：文字画完，把 [cw, w-1] 刷回行底色。区域级的 `_clip_rect` 挡的是越出**整区**，
            # 挡不住越出列区，两处不重复。
            if cw > s3 and cw < w:
                _pen(self, tbg)
                self.DrawRectangle(cw, top + 1, w - 1, row_bot)
        # r314：行循环结束就撤掉裁切区，别让它的状态影响后面（胶囊本来就画在区内）
        self._clip_clear()
        # r309：胶囊最后画，落在右侧那条**永久**空位里（谁也不压、谁也不挪）
        self._draw_scrollbar(w, h)

    def _as_xy(self, v):
        """r133：Screen2Local/Local2Screen 的返回值实测是**字符串**（r132 日志 str-str 报错），
        里面带着坐标数字。这里用正则把前两个数字抠出来转 int——元组/字符串/Vector 都能兜。"""
        import re as _re
        m = _re.findall(r"-?\d+\.?\d*", str(v))
        if len(m) >= 2:
            return int(float(m[0])), int(float(m[1]))
        raise ValueError("bad xy %r" % (v,))

    def _conv_one(self, name, rawx, rawy):
        """按名称套用一种坐标换算。r131：r130 日志实锤 Screen2Local/Local2Screen
        **不收参数**——返回的是「本区/对话框 局部(0,0) 在屏幕上的位置」，是原点不是转换函数。
        r133：返回值实测是字典 {'x':..,'y':..}，用 _as_xy 抠出数字。r134 修正语义：
        Screen2Local() = 屏幕(0,0) 在本区局部里的位置 = **本区屏幕原点的负值**；
        对话框.Local2Screen() = 对话框屏幕原点。
        故 本区原点(对话坐标) = (−ax−dx2, −ay−dy2)。实测 3617−2547=1070、535−285=250，
        正是历史区在对话框里的位置；raw 1172−1070=102 ≈ s1=101（领导点击点）。"""
        if name == "s2l_origin":
            av = self.Screen2Local()            # 字典：屏幕(0,0) 在本区局部里的位置
            d = self.GetDialog()
            dv = d.Local2Screen()               # 字典：对话框局部(0,0) 的屏幕位置
            if not getattr(self, "_s2l_logged", False):
                self._s2l_logged = True
                dbg("hist s2l repr=%r l2s repr=%r" % (av, dv))
            ax, ay = self._as_xy(av)
            dx2, dy2 = self._as_xy(dv)
            ox, oy = -ax - dx2, -ay - dy2       # r134：符号修正（旧式 asx−dsx 算出 −6164 全错）
            return rawx - ox, rawy - oy
        if name == "scr_offset":
            # r140：给「屏幕坐标」的来源用——Screen2Local 字典=局部(0,0) 的屏幕位置取负，
            # 所以 屏幕坐标 + (ax,ay) = 本区局部
            ax, ay = self._as_xy(self.Screen2Local())
            return rawx + ax, rawy + ay
        return rawx, rawy

    def _to_local(self, rawx, rawy):
        """raw（对话框坐标）→ 本区局部。r131：用 Screen2Local/Local2Screen 的原点差换算。
        自动校准：首次命中哪条就缓存哪条（HISTCONV pick=...），之后直接用。"""
        w = max(1, self.GetWidth())
        h = max(1, self.GetHeight())
        pick = getattr(self, "_conv_pick", None)
        if pick:
            try:
                lx, ly = self._conv_one(pick, rawx, rawy)
                return lx, ly
            except Exception:
                self._conv_pick = None
        for name in ("s2l_origin", "scr_offset", "raw"):
            try:
                lx, ly = self._conv_one(name, rawx, rawy)
            except Exception as e:
                dbg("hist conv %s ERR %s" % (name, e))
                continue
            if 0 <= lx < w and 0 <= ly < h:
                self._conv_pick = name
                dbg("HISTCONV pick=%s raw=(%d,%d) -> local=(%d,%d)" % (
                    name, rawx, rawy, lx, ly))
                return lx, ly
        dbg("hist conv: 无候选落在本区 raw=(%d,%d) wh=%dx%d" % (rawx, rawy, w, h))
        return rawx, rawy

    def _press_local(self, msg):
        return self._to_local(msg.GetInt32(c4d.BFM_INPUT_X), msg.GetInt32(c4d.BFM_INPUT_Y))

    def _drag_sep(self, idx, sep_x):
        """r125：拖列头竖分隔改列宽——循环里只更新 owner.hist_colw 比例 + Redraw。
        r137：弃用 MouseDragStart（会隐藏/挪动系统光标），改 GetInputState 轮询。
        r141：绝对夹取+起始自愈（防坏分数把竖线推到区域外）。
        r143：**纯位移增量模式**——新竖线位 = 按下时竖线位 + 鼠标位移增量（累加）。
        之前「每帧绝对位置映射」会因 GetInputState 与按下消息的坐标系不一致
        而在点击瞬间跳变；位移增量对任何恒定坐标偏移都免疫，点一下绝不跳。"""
        o = self.owner
        if getattr(o, "hist_col_auto", True):
            fr = list(self._auto_fracs(o))       # 从当前自动布局接管
            o.hist_col_auto = False              # 拖了即转手动
        else:
            fr = list(getattr(o, "hist_colw", None) or (0.4006, 0.4647, 0.6442, 0.7019))
        # r220：4 条分隔线，夹到 [0.02,0.98] 且相邻留 GAP 保持递增（防列塌/越界）
        GAP = 0.03
        fr = [max(0.02, min(0.98, f)) for f in fr[:4]]
        for i in range(1, 4):
            fr[i] = max(fr[i], fr[i - 1] + GAP)
        o.hist_colw = tuple(fr)
        w = self._content_w(max(1, self.GetWidth()))   # 与 `_seps` 同一个预算，否则一按竖线就跳
        sep_pos = float(fr[idx] * w)            # 按下时竖线的实际像素位置（局部）
        dbg("hist col drag start idx=%d sep_x=%d sep_pos=%.1f cw=%d start=%.3f" % (
            idx, sep_x, sep_pos, w, fr[idx]))
        try:
            gis = getattr(c4d.gui, "GetInputState", None)
            if gis is None:
                dbg("hist col drag: GetInputState 不存在，放弃")
                return
            import time as _t
            bc = c4d.BaseContainer()
            idle = 0
            n = 0
            ref = None                          # 第一帧轮询坐标（只当基准）
            acc = 0.0                           # 累计位移
            while True:
                if not gis(c4d.BFM_INPUT_MOUSE, c4d.BFM_INPUT_MOUSELEFT, bc):
                    _t.sleep(0.01)
                    idle += 1
                    if idle > 3000:      # ~30s 保险丝，防止死循环
                        dbg("hist col drag idle 超时退出")
                        break
                    continue
                idle = 0
                if bc.GetInt32(c4d.BFM_INPUT_VALUE) == 0:
                    break                # 左键松开 → 拖拽结束
                lx, _ly = self._to_local(bc.GetInt32(c4d.BFM_INPUT_X),
                                         bc.GetInt32(c4d.BFM_INPUT_Y))
                if ref is None:
                    ref = lx             # 首帧只记基准，不施加（防点击即跳）
                    continue
                acc += lx - ref          # 增量累加（恒定坐标偏移会自动抵消）
                ref = lx
                sep_pos = sep_x + acc
                f = sep_pos / w
                # r222：Picture Viewer 式平移——拖第 idx 条线，它左边的列变宽窄，
                # 它和右边所有线整体平移 delta（右边各列宽度不变、跟着走），不再拉伸错位。
                delta = f - fr[idx]
                dmin = (0.02 if idx == 0 else fr[idx - 1] + GAP) - fr[idx]
                dmax = 0.98 - fr[3]
                delta = max(dmin, min(dmax, delta))
                new = list(fr)
                for j in range(idx, 4):
                    new[j] += delta
                # r326（体检报告 B2）：以前每圈都 `o.hist_colw=…` + `Redraw()`，而这一支
                # **一次都不 sleep** —— 鼠标按住不动时是零延时狂转（主线程空转、Timer 停摆，
                # r164 起就记着没改）。现在：值真变了才刷，每圈让出 2ms。
                if new != fr:
                    fr = new
                    o.hist_colw = tuple(fr)
                    self.Redraw()
                n += 1
                _t.sleep(0.002)
                # r258：保险丝 20000 → 200000。领导 21:19 那次按住慢慢拖了 10 秒正好撞上旧的 20000
                # （日志 frames=20001）→ 线会"按住不动了"，看着像卡死。轮询约 2000 次/秒，20 万 ≈ 100 秒。
                if n > 200000:
                    dbg("hist col drag 保险丝触发 n=%d -> 提前结束拖拽" % n)
                    break
            dbg("hist col drag done(轮询) frames=%d acc=%.1f" % (n, acc))
            # r257：松手即落盘，下次开面板直接是这个宽度（写失败只影响"记不住"，
            # 不能连带把整次拖拽说成出错，所以单独一个 try）
            # r257：**拖出来的宽度当场记住**（写失败只影响"下次开面板回到自动布局"，
            # 不能连带把整次拖拽说成出错，所以单独一个 try）。
            # r326：改走 `_save_cfg` 唯一出口（配置读不出来时不许把默认值盖回盘）。
            try:
                o.cfg["hist_colw"] = [round(float(f), 4) for f in o.hist_colw]
                o.cfg["hist_col_auto"] = False
                o._mark_cfg("hist_colw", "hist_col_auto")
                if o._save_cfg("拖列宽"):
                    dbg("hist col 记住宽度 %s" % o.cfg["hist_colw"])
            except Exception as se:
                dbg("hist col save_config ERR %s" % se)
        except Exception as e:
            dbg("hist col drag ERR %s" % e)

    def CheckFocus(self):
        """r129 探针：声明本区可获焦——测 GeUserArea 能否收到键盘/IME 输入
        （决定"自绘文本编辑器"到底可不可行；先测再动手，别做完发现中文打不进去）。"""
        return True

    def GetInputSensitivity(self):
        """r307：声明本区接受鼠标输入。`preview.py` r191 实测过大图区不加这个收不到事件，
        滚轮尤其要它；左键/键盘此前不加也收得到，所以这条对现有交互是"只放宽不收紧"。"""
        return True

    def SetFocus(self):
        dbg("hist SetFocus（本区已获焦）")
        return True

    def InputEvent(self, *args):
        msg = args[0] if args else None
        if msg is None:
            return False
        try:
            dev = msg.GetInt32(c4d.BFM_INPUT_DEVICE)
            if dev == c4d.BFM_INPUT_KEYBOARD:
                # r318：以前每次按键都跑一遍"五种键码字段各 getattr 一次 + 全打日志"，那是
                # r231~r232 判 Delete 键码用的探针。键码早已定案（`_DEL_CHANS=(61823,)`，
                # 且本 build 无 BFM_INPUT_KEYCODE），所以只留一条轻量日志，逻辑一字不动。
                try:
                    ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
                    val = msg.GetInt32(c4d.BFM_INPUT_VALUE)
                    if ch in _DEL_CHANS and val == 1:
                        return self.owner._delete_key(ch)
                except Exception as e:
                    dbg("hist DEL key ERR %s" % e)
                # r323：非 Delete 的按键也转去取证（顺便认 Esc）。
                # ⚠ 这里**必须仍然 return True 把事件吃掉**：本分支改以前所有按键都被消费，
                # 把 `_on_key` 的返回值直接 return 出去 = 非 Esc 的键漏给 C4D，行为会变。
                try:
                    self.owner._on_key(msg, "hist")
                except Exception as e2:
                    dbg("hist 按键转 owner ERR %s: %s" % (type(e2).__name__, e2))
                return True
            if dev != c4d.BFM_INPUT_MOUSE:
                return False
            ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            _wh = getattr(c4d, "BFM_INPUT_MOUSEWHEEL", None)
            if _wh is not None and ch == _wh:
                return self._wheel(msg)
            if ch not in (c4d.BFM_INPUT_MOUSELEFT, c4d.BFM_INPUT_MOUSERIGHT):
                return False
            # r318：`_probe_apis`（dir() 全量扫描）与 `RequestFocus` 那两句一起撤了——
            # 前者取证早已完成（结论都在 `c4d-api-reality.md`），后者被 `HISTPROBE` 的 dir()
            # 证明本 build 压根没有，留着就是每帧空转。
            rawx = msg.GetInt32(c4d.BFM_INPUT_X)
            rawy = msg.GetInt32(c4d.BFM_INPUT_Y)
            lx, ly = self._to_local(rawx, rawy)
            w = self.GetWidth()
            h = self.GetHeight()
            seps = self._seps(w)
            cw = self._content_w(w)
            m = self._max_scroll()
            scroll = self._scroll()
            dbg("hist InputEvent lx=%d ly=%d ch=%d seps=%s hdr=%d cw=%d scr=%d/%d" % (
                lx, ly, ch, seps, self.HDR, cw, scroll, m))
            is_left = (ch == c4d.BFM_INPUT_MOUSELEFT)
            # r309：最右 SB_W 是**永久空位**（列本来就止于 cw），所以这一下不该落到任何行上；
            # 没溢出时 `_sb_press` 里 `_sb_geom` 返回 None，就是"点在空位上"，什么都不做。
            if lx >= cw:
                if is_left and ly >= self.HDR:
                    self._sb_press(ly, w, h)
                return True
            if ly < self.HDR:
                # 列头带：命中 4 条可拖竖分隔任一 ±8px → 拖列宽；否则吞掉
                if is_left:
                    for i in range(4):
                        if abs(lx - seps[i]) <= 8:
                            self._drag_sep(i, seps[i])
                            return True
                return True
            # r307：屏上行号 + scroll = _rows() 的绝对下标；_row_clicked 收的就是绝对下标
            r = (ly - self.HDR) // self.ROW + scroll
            if not is_left:
                rows = self._rows()
                if 0 <= r < len(rows) and rows[r][0] == "folder":
                    self.owner._rename_group(rows[r][1])
                return True
            self.owner._row_clicked(r, lx)
            return True
        except Exception as e:
            dbg("hist InputEvent ERR %s: %s" % (type(e).__name__, e))
            traceback.print_exc()
        return False

    # ---- r307：滚动交互（滚轮 / 胶囊拖动 / 轨道翻页）------------------------------
    WHEEL_ROWS = 3    # 滚轮一格滚 3 行（Windows 默认一格的行数）

    def _wheel(self, msg):
        """滚轮按行滚列表。本 build 滚轮在自绘区收得到（`preview.py` 的 `PA InputEvent ch=100`
        已验通），方向按 VALUE 符号：>0 = 向上滚 → 偏移变小。
        没溢出时 `_max_scroll()` 为 0，这里自然什么都不动（事件仍吞掉，别漏给 C4D 去改窗口）。"""
        try:
            v = msg.GetInt32(c4d.BFM_INPUT_VALUE)
        except Exception as e:
            dbg("hist wheel VALUE ERR %s" % e)
            v = 0
        old = self._scroll()
        new = self._set_scroll(old + (-self.WHEEL_ROWS if v > 0 else self.WHEEL_ROWS))
        if new != old:
            dbg("hist wheel val=%d scr %d->%d" % (v, old, new))
            self.Redraw()
        return True

    def _sb_press(self, ly, w, h):
        """按在滚动条带子上：按中胶囊 = 拖；按在胶囊外 = 朝点击方向翻一页。"""
        g = self._sb_geom(w, h)
        if g is None:
            return
        if g["th1"] <= ly <= g["th2"]:
            self._drag_thumb(g)
            return
        old = g["scroll"]
        new = self._set_scroll(old + (self._vis_rows() if ly > g["th2"] else -self._vis_rows()))
        dbg("hist sb page ly=%d th=%d..%d scr %d->%d" % (ly, g["th1"], g["th2"], old, new))
        if new != old:
            self.Redraw()

    def _drag_thumb(self, g):
        """拖胶囊 = 按位移增量映射成滚动行数。
        与 `_drag_sep` 同一套：本 build 的 `GetInputState` 轮询坐标与按下消息可能不同源，
        增量累加对任何恒定偏移免疫，按下第一帧不施加位移（防"点一下跳到别处"）。"""
        try:
            gis = getattr(c4d.gui, "GetInputState", None)
            if gis is None:
                dbg("hist sb drag: GetInputState 不存在，放弃")
                return
            import time as _t
            bc = c4d.BaseContainer()
            start = g["scroll"]
            m = g["max_scroll"]
            travel = max(1, g["travel"])
            ref = None
            acc = 0.0
            idle = 0
            self._sb_drag = True
            while True:
                if not gis(c4d.BFM_INPUT_MOUSE, c4d.BFM_INPUT_MOUSELEFT, bc):
                    _t.sleep(0.01)
                    idle += 1
                    if idle > 3000:      # ~30s 保险丝，防止死循环
                        dbg("hist sb drag idle 超时退出")
                        break
                    continue
                idle = 0
                if bc.GetInt32(c4d.BFM_INPUT_VALUE) == 0:
                    break                # 左键松开 → 拖拽结束
                _lx, ly = self._to_local(bc.GetInt32(c4d.BFM_INPUT_X),
                                         bc.GetInt32(c4d.BFM_INPUT_Y))
                if ref is None:
                    ref = ly             # 首帧只记基准
                    continue
                acc += ly - ref
                ref = ly
                old = self._scroll()
                # 行程像素 → 行数：拖满整段 travel = 滚满 m 行；越界由 _set_scroll 夹住
                if self._set_scroll(start + acc * m / travel) != old:
                    self.Redraw()
                # r326（B2）：值没变就一圈空转，成功分支以前一次都不让出 CPU
                _t.sleep(0.002)
            dbg("hist sb drag done acc=%.1f scr=%d" % (acc, self._scroll()))
        except Exception as e:
            dbg("hist sb drag ERR %s: %s" % (type(e).__name__, e))
        finally:
            self._sb_drag = False
            self.Redraw()


__all__ = ["HistColumnArea"]
