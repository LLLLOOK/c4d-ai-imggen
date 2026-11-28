# -*- coding: utf-8 -*-
"""简单控件层（r343：ai_imggen.pyp 拆分第 3 刀，整块剪切自 .pyp 原第 69~441 行与 1562~1864 行）。
装什么：9 个自绘小控件 —— SlotCell（参考槽）/ FreeChkArea（自由模式勾选框）/
BalanceLabelArea（余额标签）/ HistLabelArea（历史标题栏）/ IconBtnArea（图标按钮）/
SetBtnArea（设置按钮）/ ToolBarFiller（工具条填充）/ HSplitLine（分割线）/
ZoomLabelArea（缩放百分比标签）。
与剪切前唯一的差异：`preview_mod`（SlotCell 双击判据借 `preview.is_double`）改为本文件
自己 import（原来吃宿主顶部那句 `import preview as preview_mod`）。其余逻辑一个字符没改：
这批控件全是依赖注入（owner 由主对话框递进来），不反向读宿主命名空间，
所以**不需要** dialogs 那种 `_bind_host`。
纪律：本文件只许依赖系统库 + c4d/gui + uiutil + preview，**不许** import 宿主或入口。
主文件 `from areas_simple import *` 按文件尾 `__all__` 取用。"""
import os
import traceback

import c4d
from c4d import gui

import preview as preview_mod
from uiutil import *


class SlotCell(SizedArea):
    """单个参考图槽（r101）：独立 UserArea，点击只设 ref_sel=index、不算坐标。
    规避 r68——这版 C4D 的 UserArea InputEvent 给的是对话框坐标，单块 SlotArea
    用 (x-4)//cell 会恒夹到最后一格。画一个约 1:1 方格：缩略图 / +号 / 序号 / 选中框。"""

    def __init__(self, owner, index):
        gui.GeUserArea.__init__(self)
        self.owner = owner
        self.index = index
        self._logged = False

    def GetMinSize(self, *a):
        return 48, 48  # 约 1:1

    def DrawMsg(self, *a):
        o = self.owner
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            dbg("SlotCell[%d].DrawMsg %dx%d" % (self.index, w, h))
        bg = c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0)
        _pen(self, COL_BG)
        self.DrawRectangle(0, 0, w - 1, h - 1)
        bmp = o.ref_bmps[self.index]
        if bmp is not None:
            # r327：**等比缩放 + 两侧留黑**（领导："长图能保持高跟槽位一样、两边用黑色填充吗，
            # 不然长图在我们槽位是左右拉宽的"）。以前是 `DrawBitmap(..., 2, 2, w-4, h-4, 0,0, bw,bh)`
            # —— 目标框就是整个格子，等于强行拉成方的，竖构图/长截图一眼就变形。
            # 先按格子内框刷一层纯黑当留底色，再把图居中放进去。
            try:
                bw, bh = bmp.GetBw(), bmp.GetBh()
            except Exception:
                bw = bh = 0
            aw, ah = w - 4, h - 4
            if bw > 0 and bh > 0 and aw > 0 and ah > 0:
                sc = min(1.0 * aw / bw, 1.0 * ah / bh)
                dw = max(1, int(round(bw * sc)))
                dh = max(1, int(round(bh * sc)))
                dx = 2 + (aw - dw) // 2
                dy = 2 + (ah - dh) // 2
                try:
                    _pen(self, (0, 0, 0))
                    self.DrawRectangle(2, 2, w - 3, h - 3)
                    self.DrawBitmap(bmp, dx, dy, dw, dh, 0, 0,
                                    bw, bh, c4d.BMP_NORMALSCALED)
                except Exception as de:
                    _err_once("槽%d 画参考图" % self.index, de)
                if not getattr(self, "_geo_logged", False):
                    self._geo_logged = True
                    dbg("SlotCell[%d] 等比摆放 源%dx%d → 框%dx%d @(%d,%d) 内框%dx%d"
                        % (self.index, bw, bh, dw, dh, dx, dy, aw, ah))
            else:
                try:
                    self.DrawBitmap(bmp, 2, 2, aw, ah, 0, 0,
                                    1, 1, c4d.BMP_NORMALSCALED)
                except Exception as de:
                    _err_once("槽%d 画参考图(尺寸异常)" % self.index, de)
        else:
            try:
                self.DrawSetTextCol(c4d.Vector(0.5, 0.5, 0.5), bg)
            except Exception:
                pass
            _text(self, w // 2 - 4, h // 2 - 7, "+")
        _pen(self, COL_SEL if o.ref_sel == self.index else COL_LINE)
        _rect(self, 0, 0, w - 1, h - 1)
        # 序号：左下角。**一律显示槽号 1~6**（领导 r261："1-6 的数字还是要加"）。
        # 试过改成"发送序号"：只放槽1和槽3 时，空着的槽2显示槽号 2、槽3显示发送号 2 →
        # 一排格子里出现两个"2"，比原来更看不懂，所以显示退回槽号；
        # "第几张发出去"这件事仍由话术那边按 `_sent_slots()` 正确编号（顺序填满时两者本来就相同）。
        try:
            self.DrawSetTextCol(c4d.Vector(0.9, 0.9, 0.9), bg)
        except Exception:
            pass
        _text(self, 2, h - 14, str(self.index + 1))
        # 角色标记：右上角（非 free 才画）。r269：角色写死在 `SLOT_ROLES`，不再读 cfg。
        role = SLOT_ROLES[self.index] if self.index < len(SLOT_ROLES) else "free"
        badge = {"film": "膜", "scene": "场", "material": "材",
                 "light": "光"}.get(role)
        if badge and not o.free_mode:   # r264：自由模式下角标全部不画（左下角槽号照旧）
            try:
                self.DrawSetTextCol(c4d.Vector(1.0, 0.7, 0.2), bg)
            except Exception:
                pass
            _text(self, w - 14, 1, badge)

    def InputEvent(self, *a):
        msg = a[0] if a else None
        if msg is None:
            return False
        try:
            _dev = msg.GetInt32(c4d.BFM_INPUT_DEVICE)
            if _dev == c4d.BFM_INPUT_KEYBOARD:
                # r323：键盘转给 owner 取证（顺便看"双击槽格之后按键到底进不进槽格"）
                return self.owner._on_key(msg, "slot%d" % self.index)
            if _dev != c4d.BFM_INPUT_MOUSE:
                return False
            ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            # r263 留的取证问题已在 r265 定案：日志打出 `SlotCell[1] mouse ch=2 ML=1 MR=2`
            # 紧跟一条 `InputEvent ERR AttributeError: module 'c4d' has no attribute
            # 'BFM_INPUT_SCREEN_X'` —— 三种可能里中的是**第②种**：右键事件送得到（ch=2=MR），
            # 是本 build **没有 `BFM_INPUT_SCREEN_X`** 这个常量，取坐标那行当场抛，
            # 整块走到末尾 `return False` → C4D 以为没人吃这个事件，把它自己的面板右键菜单端了出来
            # （领导截图里那个"解锁/新建面板/命令管理器…"就是 C4D 的，不是我们的）。
            # r318：这条逐事件 dbg + 每次两个 getattr 是 r263~r265 取右键用的探针，结论已经
            # 写进 `c4d-api-reality.md`（右键送得到、MR=2、本 build 无 BFM_INPUT_SCREEN_X）。
            # 红线：回调里只做已验证的轻调用 → 撤探针，不撤逻辑。
            if ch == c4d.BFM_INPUT_MOUSELEFT:
                self.owner.ref_sel = self.index
                self.owner._redraw_slots()
                # r322（方案 B）：双击同一格 = 在中间大图区看这张参考图，再双击退回原 A/B。
                # 判据借 `preview.is_double`（大图区"双击复位"用的就是它：0.5 秒内、24 像素内），
                # 它只比较**同一坐标系里的位移**，所以本 build 给的是对话框坐标（r68 那条）也不影响。
                try:
                    if preview_mod.is_double(self, msg.GetInt32(c4d.BFM_INPUT_X),
                                             msg.GetInt32(c4d.BFM_INPUT_Y)):
                        self.owner._peek_ref(self.index)
                except Exception as de:
                    dbg("SlotCell[%d] 双击看图 ERR %s: %s" % (self.index, type(de).__name__, de))
                return True
            _mr = getattr(c4d, "BFM_INPUT_MOUSERIGHT", None)
            if _mr is not None and ch == _mr:
                # r269：角色写死在 `SLOT_ROLES`，右键**什么都不做**，但必须 return True 把事件吃掉。
                # 返回 False = 告诉 C4D"没人吃这个事件"，它会把自己的面板右键菜单
                # （解锁/新建面板/命令管理器…）端出来——那是面板菜单，跟本插件无关，弹出来只会碍事。
                return True
        except Exception as e:
            dbg("SlotCell[%d] InputEvent ERR %s: %s" % (self.index, type(e).__name__, e))
        return False


class FreeChkArea(SizedArea):
    """r264：「开启自由模式」勾选框——**自绘**，不是原生控件。
    来历（r265 的 `dir()` 探测把话翻回来了）：r264 用原生 `AddCheckBox` 直接抛 AttributeError，
    当时判成"本 build 没有勾选框 API"——**那是错的**，真名是 **`AddCheckbox`（小写 b）**，
    配套的取值/赋值看着是 `GetBool`/`SetBool`（`dir()` 里有，签名未验）。
    现役自绘版已在 r265 实测能点、能切换（日志 `free_mode -> True/False`），所以不折腾换回去；
    要原生外观就照上面那两个名字试。做法照 `BalanceLabelArea`/`HistLabelArea`：铺 `COL_BG` 底、
    设色单独一个 try。左键点击在自绘区是验证过的（六个槽位就是这么点的）。
    这里**不存状态**，真值只有 `owner.free_mode` 一份。"""

    W = 130      # 方框 12 + 间距 5 + 「开启自由模式」6 字×13 + 余量
    H = 16
    BOX = 12     # 方框边长
    LABEL = "开启自由模式"

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner
        self._logged = False

    def GetMinSize(self, *a):
        return self.W, self.H

    def _px(self, s):
        """文本估宽：CJK≈13、半角≈7（本 build 无文本测量 API，口径同 `BalanceLabelArea._px`）。"""
        return sum(13 if ord(c) > 0x2E7F else 7 for c in (s or ""))

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            dbg("FreeChkArea.DrawMsg %dx%d" % (w, h))
        _pen(self, COL_BG)
        self.DrawRectangle(0, 0, w - 1, h - 1)
        # r267：**整组内容贴右**（领导："离右边还有一点距离，能右对齐清空历史"）。
        # 以前是从区的左边缘往右排（方框 0~11、文字 17 起），区宽 130 而内容只占 ~95，
        # 右边那 ~35px 空白就是领导量出来的那段。现在反过来算：文字右端贴区的右端，
        # 方框挂在文字左边——算法照 `BalanceLabelArea.DrawMsg` 的右对齐（那套已实测对齐正常）。
        by = max(0, (h - self.BOX) // 2)
        tx = max(self.BOX + 6, w - self._px(self.LABEL) - 1)
        bx = tx - 5 - self.BOX
        _pen(self, (30, 30, 30))
        self.DrawRectangle(bx, by, bx + self.BOX - 1, by + self.BOX - 1)
        _rect(self, bx, by, bx + self.BOX - 1, by + self.BOX - 1)
        if self.owner.free_mode:
            # 勾：两段 DrawLine（该原语本 build 可用，`_rect`/表头横线一直在用）
            _pen(self, COL_SEL)
            try:
                self.DrawLine(bx + 2, by + 6, bx + 5, by + 9)
                self.DrawLine(bx + 5, by + 9, bx + 10, by + 2)
            except Exception as e:
                dbg("free chk 勾线 ERR %s" % e)
        try:
            self.DrawSetTextCol(
                c4d.Vector(0.95, 0.95, 0.95) if self.owner.free_mode
                else c4d.Vector(0.62, 0.62, 0.62),
                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception as e:
            dbg("free chk 设色 ERR %s" % e)
        _text(self, tx, max(0, (h - 12) // 2 - 1), self.LABEL)

    def InputEvent(self, *a):
        msg = a[0] if a else None
        if msg is None:
            return False
        try:
            if msg.GetInt32(c4d.BFM_INPUT_DEVICE) != c4d.BFM_INPUT_MOUSE:
                return False
            # r318：非左键必须 `return True` 把事件吃掉。返回 False = 告诉 C4D"没人吃这个事件"，
            # 它会把自己那套**面板菜单**（解锁/新建面板/命令管理器…）端出来碍事——
            # 同一条定案见 `SlotCell.InputEvent` 的右键分支与 `c4d-api-reality.md`。
            if msg.GetInt32(c4d.BFM_INPUT_CHANNEL) != c4d.BFM_INPUT_MOUSELEFT:
                return True
            self.owner._set_free_mode(not self.owner.free_mode)
            return True
        except Exception as e:
            dbg("FreeChk InputEvent ERR %s: %s" % (type(e).__name__, e))
        return False


class BalanceLabelArea(SizedArea):
    """工具条「余额：$x.xx」（r261：从原生 AddStaticText 改成自绘）。
    原生静态文字改不了颜色（`docs/integrations.md` 账单节已定论），领导要绿色就只能自绘，
    做法照 `HistLabelArea`：背景刷 COL_BG、**设色单独一个 try**（本 build 缺字体常量时，
    同一个 try 里的设色会被连带跳过 = "颜色没生效"，那条教训在 history-panel.md）。
    文字由主线程写 `self.text` 再 Redraw——控件调用不许跨线程，拉账单的线程只写 `self._bal_txt`。"""

    W = 120      # 「余额：不限额」「已用：$33.10」都放得下的估宽
    GREEN = c4d.Vector(0.55, 0.85, 0.55)    # 与画布上 A/B 标签同一个亮绿
    # r318：这个区和下面的 `HistLabelArea` 以前**没开离屏缓冲**，而"残帧/白边"那族问题
    # 恰恰写在它们身上（`_bal_txt` 由 Timer 主动 Redraw，最容易露出没重绘的条带）。
    # 开关走全文件公用的 `_use_offscreen`，只开一次；标记放**类属性**（离线 stub 的
    # `__getattr__` 对缺失属性返回假函数，`getattr(self,...,False)` 兜不住）。
    _os_done = False

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner
        self.text = "余额：拉取中…"

    def GetMinSize(self, *a):
        return self.W, 16

    @staticmethod
    def _px(s):
        """粗略文本像素宽：CJK≈13、半角≈7（本 build 无文本测量 API，同 HistColumnArea._units 的口径）。"""
        return sum(13 if ord(c) > 0x2E7F else 7 for c in (s or ""))

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._os_done:
            self._os_done = True
            try:
                _use_offscreen(self)
            except Exception as e:
                dbg("BalanceLabel OffScreenOn ERR %s: %s" % (type(e).__name__, e))
        _pen(self, COL_BG)
        self.DrawRectangle(0, 0, w - 1, h - 1)
        try:
            self.DrawSetTextCol(self.GREEN,
                                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception as e:
            dbg("BalanceLabel 设色 ERR %s" % e)
        th = 12
        ty = max(0, (h - th) // 2 - 1)
        _text(self, max(0, w - self._px(self.text) - 2), ty, self.text)


class HistLabelArea(SizedArea):
    """「历史」标签（r124）：自绘加粗亮字，对齐 PV 选中 tab 的观感。
    native AddStaticText 改不了字重/颜色，故自绘。实例须 owner 持有防 GC。"""

    _os_done = False      # r318：离屏缓冲开关，理由见 `BalanceLabelArea` 上方那段

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner

    def GetMinSize(self, *a):
        return 40, 16

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._os_done:
            self._os_done = True
            try:
                _use_offscreen(self)
            except Exception as e:
                dbg("HistLabel OffScreenOn ERR %s: %s" % (type(e).__name__, e))
        _pen(self, COL_BG)
        self.DrawRectangle(0, 0, w - 1, h - 1)
        th = 12
        ty = max(0, (h - th) // 2 - 1)
        # r318：设字重与设色以前挤在同一个 try 里——正是下面那条"颜色没变"教训的复发点：
        # `FONT_BOLD` 这个常量要是不存在，抛异常会把紧跟其后的设色一起带走，"历史"就退回默认灰。
        try:
            self.DrawSetFont(c4d.FONT_BOLD)
        except Exception as e:
            dbg("HistLabel 设字重 ERR %s: %s" % (type(e).__name__, e))
        try:
            self.DrawSetTextCol(c4d.Vector(0.85, 0.85, 0.85),
                                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception as e:
            dbg("HistLabel 设色 ERR %s: %s" % (type(e).__name__, e))
        _text(self, 0, ty, "历史")
        # 清空历史：贴最右（本区已占满整行）。设色单独一个 try——
        # 之前 DrawSetFont(FONT_REGULAR) 因该常量不存在抛异常、把同 try 的 DrawSetTextCol 一起跳过，
        # 导致清空历史一直沿用"历史"的 0.85 亮灰（领导反馈"颜色没变"的根因）。
        self._clear_x0 = w - 54
        try:
            self.DrawSetTextCol(c4d.Vector(0.82, 0.62, 0.42),
                                c4d.Vector(43 / 255.0, 43 / 255.0, 43 / 255.0))
        except Exception:
            pass
        try:
            self.DrawSetFont(0)   # regular = 无标志位（本 build 无 FONT_REGULAR 常量）
        except Exception:
            pass
        _text(self, self._clear_x0, ty, "清空历史")

    def InputEvent(self, *args):
        msg = args[0] if args else None
        if msg is None:
            return False
        try:
            # r326（体检报告 B7）：补上兄弟类都有的**设备守卫**。以前没有这一条，
            # 键盘事件的 CHANNEL 是键码、不等于左键，于是被下面那句 `return True` 吃掉，
            # 焦点在这个区时按键就进不了 C4D。
            if msg.GetInt32(c4d.BFM_INPUT_DEVICE) != c4d.BFM_INPUT_MOUSE:
                return False
            # r318：非左键 return True，理由见 `FreeChkArea.InputEvent` 里那一段
            if msg.GetInt32(c4d.BFM_INPUT_CHANNEL) != c4d.BFM_INPUT_MOUSELEFT:
                return True
            x = msg.GetInt32(c4d.BFM_INPUT_X)
            y = msg.GetInt32(c4d.BFM_INPUT_Y)
            loc = self._to_local(x, y)
            if loc is None:
                # r326（B7 的正身）：换算失败**就当没点**。以前失败时返回的是原始对话框坐标
                # （那时 lx≈1300，必然大于 `_clear_x0`≈248）→ 「历史」那一行随便点一下
                # 都算命中「清空历史」，弹的是清空确认框。有 `ConfirmDialog` 兜着不会真清掉，
                # 但这颗雷按下去的成本是"整张列表"，不能再靠兜底。
                dbg("HistLabel 坐标换算失败 raw=(%d,%d) -> 当没点到" % (x, y))
                return True
            lx, _ly = loc
            if lx >= getattr(self, "_clear_x0", 1 << 30):
                dbg("HistLabel click raw=(%d,%d) lx=%d clear_x0=%s -> 清空历史"
                    % (x, y, lx, getattr(self, "_clear_x0", None)))
                self.owner._clear_history()
                return True
        except Exception as e:
            dbg("HistLabel InputEvent ERR %s: %s" % (type(e).__name__, e))
            traceback.print_exc()
        return False

    def _to_local(self, rawx, rawy):
        """与 `HistColumnArea._to_local` 同一套换算：msg 按下坐标(对话坐标)→本区局部。
        Screen2Local()=屏幕(0,0)在本区局部的位置(=本区屏幕原点负值)；
        dialog.Local2Screen()=对话框局部(0,0)的屏幕位置。本区原点(对话坐标)=−ax−dx2。
        r326：**取不到就返回 None**（以前返回原始坐标，调用方拿它跟本区像素比 = 恒真，
        这就是 B7「点一下历史标签就弹清空框」的成因）。"""
        try:
            ax, ay = _as_xy(self.Screen2Local())
            d = self.GetDialog()
            dx2, dy2 = _as_xy(d.Local2Screen())
            ox, oy = -ax - dx2, -ay - dy2
            lx, ly = rawx - ox, rawy - oy
            w, h = self.GetWidth(), self.GetHeight()
            if not (0 <= lx < max(1, w) and 0 <= ly < max(1, h)):
                dbg("HistLabel 换算结果不在本区 local=(%d,%d) wh=%dx%d -> 取不到"
                    % (lx, ly, w, h))
                return None
            return lx, ly
        except Exception as e:
            dbg("HistLabel _to_local ERR %s: %s" % (type(e).__name__, e))
            return None


class IconBtnArea(SizedArea):
    """图标按钮：底色 + 居中图标 + 选中态高亮（上下边亮线）。
    owner 通过 on_click / selected_fn 控制行为与状态。
    资源从 on-disk .tif 加载（resources/ 目录下）。
    SIZE=(28,28) 对齐 C4D Picture Viewer 工具栏的标准按钮尺寸。"""
    SIZE = (28, 28)
    # 图标在按钮内的目标边长（居中，四周留白）。对齐 C4D Picture Viewer：
    # 按钮 28×28 是原生工具栏尺寸，但里面的图标只画 ~18px，四周留白更透气。
    # 想调图标大小改这个值即可（16=更小巧 / 20=更饱满 / 28=撑满按钮）。
    # 领导指示（r44）：按自做图标比例做成填满按钮高度，ICON=28（完全撑满，近零留白）。
    ICON = 28

    def __init__(self, owner, bmp_path, on_click, selected_fn, enabled_fn=None,
                 tip=""):
        gui.GeUserArea.__init__(self)
        self.owner = owner
        self._tip = tip or ""
        self._bmp_path = bmp_path
        self._bmp = None
        self._dim_bmp_path = None
        if bmp_path:
            self._dim_bmp_path = os.path.join(os.path.dirname(bmp_path), "dim", os.path.basename(bmp_path))
        self._dim_bmp = None
        self._on_click = on_click
        self._selected_fn = selected_fn
        self._enabled_fn = enabled_fn
        self._logged = False

    def _ensure_bmp(self):
        if self._bmp is None and self._bmp_path:
            self._bmp = load_bmp(self._bmp_path)
        return self._bmp

    def _ensure_dim_bmp(self):
        if self._dim_bmp is None and self._dim_bmp_path:
            self._dim_bmp = load_bmp(self._dim_bmp_path)
        return self._dim_bmp

    def GetMinSize(self, *a):
        return self.SIZE

    def CheckCursor(self, x, y):
        """r244：悬停提示。原生 `SetToolTip` 本 build 不存在（日志实证 5 个按钮各打
        56 次 "no SetToolTip API"），`MouseMove` 又不派发 → 唯一可能的 hover 回调是
        `CheckCursor`（`PreviewArea` 那边它被调过没验证过，这次直接在按钮上验）。
        做法：第一次进本钮时把 tip 写进底部状态栏，不弹气泡。
        日志里出现 `IconBtn CheckCursor` 就说明这条路通；一次都没有就得退回常驻文字。"""
        o = self.owner
        try:
            if not getattr(self, "_cc_logged", False):
                self._cc_logged = True
                dbg("IconBtn CheckCursor x=%d y=%d w=%d h=%d tip=%r"
                    % (x, y, self.GetWidth(), self.GetHeight(), self._tip))
            if self._tip and getattr(o, "_hover_tip_area", None) is not self:
                o._hover_tip_area = self
                try:
                    o.status(self._tip)
                except Exception as e:
                    dbg("IconBtn hover status ERR %s" % e)
        except Exception as e:
            dbg("IconBtn CheckCursor ERR %s" % e)
        return 0

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            # r186：尝试悬浮提示（本 build 若无 SetToolTip 则日志说明）
            st = getattr(self, "SetToolTip", None)
            if st is not None and self._tip:
                try:
                    st(self._tip)
                    dbg("IconBtn SetToolTip ok: %s" % self._tip)
                except Exception as e:
                    dbg("IconBtn SetToolTip fail: %r" % e)
            else:
                dbg("IconBtn no SetToolTip API (tip=%r)" % self._tip)
            dbg("IconBtn.DrawMsg %dx%d %s" % (w, h, self._bmp_path))
        sel = False
        try:
            sel = bool(self._selected_fn())
        except Exception:
            sel = False
        enabled = True
        if self._enabled_fn is not None:
            try:
                enabled = bool(self._enabled_fn())
            except Exception:
                enabled = True
        try:
            if sel and enabled:
                # 激活态：底部 2px 高亮条（保留选中反馈，不遮图标，避免 compare 泛蓝）
                _pen(self, TOOLBAR_BG)
                self.DrawRectangle(0, 0, w - 1, h - 1)
                _pen(self, TOOLBAR_SEL_BG)
                self.DrawRectangle(0, h - 2, w - 1, h - 1)
            else:
                _pen(self, TOOLBAR_BG)
                self.DrawRectangle(0, 0, w - 1, h - 1)
        except Exception as e:
            dbg("IconBtn bg %s" % e)
        bmp = self._ensure_bmp() if enabled else self._ensure_dim_bmp()
        if bmp is not None:
            try:
                bw, bh = bmp.GetBw(), bmp.GetBh()
                s = min(float(self.ICON) / bw, float(self.ICON) / bh, 1.0)
                dw, dh = max(1, int(bw * s)), max(1, int(bh * s))
                ox, oy = (w - dw) // 2, (h - dh) // 2
                self.DrawBitmap(bmp, ox, oy, dw, dh, 0, 0, bw, bh,
                                c4d.BMP_NORMALSCALED)
            except Exception as e:
                dbg("IconBtn draw %s" % e)

    def InputEvent(self, *a):
        msg = a[0] if a else None
        if msg is None:
            return False
        try:
            if msg.GetInt32(c4d.BFM_INPUT_DEVICE) != c4d.BFM_INPUT_MOUSE:
                return False
            ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            x = msg.GetInt32(c4d.BFM_INPUT_X)
            y = msg.GetInt32(c4d.BFM_INPUT_Y)
            w, h = self.GetWidth(), self.GetHeight()
            # r68：关键修复——BFM_INPUT_X/Y 返回的是**对话框坐标**（不是 GeUserArea 内部坐标）。
            # r55-r67 一直写 `0 <= x < w`（w=28），但设置按钮实际 x=1361~1379（对话框坐标），
            # 判断永远 False → 永远不调 on_click。这就是"换成图标就点不出弹窗"的根因。
            # 修复：删掉坐标范围判断——InputEvent 被 C4D 路由到本控件，本身就说明点击落在控件上。
            dbg("IconBtn.InputEvent bmp=%s w=%d h=%d x=%d y=%d ch=%d"
                % (os.path.basename(self._bmp_path) if self._bmp_path else "?", w, h, x, y, ch))
            if ch == c4d.BFM_INPUT_MOUSELEFT:
                if self._enabled_fn is not None:
                    try:
                        if not bool(self._enabled_fn()):
                            return True
                    except Exception:
                        pass
                dbg("IconBtn.InputEvent -> on_click bmp=%s" % os.path.basename(self._bmp_path))
                self._on_click()
                dbg("IconBtn.InputEvent <- on_click done bmp=%s" % os.path.basename(self._bmp_path))
                # r245：本 build 没有任何 hover 回调（CheckCursor 实测不被调用、SetToolTip 不存在），
                # 领导退一步要"点一下才显示"——动作跑完再把这颗按钮的说明写进底部状态栏。
                # 必须放在 on_click 之后：动作自己若也 status()，让说明盖在它上面。
                if self._tip:
                    try:
                        self.owner.status(self._tip)
                    except Exception as e:
                        dbg("IconBtn click tip ERR %s" % e)
                return True
            # r318：非左键也吃掉（理由见 `FreeChkArea.InputEvent` 里那一段——返回 False 会让
            # C4D 把自己的面板右键菜单端出来）。顺带补 dbg：`print_exc` 不进 debug.log（红线）。
            return True
        except Exception as e:
            dbg("IconBtn InputEvent ERR %s: %s" % (type(e).__name__, e))
            traceback.print_exc()
        return False


class SetBtnArea(IconBtnArea):
    """工具条右侧的「设置」按钮：同 4 图标 28×28 + 设置图标位图。
    无选中态（selected_fn 恒 False），始终可用。复用 IconBtnArea 的位图/底色/缩放逻辑。"""
    def __init__(self, owner, bmp_path, on_click, tip=""):
        IconBtnArea.__init__(self, owner, bmp_path, on_click, lambda: False,
                             tip=tip)
        self._logged = False  # 让 dbg 重打一次


class ToolBarFiller(SizedArea):
    """工具条中间 filler：整片画 COL_BG，让 4 图标 + 设置看起来一整条延伸过去。
    对齐 C4D Picture Viewer 工具条整条一色的观感。"""

    def __init__(self):
        gui.GeUserArea.__init__(self)
        self._logged = False
        self._draw_n = 0

    def GetMinSize(self, *a):
        return 0, 28

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
        # r289 取证（前 6 次）：本区是 09-23 那张截图里**整行没画**的那个区，
        # 而同一行的 `BalanceLabelArea` 画对了。要分清"没被调"还是"被调了但没上屏"，
        # 只能把 `DrawMsg` 的调用次数和 C4D 传进来的脏矩形一起打出来（`a` = x1,y1,x2,y2）。
        if self._draw_n < 6:
            self._draw_n += 1
            dbg("ToolBarFiller.DrawMsg#%d 区=%dx%d rect=%s" % (self._draw_n, w, h, a))
        _pen(self, TOOLBAR_BG)
        self.DrawRectangle(0, 0, w - 1, h - 1)


class HSplitLine(SizedArea):
    """工具条下方 1px 横线（r56 第三次恢复）：自绘 COL_LINE，对齐 PV 工具栏底边。
    r52 删除 → r54 恢复但 attach 在 2009 group 外（距离大）→ r55 又删改用 BORDER_BLACK（4 周框）
    → r56 改 attach 在 2009 group **内部** btn_set 之后（紧贴按钮，距离 0）。
    COL_LINE=(31,31,31) 与背景 (43,43,43) 差 12 色阶，可见。
    不用 AddSeparatorH（r28 实测撑高+双线夹空），不用 AddStaticText BORDER_THIN_IN（4 周框）。
    """

    def __init__(self):
        gui.GeUserArea.__init__(self)
        self._logged = False

    def GetMinSize(self, *a):
        return 50, 1

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            dbg("HSplitLine.DrawMsg %dx%d" % (w, h))
        _pen(self, COL_LINE)
        self.DrawLine(0, 0, w - 1, 0)


class ZoomLabelArea(SizedArea):
    """缩放百分比标签（r90）：自绘平面圆角块 + 水平/垂直居中文本 "100 %"。
    替代 AddEditText——C4D native 输入框不支持文本居中（r85 结论）。
    不可编辑；缩放靠 slider / 滚轮控制，owner.zoom 变化后 Redraw 即刷新。
    平面无边框（r90 领导要"平面"）：(35,35,35) 圆角填充块浮在 (43,43,43) 父背景上，
    靠色差成形，不描边、不做凹陷立体。GetMinSize=(85,18)。圆角半径 2px。"""

    R = 2  # 圆角半径（像素）

    def __init__(self, owner):
        gui.GeUserArea.__init__(self)
        self.owner = owner
        self._logged = False

    def GetMinSize(self, *a):
        return 85, 18

    def DrawMsg(self, *a):
        w, h = self.GetWidth(), self.GetHeight()
        if not self._logged:
            self._logged = True
            try:
                _use_offscreen(self)
            except Exception:
                pass
            dbg("ZoomLabelArea.DrawMsg %dx%d" % (w, h))
        r = self.R
        if w < 2 * r + 2 or h < 2 * r + 2:
            r = 0  # 太小画不了圆角，退化为直角
        # 1) 先用父背景色 (43,43,43) 填满整个控件区域（圆角外露出的部分）
        _pen(self, COL_BG)
        self.DrawRectangle(0, 0, w - 1, h - 1)
        # 2) 用内部背景色 (35,35,35) 画圆角矩形填充
        _pen(self, (35, 35, 35))
        if r > 0:
            # 中间横带（去掉上下圆角行）
            self.DrawRectangle(r, 0, w - 1 - r, h - 1)
            # 中间竖带（去掉左右圆角列）
            self.DrawRectangle(0, r, w - 1, h - 1 - r)
            # 4 个圆角内缩 1px 补角（近似圆弧）
            self.DrawRectangle(1, 1, r - 1, r - 1)            # 左上
            self.DrawRectangle(w - r, 1, w - 2, r - 1)        # 右上
            self.DrawRectangle(1, h - r, r - 1, h - 2)        # 左下
            self.DrawRectangle(w - r, h - r, w - 2, h - 2)    # 右下
        else:
            self.DrawRectangle(0, 0, w - 1, h - 1)
        # r90：删整圈描边（领导要"平面"，连 r89 的 20 灰边框也去掉）——
        # 只留 (35,35,35) 圆角填充块浮在 (43,43,43) 父背景上，靠色差成形，无边框。
        # 3) 居中文本（水平 + 垂直）
        # r209：读 owner.zoom_pct()（自适应=None 时现算有效百分比），不再直接乘 owner.zoom。
        text = "%d %%" % self.owner.zoom_pct()
        try:
            tw = self.DrawGetTextWidth(text)
        except Exception:
            tw = len(text) * 7
        # r88：DrawGetTextHeight 返回值不稳定（r87 居中算歪根因），
        # 用固定 12px 估算（C4D UI 字体数字行高实测约 12-13）。
        th = 12
        # r89：数字字形实际贴 12px 行框底部排（无下延部），纯 (h-th)//2 视觉偏下
        # （debug.log: h=18 ty=3 数学对称但领导反馈偏下），整体上移 2px 修正。
        TY_TRIM = -2
        tx = max(1, (w - tw) // 2)
        ty = max(0, (h - th) // 2 + TY_TRIM)
        if not getattr(self, "_center_logged", False):
            self._center_logged = True
            dbg("ZoomLabelArea center w=%d h=%d tw=%d th=%d tx=%d ty=%d"
                % (w, h, tw, th, tx, ty))
        try:
            # 文字背景色 = 框内部背景色 (35,35,35)，避免"黑底"（r80/r81 教训）
            self.DrawSetTextCol(c4d.Vector(0.82, 0.82, 0.82),
                                c4d.Vector(35 / 255.0, 35 / 255.0, 35 / 255.0))
        except Exception:
            pass
        _text(self, tx, ty, text)


__all__ = [
    "SlotCell", "FreeChkArea", "BalanceLabelArea", "HistLabelArea",
    "IconBtnArea", "SetBtnArea", "ToolBarFiller", "HSplitLine", "ZoomLabelArea",
]
