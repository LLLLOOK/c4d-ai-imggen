# -*- coding: utf-8 -*-
"""弹窗层（r342：ai_imggen.pyp 拆分第 2 刀，整块剪切自 .pyp 原第 1863~2241 行）。
装什么：三个模态弹窗（NameDialog 重命名输入 / DeleteDialog 删除三态 / ConfirmDialog 是否确认）+
弹窗定位函数族（_popup_xy / _popup_xy_hist_row / _popup_xy_hist_list / _open_modal）与它们的
偏移常量（_POPUP_DXY / _POPUP_HIST_DXY / _POPUP_HIST_LIST_DXY / _SETTINGS_XY）。
与剪切前唯一的差异：定位要读的 `AiCmd.dlg` / `AiCmd.last_pos` 与 `HistColumnArea` 常量改走
`_bind_host()` 登记的宿主命名空间现取（审查报告第 2 刀点名的唯一的坑——.pyp 不能按名 import、
反向 import 就是循环引用）；拿不到一律按老语义"取不到锚点就退回"，行为不变。
纪律：本文件只许依赖系统库 + c4d/gui + uiutil，**不许** import 宿主或入口。
主文件 `from dialogs import *` 按文件尾 `__all__` 取用（含下划线名）。"""
import re

import c4d
from c4d import gui

from uiutil import dbg, _area_org

# 宿主（ai_imggen.pyp）的全局命名空间，由宿主在 `from dialogs import *` 之后立刻
# `dialogs._bind_host(globals())` 登记。用 globals() 而不是 sys.modules[__name__]：
# C4D 把 .pyp 当脚本 exec，不保证模块对象登记在 sys.modules 里，而 globals() 两种
# 加载方式（C4D exec / 离线测试 exec）下都成立。取元素一律现取——`AiCmd`/`HistColumnArea`
# 在宿主文件尾部才定义，导入期取会拿到 KeyError。
_HOST = [None]


def _bind_host(g):
    """宿主登记自己的全局命名空间（见 `_HOST` 注释）。只许宿主调一次，别在回调里反复调。"""
    _HOST[0] = g


def _aicmd():
    """宿主的 `AiCmd`（入口类，弹窗定位要读它的 `dlg`/`last_pos`）。
    宿主没登记/还没定义 = None，调用方按"取不到锚点"的老语义退回。"""
    g = _HOST[0]
    return g.get("AiCmd") if g else None


# 弹窗位置的整体微调（像素）。**要再挪就只改这一行**，别去动上面的公式（这条位置他连着反馈五轮）。
# r300 的数是从日志对出来的：r299 实际打在 `@屏幕(3693,980)｜面板(2669,363)` = 面板内 (1024,617)，
# 而他手动把框挪到面板内 (803,645)（量他截图：标题栏顶 y=645、x 803~1166，宽 363≈380 对得上）
# → 往左 221、往下 28。
_POPUP_DXY = (-221, 28)
_POPUP_LOGGED = []


def _popup_xy(w, h):
    """模态弹窗的左上角屏幕坐标 —— **锚在右栏的两行上**：水平取参考图那一排 6 个槽的中心，
    竖直取「提示词」那一行与槽行之间的中点。
    为什么一路改到这儿（每次都是他实测反馈）：不传位置 = 弹在鼠标上（"直接在下面"）→ 屏顶 18%
    （"太高"）→ 屏幕正中（"还是太高"，而且**双屏时按主屏算会整颗跑到另一台显示器**）→ r298 锚整块面板
    （横向在面板正中 = 偏左，他要的是右栏）。09-24 他画红框那张量出来中心在右栏、纵向落在
    提示词行与槽行之间，就按这个来。
    用的都是本项目早就跑通的调用：`_area_org()` 取控件在对话框内的坐标、`GetWidth()/GetHeight()` 取尺寸、
    `AiCmd.last_pos` 是面板左上角的屏幕坐标（r296 起每拍记）。任何一环拿不到就返回 None，
    调用方退回 C4D 默认位置（宁肯弹在鼠标上，也不要弹到屏外）。
    """
    AiCmd = _aicmd()                 # r342：宿主登记取值（见文件头），语义不变
    if AiCmd is None:
        return None
    dlg = AiCmd.dlg
    pos = AiCmd.last_pos
    if dlg is None or pos is None:
        return None
    try:
        cells = getattr(dlg, "slot_cells", None)
        chk = getattr(dlg, "free_chk", None)          # 「开启自由模式」那颗勾选框，就在提示词那一行
        if not cells or chk is None:
            return None
        c0 = _area_org(cells[0])
        cN = _area_org(cells[-1])
        rw = _area_org(chk)
        if c0 is None or cN is None or rw is None:
            return None
        col_cx = (c0[0] + cN[0] + cells[-1].GetWidth()) // 2      # 右栏水平中心
        row_cy = (rw[1] + chk.GetHeight() // 2 + cN[1] + cells[0].GetHeight() // 2) // 2
    except Exception as e:
        if len(_POPUP_LOGGED) < 2:
            _POPUP_LOGGED.append(1)
            dbg("弹窗取锚点 ERR %s: %s" % (type(e).__name__, e))
        return None
    x = pos[0] + col_cx - w // 2 + _POPUP_DXY[0]
    y = pos[1] + row_cy - h // 2 + _POPUP_DXY[1]
    if len(_POPUP_LOGGED) < 4:             # 本函数每次弹窗都走，只报前四次供核对
        _POPUP_LOGGED.append(1)
        dbg("弹窗 %dx%d @屏幕(%d,%d)｜面板(%d,%d) 锚点=右栏(%d,%d)"
            % (w, h, x, y, pos[0], pos[1], col_cx, row_cy))
    return x, y


_POPUP_HIST_DXY = (0, 0)     # r323 删除框锚点的微调（像素），要挪只改这一行
# r336 清空框的微调。基准是"整块历史列表正中"（`_popup_xy_hist_list` 算出来的那个点），
# 这个偏移是 09-30 他**把框拖到满意位置后截图**量出来的：框左上角在面板内 (955,170)，
# 而居中算出来是 (1042,348) → 差 (-87,-178)。要再挪只改这一行，别动公式。
_POPUP_HIST_LIST_DXY = (-87, -178)
# r336：设置窗的左上角，**相对面板**的偏移。09-30 他把设置窗拖到贴着面板右上角后截图说"按图2来"，
# 量出来是 (843, 15)。以前传的是 -3,-3（交给 C4D 的布局恢复），落点由不得我们。
_SETTINGS_XY = (843, 15)
_HIST_LOGGED = []


def _popup_xy_hist_row(w, h):
    """删除确认框的锚点 = **当前选中的那一行历史**（09-28 他定的：别跟其它提示框挤在同一处，
    "我选哪条就在哪条附近"）。水平取历史列表内容区的中心（扣掉右侧那条永久留白），
    竖直取选中行的中心；选中行被滚出可视区就夹到看得见的那一行。
    拿不到就退回右栏那个通用锚点（`_popup_xy`）—— 宁肯位置普通，也不要弹到屏外或弹在鼠标上。"""
    AiCmd = _aicmd()                 # r342：宿主登记取值（见文件头），语义不变
    if AiCmd is None:
        return _popup_xy(w, h)
    dlg = AiCmd.dlg
    pos = AiCmd.last_pos
    if dlg is None or pos is None:
        return _popup_xy(w, h)
    try:
        hc = getattr(dlg, "hist_col", None)
        if hc is None:
            return _popup_xy(w, h)
        org = _area_org(hc)
        if org is None:
            return _popup_xy(w, h)
        aw, ah = hc.GetWidth(), hc.GetHeight()
        hdr, row_h = _HOST[0]["HistColumnArea"].HDR, _HOST[0]["HistColumnArea"].ROW
        sel = int(getattr(dlg, "hist_sel", 0) or 0)
        scr = int(getattr(dlg, "hist_scroll", 0) or 0)
        vis = max(1, (ah - hdr) // row_h)
        vr = min(max(sel - scr, 0), vis - 1)              # 夹进看得见的那几行
        cx = org[0] + max(1, aw - hc.SB_W) // 2
        cy = org[1] + hdr + vr * row_h + row_h // 2
    except Exception as e:
        if len(_HIST_LOGGED) < 2:
            _HIST_LOGGED.append(1)
            dbg("删除框取历史行锚点 ERR %s: %s" % (type(e).__name__, e))
        return _popup_xy(w, h)
    x = pos[0] + cx - w // 2 + _POPUP_HIST_DXY[0]
    y = pos[1] + cy - h // 2 + _POPUP_HIST_DXY[1]
    if len(_HIST_LOGGED) < 4:
        _HIST_LOGGED.append(1)
        dbg("删除框 %dx%d @屏幕(%d,%d) 选中行=%d 偏移=%d 可视第%d行"
            % (w, h, x, y, sel, scr, vr))
    return x, y


def _popup_xy_hist_list(w, h):
    """**整张表**的动作（「清空历史」）的锚点 = 历史列表那一块的正中，不是某一行。
    09-30 他报的：清空框弹在右栏下面那两行（提示词 / 参考图）上，"不要在下面"。
    那个位置是 r298 给"提示类"弹窗定的，对整张历史表的操作来说视线该落在列表本身。
    与 `_popup_xy_hist_row` 的分工：删某一条 → 跟着那一行；清整张表 → 跟着整块列表。
    拿不到一律退回右栏通用锚点 —— 宁肯位置普通，也不要弹到屏外或弹在鼠标上。"""
    AiCmd = _aicmd()                 # r342：宿主登记取值（见文件头），语义不变
    if AiCmd is None:
        return _popup_xy(w, h)
    dlg = AiCmd.dlg
    pos = AiCmd.last_pos
    if dlg is None or pos is None:
        return _popup_xy(w, h)
    try:
        hc = getattr(dlg, "hist_col", None)
        if hc is None:
            return _popup_xy(w, h)
        org = _area_org(hc)
        if org is None:
            return _popup_xy(w, h)
        aw, ah = hc.GetWidth(), hc.GetHeight()
        cx = org[0] + max(1, aw - hc.SB_W) // 2          # 扣掉右侧那条永久留白
        cy = org[1] + ah // 2
    except Exception as e:
        if len(_HIST_LOGGED) < 6:
            _HIST_LOGGED.append(1)
            dbg("清空框取历史区锚点 ERR %s: %s" % (type(e).__name__, e))
        return _popup_xy(w, h)
    x = pos[0] + cx - w // 2 + _POPUP_HIST_LIST_DXY[0]
    y = pos[1] + cy - h // 2 + _POPUP_HIST_LIST_DXY[1]
    if len(_HIST_LOGGED) < 8:
        _HIST_LOGGED.append(1)
        dbg("清空框 %dx%d @屏幕(%d,%d) 历史区原点(%d,%d) 尺寸%dx%d"
            % (w, h, x, y, org[0], org[1], aw, ah))
    return x, y


def _open_modal(dlg, w, h, anchor=None):
    """模态弹窗统一走这里开，位置算法只留一份。
    `anchor=None` = 右栏那个通用锚点（r298 定）；`anchor="hist_row"` = 选中那行历史附近（删除框用）；
    `anchor="hist_list"` = 整块历史列表正中（r334，「清空历史」用——它管的是整张表不是某一行）。"""
    if anchor == "hist_row":
        pos = _popup_xy_hist_row(w, h)
    elif anchor == "hist_list":
        pos = _popup_xy_hist_list(w, h)
    else:
        pos = _popup_xy(w, h)
    if pos is None:
        dlg.Open(dlgtype=c4d.DLG_TYPE_MODAL, defaultw=w, defaulth=h)
    else:
        dlg.Open(dlgtype=c4d.DLG_TYPE_MODAL, xpos=pos[0], ypos=pos[1],
                 defaultw=w, defaulth=h)


class NameDialog(gui.GeDialog):
    """r218：改组名用的最小模态输入框（本 build 无内置文本 prompt）。"""
    _EDIT, _OK, _CANCEL, _GRP = 3201, 3202, 3203, 3200

    def __init__(self, title="输入", default=""):
        gui.GeDialog.__init__(self)
        self._title = title
        self._default = default
        self.result = None

    def CreateLayout(self):
        self.SetTitle(self._title)
        self.GroupBegin(self._GRP, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        self.GroupBorderSpace(8, 8, 8, 8)
        self.AddEditText(self._EDIT, c4d.BFH_SCALEFIT, 220, 0)
        self.SetString(self._EDIT, self._default or "")
        self.GroupBegin(3210, c4d.BFH_RIGHT, 2)
        self.AddButton(self._OK, c4d.BFH_LEFT, 64, 0, "确定")
        self.AddButton(self._CANCEL, c4d.BFH_LEFT, 64, 0, "取消")
        self.GroupEnd()
        self.GroupEnd()
        return True

    def InitValues(self):
        # r282 删掉这里的 `self.SetFocus(True)`：**本 build 的 `GeDialog` 根本没有 `SetFocus`**
        # （设置窗同类调用三次实测抛 `AttributeError: 'SettingsDialog' object has no attribute 'SetFocus'`，
        # 20:20 / 23:18 / 09-23 09:22 各一条）。它一直被 `except` 吞掉，也就是说这句**从来没生效过**，
        # 编辑框能打字纯粹因为它恰好是窗口第一个控件、默认就在焦点上。`GeUserArea` 才有 `SetFocus`。
        return True

    def Command(self, id, msg):
        if id == self._OK:
            self.result = self.GetString(self._EDIT)
            self.Close()
            return True
        if id == self._CANCEL:
            self.result = None
            self.Close()
            return True
        return True

    @staticmethod
    def ask(parent, title, default=""):
        d = NameDialog(title, default)
        _open_modal(d, 260, 90)
        return d.result


class DeleteDialog(gui.GeDialog):
    """r233：删除确认框。`gui.QuestionDialog` 只有是/否两档，而"删文件"和"只删记录"
    两种结果都要保留，就没有位置给"取消"了 —— 点错只能眼看着记录没了。
    所以自建三态模态框，复用 NameDialog 那套已验证的模态写法（原生控件，非自绘）。
    三钮：连图片删 / 只删记录 / 取消。
    result：1=连文件送回收站 / 0=仅移除记录 / None=取消（含直接关窗）。"""
    _GRP = 3220
    _GRP_T1, _TXT_A = 3221, 3222   # 两行文字各套一个 group——同组内两行左边界必然相同，
    _GRP_T2, _TXT_B = 3228, 3223   # 要"第一行比第二行再多缩一个字距"只能拆开
    _GRP_BTN = 3224
    _BTN_FILE, _BTN_REC, _BTN_NO = 3225, 3226, 3227
    _BTN_PAD = 3229                # 按钮行第 1 列的空拉伸占位（见 CreateLayout 注释）

    def __init__(self, q):
        gui.GeDialog.__init__(self)
        self._q = q
        self.result = None

    def CreateLayout(self):
        """r238 定稿：常规对话框版式（文字左对齐 + 按钮贴右），不整块居中——
        居中会让两行字各找各的中心、右边缘参差。
        一个"字距"按 CJK 字宽约 13px 折算。r239：第二行 3 字距、第一行再多 1 字距、按钮往下 2 字距。
        r240：领导看实图说两行再往左 1.5 字距 → 第二行 19、第一行 32；r241：文字到按钮 2 字距→1.5 字距(20)。
        按钮改成靠空列顶到右边（`BFH_RIGHT` 在 group 上不生效）。"""
        self.SetTitle("删除")
        self.GroupBegin(self._GRP, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # 左右内边距交给各子 group 自己控，外层只留上下——否则缩进会被叠加一份
        self.GroupBorderSpace(0, 12, 0, 10)
        self.GroupBegin(self._GRP_T1, c4d.BFH_LEFT, 1)
        self.GroupBorderSpace(32, 0, 0, 2)
        self.AddStaticText(self._TXT_A, c4d.BFH_LEFT, 0, 0, self._q, 0)
        self.GroupEnd()
        self.GroupBegin(self._GRP_T2, c4d.BFH_LEFT, 1)
        self.GroupBorderSpace(19, 0, 0, 0)
        self.AddStaticText(self._TXT_B, c4d.BFH_LEFT, 0, 0,
                           "「连图片删」会送进回收站，可还原。", 0)
        self.GroupEnd()
        # r240：按钮贴右**不能靠 `BFH_RIGHT`**——加在 group 上本 build 不生效
        # （r239 截图实证：三钮仍从组左边缘排起，右边空约 80px；NameDialog 那个两钮组同理）。
        # 改用"第 1 列放一个空的 BFH_SCALEFIT 静态文字吃掉余宽"把三钮顶到右边，
        # 这样不管原生列间距是多少，三钮都恰好贴到右内边距。
        self.GroupBegin(self._GRP_BTN, c4d.BFH_SCALEFIT, 4, 1)
        # 上 20 = 按钮离上面文字 1.5 个字距（r241，原 26=2 字距）；右 12 = 离窗口右边的气口
        self.GroupBorderSpace(0, 20, 12, 0)
        self.AddStaticText(self._BTN_PAD, c4d.BFH_SCALEFIT, 0, 0, "", 0)
        self.AddButton(self._BTN_FILE, c4d.BFH_LEFT, 84, 0, "连图片删")
        self.AddButton(self._BTN_REC, c4d.BFH_LEFT, 84, 0, "只删记录")
        self.AddButton(self._BTN_NO, c4d.BFH_LEFT, 84, 0, "取消")
        self.GroupEnd()
        self.GroupEnd()
        return True

    def Command(self, id, msg):
        if id == self._BTN_FILE:
            self.result = 1
        elif id == self._BTN_REC:
            self.result = 0
        elif id == self._BTN_NO:
            self.result = None
        else:
            return True
        self.Close()
        return True

    @staticmethod
    def ask(q):
        d = DeleteDialog(q)
        # 300 = 按钮行 3×84 + 原生列间距 + 右边 12 气口，窗口刚好抱住内容
        # 96→124：r239 按钮往下挪；r241 文字到按钮收到 1.5 字距(20px)，高度跟着收到 118
        _open_modal(d, 300, 118, anchor="hist_row")   # r323：删除框跟着选中的那行走
        return d.result


class ConfirmDialog(gui.GeDialog):
    """r279：是/否确认框。走自建而不用 `gui.QuestionDialog` ——
    ⚠ 别再拿"本 build 没有 QuestionDialog"当**实锤**引用：r278 那行 `QuestionDialog=False` 是**导入期** `hasattr` 打的，同一个探测在 r282 三次跑出 `False/False/True`（懒加载，判不了）。真正的理由有两条，都成立：① r218 以来三处调用一次都没弹出来过；② 它只有是/否两档，而删除要"连图片删 / 只删记录 / 取消"三档。详见 `docs/c4d-api-reality.md` 缺失表的 ⚠ 行。
    （r279 之前那三处调用一直全被 `except` 静默吞掉 —— 顺带把 docs 里"QuestionDialog 已验证可用"那句错账清了。）
    做法照 `DeleteDialog`/`NameDialog` 那套已验证的模态写法（原生控件，非自绘）。
    返回 True=是；**False=否或直接关窗**（默认拒绝，符合"确认框必须留反悔出口"）。
    长文本自己折行（原生静态文字不会自动折，一行拉太长会被窗口裁掉）。
    r282 加 `yes_only`：只有一颗「确定」的**通知模式**（`MainDialog._alert` 用）。
    领导否掉了 `gui.MessageDialog`——它弹出来是 C4D 系统那种浅色框（标题"Cinema 4D"、自带焦点框的「确定」），
    跟咱们自建的删除框/确认框是两套样子，统一成一套才对。"""

    # r280 重排：r279 那版是 3231+i / 3240+i，`MAX_LINES` 从 7 提到 10 之后
    # **第 10 行的 group 编号 3240 正好等于第一行文字的编号**，按钮 3247/3248/3249 也被文字盖到，
    # 当时还跟另一个已删除的档位框（`ZoomMenuDialog` 3240~3251）撞。这就是本文件红线说的
    # "同对话框内 group ID 与控件 ID 同值 → 权重加载与命令路由错乱"。
    # 教训：**改了 `MAX_LINES` 这类"展开成号段"的常量，必须重跑一遍号段重叠检查**——
    # 我 r279 那次唯一性检查是按 7 行算的，通过不代表改完还通过。现在整块搬到 3260 起、每族各留 10 个号：
    _GRP = 3260
    _GRP_T0 = 3261        # 每行文字的 group：3261~3270
    _TXT_A = 3271         # 每行文字的控件：3271~3280
    _GRP_BTN, _BTN_PAD, _BTN_YES, _BTN_NO = 3281, 3282, 3283, 3284
    MAX_LINES = 10
    # r302 收到 300（领导"左右宽度小一点"）→ r303 回放到 **340**：300 那版把句号挤到了单独一行。
    # **实测汉字宽 ≈15px，不是老注释里写的 13px**：300 的窗口扣掉左右各 10 的边距只剩 280 可用，
    # 而他截图里那一行只有 19 个字（19x15=285）就已经放不下 → 原生静态文字自己折了行。
    # 20 个字要 300px，加边距取 340（留 20px 余量）。
    # **宽度 W 与折行字数 WRAP 必须一起改**：折行按字数算，只改窗口不改字数就会像这样被折第二行。
    W = 340
    # 折行按**像素预算**算，不再按字数硬切：`GroupBorderSpace(10,8,10,0)` 左右各吃 10，
    # 再留 20 余量 → 一行可用 300px。
    _LINE_PX = 300
    _PX_CJK = 15                      # 实测值：可用 280px 装 19 个汉字就溢出 → 约 15px/字
    _PX_HALF = 7                      # 半角/ASCII 沿用旧口径（没单独量过，够准）
    _TAIL = "。，、；：？！）】」》%…～"  # 收尾标点不能放行首

    @classmethod
    def _px(cls, t):
        return sum(cls._PX_CJK if ord(c) > 0x2E7F else cls._PX_HALF for c in t)

    @classmethod
    def _wrap(cls, para):
        """把一段文字折成若干行：按像素预算打包，**不拆英文词/路径、不把句号甩到行首**。
        r303 之前是 `para[:WRAP]` 硬切，实测两头都出问题：长报错被切成"…生成不 / 了。"，
        `config.json` 从中间劈成"c / onfig.json"（领导 14:52 那张截图就是前者）。"""
        out, cur, used = [], "", 0
        for tok in re.findall(r"[A-Za-z0-9_.:/\-]+|\s|.", para):
            if tok in cls._TAIL and cur:
                cur += tok                       # 标点跟着前一个字符走，允许这一行小幅溢出
                continue
            w = cls._px(tok)
            if cur and used + w > cls._LINE_PX:
                out.append(cur.rstrip())
                cur, used = "", 0
            cur += tok
            used += w
        if cur.strip():
            out.append(cur.rstrip())
        return out or [""]

    def __init__(self, q, yes_only=False):
        gui.GeDialog.__init__(self)
        self.result = False
        self._yes_only = bool(yes_only)
        lines = []
        for para in str(q or "").split("\n"):
            para = para.strip()
            if not para:
                continue
            lines.extend(self._wrap(para))
        self._lines = lines[:self.MAX_LINES] or [""]

    def CreateLayout(self):
        self.SetTitle("提示" if self._yes_only else "确认")
        self.GroupBegin(self._GRP, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        self.GroupBorderSpace(10, 8, 10, 0)
        for i, line in enumerate(self._lines):
            # 每行单独套一个 group——同组内多个 SCALEFIT 行会互相挤，拆开才各占一行
            self.GroupBegin(self._GRP_T0 + i, c4d.BFH_SCALEFIT, 1)
            self.AddStaticText(self._TXT_A + i, c4d.BFH_LEFT | c4d.BFV_TOP, 0, 0, line, 0)
            self.GroupEnd()
        # 按钮贴右：照 r240 那套——第 1 列塞一根空拉伸占位（group 上写 BFH_RIGHT 不生效）
        self.GroupBegin(self._GRP_BTN, c4d.BFH_SCALEFIT, 2 if self._yes_only else 3)
        self.GroupBorderSpace(0, 14, 12, 8)
        self.AddStaticText(self._BTN_PAD, c4d.BFH_SCALEFIT, 0, 0, "", 0)
        if self._yes_only:
            self.AddButton(self._BTN_YES, c4d.BFH_LEFT, 76, 0, "确定")
        else:
            self.AddButton(self._BTN_YES, c4d.BFH_LEFT, 76, 0, "是")
            self.AddButton(self._BTN_NO, c4d.BFH_LEFT, 76, 0, "否")
        self.GroupEnd()
        self.GroupEnd()
        return True

    def Command(self, id, msg):
        if id == self._BTN_YES:
            self.result = True
            self.Close()
        elif id == self._BTN_NO:
            self.result = False
            self.Close()
        return True

    @staticmethod
    def ask(q, yes_only=False, anchor=None):
        d = ConfirmDialog(q, yes_only)
        # 高 = 上下 padding + 每行 16 + 按钮行(14 上间距 + 22 钮)；行数是折出来的，只能现算
        h = 8 + 16 * len(d._lines) + 14 + 22 + 8
        _open_modal(d, d.W, h, anchor=anchor)      # r334：位置由调用方按"这事关于哪一块"选
        return d.result


__all__ = [
    "_POPUP_DXY", "_POPUP_HIST_DXY", "_POPUP_HIST_LIST_DXY", "_SETTINGS_XY",
    "_popup_xy", "_popup_xy_hist_row", "_popup_xy_hist_list", "_open_modal",
    "_bind_host", "NameDialog", "DeleteDialog", "ConfirmDialog",
]
