# -*- coding: utf-8 -*-
"""AI 生图工作台 · C4D Python 插件（Py3，2021+）
r14 布局对标白无常：左历史缩略图列 + 中间大对比画布（分界滑杆）+ 右滚动参数列。
所有失败上状态栏，不弹系统窗、不指望控制台。"""
import os
import re
import sys
import time
import json
import shutil
import threading
import queue
import traceback

import c4d
from c4d import plugins, gui, bitmaps

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
if PLUGIN_DIR not in sys.path:
    sys.path.insert(0, PLUGIN_DIR)

import api
import clip
import guihelp
import preview as preview_mod

import uiutil
from uiutil import *

# r341 拆分第 1 刀：原第 27~508 行的工具层（dbg/全部 ID 与主题色/绘制原语/纯函数/SizedArea）
# 整块搬进 uiutil.py，逻辑一个字符没改；上面 `from uiutil import *` 按 uiutil.__all__ 把名字
# 原样拿回本命名空间，下文 6200 行不用动。
# LOG_PATH 必须按**本文件**的 PLUGIN_DIR 重算再回写 uiutil：离线测试在临时目录 exec 本文件
# （__file__ 指向临时目录），不回写的话 dbg 会写进**项目根** debug.log——「最后一条
# === import rNN ===」这条版本取证信号就被测试跑出来的假行污染。
LOG_PATH = os.path.join(PLUGIN_DIR, "debug.log")
uiutil.LOG_PATH = LOG_PATH

import dialogs
from dialogs import *

# r342 拆分第 2 刀：原第 1863~2241 行的弹窗层（NameDialog/DeleteDialog/ConfirmDialog +
# _popup_xy 定位函数族与偏移常量）整块搬进 dialogs.py，上面 `from dialogs import *` 按
# dialogs.__all__ 把名字原样拿回本命名空间，下文不用动。唯一的适配：dialogs 不能反向
# import 本文件（.pyp 不能按名 import、且是循环引用），它要读的 `AiCmd`/`HistColumnArea`
# 靠这句把本命名空间登记过去，它那边现取（globals() 在 C4D exec 与离线测试 exec 下都成立）。
dialogs._bind_host(globals())

import areas_simple
from areas_simple import *

# r343 拆分第 3 刀：9 个自绘小控件（SlotCell 参考槽 / FreeChkArea 自由模式勾选框 /
# BalanceLabelArea 余额标签 / HistLabelArea 历史标题栏 / IconBtnArea 图标按钮 /
# SetBtnArea 设置按钮 / ToolBarFiller 工具条填充 / HSplitLine 分割线 / ZoomLabelArea
# 缩放百分比标签）整块搬进 areas_simple.py，上面 `from areas_simple import *` 按
# areas_simple.__all__ 把名字原样拿回本命名空间，下文不用动。与 dialogs 不同：
# 这批控件全是依赖注入（owner 由本文件递进去），不反向读本命名空间，**不需要** _bind_host。

import hist_area
from hist_area import *

# r344 拆分第 4 刀：HistColumnArea（历史列表自绘区）与 _DEL_CHANS 整块搬进 hist_area.py，
# 上面 `from hist_area import *` 按 hist_area.__all__ 把类名原样拿回本命名空间，下文不用动。
# 与 areas_simple 同理不需要 _bind_host：它对主对话框的调用全走实例属性 self.owner.xxx。
# 注意 dialogs._bind_host(globals()) 登记的是本命名空间的**活字典**，HistColumnArea 这里
# 后进来，dialogs 那边弹窗定位现取照样拿得到。

dbg("=== import r353 ===")
# r278 加的探针。**它后来把 r279 那个结论推翻了**：全 `debug.log` 这一句共采样 56 次 =
# 11 次 False + 45 次 True，而分界线正好落在版本上 —— **r304 及以前恒 False、r305 起恒 True**
# （同一行代码、同一个 build）。所以这句探测**不能当"某 API 存不存在"的证据**，
# 它只反映"这一刻 `gui` 的懒加载属性露出来没有"。r279 当年据此写死的
# "QuestionDialog 不存在、r218 以来三处调用一直在抛 AttributeError"是**误判**，
# 已在 `docs/c4d-api-reality.md` 更正。
# 现役仍然一律走自建 `ConfirmDialog`，但理由换成两条硬的：① 系统框只有是/否两档，
# 而删除框要"连图片删 / 只删记录 / 取消"三档；② 它不吃我们传的坐标（弹窗位置见
# `ui-layout.md`）。r282 那次从 `MessageDialog` 换回自建框也是同一原因（浅灰框两套样子）。
# 这行探测留着：换 C4D 版本时一眼看出差异。
try:
    dbg("弹窗 API: MessageDialog=%s QuestionDialog=%s"
        % (hasattr(gui, "MessageDialog"), hasattr(gui, "QuestionDialog")))
except Exception as e:
    dbg("弹窗 API 探测 ERR %s" % e)








# r323 留的空表是取证用的；**r324 已实测到值并填上**（见下面那行的凭据）。
# 填值之后状态栏那句提示会自动变成"按 Esc 或再双击这一格"，不用改文案代码。
# 教训在 r257：当年把 61861 当成"另一个 Delete 值"收进 `_DEL_CHANS`，结果按 F6 会弹删除框，
# 查日志才发现 61861 是 F6（功能键从 61856=F1 连排）。
# 取证办法：`_on_key()` 会把键盘事件的 `ch/val` 打进日志（也认哪个区收到了），
# 实测到值就把它填进这个元组，状态栏那句提示会**自动**跟着变成"按 Esc 退出查看"。
_ESC_CHANS = (61723,)   # 0xF13B。r324 实测值（09-28 18:22，`debug.log`）：只按 Esc 打了 20 条，
                        # 全部 `ch=61723 val=1`，同一次会话里没出现过第二个值；三个区（canvas/hist/slot0）
                        # 都收到 —— 谁拿到焦点谁收，所以三处都转给了 `_on_key`。val=1 = 按下。
_KEY_LOGGED = []


# r344 拆分第 4 刀：HistColumnArea（原第 101~1196 行）与 _DEL_CHANS（原第 81~87 行）
# 整块搬进 hist_area.py；上面 `from hist_area import *` 把类名原样拿回本命名空间，下文不用动。
# 它要用的 c4d/gui/bitmaps/api/os/traceback/PLUGIN_DIR 都由 hist_area.py 自己 import/自算，
# 与主对话框的双向调用走实例属性 self.owner.xxx（运行期现取），不需要 _bind_host 登记。




def _ratio_label(v):
    """比例显示标签：值 'auto' → '自适应'（领导 2026-09-15 定），其余原样。
    仅用于下拉显示/状态文案；发送与历史仍存原始值 'auto'（按 index 反查，不受标签影响）。"""
    return "自适应" if v == "auto" else (v or "")


class MainDialog(gui.GeDialog):
    def __init__(self):
        gui.GeDialog.__init__(self)
        # r326（体检报告 S2）：`load_config` 现在分得清"读到了"和"没读到"。以前读失败等于
        # 全默认值，于是 Key / 中转站地址 / 数据目录一次性没了，而**下一次拖列线就把这份空的写回盘**
        # —— 真配置就此救不回来。现在读失败会置 `cfg_err`，所有自动落盘一律拒绝（见 `_save_cfg`）。
        self.cfg, self.cfg_err = api.load_config(PLUGIN_DIR)
        if self.cfg_err:
            dbg("CONFIG 读不出来 -> 本次只读，绝不自动写回盘：%s" % self.cfg_err)
        # 本次会话**主动改过**的配置键。写盘时先重读盘上那份，只覆盖这些键，
        # 其余以盘上为准 —— 治"self.cfg 是 __init__ 的一次性快照，运行期手动改 config 会被抹"。
        self._cfg_dirty = set()
        # 历史落盘失败标记（体检报告·结构性 2）：一旦写失败，内存就是唯一正确的历史，
        # 此后禁止 `_load_history_ui` 用盘上那份（可能已被写坏/写半）覆盖内存。
        self._hist_bad = False
        self.ref_paths = [None] * 6
        self.ref_bmps = [None] * 6
        self.ref_sel = 0
        # r327：参考图「删除 / 清空」的撤销栈（领导问"删了能撤回吗"）。
        # 只存**本进程内存**：元素是 [(槽号, 路径, 位图), ...]，一次删除压一组。
        # 不写盘、不跨重启 —— 盘上的文件本来就没动（`_reclaim_paste` 送的是回收站，能救），
        # 这里要撤的只是"屏幕上那格没了"。
        self._ref_undo = []
        self.history = []
        self.hist_bmps = {}
        # r327：`hist_bmps` 存的现在是**降过尺寸的缩略图**（16px），所以"分辨率"那一列要的
        # 真实像素得另记一份 —— 键同样是文件路径：`path → (w, h)`。
        self.hist_dims = {}
        self.hist_sel = -1
        self.hist_child = 0
        self.hist_kind = "item"
        # r307：历史列表滚动偏移（单位=**行**不是像素）。放在对话框而非自绘区上：
        # 偏移每次由 `_scroll()` 现算并夹取，C4D 重建区域实例也不会丢。
        self.hist_scroll = 0
        self.current_entry = None
        self.bmp_result = None
        self.bmp_sent = None
        self.mode = 0
        self.hist_bins = None
        self.split = 0.5
        self.zoom, self.off_x, self.off_y = None, 0.0, 0.0   # r209：None=自适应（整图铺满）起步
        self._zoom_b = None   # r259：A/B 尺寸匹配用的"B 基准"，换图/开面板都要清
        self._dbl_state = "fit"                              # r209：双击 100%↔自适应 的当前态
        # r86：删 nav_zoom——slider/滚轮/菜单统一控制 self.zoom（缩略图+主画布同步缩放）
        self.q = queue.Queue()
        self.busy = False
        self._gen_t0 = None  # r183：生成起始时刻，状态栏动态计时用
        self._peek = None    # r322：双击参考图槽看大图时的快照（None = 没在看）
        self.settings_dlg = None
        self.slot_cells = [SlotCell(self, i) for i in range(6)]  # r101：6 个独立可点槽
        # r264：自由模式（不画槽位角标 + 内置提示词全部不发）。必须在 slot_cells 之后、
        # 任何一次 DrawMsg 之前存在——绘制路径只读这个属性，不去调 GetCheckBox。
        self.free_mode = bool(self.cfg.get("free_mode", False))
        # r264：勾选框是自绘区，实例必须挂成属性（临时对象被 GC → 控件消失，本文件红线）
        self.free_chk = FreeChkArea(self)
        self.hist_col = HistColumnArea(self)
        self.hist_label = HistLabelArea(self)  # r124：「历史」加粗亮字标签（r219：右侧兼画"清空历史"）
        # r261：账单文字改自绘（原生静态文字上不了绿色）。实例必须挂成属性，临时对象被 GC 控件就没了。
        self.balance_lbl = BalanceLabelArea(self)
        # r125：历史列头 4 条竖分隔的位置（占列表宽的比例），拖竖线时改这里
        # r257：**拖出来的宽度写进 config.json 记住**（领导："初始宽度按我现在调的来"）。
        # 以前每次重开都回自动布局，同一根线要反复拖。存的是比例不是像素（窗口会缩放）。
        self.hist_col_auto = bool(self.cfg.get("hist_col_auto", False))
        _sv = self.cfg.get("hist_colw")
        # r305：默认值换成领导 09-24 亲手拖好的那四个分数（"按我现在拖动好的当初始"），
        # 并且**默认就是手动模式**——自动按内容分配从此只在配置里把 hist_col_auto 改回 true 时才生效。
        # r326（体检报告 B6）：读盘时先过一遍 `_norm_colw`（夹进 [0.02,0.98] + 强制递增），
        # 以前只验"长度是 4、能转 float"，非递增的存值要靠绘制里那句 `max(prev+8, x)` 硬顶。
        _cw, _cw_fixed = _norm_colw(_sv)
        self.hist_colw = _cw
        if _cw_fixed:
            dbg("hist colw 配置不合法已修正 %r -> %s" % (_sv, str(_cw)))
        # r87：删 self.tri_zoom（倒三角按钮去掉，缩放行只剩 ZoomLabelArea + slider）
        self.center_area = preview_mod.PreviewArea(self)
        self.toolbar_filler = ToolBarFiller()
        # r96：删 self.vsplit（左右栏目间垂直 splitter 线去掉，实例不再使用）
        self.hsplit = HSplitLine()
        self.nav_panel = preview_mod.NavPanelArea(self)
        # r94：删 self.nav_hline（导航器块改用 BORDER_GROUP_IN 包围框，框底边即分隔线，实例不再使用）
        # r98：删 self.hist_bottom_hline（历史块改用包围框，框底边即分隔线）；
        # 新增底部装饰线 + 占位块控制框间距。
        self.bottom_line2 = HSplitLine()  # r100：改为贯穿整个对话框底部的全宽线
        # r106：删 self.sp_f1f2 / self.sp_f2f3——三框改网格组行，框间用原生可拖分隔条，占位块不再需要
        # r86：两个缩放百分比标签（自绘居中，替代 AddEditText）
        self.zoom_label_top = ZoomLabelArea(self)     # 缩放行（原 ID_ZOOMTXT）
        self.zoom_label_bottom = ZoomLabelArea(self)  # 左下角（原 ID_ZOOMPC）
        # r271：两个倒三角按领导要求下架（"还是去掉两个倒三角吧 好丑"）。
        # r280：那批死代码（`TriBtnArea` 类、`ZoomMenuDialog`、`_zoom_menu`/`_apply_zoom_choice`、
        # 两个 ID 常量、`clip.cursor_pos()`）**已彻底删除**——领导："死代码删干净"。
        # 别以为功能被否了：r270 日志证明档位框确实能弹（`zoom menu -> '适合屏幕' zoom=None`），
        # 要重做得从 PROGRESS r269~r270 那两段重新写，别在注释里找类名。
        # r66：恢复 SetBtnArea 设置图标按钮（保留原图标）。on_click 调 _on_settings_click
        # → _open_settings(pluginid=ID_CMD)——r65 验证 ID_CMD 路径 OK（AddButton 走 _command
        # 也调 _open_settings 同条路径）。同时 _command 保留 ID_TAB_SET 分支作双保险。
        self.btn_set = SetBtnArea(
            self,
            bmp_path=os.path.join(PLUGIN_DIR, "resources", "设置.tif"),
            on_click=self._on_settings_click,
            tip="设置：中转站地址与 Key",
        )
        # r68 删：self.nav_border = NavPanelBorderArea() —— 实测 DrawMsg 只有 316x4
        # （attach 在 NavPanel 内部最后一项 → 只占底部 4px），画不出包住整个 NavPanel 的 4 周框。
        # C4D 中 GeUserArea 无法"包住"其他控件，只能回到 native group 边框（见 CreateLayout）。
        pass
        _res = os.path.join(PLUGIN_DIR, "resources")
        has_img = lambda: self.bmp_result is not None
        self.btn_split = IconBtnArea(
            self, os.path.join(_res, "compare.tif"),
            on_click=self._click_split,
            selected_fn=lambda: False,  # compare 不需要选中态高亮
            enabled_fn=has_img,
            tip="滑动对比：左右拖动灰线比较白膜与AI出图")
        self.btn_a = IconBtnArea(
            self, os.path.join(_res, "a.tif"),
            on_click=self._click_a,
            selected_fn=lambda: self.mode == 2,
            enabled_fn=has_img,
            tip="A：查看白膜（发送的参考图）")
        self.btn_b = IconBtnArea(
            self, os.path.join(_res, "b.tif"),
            on_click=self._click_b,
            selected_fn=lambda: self.mode == 1,
            enabled_fn=has_img,
            tip="B：查看AI出图（生成结果）")
        self.btn_swap = IconBtnArea(
            self, os.path.join(_res, "swap.tif"),
            on_click=self._click_swap,
            selected_fn=lambda: False,
            enabled_fn=has_img,
            tip="互换 A/B（白膜与AI出图对调）")

    # ---------- 工具 ----------
    def status(self, t):
        try:
            self.SetString(ID_STATUS, t)
        except Exception as e:
            # r326：`status()` 自己以前是 `except: pass`（体检报告·结构性 6）——
            # "屏幕上没反馈"和"日志里没有"是同一个根因，所以这里必须留一行。
            dbg("status 写不上(%s) %s: %s" % (str(t)[:40], type(e).__name__, e))

    def _mark_cfg(self, *keys):
        """声明"这几个配置键是本次会话主动改的"，`_save_cfg` 才会把它们写回去。"""
        self._cfg_dirty.update(keys)

    def _save_cfg(self, why, force=False):
        """`config.json` 落盘的**唯一**出口（r326，体检报告 S2）。三道闸：
        ① 本进程没能读懂盘上那份 → **拒绝自动写**。这时内存里是默认值，写回去就是把
          `api_key`/中转站地址/数据目录一次性抹掉，而且下一次拖列线就会真的落盘。
        ② 写之前**重读**盘上那份，以它为底、只盖本次改过的键 → 运行期在盘上手动加/改的键
          不再被这份常驻快照抹掉（`self.cfg` 是 `__init__` 时读的，单例活到退出）。
          重读也读不动 → 同样拒绝（宁可记不住宽度，也不能盖坏配置）。
        ③ 任何失败只记日志 + 返回 False，调用方按"没记住"处理，不许说成"出错"。
        `force=True` 只有一个来源：用户在设置窗里**当面重新填过并点了保存**。那条路会先把
        读不动的那份改名留底（`config.json.broken-时间戳`），所以真配置不会凭空消失。"""
        if self.cfg_err and not force:
            dbg("save_config 拒绝(%s)：%s" % (why, self.cfg_err))
            return False
        base = {}
        if not force:
            disk, derr = api.load_config(PLUGIN_DIR)
            if derr:
                dbg("save_config 拒绝(%s)：写前重读失败 %s" % (why, derr))
                return False
            base = disk
        out = dict(base)
        for k in self._cfg_dirty:
            if k in self.cfg:
                out[k] = self.cfg[k]
        try:
            api.save_config(PLUGIN_DIR, out)
        except Exception as e:
            dbg("save_config 失败(%s) %s: %s" % (why, type(e).__name__, e))
            return False
        self.cfg = out
        return True

    def _save_hist(self, why):
        """历史落盘的唯一出口（r326，体检报告·结构性 2）。
        以前 6 个写盘点各写一份 `try: save except: 打个日志`，写失败只在日志里，
        紧接着的 `_load_history_ui()` 就把内存那份（含刚出的图）回退成盘上的旧表 ——
        现象是"刚出的图从列表消失、盘上文件成了孤儿"。现在：写失败就置标记，
        本进程此后**禁止**从盘回读覆盖内存，直到某一次写成功才解除。"""
        try:
            api.save_history(self._data_root(), self.history)
        except Exception as e:
            self._hist_bad = True
            dbg("save_history 失败(%s) %s: %s -> 本会话不再从盘回读历史"
                % (why, type(e).__name__, e))
            return False
        if self._hist_bad:
            dbg("save_history(%s) 写通了，解除写失败标记" % why)
        self._hist_bad = False
        return True

    def _alert(self, text):
        """r278：状态栏那行字太小、位置又偏，领导"点了生成没提示"就是这么漏过去的——
        该让用户看见的话要用弹窗。
        r279 取证：本 build **有 `gui.MessageDialog`、没有 `gui.QuestionDialog`**
        （建插件时那行 `弹窗 API: MessageDialog=True QuestionDialog=False`）。r279~r281 用它，
        但领导 09-23 否掉了：弹出来是 C4D 系统那种浅色框（标题写"Cinema 4D"、按钮自带焦点框），
        跟咱们自建的删除框两套样子 → **改走 `ConfirmDialog.ask(yes_only=True)`**，只一颗「确定」。
        抛了也只记日志——**提示框绝不能把主流程带崩**，
        调用前那句 `self.status()` 已经把同样的话写在状态栏里了。"""
        try:
            ConfirmDialog.ask(text, yes_only=True)
            dbg("alert 走 ConfirmDialog(yes_only)")
        except Exception as e:
            dbg("alert ConfirmDialog ERR %s: %s -> 只剩状态栏" % (type(e).__name__, e))

    def _balance_text(self, info, tries=0):
        """账单显示口径**集中在这一个函数**。r250 改定、r261 统一加全角冒号（领导：「余额」后面要有冒号）：
          上限 ≥1e6        → "余额：不限额"（中转站的哨兵写法）
          上限+已用都有    → "余额：$x.xx"   ← 正常情况，实测 43.20-33.50=9.70
          只拿到已用 / 只拿到上限 → 前 4 次返回 None（宁可不更新，也别把"已用"当成"余额"闪一下），
                            第 5 次起才退回 "已用：$x.xx" / "余额：未知"，避免永远卡在"拉取中"
          什么都没拿到     → "余额：未知"
        领导反馈"第一次开显示已用、重开才显示余额"就是旧版第二档没做退避造成的。
        **r282 补的就是第四档的反面**：09-23 09:21:42 那次 usage 端点 TLS 握手超时
        （日志 `used_cents=None hard=43.94351 err=['usage URLError …handshake operation timed out']`），
        即**上限拿到了、已用没拿到**，旧代码直接 return "余额：未知" —— 而返回非 None 就等于
        **放弃了那 4 次重试**，一次网络抖动就把余额永久显示成"未知"，直到你重开面板。
        现在这种"缺一条"跟"缺另一条"走同一套退避。
        """
        used = info.get("used_cents")
        hard = info.get("hard_limit_usd")
        used_usd = None if used is None else used / 100.0
        if hard is not None and hard >= 1e6:
            return "余额：不限额"
        if hard is not None and used_usd is not None:
            return "余额：$%.2f" % (hard - used_usd)
        if used_usd is None:
            return None if tries < 4 else "余额：未知"
        return None if tries < 4 else "已用：$%.2f" % used_usd

    def _bal_schedule_late(self, why):
        """r321：出图结束后**再补拉两次**账单。凭据（`debug.log` 09-28）：
        16:59:11 `kind=done` → 16:59:12 拉到 `used_cents=3421.3622`，**跟出图前一个数**；
        17:13:07 再拉才变 3451.3622。站点的用量账本滞后几十秒到一两分钟，
        只拉一次必然还是旧数 —— 就是领导报的"出图了余额怎么不跟着变"。"""
        _n = time.time()
        self._bal_late = [_n + 45.0, _n + 120.0]
        dbg("balance 安排补拉(%s) +45s / +120s" % why)

    def _refresh_balance(self):
        """后台线程拉账单，只把结果写进 self._bal_txt；SetString 留给 Timer（主线程）做
        ——C4D 控件调用不能跨线程，沿用本文件既有的线程纪律。"""
        if getattr(self, "_bal_busy", False):
            return
        self._bal_busy = True
        base = (self.cfg.get("base_url") or "").strip()
        key = (self.cfg.get("api_key") or "").strip()
        # 记下用的是哪套地址+Key，Timer 靠它判断"设置里改过了"要重拉
        self._bal_sig = (base, key)
        if not base or not key:
            self._bal_busy = False
            self._bal_txt = "余额：—"   # r282 补全角冒号（r261 统一文案时漏了这一支）
            return
        tries = getattr(self, "_bal_tries", 0)

        def _work():
            try:
                info = api.fetch_billing(base, key)
                txt = self._balance_text(info, tries)
                if txt is None:
                    # 两个端点只要有一个没回来就重试（r282：以前注释只写"上限没回来"，
                    # 实际"已用没回来"也会走到这里，措辞对齐，免得下次又误判成只缺一种）
                    self._bal_tries = tries + 1
                    self._bal_retry = time.time()
                    dbg("balance 数据不全，稍后重试(第%d次) used=%s hard=%s err=%s"
                        % (tries + 1, info.get("used_cents"),
                           info.get("hard_limit_usd"), info.get("err")))
                else:
                    self._bal_txt = txt
                    self._bal_tries = 0
                    self._bal_retry = 0.0
                    dbg("balance ok used_cents=%s hard=%s err=%s"
                        % (info.get("used_cents"), info.get("hard_limit_usd"),
                           info.get("err")))
            except Exception as e:
                # r282：整条都挂了也只算"这一次没拿到"。头 4 次**保留上一次的显示**、只安排重试，
                # 别一次抖动就把工具条写成"未知"（跟 `_balance_text` 的退避同一条道理）；
                # 顺手把 r261 漏掉的半角空格补成全角冒号。
                self._bal_tries = tries + 1
                if tries >= 4:
                    self._bal_txt = "余额：未知"
                self._bal_retry = time.time()
                dbg("balance ERR(第%d次) %s: %s" % (tries + 1, type(e).__name__, e))
            self._bal_busy = False

        try:
            threading.Thread(target=_work, daemon=True).start()   # r317：与 worker 一致，别吊住退出
        except Exception as e:
            self._bal_busy = False
            dbg("balance thread ERR %s" % e)

    def _on_key(self, msg, where):
        """r322：键盘事件统一入口（三个自绘区都往这里转）。两件事：
        ① **取证** —— 把 `ch/val` 与"是哪个区收到的"写进日志，用来定 Escape 的键码；
        ② 键码一旦实测到（填进 `_ESC_CHANS`），就顺手处理"退出参考图查看"。
        只读 `BFM_INPUT_CHANNEL` / `BFM_INPUT_VALUE` 两个已验证字段（本 build 没有 `BFM_INPUT_KEYCODE`）。"""
        try:
            ch = msg.GetInt32(c4d.BFM_INPUT_CHANNEL)
            val = msg.GetInt32(c4d.BFM_INPUT_VALUE)
        except Exception as e:
            dbg("按键取证 ERR(%s) %s: %s" % (where, type(e).__name__, e))
            return False
        # r328：把修饰键一起取证。凭据（`debug.log` 09-29 17:03:48 的探针）：
        # **`c4d.BFM_INPUT_MODIFIERS` 这个常量在本 build 存在**（值 1768975727），
        # 而 `gui` 里没有 `GetInputMod` 一类函数。所以 Ctrl 只能从消息里读。
        # **09-30 两组真机样本定案**：裸 Z → `mods=0`、Ctrl+Z → `mods=258`（同日 Ctrl+V 也是 258）。
        # 所以 `mods` **能可靠分清"有没有按修饰键"**（下面 Ctrl+V 就靠这个），
        # 但 258 = 256+2，**哪一位是 Ctrl 还没有反例**（没采过 Alt+? / Shift+?）→ 不写死位值。
        _mods = -1
        _mid = getattr(c4d, "BFM_INPUT_MODIFIERS", None)
        if _mid is not None:
            try:
                _mods = msg.GetInt32(_mid)
            except Exception:
                _mods = -1
        if len(_KEY_LOGGED) < 60:                 # 一次会话最多打 60 条，不刷盘
            _KEY_LOGGED.append(1)
            dbg("按键[%s] ch=%d val=%d mods=%d" % (where, ch, val, _mods))
        if _ESC_CHANS and ch in _ESC_CHANS and val == 1:
            if getattr(self, "_peek", None) is not None:
                self._peek_exit("Esc(%s)" % where)
                return True
        # r327：Z = 撤回上一次「删除 / 清空」参考图。键码有凭据（字母键给 ASCII 大写：
        # 09-29 抓到 `ch=86` = V，Z 就是 90），真机也验通了（`撤销参考图 触发（ch=90 …）`）。
        # r328 两处改：
        # ① **不管有没有按 Ctrl 都认**（09-30 定案后**保持**：他说"按 Z 可以撤回"，裸 Z 这条有用；
        #    而且位值仍拆不开，写死某一位反而可能把他现在能用的那一下挡掉）
        #    ——所以提示文案写"Z 或 Ctrl+Z"，两句都是真的；
        # ② **栈空也要给反馈**。以前栈是空的就直接 `return False` 什么都不说，
        #    他要的"按键反馈"缺的正是这一档。
        if val == 1 and ch in self._Z_CHANS:
            dbg("撤销参考图 触发（ch=%d 来自 %s mods=%d 栈里 %d 组）"
                % (ch, where, _mods, len(getattr(self, "_ref_undo", []) or [])))
            self._undo_ref()
            return True
        # r330：**Ctrl+V = 把剪贴板里的图贴进当前选中槽**（领导："点击槽位按 Ctrl+V 能直接把图片复制进去"）。
        # 事件本来就进得来（`debug.log` 09-30 09:10 `按键[slot0] ch=86 val=1 mods=258` —— 他点了槽
        # 按 Ctrl+V，我们只是没人接），所以这里不新增任何取图逻辑，走的是「粘贴」那颗钮同一个 `_paste_ref()`。
        # 认"V + 有修饰键"而不是"V + 某一位"：09-30 两组样本（裸 Z → mods=0、Ctrl+Z → mods=258）
        # 只证明了 `mods` 能分清**有没有**按修饰键，258=256+2 里哪一位是 Ctrl 仍无反例。
        # `_mods` 读失败时是 -1，所以这里要 `> 0` 而不是"非零"——读不到就当没按，宁可漏按不可误粘。
        if val == 1 and ch in self._V_CHANS and _mods > 0:
            dbg("粘贴参考图 触发（ch=%d 来自 %s mods=%d 槽 %d）"
                % (ch, where, _mods, self.ref_sel + 1))
            self._paste_ref()
            return True
        return False

    def _peek_ref(self, idx):
        """r322（方案 B）：双击参考图槽 → 中间大图区**临时**看这一张；再双击同一格退回原 A/B。
        只借道画布本来就认的 `bmp_result` / `bmp_sent` / `mode` 三个值，所以 `preview.py` 一行没改。
        双击别的格子=换一张看（快照仍是第一次那份，退出去的就是原 A/B）。"""
        bmp = None
        try:
            cells = getattr(self, "ref_bmps", None)
            if cells is not None and 0 <= idx < len(cells):
                bmp = cells[idx]
        except Exception as e:
            dbg("_peek_ref 取槽位图 ERR %s: %s" % (type(e).__name__, e))
        if bmp is None:
            self.status("槽 %d 是空的，没有可看的图" % (idx + 1))
            return
        pk = getattr(self, "_peek", None)
        if pk is not None and pk.get("idx") == idx:
            self._peek_exit("再双击槽%d" % (idx + 1))
            return
        if pk is None:
            self._peek = {"idx": idx,
                          "bmp_result": self.bmp_result, "bmp_sent": self.bmp_sent,
                          "mode": self.mode, "zoom": self.zoom,
                          "off_x": getattr(self, "off_x", 0.0),
                          "off_y": getattr(self, "off_y", 0.0),
                          "zoom_b": getattr(self, "_zoom_b", None),
                          "dbl": getattr(self, "_dbl_state", "fit"),
                          "split": getattr(self, "split", 0.5)}
            pk = self._peek
        else:
            pk["idx"] = idx
        # 白膜一起清掉：mode=1 时画布只画 result，但 `vis_bmp`/导航器那几处会 `or bmp_sent`，
        # 留着旧白膜会让百分比和视口框按错的尺寸算（r259 那族错就是这么来的）。
        self.bmp_sent = None
        self.bmp_result = bmp
        self.mode = 1
        self.zoom, self.off_x, self.off_y = None, 0.0, 0.0
        self._zoom_b = None
        self._dbl_state = "fit"
        try:
            self._redraw_modepicker()
        except Exception as e:
            dbg("_peek_ref modepicker ERR %s" % e)
        try:
            self.center_area.Redraw()
        except Exception as e:
            dbg("_peek_ref Redraw ERR %s" % e)
        try:
            _w, _h = bmp.GetBw(), bmp.GetBh()
        except Exception:
            _w = _h = 0
        _hint = "按 Esc 或再双击这一格" if _ESC_CHANS else "再双击这一格"
        self.status("在看参考图 槽%d（%dx%d）｜%s返回" % (idx + 1, _w, _h, _hint))
        dbg("peek 进入 槽%d %dx%d" % (idx + 1, _w, _h))

    def _peek_exit(self, why):
        """退出：把画布整个还原成进入前那份（图、模式、倍率、平移、分栏线）。"""
        pk = getattr(self, "_peek", None)
        if not pk:
            return
        self._peek = None
        self.bmp_result = pk["bmp_result"]
        self.bmp_sent = pk["bmp_sent"]
        self.mode = pk["mode"]
        self.zoom = pk["zoom"]
        self.off_x, self.off_y = pk["off_x"], pk["off_y"]
        self._zoom_b = pk["zoom_b"]
        self._dbl_state = pk["dbl"]
        self.split = pk["split"]
        dbg("peek 退出(%s) -> 回到原 A/B" % why)
        try:
            self._redraw_modepicker()
        except Exception as e:
            dbg("peek 退出 modepicker ERR %s" % e)
        try:
            self.center_area.Redraw()
        except Exception as e:
            dbg("peek 退出 Redraw ERR %s" % e)
        try:
            self.update_status()
        except Exception as e:
            dbg("peek 退出 update_status ERR %s" % e)

    def _peek_drop(self, why):
        """画布要被别的动作接管了（点历史、开新单）——**作废快照、不恢复**。
        不这么做的话，退出时那次"还原"会把参考图盖回刚出来的结果图上。"""
        if getattr(self, "_peek", None) is not None:
            self._peek = None
            dbg("peek 快照作废(%s)" % why)

    def _redraw_hist(self):
        """历史列重绘的唯一出口（r326）。以前四个调用点各写一份 `except: pass` ——
        它一抛就是"点了记录/删了记录，左边那张列表纹丝不动"，日志里查不到。"""
        try:
            self.hist_col.Redraw()
        except Exception as e:
            _err_once("历史列 Redraw", e)

    def _redraw_slots(self):
        # r101：6 个槽各自是独立 UserArea，选中/放图后统一重绘
        for c in self.slot_cells:
            try:
                c.Redraw()
            except Exception:
                pass

    def _set_free_mode(self, on):
        """r264：自由模式 = 槽位右上角的角色角标不画 + 内置提示词（分工合同和"必须避免"
        那句反向提示）一个字都不发。参考图仍照常上传，只是不再有"图N 是什么"这句话。
        真值只有 `self.free_mode` 这一份，槽位绘制和拼提示词都读它——绘制路径里不许调
        对话框 API。落盘失败只记日志，不回滚本次开关（当前会话内仍然生效）。"""
        on = bool(on)
        if on == self.free_mode:
            return
        self.free_mode = on
        self.cfg["free_mode"] = on
        self._mark_cfg("free_mode")
        self._save_cfg("自由模式")   # 写失败自己打日志；当前会话内仍然生效
        dbg("free_mode -> %s" % on)
        self._redraw_slots()
        try:
            self.free_chk.Redraw()   # r264：勾选框本身也是自绘区，得自己刷
        except Exception as e:
            dbg("free_chk Redraw ERR %s" % e)
        self.status("自由模式已开启：角标不画、内置提示词全部取消（参考图仍发送）" if on
                    else "自由模式已关闭：恢复角标与内置提示词")

    def zoom_pct(self):
        """当前**有效**缩放百分比（以原始像素为基准，r209）。self.zoom=None → 自适应现算。
        供 ZoomLabelArea 与 slider 统一读取，避免各处直接乘 self.zoom 在 None 上崩。"""
        try:
            bmp = preview_mod.vis_bmp(self)   # r259：单看 A 时这个数必须是 A 的，不能拿 B 算
            ca = getattr(self, "center_area", None)
            if self.zoom is None:
                if ca is not None and bmp is not None:
                    return int(round(preview_mod.eff_scale(
                        self, bmp, ca.GetWidth(), ca.GetHeight()) * 100))
                return 100
            return int(round(self.zoom * 100))
        except Exception:
            return 100

    def update_status(self):
        try:
            # r209：slider 显示**有效**百分比（自适应时现算），范围 10%~1600%。
            self.SetInt32(ID_ZOOM, self.zoom_pct(),
                          min=10, max=1600, step=5)
        except Exception as e:
            _err_once("缩放行 SetInt32", e)
        # r86：两个百分比标签是自绘 ZoomLabelArea（DrawMsg 里读 owner.zoom_pct()），
        # 只需 Redraw 即可刷新显示——不再 SetString。
        try:
            self.zoom_label_top.Redraw()
        except Exception as e:
            _err_once("缩放行标签 Redraw(上)", e)
        try:
            self.zoom_label_bottom.Redraw()
        except Exception as e:
            _err_once("缩放行标签 Redraw(下)", e)

    def sync_split(self):
        pass

    def _load_history_ui(self):
        if self._hist_bad:
            # r326（体检报告·结构性 2）：本进程已经有一次历史写失败，内存那份是唯一正确的。
            # 再从盘上回读会把"刚出的图"抹掉（盘上还是旧表），现象是图存了盘、记录没了。
            dbg("历史回读跳过：本会话有一次落盘失败，沿用内存 %d 条" % len(self.history or []))
            return
        _h = api.load_history(self._data_root())
        if _h is None:
            # r317：读不动 / JSON 坏了 不等于"没有历史"。留着内存里那份继续用，
            # 也不再往下走覆盖盘（后面任何一次 save_history 都会把空表写成"真的没有"）。
            dbg("历史读不出来，沿用内存里 %d 条（不覆盖盘）" % len(self.history or []))
            return
        self.history = _h
        # r326（体检报告 A2）：**对账**。以前全仓没有任何一处清理 `ok is None` 的占位行 ——
        # C4D 生成中被关掉/崩掉，那条灰点「生成中」就永久躺在历史最上面，谁也不知道它什么意思，
        # 只能整张清空。现在：本进程没有线程在跑的占位行一律判"已中断"（红点 + 一句人话原因），
        # 并且把 `history/tasks.json` 里存着的任务号挂回条目 —— 号在，钱才有办法去站点那边捞回来
        # （r327：面板上那颗「重取结果」按钮已按领导要求撤掉，所以这里只把号留住、不承诺入口）。
        # 活着的判据只看 `_gen_pid`：它在开新单时写下、Timer 收到终局消息时清成 None，
        # 所以"这一单的线程还在跑"等价于"这个号还在"。**不要**再看 `busy` ——
        # `_start_gen` 是先插占位行、再 `_load_history_ui()`、最后才 busy=True，
        # 拿 busy 当条件会把刚插进去的这一条判成"已中断"。
        _gp = getattr(self, "_gen_pid", None)
        live = {_gp} if _gp else set()
        try:
            _h, n_int = api.reconcile_pending(self.history, live)
            todo = api.load_tasks(self._data_root())
            n_att = 0
            for e in self.history:
                pid = e.get("pid")
                if pid is not None and not (e.get("tasks") or []):
                    got = todo.get(str(pid))
                    if got:
                        e["tasks"] = list(got)
                        n_att += 1
            if n_int or n_att:
                dbg("历史对账：判已中断 %d 条，挂回任务号 %d 条（活线程 %d 个）"
                    % (n_int, n_att, len(live)))
            if n_int:
                self._save_hist("对账")
        except Exception as e:
            dbg("历史对账 ERR %s: %s -> 原样显示" % (type(e).__name__, e))
        # r318：**这里不再解码任何缩略图**，画到哪一行解哪一行（见 `HistColumnArea._thumb`）。
        # r327：**这里也不再清空缩略图缓存**。以前每次刷历史都 `hist_bmps = {}`，
        # 而调用点包括开面板、开新单、每次出图完成、每次失败、每次删除 —— 缓存刚攒起来就被扔掉，
        # 下一帧又把可见行全部重解一遍。缓存键换成文件路径之后不存在"指错条目"的问题，
        # 所以只有「清空历史」那种整表作废的地方才需要手动清（见 `_clear_history`）。
        # r333：顺手扫一遍"图已经不在盘上"的记录（只 stat，不解码），供列表灰字、
        # 状态栏那句提示、以及设置窗那颗「清掉没图的」用。
        self._scan_missing()

    def _scan_missing(self):
        """扫一遍"**记录还在、图已经不在盘上**"的那些 —— 你在资源管理器里删图，插件这边得看得见。
        结果存 `self._miss` = `{记录下标: (缺几张, 共几张)}`，另有 `self._miss_suspect` 一面保命的旗子。

        旗子这条为什么必须有：出图目录是可以指到外接盘 / 网络盘的（设置里那颗「浏览…」就是干这个的）。
        哪次盘没挂上，**所有**记录都会"全都缺" —— 按"记录烂了"去标去清，一次就把整个历史判成废物。
        所以整表都缺的时候反过来：一条都不标，只报"像是目录没挂上"。"""
        self._miss = {}
        self._miss_suspect = False
        try:
            miss, used = api.missing_results(self.history)
        except Exception as e:
            dbg("扫缺图 ERR %s: %s -> 不标" % (type(e).__name__, e))
            return
        n_rec = sum(1 for e in (self.history or []) if (e.get("results") or []))
        if miss and n_rec and len(miss) >= n_rec:
            self._miss_suspect = True
            dbg("扫缺图：%d/%d 条有图的记录全都缺 -> 判成数据目录读不到，一条都不标"
                % (len(miss), n_rec))
            return
        self._miss = miss
        if miss:
            dbg("扫缺图：%d 条记录的图不全在盘上（判了 %d 个文件）" % (len(miss), used))

    _DIMS_FILES = 60      # 一次开面板最多读多少个文件头（出图目录可以在外接盘/网络盘上）

    def _backfill_dims(self):
        """r338：给**老记录**补真实宽高。r337 之前出的那些没有 `dims` 字段，图一被删
        那一列就只剩破折号 —— 他手上正好 6 条 14 张全是这种（10-01 点名要补的就是这个尾巴）。
        只读文件头（`api.image_dims_file`，默认 64KB），不连网、不解码整张图。
        两条口径别放开：① 一条记录**所有**图都量到了才写 `dims` 并落盘 ——
        量不到就整条不写，下次开框还会再试；写半份等于把那格永久钉成空格。
        ② 一次最多读 `_DIMS_FILES` 个文件头，剩下的下次接着补，别把开框拖死。
        幂等靠"这条已经有 `dims` 就跳过"，不设"本进程跑过没有"那道闸
        （r338 反向用例验过：那道闸在这条判据面前是空转，删掉少一个测不到的分支）。"""
        try:
            left = self._DIMS_FILES
            changed = 0
            later = 0
            for e in (self.history or []):
                res = e.get("results") or []
                if not res or len(res) != len([p for p in res if p]):
                    continue                 # 有空路径的记录不碰，下标会对不上
                got_old = e.get("dims") or []
                if len(got_old) == len(res) and any(got_old):
                    continue                 # 已经补过（或 r337 之后出的，本来就带 dims）
                if left <= 0:
                    later += 1
                    continue
                got = []
                whole = True
                for p in res:
                    left -= 1
                    d = api.image_dims_file(p)
                    if not d:
                        whole = False
                        break
                    got.append(list(d))
                if whole and len(got) == len(res):
                    e["dims"] = got
                    changed += 1
            if later:
                dbg("补宽高：本框只读了 %d 个文件头，还有 %d 条没轮到，下次开框接着补"
                    % (self._DIMS_FILES, later))
            if changed:
                dbg("补宽高：给 %d 条老记录写上了真实像素" % changed)
                self._save_hist("补宽高")     # 唯一写盘出口；此刻还没画第一帧，Redraw 不用管
        except Exception as e:
            dbg("补宽高 ERR %s: %s -> 一条都不改" % (type(e).__name__, e))

    def _miss_idx(self, e):
        """记录对象 -> 它在 `self.history` 里的下标。**按身份找不是按值找**：
        两条字段全同的记录（同一秒重跑两次）用 `list.index` 会都落到第一条上，标错行。"""
        for i, x in enumerate(self.history or []):
            if x is e:
                return i
        return None

    def _miss_txt(self, e):
        """选中一条时接在状态栏末尾那句「｜图已不在盘上」。不缺就不加。"""
        i = self._miss_idx(e)
        m = (getattr(self, "_miss", None) or {}).get(i) if i is not None else None
        if not m:
            return ""
        miss, total = m
        if miss >= total:
            return "｜图已不在盘上（%d 张全没了）" % total
        return "｜图缺了 %d/%d 张" % (miss, total)

    def _purge_missing(self):
        """设置窗那颗「清掉没图的」：把**图已经全都不在盘上**的记录从历史里去掉。
        只删"全缺"的；缺一张的那条还有能看的图，一条都不动。

        ⚠ 与「参考图缓存」那颗「清理」**不是一档**，别照抄它的"不弹框"：
        清理粘贴图送的是回收站（右键还原就回来），删记录只能靠这份 `.bak_purge` 手工盖回去。
        判据是"救不救得回来"，所以这里跟「清空历史」同档 —— **先弹确认框**，说清几条、备份在哪儿。"""
        if self.busy:
            return "上一单还在生成，等它跑完再清"
        self._scan_missing()
        if self._miss_suspect:
            return "有图的记录全都读不到，像是数据目录没挂上，先确认盘在不在，不清"
        drop = sorted(i for i, (m, t) in (self._miss or {}).items() if m >= t)
        if not drop:
            return "没有「图全都不在」的记录（只缺一两张的不动，那些还有能看的）"
        names = [(self.history[i].get("time") or "?") for i in drop]
        root = self._data_root()
        bak = os.path.join(api.history_dir(root), "history.json.bak_purge")
        try:
            yes = ConfirmDialog.ask(
                "确定清掉这 %s 记录？\n（图已经被删掉了，记录留着也打不开）\n%s\n\n"
                "记录会先备份成 history.json.bak_purge，要退回去把那个文件盖回 history.json 就行。"
                % (_unit_cnt([self.history[i] for i in drop]),
                   "、".join(names[:6]) + ("…" if len(names) > 6 else "")))
        except Exception as e:
            dbg("清缺图 确认框 ERR %s: %s -> 不删" % (type(e).__name__, e))
            return "清理没成：确认框打不开（%s），一条没删" % type(e).__name__
        if not yes:
            return "没清，一条都没动"
        try:
            src = os.path.join(api.history_dir(root), "history.json")
            if os.path.isfile(src):
                with open(src, "rb") as f:
                    blob = f.read()
                with open(bak, "wb") as f:
                    f.write(blob)
        except Exception as e:
            dbg("清缺图 备份 ERR %s: %s -> 不删" % (type(e).__name__, e))
            return "清理没成：备份写不下去（%s），一条没删" % type(e).__name__
        gone = set(drop)
        gone_txt = _unit_cnt([self.history[i] for i in drop])   # 说"几条"要对得上列表里看到的组
        self.history = [e for i, e in enumerate(self.history or []) if i not in gone]
        self.hist_bmps = {}              # 下标全变了，缩略图缓存整表作废（同「清空历史」）
        self.hist_sel = -1
        self.hist_child = 0
        self.hist_kind = "item"
        if not self._save_hist("清掉没图的记录"):
            return "记录已在内存里清掉 %s，**但落盘失败**，重启后会回来" % gone_txt
        self._miss = {}
        self._redraw_hist()
        dbg("清掉没图的记录 %d 条，备份 %s" % (len(gone), bak))
        return "已清掉 %s 没图的记录（备份 history.json.bak_purge）" % gone_txt

    def _load_bmp_memo(self, path, which):
        """按路径取大图位图，**同一张且没人换过就直接沿用**。
        r327：这是"点历史记录卡"的大头 —— 以前每点一次都 `InitWith` 重解一张原尺寸图，
        而同一条记录在组里切两张再切回来、删完自动落位、切 A/B 都会重复解同一张文件。
        判据用**对象身份**而不是只比路径：`bmp_result` 会被 peek / 开新单 / 互换 好几处换掉，
        只比路径就会在那些地方拿到一张过期的图。"""
        attr = "_shown_" + which
        cur = getattr(self, "bmp_result" if which == "result" else "bmp_sent", None)
        last_path, last_bmp = getattr(self, attr, (None, None))
        p = path if (path and os.path.exists(path)) else None
        if p == last_path and cur is last_bmp and (p is None or cur is not None):
            return cur
        bmp = load_bmp(p) if p else None
        setattr(self, attr, (p, bmp))
        return bmp

    def _cost_txt(self, e):
        """选中一条记录时接在状态行末尾那句「｜花费 $0.10」。三种状态必须分清，不许糊成"免费"：
        ① 有 `cost` → 报数；② 没 `cost` 但有任务号 → 站点这一单没回花费
           （走降级/同步通道就没有那个字段，见 `api.generate_async` 的 `cost_out` 那段）；
        ③ 两样都没有 → 老记录压根没记过，**什么都不加**（历史里满屏都是老记录，
           每条挂一句"没记花费"就是噪音，而且那不是在报告缺陷、是在报告版本）。"""
        c = e.get("cost")
        if c is not None:
            try:
                return "｜花费 $%.2f" % float(c)
            except Exception:
                dbg("cost 字段不是个数 %r" % (c,))
                return "｜花费 ?"
        if e.get("tasks"):
            return "｜站点没回这一单的花费"
        return ""

    def _show_entry(self, e, child=0):
        self._peek_drop("点历史记录")      # r322：画布即将换成这条记录，参考图快照作废
        self.current_entry = e
        res = e.get("results") or []
        ci = child if 0 <= child < len(res) else 0
        self.bmp_result = self._load_bmp_memo(res[ci] if res else None, "result")
        self.bmp_sent = self._load_bmp_memo(e.get("sent"), "sent")
        self.zoom, self.off_x, self.off_y = None, 0.0, 0.0   # r209：换图回到自适应
        self._zoom_b = None   # r259：新的一张图，旧的"B 基准"必须清（否则切 A 会拿上一张的倍率去配）
        self._dbl_state = "fit"
        self.split = 0.5
        self.sync_split()
        # r218：结果为空（失败）但有白膜 → 只看 sent，避免黑屏
        # r326（体检报告 A1）：这一句以前**只抬不落** —— `if bmp_result is None and bmp_sent
        # is not None: mode = 2`。于是出过一次失败（mode=2）之后，再点任何一条**成功**记录，
        # mode 还停在 2，`preview.vis_bmp()` 就照"只看 A"去画那张白膜；
        # 状态栏同时却写着「已载入 … 尺寸:4096x4096」（那是 bmp_result 的尺寸）。
        # 现在三态一次算清：有结果→B，只有白膜→A，什么都没有→不画。
        if self.bmp_result is not None:
            self.mode = 1
        elif self.bmp_sent is not None:
            self.mode = 2
        else:
            self.mode = 0
        self.update_status()
        # r327：直方图也按路径缓存（它比解码还贵，见 `compute_hist` 那节的采样数）
        _rp = getattr(self, "_shown_result", (None, None))[0]
        if self.bmp_result is None:
            self.hist_bins = None
        elif getattr(self, "_bins_path", None) == _rp and self.hist_bins:
            pass
        else:
            self.hist_bins = compute_hist(self.bmp_result)
            self._bins_path = _rp
        if self.hist_bins is None and self.bmp_result is None:
            self._bins_path = None
        self.update_status()
        _c = self._cost_txt(e) + self._miss_txt(e)
        if self.bmp_result is not None:
            self.status("已载入 %s｜%dx%d%s" % (e.get("time", ""),
                                               self.bmp_result.GetBw(),
                                               self.bmp_result.GetBh(), _c))
        elif _c:
            # r332：没出图的那几条也要看得见钱 —— "失败也可能已计费"本来就是这条功能最该说话的地方
            # r333：文件被本地删掉时 `bmp_result` 也是 None，正好走这一支报「图已不在盘上」
            # r336：一次出多张的那条在列表里就是"一组"，说"这条"对不上他看到的画面（他 09-30 指出来）
            # r338：量词收进 `_unit_word`，判据与 `_unit_cnt`/组行同一条
            self.status("%s %s没有图%s" % (e.get("time", ""), _unit_word(e)[1], _c))
        self._redraw_canvas()
        self._redraw_toolbar_buttons()

    def _row_clicked(self, r, lx=None):
        """r218：按可见行索引点击。child/item→选中查看该图。
        r233：folder 行也要把选中落在这条记录上——以前只切折叠就 return，
        hist_sel 还停在上一次点的记录，按 Delete 删的却是那条（领导："点第N行、删的是另一行"）。
        r327：**组行改成"点箭头才折叠"**（领导："点击箭头才是关闭组"，照 Picture Viewer）。
        以前整行哪一处点下去都切折叠，于是"想选中这一组"这个动作根本没有入口。
        `lx` 是点击在本区里的横坐标；没传（键盘/其它调用）时**保守地不切折叠**，只选中。"""
        rows = self.hist_col._rows()
        if not (0 <= r < len(rows)):
            return
        kind, eidx, child = rows[r]
        if not (0 <= eidx < len(self.history)):
            return
        e = self.history[eidx]
        on_arrow = (lx is not None and self.hist_col.ARROW_HIT[0] <= lx < self.hist_col.ARROW_HIT[1])
        dbg("hist click r=%d -> kind=%s eidx=%d child=%d lx=%s 箭头=%s name=%s" % (
            r, kind, eidx, child, lx, on_arrow, self.hist_col._disp_name(e)))
        if kind == "folder":
            self.hist_sel = eidx
            self.hist_kind = "folder"
            self.hist_child = 0
            if on_arrow:
                e["collapsed"] = not e.get("collapsed")
                self._save_hist("折叠")   # 写失败只影响"重启后折叠状态丢了"
            self._redraw_hist()
            return
        self.hist_sel = eidx
        self.hist_child = child if kind == "child" else 0
        self.hist_kind = kind
        self._show_entry(e, self.hist_child)
        self._redraw_hist()

    def _history_clicked(self, i):
        # 兼容旧调用：i 视作 entry 索引，选中其首图
        if 0 <= i < len(self.history):
            self.hist_sel = i
            self.hist_child = 0
            self._show_entry(self.history[i], 0)
            self._redraw_hist()

    def _clear_history(self):
        """r218：清空历史列表（仅清记录，磁盘图片文件不动——领导：本地手动清）。"""
        if not self.history:
            return
        # r326（体检报告 A3）：生成中清空要提前说清后果——那一单还在线程里跑，
        # 清空拦不住它，出图之后它会作为一条**新记录**回到列表（钱已经扣了，图不能变孤儿）。
        _busy_note = ("\n注意：现在还在生成中，清空挡不住这一单 ——\n"
                      "它出图后会作为一条新记录回到列表。" if self.busy else "")
        try:
            yes = ConfirmDialog.ask("确定清空全部历史？\n（只清空列表，磁盘上的图片文件不会被删除）"
                                    + _busy_note, anchor="hist_list")
        except Exception as e:
            # r279：这条 `except: return` 就是"清空历史从来没生效过"却没人发现的藏身处——
            # 里面那句 `gui.QuestionDialog` 在本 build 压根不存在，每次都是抛 AttributeError 被吞。
            dbg("清空历史 确认框 ERR %s: %s -> 不删" % (type(e).__name__, e))
            return
        if not yes:
            return
        self.history = []
        self.hist_bmps = {}
        self.hist_sel = -1
        self.hist_child = 0
        self.hist_kind = "item"
        self._save_hist("清空历史")
        self.bmp_result = None
        self.bmp_sent = None
        self.current_entry = None
        self._redraw_canvas()
        self._redraw_hist()
        self.status("历史已清空")

    def _rename_group(self, eidx):
        """r218：右键组表头 → 弹输入框改组名。"""
        if not (0 <= eidx < len(self.history)):
            return
        e = self.history[eidx]
        cur = self.hist_col._gname(e)
        try:
            newname = NameDialog.ask(self, "重命名组", cur)
        except Exception as ex:
            dbg("rename_group ERR %s: %s" % (type(ex).__name__, ex))
            return
        if newname is None:
            return
        e["gname"] = newname.strip()
        self._save_hist("改组名")
        self._redraw_hist()

    def _sel_hist(self, i):
        """选中第 i 条，并把 hist_kind 对齐它的形态：多张组→选表头行，否则选那条单行。
        新生成回填、删除后落位、以及高亮判定必须共用这一条规则，否则高亮行和 Delete 目标会不一致。"""
        if not (0 <= i < len(self.history)):
            self.hist_sel = -1
            self.hist_child = 0
            self.hist_kind = "item"
            return False
        self.hist_sel = i
        self.hist_child = 0
        self.hist_kind = "folder" if len(self.history[i].get("results") or []) >= 2 else "item"
        return True

    def _delete_key(self, ch):
        """键盘 Delete 的唯一出口（HistColumnArea.InputEvent 调这里）。
        必带 ch 和 hist_sel 打日志：这两个值决定"按了没反应"是键码没对上还是没有选中行。"""
        now = time.time()
        if now - getattr(self, "_del_t", 0.0) < 0.8:
            dbg("hist DEL 去抖忽略 ch=%d" % ch)
            return True
        self._del_t = now
        dbg("hist DEL key hit ch=%d hist_sel=%d hist_len=%d" % (ch, self.hist_sel, len(self.history)))
        self._delete_selected()
        return True

    def _delete_selected(self):
        """r218：Delete 删选中。组/单条→删整条；组内某张→只删那张。
        弹窗：是=连图片文件送回收站；否=仅从历史移除、保留文件。"""
        if not (0 <= self.hist_sel < len(self.history)):
            return
        e = self.history[self.hist_sel]
        res = e.get("results") or []
        kind = getattr(self, "hist_kind", "item")
        hc = getattr(self, "hist_child", 0)
        if kind == "child" and 0 <= hc < len(res):
            del_paths = [res[hc]]
            prompt = "删除这张图？（1 个文件）"
        elif kind == "folder":
            del_paths = list(res)
            prompt = "删除该组（%d 张）？" % len(res)
        else:
            del_paths = list(res)
            prompt = "删除%s？" % _unit_word(e)[0]                      + ("（%d 个文件）" % len(res) if res else "（无图片文件）")
        # r326（体检报告 A3）：删的正是**还在跑的那一单** → 提前说清它出图后会作为新记录回来。
        # 不这么做的话现象就是"我明明删了，怎么又冒出来一条"。
        if self.busy and e.get("pid") == getattr(self, "_gen_pid", None):
            prompt += "\n注意：这一单还在生成中，删掉挡不住它 ——\n出图后会作为一条新记录回到列表。"
        try:
            act = DeleteDialog.ask(prompt)
        except Exception as ex:
            dbg("hist DEL DeleteDialog ERR %s -> 中止" % ex)
            return
        dbg("hist DEL 确认 act=%s kind=%s paths=%d" % (act, kind, len(del_paths)))
        if act is None:
            self.status("已取消，未删除")
            return
        popped = self.hist_sel
        # 先改记录（两种删除方式都从历史移除）
        if kind == "child" and 0 <= hc < len(res):
            res.pop(hc)
            e["results"] = res
            if not res:
                self.history.pop(self.hist_sel)
        else:
            self.history.pop(self.hist_sel)
        # r326（体检报告 A4）：**记录先落盘成功，才许把图片送回收站**。
        # 以前落盘失败只打一句"重启后会复活"，紧接着照样送删 —— 结果是记录复活了、
        # 图已经在回收站里，盘上那份 history.json 指向一堆不存在的路径。
        saved = self._save_hist("删除记录")
        if act == 1 and not saved:
            self.status("记录没写进盘，图片先不送回收站（重启后这条会复活）")
            act = 0
        if act == 1:
            try:
                n = api.recycle_paths(del_paths, log=dbg)
                dbg("hist DEL 回收站 %d/%d" % (n, len(del_paths)))
            except Exception as ex:
                dbg("recycle ERR %s: %s" % (type(ex).__name__, ex))
        self._load_history_ui()
        if self.history:
            # r233：删完选中留在原来的位置（就是被顶上来的那一条），越界才退到最后一条。
            # 旧写法写死 hist_sel=0 → 高亮每次跑回最上面，看着就像整体偏了一行。
            self._sel_hist(min(max(popped, 0), len(self.history) - 1))
            self._show_entry(self.history[self.hist_sel], 0)
        else:
            self._sel_hist(-1)
            self.bmp_result = None
            self.bmp_sent = None
            self.current_entry = None
            self._redraw_canvas()
        self._redraw_hist()
        self.status("已删除")

    def _set_view_mode(self, m):
        """A / B / 对比 三个视图的**唯一**切换入口（工具条四颗钮 + 画布右键菜单都走这里）。
        r259：切到「只看 A」时先把 B 当前的倍率存进 `_zoom_b`，再给 A 换算一个
        「显示宽 = B 的显示宽」的百分比（B 在 100% → A 可能显示 120%），两张看上去一样大；
        切回 B 或对比时把 B 的倍率原样还回去。**B 永远是基准、A 单向去配 B**（领导定的方向），
        所以滚轮/滑块在 A 上调不影响 B 存着的那个值。"""
        old = self.mode
        if old != m:
            if m == 2 and self.bmp_sent is not None and self.bmp_result is not None:
                self._zoom_b = {"z": self.zoom, "d": getattr(self, "_dbl_state", "fit")}
                nz = preview_mod.match_zoom(self, self.bmp_sent, self.bmp_result)
                if nz is None:
                    self._zoom_b = None     # 算不出来（尺寸异常）就别在切回时"还原"一个没存过的值
                else:
                    self.zoom = nz
                    self._dbl_state = "100"   # 已经是个具体倍率，不能再当"自适应"处理
                    _b = self._zoom_b["z"]
                    dbg("AB 尺寸匹配 -> A=%d%%（B 基准 %s）" % (
                        round(nz * 100), "自适应" if _b is None else "%d%%" % round(_b * 100)))
            elif old == 2:
                sv = getattr(self, "_zoom_b", None)
                if sv is not None:
                    self.zoom = sv["z"]
                    self._dbl_state = sv["d"]
                    self._zoom_b = None
                    dbg("AB 切回 mode=%d，还原 B 倍率 %s" % (
                        m, "自适应" if sv["z"] is None else "%d%%" % round(sv["z"] * 100)))
        self.mode = m
        self._redraw_modepicker()

    # ---------- 顶栏 4 个图标按钮回调 ----------
    def _click_split(self):
        # r201：对比按钮=开关。已在对比→关闭并切到 B(只看结果)；否则进入对比
        self._set_view_mode(1 if self.mode == 0 else 0)

    def _click_a(self):
        self._set_view_mode(2)

    def _click_b(self):
        self._set_view_mode(1)

    def _click_swap(self):
        # r204：单图查看(A/B)时"互换"=跳到另一颗看另一张（只切 mode，画面可见变化+高亮跟跳）；
        # 对比模式才真正交换左右两张缓冲。
        if self.mode == 2:
            self._set_view_mode(1)
        elif self.mode == 1:
            self._set_view_mode(2)
        else:
            self.bmp_result, self.bmp_sent = self.bmp_sent, self.bmp_result
            self._zoom_b = None   # 交换后 result 已换人，存着的"B 基准"不再是屏幕上那张
            self._redraw_modepicker()
        self._redraw_toolbar_buttons()
        self.update_status()

    def _redraw_modepicker(self):
        for ua in (self.btn_split, self.btn_a, self.btn_b):
            try:
                ua.Redraw()
            except Exception as e:
                _err_once("modepicker Redraw(%s)" % type(ua).__name__, e)
        self._redraw_canvas()

    def _redraw_toolbar_buttons(self):
        for ua in (self.btn_split, self.btn_a, self.btn_b, self.btn_swap, self.btn_set):
            try:
                ua.Redraw()
            except Exception as e:
                _err_once("工具条按钮 Redraw(%s)" % type(ua).__name__, e)

    def _redraw_canvas(self):
        """Redraw 主画布 + 右侧 NavPanelArea（共享 bmp_result/bmp_sent + zoom/off 状态）。
        r50 删画布浮层后：缩略图/直方图只走右侧 NavPanelArea，不再在画布上叠加。
        r326：这两句以前 `except: pass` —— 它一抛，"点了历史/出了图，中间那块什么都不变"
        就是彻底的哑巴现象，日志里一个字没有。改成限流上报（每处每进程前 3 次）。"""
        try:
            self.center_area.Redraw()
        except Exception as e:
            _err_once("画布 Redraw", e)
        try:
            self.nav_panel.Redraw()
        except Exception as e:
            _err_once("导航器 Redraw", e)

    # ---------- r283 尺寸看门狗：顶栏残帧的备用出路 ----------
    # 类属性写死默认值，**不要用 `getattr(self, "_x", 默认)` 兜**——GeDialog/GeUserArea 的
    # 离线 stub 带 `__getattr__`，缺属性会返回一个假函数（真值），把"首次"分支整个吃掉。
    _REPAINT_ATTRS = ("toolbar_filler", "hsplit", "bottom_line2", "btn_set", "btn_split",
                      "btn_a", "btn_b", "btn_swap", "balance_lbl", "hist_label", "hist_col",
                      "free_chk", "zoom_label_top", "zoom_label_bottom", "center_area",
                      "nav_panel")
    _size_sig_last = None
    _size_chg_n = 0
    _size_pending = False

    def _size_sig(self):
        """面板"尺寸签名"= 工具条 filler 的当前宽高。它挂 `BFH_SCALEFIT`，宽度必然跟着窗口走。
        **这条每 300ms 跑一次，只准放已验证存在的调用**：`GetVisibleArea()` 本 build 有没有、
        返回什么**都还没实测**，r283 差点把它塞进这里（同一天 r283 已经因为"在回调里做没验的事"
        把插件开崩过一次），改成只在 `InitValues` 探一次。"""
        try:
            return "%dx%d" % (self.toolbar_filler.GetWidth(), self.toolbar_filler.GetHeight())
        except Exception as e:
            return "ERR:%s" % type(e).__name__

    def _repaint_all(self):
        """强制所有自绘区重画一遍。**只碰控件、不读数据**，且每个区单独 try
        （一个区抛不能连带后面的区都不刷，见 AGENTS.md 那条"一个 try 别堆多个绘制副作用"）。
        注意：`slot_cells` 是列表，**不能**把 "slot_cells[0]" 当属性名喂给 `getattr`——
        那样取到的是不存在的属性（离线 stub 还会返回假函数），所以列表单独展开成真对象。"""
        pairs = [(nm, getattr(self, nm, None)) for nm in self._REPAINT_ATTRS]
        pairs += [("slot_cells[%d]" % i, c) for i, c in enumerate(self.slot_cells)]
        for nm, a in pairs:
            try:
                if a is not None:
                    a.Redraw()
            except Exception as e:
                dbg("_repaint_all %s ERR %s: %s" % (nm, type(e).__name__, e))

    def _apply_frame_weights(self):
        """r161：右栏三框的**设计初始权重**（结构与数值必须与 CreateLayout 的两级网格一致）：
        外层 SCROLLIN [上块 +1 吃剩余 | 框3 -312 锁高贴底]；
        内层 TOP [框1 -160 锁高贴顶 | 历史 +1 吃本块剩余]；框3 内 PGRID [1.0 | -160]。
        只在 CreateLayout 调用——r159 的 RestoreLayout 钩子/Timer 守卫会在 C4D 重建
        布局时插权重导致右栏坍缩，r160 已撤销，勿再恢复。"""
        try:
            _fw = c4d.BaseContainer()
            _fw[c4d.GROUPWEIGHTS_PERCENT_H_CNT] = 2
            _fw[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 0] = 1.0      # 上块吃剩余
            _fw[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 1] = -230.0   # r176：框3 锁230 贴底（原312→230，2-3分割线下移、历史更高）
            self.GroupWeightsLoad(ID_GRP_SCROLLIN, _fw)
        except Exception as e:
            dbg("frame weights SCROLLIN ERR %s" % e)
        try:
            _ft = c4d.BaseContainer()
            _ft[c4d.GROUPWEIGHTS_PERCENT_H_CNT] = 2
            _ft[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 0] = -160.0   # r243：框1 导航器锁 160 贴顶（原 180；改初始高度只动这一行）
            _ft[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 1] = 1.0      # 历史吃本块剩余
            self.GroupWeightsLoad(ID_GRP_TOP, _ft)
        except Exception as e:
            dbg("frame weights TOP ERR %s" % e)
        try:
            _fp = c4d.BaseContainer()
            _fp[c4d.GROUPWEIGHTS_PERCENT_H_CNT] = 2
            _fp[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 0] = 1.0      # r176：提示词面板 +1 吸收剩余
            _fp[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 1] = -160.0   # r176：参考图+生成 固定160贴合内容→生成下方不再留白
            # r234 曾把两行都改成正比例 [70|160] 想让分隔条可拖，实测更差：
            # 拖它变成"整块内容跟着挪"，领导 r235 要求退回。结论见 docs/ui-layout.md 铁律。
            self.GroupWeightsLoad(ID_GRP_PGRID, _fp)
        except Exception as e:
            dbg("frame weights PGRID ERR %s" % e)
        try:
            self._frame_sig = "%r|%r|%r" % (
                self.GroupWeightsSave(ID_GRP_SCROLLIN),
                self.GroupWeightsSave(ID_GRP_TOP),
                self.GroupWeightsSave(ID_GRP_PGRID))
        except Exception:
            self._frame_sig = None

    # ---------- 布局 ----------
    def CreateLayout(self):
        # r286：`dbg` 挪到 `SetTitle` **之前**。原来这两行的顺序反着，万一 `SetTitle` 抛异常，
        # 日志表现就和"`Open()` 压根没走到 CreateLayout"一模一样，白排一轮。
        dbg("CreateLayout begin")
        self.SetTitle("AI 生图工作台 r353")
        self.GroupBegin(ID_GRP_MAIN, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # r60：主 group 子项间距设为 0（GroupSpace），消除 2009 group 和 HSplitLine 之间的间距。
        # GroupBorderSpace 只管 group 周围 padding（不管子项间距），GroupSpace 才管子项间距。
        self.GroupSpace(0, 0)
        # 顶工具条：一整条延伸（对比|A|B|交换 …… 设置）。
        # 中间 ToolBarFiller 把整条工具条染成同色，让观感是连续一条。
        self.GroupBegin(2009, c4d.BFH_SCALEFIT, 7)
        # r62：工具条按钮之间水平间距。GroupSpace 作用于本 group 的子项（5 按钮 + filler + 余额 + 设置），
        # 与主 group 的 GroupSpace(0,0) 是不同层级——那个只管 2009/HSplitLine/2090 三个大块。
        self.GroupSpace(TOOLBAR_BTN_GAP, 0)
        guihelp.attach_area(self, self.btn_split, ID_M_SPLIT,
                            c4d.BFH_LEFT | c4d.BFV_FIT, dbg, 28, 28)
        guihelp.attach_area(self, self.btn_a, ID_M_A,
                            c4d.BFH_LEFT | c4d.BFV_FIT, dbg, 28, 28)
        guihelp.attach_area(self, self.btn_b, ID_M_B,
                            c4d.BFH_LEFT | c4d.BFV_FIT, dbg, 28, 28)
        guihelp.attach_area(self, self.btn_swap, ID_M_SWAP,
                            c4d.BFH_LEFT | c4d.BFV_FIT, dbg, 28, 28)
        guihelp.attach_area(self, self.toolbar_filler, ID_FIL,
                            c4d.BFH_SCALEFIT | c4d.BFV_FIT, dbg, 0, 28)
        # r245：账单/余额文字，贴在「设置」左边。r261 改自绘 `BalanceLabelArea`——
        # 原生 AddStaticText 改不了颜色（领导要绿色），照 HistLabelArea 那套自绘标签做。
        # 更新走 `self.balance_lbl.text = ...; Redraw()`，只允许在主线程 Timer 里做。
        guihelp.attach_area(self, self.balance_lbl, ID_BALANCE,
                            c4d.BFH_RIGHT | c4d.BFV_FIT, dbg, 120, 28)
        # r66：恢复 SetBtnArea 设置图标按钮（attach 在 2009 group 内最后一项，BFH_RIGHT 贴右）
        guihelp.attach_area(self, self.btn_set, ID_TAB_SET,
                            c4d.BFH_RIGHT | c4d.BFV_FIT, dbg, 28, 28)
        self.GroupEnd()
        # r60：HSplitLine 移出 2009 group（不参与 6 列布局，按钮不被推走）。
        # 主 group GroupSpace(0,0) 消除与上方 2009 group 的子项间距，HSplitLine 紧贴按钮下方。
        # COL_LINE=(31,31,31) 与背景 (43,43,43) 差 12 色阶，1px 黑线可见。
        guihelp.attach_area(self, self.hsplit, ID_HSPLIT,
                            c4d.BFH_SCALEFIT | c4d.BFV_FIT, dbg, 0, 1)
        # 内容：左画布 + 右滚动列（r96 删中间垂直 splitter 线，领导要去掉）
        # r101：2090 改 1 列 = [内容行 2092 + 底部全宽线]，底部线成为内容区底行，
        # 不再排在 SCALEFIT 之后被挤 0 高（顶部线能出、底部线出不来的根因）。
        # r105：2090 改网格组 2 行 [内容行 2092 | 底部固定线]，底行用负权重=绝对高度，
        # 解决底部线排在 scalefit 内容后被挤 0 高、一直不显示的问题。
        # r112：2090 改 2 行 = [内容行 2092 | 底部条 ID_GRP_BOTTOMSTRIP(2324)]，底部条内部精确控制线+100% 间距
        #   （旧注释误写"2096"——2096 实为工具条 ID_M_B，勿再沿用该假号）
        self.GroupBegin(2090, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1, 2, "",
                        c4d.BFV_GRIDGROUP_ALLOW_WEIGHTS)
        # r67：消除 2090 group 4 周默认 padding（GroupBorderSpace 消除"内容到边界"距离）——
        # 解决"导航器到上面总有一大块距离"。主 group GroupSpace 不会传到子 group 内部。
        self.GroupBorderSpace(0, 0, 0, 0)
        # r119：撤销 r118 自定义把手（中间多一条线 + 拖不动），回到 2 列 [画布 | 右栏]。
        # 右栏列用负权重固定宽 → 缩放/左右拉窗口时右栏宽度不变、只画布变（领导定夺：不要可拖）。
        # r116：保留 BFV_SCALEFIT——内容行纵向填满 2090 行格（底部条由 2090 负权重行预留）。
        self.GroupBegin(2092, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 2, 0, "",
                        c4d.BFV_GRIDGROUP_ALLOW_WEIGHTS)
        # 左：大画布（r111：左下角 "100 %" 移出画布，放到底部全宽线下方，对齐 PV）
        self.GroupBegin(2008, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        guihelp.attach_area(self, self.center_area, ID_PREVIEW_MAIN,
                            c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, dbg, 0, 0)
        self.GroupEnd()

        # 右：两级网格 [上块(框1|历史) | 提示词区]。
        # r161：修复 r159/r160 的「结构(平铺3行) vs 权重(两级)」不匹配——
        # 恢复 r155~r157 验证过的两级配置，与 _apply_frame_weights() 严格对应：
        # 外层 SCROLLIN [上块 +1 吃剩余 | 框3 -312 锁高贴底]；
        # 内层 TOP [框1 -180 锁高贴顶 | 历史 +1 吃本块剩余]。
        self.GroupBegin(ID_GRP_SCROLLIN, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1, 2, "",
                        c4d.BFV_GRIDGROUP_ALLOW_WEIGHTS)
        # r116：给纵向间距——拖拽把手住在子项间隙里，行缝=0 则横向把手无处落脚 → 框间拖不动。
        # r117：领导要肉眼 2px。SDK 不暴露分隔条粗细（只随 GroupSpace），先试最小 1px 缝；
        # 若 1px 抓不住拖不动，回退到已验证可拖的 2px。
        self.GroupSpace(0, 1)
        self.GroupBorderSpace(0, 1, 0, 0)
        # r161：上块子网格 [框1 锁180 | 历史 +1 吃本块剩余]
        self.GroupBegin(ID_GRP_TOP, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1, 2, "",
                        c4d.BFV_GRIDGROUP_ALLOW_WEIGHTS)
        self.GroupSpace(0, 1)
        self.GroupBorderSpace(0, 0, 0, 0)
        # 右侧上半段：PV 导航器面板（导航器/柱状图 tabs + 底部缩放行）
        # r109：撤销 r108 的 BFH_LEFT+initw（group initw 只当最小值→框塌回内容宽、右边空）→ 恢复 SCALEFIT 填满
        # r115：加 BFV_SCALEFIT——网格"行"要可拖，行子项需纵向 scalefit（让行高由权重控制）
        self.GroupBegin(ID_NAV_PANEL, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # r69：消 ID_NAV_PANEL 左右/顶部 padding（NavPanel 顶部贴 ID_GRP_SCROLLIN 顶部 0 距离）
        # r97：底部留 5px，让"100 %"滑杆行离包围框底线 5px（框底往下挪一点）
        self.GroupBorderSpace(0, 0, 0, 5)
        # r94：给导航器块加 PV 同款原生包围框（BORDER_GROUP_IN 主题色，跟 C4D 皮肤走）。
        # 必须在 GroupBegin 之后、GroupEnd 之前调用——它框的是"当前正在定义的 group"。
        try:
            self.GroupBorderNoTitle(c4d.BORDER_GROUP_IN)  # r114：恢复包围框（r113 测试证明去掉也不会出行分隔条）
        except Exception as e:
            dbg("nav panel border err %s" % e)
        # r117：加 BFV_SCALEFIT——框1 变高时缩略图区吃掉多余高度，把"100%"缩放行顶到框底，
        # 拖框1 下边时 100% 那一栏跟着往下走（领导"框1往下走 100% 那栏也跟着走"）。
        guihelp.attach_area(self, self.nav_panel, ID_NAV_AREA,
                            c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, dbg, 0, 0)
        # 缩放行：ZoomLabelArea + AddSlider（r271 又把倒三角撤了，回到 r87 的两列）
        self.GroupBegin(ID_GRP_ZOOMROW, c4d.BFH_SCALEFIT, 2)
        # r97：左内缩 6px，让"100 %"离包围框左边 6px（领导"100% 往右缩进 6px"）
        # r98：右也留 6px，让滑杆不拉到框右内边、露出包围框右侧竖线（修"框右边缺一点"）
        self.GroupBorderSpace(6, 0, 6, 0)
        # r86：改自绘 ZoomLabelArea（文本居中 + 85×12 DU）——替代 AddEditText（不支持居中）。
        # r88：高度 18（= 上面 21 减 3px）；BFV_CENTER 防被 slider 行拉伸（r87 实锤拉到 21）
        guihelp.attach_area(self, self.zoom_label_top, ID_ZOOMTXT,
                            c4d.BFH_LEFT | c4d.BFV_CENTER, dbg, 85, 18)
        try:
            # r271：三角下架 → 滑杆拿回整列宽度（r269 曾为它让出 24px 才变短）
            self.AddSlider(ID_ZOOM, c4d.BFH_SCALEFIT)
        except Exception as e:
            dbg("zoom slider err %s" % e)
        self.GroupEnd()  # 关闭 ID_GRP_ZOOMROW（缩放行）
        # r73：删 GroupBorderNoTitle(BORDER_BLACK)——NavPanelArea.DrawMsg 现在自绘 4 周 31 灰线（r73），
        # 不再需要 native 黑框（之前 r68 加的）。Slider 仍保留在 ID_GRP_ZOOMROW（native 控件），
        # 不被 NavPanelArea 4 周框包——4 周框只包 tab + 内容区域。
        self.GroupEnd()  # 关闭 ID_NAV_PANEL（框1 导航器）
        # （ID_GRP_TOP 在框1 之前开组——它包住 导航器+历史 两框，见上方。）
        # r106：删 sp_f1f2 占位 + ID_GRP_AI 包裹层——三框直接作为网格组的 3 行，行分隔条可拖
        # 框2：历史（历史标签 + 列表 + 打开结果/打开目录）
        # r115：加 BFV_SCALEFIT——网格行可拖需纵向 scalefit
        # r122：框2 重排——大包围框不再包整个框2，改包「列头+列表」（名称上面→打开结果上面），
        # 历史 标签和 打开结果/打开目录 按钮都在框外（领导要 PV 同款分层）。
        self.GroupBegin(2207, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # r99：左右各留 6px，让列表/按钮等 native 控件不盖住包围框左右边线
        self.GroupBorderSpace(6, 4, 6, 5)
        # r123：恢复框2 外包围框（r122 误删）——领导要"历史→打开结果"原框保留，
        # r122 新加的 列头+列表 内框（HISTBOX）是套在它里面的第二层，两层并存。
        try:
            self.GroupBorderNoTitle(c4d.BORDER_GROUP_IN)
        except Exception as e:
            dbg("hist frame err %s" % e)
        # r124：「历史」改自绘加粗亮字（对齐 PV 选中 tab 观感，native 静态字改不了字重/颜色）
        self.GroupBegin(ID_LBL_HIST, c4d.BFH_SCALEFIT, 1)
        self.GroupBorderSpace(8, 0, 0, 0)
        guihelp.attach_area(self, self.hist_label, ID_HISTLBL,
                            c4d.BFH_SCALEFIT | c4d.BFV_FIT, dbg, 0, 16)
        self.GroupEnd()
        # r122：列头+列表 大包围框（BFV_SCALEFIT 吃多余高 → 按钮始终贴在框正下方）
        self.GroupBegin(ID_GRP_HISTBOX, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        try:
            self.GroupBorderNoTitle(c4d.BORDER_GROUP_IN)
        except Exception as e:
            dbg("hist box border err %s" % e)
        # r124：边框内边距归零——历史区贴住大框内缘，列头竖线/横线与大框相连不成双线
        self.GroupBorderSpace(0, 0, 0, 0)
        # r117：ID_GRP_HISTIN 补 BFV_SCALEFIT——之前只有 hist_col 带 BFV_SCALEFIT 但它父包装层
        # 不带，多余高度停在包装层外没传到列表 → 按钮不跟框底走。父层也 scalefit 才顶得下去。
        self.GroupBegin(ID_GRP_HISTIN, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # r117：加 BFV_SCALEFIT——框2 变高时历史列表吃掉多余高度，把"打开结果/打开目录"
        # 按钮行顶到框底，拖框2 下边时两个按钮跟着往下走（领导"框2往下 那两个按钮一起走"）。
        guihelp.attach_area(self, self.hist_col, ID_HISTCOL,
                            c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, dbg, 0, 0)
        self.GroupEnd()
        self.GroupEnd()  # 关闭 ID_GRP_HISTBOX（列头+列表 大包围框）
        # r211：历史四按钮改为「贴左不拉伸」——领导"拉宽左栏时这四钮别拉伸，向左靠齐"。
        # 组 2063 改 BFH_LEFT（按内容宽贴左），每钮 BFH_LEFT + w=0（自然宽），
        # 沿用本文件 ID_BTN_SAVE/ID_BTN_WRAP 的既有写法。列变宽时右侧留白，列变窄时不再压扁文字。
        # r326 加过第五颗「重取结果」，**r327 按领导要求撤掉**（他不要那颗钮）。
        # 能力没丢：任务号照样存进历史记录与 `history/tasks.json`，`api.refetch_task` 也留着 ——
        # 复活条件写在 `docs/integrations.md`「任务号必须留底」那一节末尾。
        self.GroupBegin(2063, c4d.BFH_LEFT, 4)
        self.AddButton(ID_BTN_OPENRESULT, c4d.BFH_LEFT, 0, 0, "打开大图")
        self.AddButton(ID_BTN_OPENDIR, c4d.BFH_LEFT, 0, 0, "打开目录")
        self.AddButton(ID_BTN_RERUN, c4d.BFH_LEFT, 0, 0, "载入这条")
        self.AddButton(ID_BTN_GOCAM, c4d.BFH_LEFT, 0, 0, "回机位")
        self.GroupEnd()
        self.GroupEnd()  # 关闭 2207（框2）
        self.GroupEnd()  # 关闭 ID_GRP_TOP（上块：框1+历史）
        # r161：上块与 框3 之间的外层行分隔条（框3 锁312 贴底）
        # 框3：提示词 → 生成整块
        # r123：框3 恢复外包围框——r122 把框3 直接改成网格后边框画不出来
        # （实测 ALLOW_WEIGHTS 网格组不吃 GroupBorderNoTitle），领导要原框（提示词→生成；r305 起「导入PS」已删，这块的右端就是生成那一排）。
        # 改为：外壳 plain group 画边框，里面套 PGRID 网格承载可拖分隔条。
        self.GroupBegin(ID_GRP_PROMPTBOX, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # r99：左右各留 6px，让多行输入框/槽区/下拉等 native 控件不盖住包围框左右边线
        self.GroupBorderSpace(6, 4, 6, 5)
        try:
            self.GroupBorderNoTitle(c4d.BORDER_GROUP_IN)
        except Exception as e:
            dbg("prompt frame err %s" % e)
        # r122：内层 2 行网格 [提示词面板 | 参考图+生成包装组]——提示词下方原生可拖分隔条。
        # r149：**输入框初始 ≈4 行、内部分隔条可拖**（领导"我的意思是初始高度4行"）——
        # 撤销 r148 的锁死：输入框/2221 恢复 BFV_SCALEFIT，初始比例由 PGRID 权重调
        # （见下方 GroupWeightsLoad [100,460] ≈ 默认窗口下 4 行）。初始比例随窗口高度略有浮动，
        # 拖 提示词↔参考图 分隔条可随时改。
        self.GroupBegin(ID_GRP_PGRID, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1, 2, "",
                        c4d.BFV_GRIDGROUP_ALLOW_WEIGHTS)
        self.GroupSpace(0, 2)
        # 提示词面板（行0：可伸缩）
        self.GroupBegin(2221, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        # r99：提示词标签右移 8px 对齐
        # r128：提示词标签行加「自动折行」按钮（原生不折无空格中文，一键插硬换行看全文）
        self.GroupBegin(ID_LBL_PROMPT, c4d.BFH_SCALEFIT, 4)
        self.GroupBorderSpace(8, 0, 0, 0)
        self.AddStaticText(2021, c4d.BFH_LEFT, 0, 0, "提示词", 0)
        self.AddButton(ID_BTN_WRAP, c4d.BFH_LEFT, 58, 0, "自动折行")
        # r266：**贴右的配方**——`BFH_RIGHT` 写在 `GroupBegin` 上不生效（c4d-api-reality.md 已记），
        # 所以中间塞一根会伸长的空静态文字当顶撑，把后面的勾选框推到行尾。
        # 这样拖动左右栏分隔条把右栏拉宽/推窄，勾选框始终贴着行的右端，不会退回「自动折行」旁边。
        self.AddStaticText(ID_LBL_FREEPUSH, c4d.BFH_SCALEFIT, 0, 0, "", 0)
        # r264：「开启自由模式」挂自绘区 `FreeChkArea`（原生勾选框真名是 `AddCheckbox` 小写 b，
        # r265 的 `dir()` 探测翻的案；自绘版已实测能用，不换）。
        # 这一行探测留着：r266 靠它确认 `gui.ShowPopupMenu` **不存在**、`ShowPopupDialog` 是 Private，
        # 于是把两处"点了没反应"的菜单全改成轮换。等这里扫不出新东西就删。
        try:
            dbg("dlg 勾选类 API: %s" % [m for m in dir(self)
                                        if any(k in m.lower()
                                               for k in ("check", "bool", "toggle"))])
            dbg("gui 菜单类 API: %s" % [m for m in dir(gui)
                                        if any(k in m.lower()
                                               for k in ("menu", "popup", "list"))])
        except Exception as e:
            dbg("API 探测 ERR %s" % e)
        # r267：**贴右**（`BFH_RIGHT` 写在控件上是有效的，工具条余额 `ID_BALANCE` 就是这么贴右的；
        # 写在 `GroupBegin` 上才不生效）。配合上面的"内容右对齐"，文字右端就顶到行的右边缘。
        guihelp.attach_area(self, self.free_chk, ID_CHK_FREE,
                            c4d.BFH_RIGHT | c4d.BFV_FIT, dbg,
                            FreeChkArea.W, FreeChkArea.H)
        self.GroupEnd()
        # r127：撤销 r125 的 DR_MULTILINE_NO_SCROLLBARS——它虽然去掉了横向滚动条，
        # 但连输入框的边框和深色底一起去掉了（领导"文本框没有框跟颜色了，都是一个色"）。
        # 恢复可见框优先，代价是长行超宽时横向滚动条会回来。WORDWRAP 保留（英文/带空格文本能折行）。
        # r149：高度不再锁死——初始 ≈4 行（由 PGRID 行权重定），内部分隔条可拖改高。
        self.AddMultiLineEditText(ID_PROMPT,
                                  c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 0, 48,
                                  c4d.DR_MULTILINE_WORDWRAP)
        self.GroupEnd()
        # r122：行1 包装组 = 参考图 + 生成（分隔条下方整块）
        self.GroupBegin(ID_GRP_GENREF, c4d.BFH_SCALEFIT | c4d.BFV_SCALEFIT, 1)
        self.GroupSpace(0, 2)
        # 参考图面板（label + 槽区 + 4 按钮）
        self.GroupBegin(2222, c4d.BFH_SCALEFIT, 1)
        # r99：参考图标签右移 8px 对齐
        self.GroupBegin(ID_LBL_REF, c4d.BFH_SCALEFIT, 1)
        self.GroupBorderSpace(8, 0, 0, 0)
        self.AddStaticText(2022, c4d.BFH_LEFT, 0, 0,
                           "参考图（1锁构图｜2场景+光影｜3材质｜4独立光影可空）", 0)
        self.GroupEnd()
        # r101：6 个独立可点槽（替代单块 SlotArea，规避对话框坐标 bug + 做 1:1）
        # r117：行 + 槽都改 BFH_LEFT——右列拖宽时槽保持 48 自然方框靠左、右边留白，不铺满
        self.GroupBegin(ID_SLOT_ROW, c4d.BFH_LEFT, 6)
        for i in range(6):
            guihelp.attach_area(self, self.slot_cells[i], ID_SLOT_BASE + i,
                                c4d.BFH_LEFT | c4d.BFV_FIT, dbg, 48, 48)
        self.GroupEnd()
        # r117：行改 BFH_LEFT + 按钮固定宽——右列拖宽时靠左留白，不铺满
        self.GroupBegin(2037, c4d.BFH_LEFT, 4)
        # r172：原生按钮文字本就是主题亮白（=C4D 截图那种），要圆角+该色→用原生；+参考 退回原生 AddButton
        self.AddButton(ID_BTN_ADDREF, c4d.BFH_LEFT, 52, 0, "+参考")
        self.AddButton(ID_BTN_PASTE, c4d.BFH_LEFT, 52, 0, "粘贴")
        self.AddButton(ID_BTN_DELREF, c4d.BFH_LEFT, 52, 0, "删除")
        self.AddButton(ID_BTN_CLRREF, c4d.BFH_LEFT, 52, 0, "清空")
        self.GroupEnd()
        self.GroupEnd()
        # 生成面板（4 参数 combo + 生成按钮 + 收尾 2 按钮）
        self.GroupBegin(2255, c4d.BFH_SCALEFIT, 1)
        # r178：回一排——2045 组 4 列 BFH_LEFT，模型/比例/分辨率/张数 同一行
        self.GroupBegin(2045, c4d.BFH_LEFT, 4)
        self.AddComboBox(ID_COMBO_MODEL, c4d.BFH_LEFT, 120, 0)
        self.AddComboBox(ID_COMBO_RATIO, c4d.BFH_LEFT, 64, 0)
        self.AddComboBox(ID_COMBO_QUAL, c4d.BFH_LEFT, 52, 0)
        self.AddComboBox(ID_COMBO_COUNT, c4d.BFH_LEFT, 60, 0)
        self.GroupEnd()
        # r305：删掉同排的「导入PS」（领导判定鸡肋——它只是拿 Photoshop 把结果图当文件打开，
        # 和「打开目录」再双击没差别，也不会塞进正在编辑的文档）。2093 这个号就此空出来，别复用前先 grep。
        self.GroupBegin(2055, c4d.BFH_LEFT, 1)
        self.AddButton(ID_BTN_GEN, c4d.BFH_LEFT, 72, 0, "生成")
        self.GroupEnd()
        self.GroupEnd()  # 关闭 2255
        self.GroupEnd()  # 关闭 ID_GRP_GENREF（参考图+生成）
        self.GroupEnd()  # 关闭 ID_GRP_PGRID（提示词/参考图+生成 可拖网格）
        self.GroupEnd()  # 关闭 ID_GRP_PROMPTBOX（框3）
        self.GroupEnd()  # 关闭 ID_GRP_SCROLLIN（三行平铺 [框1|历史|提示词区] 网格组）
        # r158：三行均正权重 [导航器 158 | 历史 180 | 提示词区 400]（原初始比例）。
        # 拖 1↔2 分隔条 → 导航器/历史 互换；拖 2↔3 分隔条 → 历史/提示词区 互换；框3 底边恒贴底。
        # 固有特性：历史压到最小高（约100px）后继续拖会挤占提示词区（C4D 原生溢出）。
        # r159：权重应用统一走 _apply_frame_weights()——C4D 会在 CreateLayout 之后做布局恢复
        # （重挂控件+应用旧拖拽权重）覆盖这里设的值，故 RestoreLayout 后与 Timer 守卫还会重申。
        self._apply_frame_weights()
        self.GroupEnd()  # 关闭 2092（内容行：画布 + 右列）
        # r119：2092 两列权重——[画布 正(吃剩余) | 右栏 -316 固定宽]。
        # 右栏负权重=绝对像素宽 → 缩放/左右拉窗口时右栏 316px 不变、只有画布吸收（分隔条不可拖）。
        try:
            _w = c4d.BaseContainer()
            _w[c4d.GROUPWEIGHTS_PERCENT_W_CNT] = 2
            _w[c4d.GROUPWEIGHTS_PERCENT_W_VAL + 0] = 1084.0
            _w[c4d.GROUPWEIGHTS_PERCENT_W_VAL + 1] = -316.0
            self.GroupWeightsLoad(2092, _w)
        except Exception as e:
            dbg("lr weights err %s" % e)
        # r101：底部全宽线放进 2090 作底行（BFH_SCALEFIT 横跨左右两栏），
        # 不再挂在 ID_GRP_MAIN 层做 trailing fit（那样会被 SCALEFIT 内容挤成 0 高）。
        # r115：底部条 ID_GRP_BOTTOMSTRIP = [全宽线 | 4px | 100%(左缩5px) | 3px]，线到窗口底合计 ~26px
        self.GroupBegin(ID_GRP_BOTTOMSTRIP, c4d.BFH_SCALEFIT, 1)
        self.GroupSpace(0, 4)                # 线到 100% 之间 4px
        self.GroupBorderSpace(0, 0, 0, 3)    # 100% 到窗口最底 3px
        guihelp.attach_area(self, self.bottom_line2, ID_BOTTOM_LINE2,
                            c4d.BFH_SCALEFIT | c4d.BFV_FIT, dbg, 0, 1)
        # r115：100% 右移 5px（包一层左内缩，线保持全宽）
        # r183：100% 右边加状态文本（用时/尺寸/文件大小）；顺带修好 ID_STATUS 从未入布局导致状态看不见的老 bug
        self.GroupBegin(ID_ZOOMPC_WRAP, c4d.BFH_SCALEFIT, 2)
        self.GroupBorderSpace(5, 0, 0, 0)
        self.GroupSpace(8, 0)
        guihelp.attach_area(self, self.zoom_label_bottom, ID_ZOOMPC,
                            c4d.BFH_LEFT | c4d.BFV_FIT, dbg, 85, 18)
        # r271：底部这个倒三角也下架（领导："还是去掉两个倒三角吧 好丑"），回到 [100 %][状态] 两列
        self.AddStaticText(ID_STATUS, c4d.BFH_SCALEFIT | c4d.BFV_CENTER, 0, 0, "就绪", 0)
        self.GroupEnd()  # 关闭 100%+状态 行
        self.GroupEnd()  # 关闭 ID_GRP_BOTTOMSTRIP 底部条
        self.GroupEnd()  # content（关闭 2090）
        # r116：2090 行权重——row0 内容填满(正权重)，row1 底部条固定绝对高。
        # 负权重的「绝对值 = 像素高」：r112 误用 -1.0 → 底部条被钉成 1px，
        # debug.log 实锤 bottom_line2 / 底部 ZoomLabelArea 完全不绘制（被挤没）。
        # 改成 -26.0 → 底部条固定 26px 贴窗口底，内容行 scalefit 吃掉其余高度并随之拉伸。
        try:
            _rw = c4d.BaseContainer()
            _rw[c4d.GROUPWEIGHTS_PERCENT_H_CNT] = 2
            _rw[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 0] = 1.0
            _rw[c4d.GROUPWEIGHTS_PERCENT_H_VAL + 1] = -26.0
            self.GroupWeightsLoad(2090, _rw)
        except Exception as e:
            dbg("bottom line weights err %s" % e)
        self.GroupEnd()  # main
        # r326（体检报告·结构性 1）：**建窗末尾作废所有"只在变了时才调控件"的差异缓存**。
        # 状态挂在常驻的 `GeDialog` 实例上（`AiCmd.dlg` 跨关窗/开窗活着），控件却每次开窗由 C4D
        # 重建 —— 缓存留着旧值，新控件的显示跟它一比"没变"，于是永远不下发。
        # S5（按钮写「生成」、点下去停的是正在跑那一单）就是这一族，r325 是靠拆掉「停止」才消的，
        # 根因还在。以后再加任何差异缓存，**必须在这里登记一行**，不然就是下一个 S5。
        self._ui_caches_reset()
        dbg("CreateLayout end")
        return True

    def _ui_caches_reset(self):
        """作废"上次下发给控件的值"那份缓存 —— 控件刚被 C4D 重建，缓存里全是旧值。"""
        # 余额：`Timer` 里 `_bt != _bal_shown` 才刷自绘标签，不清就在新窗口里显示上一次的文字
        self._bal_shown = None
        try:
            self.balance_lbl.text = ""
        except Exception as e:
            dbg("作废余额缓存 ERR %s: %s" % (type(e).__name__, e))
        n = getattr(self, "_ui_reset_n", 0) + 1
        self._ui_reset_n = n
        if n <= 5:      # 每次开框一条，够看出"缓存确实被清过"；后面靠 `_bal_shown` 自己说话
            dbg("建窗末尾已作废差异缓存 第%d次" % n)

    def InitValues(self):
        # r326（体检报告 S2）：配置读不出来这件事**必须当场说**，不能只写在日志里。
        # 不说，用户看到的就是"Key 和地址怎么又空了"，然后随手点两下把默认值写回盘 —— 
        # 那才是真配置彻底救不回来的时刻。此后所有自动落盘都被 `_save_cfg` 拒掉。
        if self.cfg_err:
            self.status("config.json 读不出来（%s）—— 本次不会自动改写它，"
                        "要恢复请在设置里重填并保存" % self.cfg_err)
            self._alert("配置文件读不出来：\n%s\n\n面板现在显示的是默认值（地址与 Key 都是空的）。"
                        "\n\n在修好这个文件之前，本插件**不会自动写** config.json，"
                        "所以不会把你原来的 Key 覆盖掉。\n"
                        "恢复办法二选一：\n"
                        "① 点右上角「设置」，重填地址与 Key 并保存（旧文件会先改名留底）；\n"
                        "② 自己用记事本打开插件目录里的 config.json，把格式改对，再重启 C4D。"
                        % self.cfg_err)
        self.fill_combos()
        self._load_history_ui()
        # r338：老记录补真实宽高。**必须在第一帧画之前**（`_history_clicked` 会连着刷列表），
        # 也必须在 `_load_history_ui()` 之后 —— 历史是那里读进来的。
        self._backfill_dims()
        if self.history:
            self._history_clicked(0)
        # r337：**必须在 `_load_history_ui()` 之后** —— 是那里把 `tasks.json` 里的任务号挂回记录、
        # 并把占位行判成「已中断」的；早一步跑就一条候选都收集不到。
        self._refetch_interrupted()
        self.update_status()
        self.SetTimer(300)
        # ---------- r283b 取证三连（只在开框时跑一次，绝不放进绘制/消息回调） ----------
        # 残帧那张截图量出来是**开框尺寸**（1400x894），说明"尺寸变了"这个触发条件可能不成立，
        # 更像"被盖住再露出来时 C4D 没重绘"。这三条分别回答：有没有整窗重绘入口 / 顶栏区摆在哪儿 /
        # 有没有第二个能拿到尺寸的入口。r283 因为把 `dir(c4d)` 全扫放进了消息回调，直接把插件开崩过
        # （`Open()` 之后一行日志都没有），所以这一轮**只查白名单、只在 InitValues 跑**。
        try:
            dbg("dlg 重绘类 API: %s" % sorted(n for n in dir(self) if "draw" in n.lower()))
        except Exception as e:
            dbg("dlg 重绘 API 探测 ERR %s: %s" % (type(e).__name__, e))
        try:
            # r284 探的是无参调用 → `TypeError: Required argument 'scrollgroupid' (pos 1) not found`。
            # 这条异常本身就是收获：**这个 API 在**，而且第一个参数是 group ID。0 = 对话框根。
            va = self.GetVisibleArea(0)
            dbg("dlg GetVisibleArea(0) = %r type=%s" % (va, type(va).__name__))
        except Exception as e:
            dbg("dlg GetVisibleArea(0) ERR %s: %s" % (type(e).__name__, e))
        try:
            # r288：这条探测换成真正有用的那半边——**区级 `Sized` 在不在**。
            # （原来探的 `LayoutChanged` 已查明不是整窗重绘入口，是"某个动态 group 结构变了"的通知，
            # 真机调用报 `TypeError: Required argument 'id'`，代码里已不再用它。）
            dbg("GeUserArea.Sized 在否=%s 离屏缓冲=%s"
                % (hasattr(gui.GeUserArea, "Sized"), _USE_OFFSCREEN))
        except Exception as e:
            dbg("GeUserArea.Sized 探测 ERR %s: %s" % (type(e).__name__, e))
        try:
            dbg("顶栏 filler：%dx%d @对话%s" % (self.toolbar_filler.GetWidth(),
                                               self.toolbar_filler.GetHeight(),
                                               _area_org(self.toolbar_filler)))
        except Exception as e:
            dbg("顶栏位置取证 ERR %s: %s" % (type(e).__name__, e))
        try:
            # r313 探、r314 用：就是这一行打出了真名 —— 本 build 的 `GeUserArea` 有
            # `SetClippingRegion` / `ClearClippingRegion`，只是**不叫 `ClipRegion`**（C++ 层那个名字），
            # 所以 r312 按 `ClipRegion` 去 `getattr` 拿到 None、误判成"没有裁切原语"。
            # `HistColumnArea._clip_rect()` 已改用真名。探测留着（只在开框跑一次）：
            # 换 build 或改名时它还是第一道凭据。
            dbg("hist 裁剪类 API: %s" % sorted(
                n for n in dir(self.hist_col)
                if "clip" in n.lower() or "region" in n.lower()))
        except Exception as e:
            dbg("hist 裁剪 API 探测 ERR %s: %s" % (type(e).__name__, e))
        # r327 取证（只在开框跑一次，符合"不许进消息回调"那条红线）：
        # 撤销参考图想做成真正的 **Ctrl+Z**，就得能读到修饰键。本 build 有没有这条路，
        # 由这一行给答案 —— 下次看日志里 `修饰键探针` 那条就知道该不该把文案改成 Ctrl+Z。
        try:
            _mods = sorted(n for n in dir(c4d)
                           if "MODIFIER" in n.upper() or n.upper().startswith("KEYMOD"))
            _fns = [n for n in ("GetInputMod", "GetInputModifiers", "CheckKeyboardMod")
                    if getattr(c4d.gui, n, None) is not None]
            dbg("修饰键探针: c4d 常量=%s gui 函数=%s BFM_INPUT_MODIFIERS=%r"
                % (_mods[:12], _fns, getattr(c4d, "BFM_INPUT_MODIFIERS", None)))
        except Exception as e:
            dbg("修饰键探针 ERR %s: %s" % (type(e).__name__, e))
        try:
            # r326 挂的 `Close` 到底会不会被回调，这里先把"有没有这个方法"记下来；
            # 真正的凭据还是关一次面板看有没有 `MainDialog Close`。
            dbg("GeDialog.Close 在否=%s" % hasattr(gui.GeDialog, "Close"))
        except Exception as e:
            dbg("Close 探测 ERR %s: %s" % (type(e).__name__, e))
        # r340：原来这里打的是 `len(api.MODELS)` —— 那个常量 r340 已删（它那串模型名
        # 与 `MODEL_CAPS` 早已不是同一批），换成**现役**的能力表条数。
        dbg("InitValues caps=%d hist=%d" % (len(api.MODEL_CAPS), len(self.history)))
        return True

    def fill_combos(self):
        try:
            self.FreeChildren(ID_COMBO_MODEL)
            for i, cap in enumerate(api.MODEL_CAPS):
                self.AddChild(ID_COMBO_MODEL, i, cap["name"])
            want = self.cfg.get("model", "")
            sel = next((i for i, c in enumerate(api.MODEL_CAPS)
                        if c["name"] == want), 0)
            self.SetInt32(ID_COMBO_MODEL, sel)
            self._rebuild_param_combos(sel)
            self.FreeChildren(ID_COMBO_COUNT)
            for i, n in enumerate(api.COUNTS):
                self.AddChild(ID_COMBO_COUNT, i, "%d张" % n)
            c = self.cfg.get("count", 1)
            if c in api.COUNTS:
                self.SetInt32(ID_COMBO_COUNT, api.COUNTS.index(c))
        except Exception as e:
            # r319：这里抛过就是"下拉框是空的/参数没填上"，而 `print_exc` 不进 debug.log
            # —— 现象只剩"生成的参数跟选的不一样"，查的人完全不知道有一步早就失败了。
            dbg("fill_combos ERR %s: %s" % (type(e).__name__, e))
            traceback.print_exc()

    def _model_cap(self, idx):
        caps = api.MODEL_CAPS
        if not (0 <= idx < len(caps)):
            idx = 0
        return caps[idx]

    def _cur_model_idx(self):
        try:
            return int(self.GetInt32(ID_COMBO_MODEL))
        except Exception:
            return 0

    @staticmethod
    def _combo_lists(cap):
        """某个模型的两条下拉候选 → `(比例值列表, 画质标签列表)`。
        比例存**原始值**（`"auto"` / `"1:1"`），画质存**显示标签**（`"1K"`）。
        `_rebuild_param_combos` / `_remember_params` 共用这一个判据 ——
        以前两处各写一遍 `if cap["kind"]=="ar"`，写歪一处存的就和显示的不是一回事。"""
        if not cap:
            return [], []
        if cap.get("kind") == "ar":
            return (list(cap.get("ratios") or []),
                    [lbl for (lbl, _v) in (cap.get("resolutions") or [])])
        return (list(cap.get("sizes") or []), list(cap.get("qualities") or ["默认"]))

    @staticmethod
    def _pick_idx(lst, want, default):
        """在候选里找该选哪个下标：要的值在就用它 → 不在用该模型默认 → 默认也没有才 0。"""
        if want and want in lst:
            return lst.index(want)
        if default and default in lst:
            return lst.index(default)
        return 0

    def _remember_params(self):
        """把主面板『比例 / 画质 / 张数』三个下拉的当前选择写进 config（r305）。
        ⚠ r327 换判据：**不能用 `GetString(ID_COMBO_RATIO)`**。真机日志实锤
        （`debug.log` 09-29 15:51:56 `记住参数 ratio='' quality='' count=1`）——
        本 build 的 `GetString` 对 ComboBox 拿不到选中项文字，于是"记住比例/画质"
        从 r305 起一直在存空串，下次开面板自然回默认。领导报的"不会记住选好的比例"就是它。
        现在改成"当前模型的候选表 + 选中下标"反查真实值，全程不碰 `GetString`。"""
        try:
            r_list, q_list = self._combo_lists(self._model_cap(self._cur_model_idx()))
            ri = self.GetInt32(ID_COMBO_RATIO)
            qi = self.GetInt32(ID_COMBO_QUAL)
            self.cfg["ratio"] = r_list[ri] if 0 <= ri < len(r_list) else ""
            self.cfg["quality"] = q_list[qi] if 0 <= qi < len(q_list) else ""
            ci = self.GetInt32(ID_COMBO_COUNT)
            if 0 <= ci < len(api.COUNTS):
                self.cfg["count"] = api.COUNTS[ci]
            self._mark_cfg("ratio", "quality", "count")
            if self._save_cfg("记参数"):
                dbg("记住参数 ratio=%r quality=%r count=%s"
                    % (self.cfg["ratio"], self.cfg["quality"], self.cfg.get("count")))
        except Exception as e:
            dbg("记参数失败 %s: %s" % (type(e).__name__, e))

    def _rebuild_param_combos(self, model_idx, keep=False):
        """按选中模型重建『比例/尺寸』与『分辨率/画质』两个下拉。
        `keep=True` 只用在**换模型**那一刻：领导 r327 定"模型和比例不用联动，都是分开渲的"。
        原来这里一律拿 cfg 里的值重填，现象就是"选完模型，比例那一格自己跳走了"。
        现在优先保住眼下选着的那一项；新模型没有这个值时才退回它的默认，并在状态栏说一声。"""
        try:
            old_r = old_q = None
            old_idx = getattr(self, "_param_model_idx", None)
            if keep and old_idx is not None:
                orl, oql = self._combo_lists(self._model_cap(old_idx))
                try:
                    _i = self.GetInt32(ID_COMBO_RATIO)
                    _j = self.GetInt32(ID_COMBO_QUAL)
                    old_r = orl[_i] if 0 <= _i < len(orl) else None
                    old_q = oql[_j] if 0 <= _j < len(oql) else None
                except Exception as ie:
                    dbg("换模型取旧选项 ERR %s: %s" % (type(ie).__name__, ie))
            cap = self._model_cap(model_idx)
            r_list, q_list = self._combo_lists(cap)
            if cap.get("kind") == "ar":
                r_def = cap.get("default_ratio")
                q_def = cap.get("default_resolution")
            else:
                r_def = cap.get("default_size")
                q_def = cap.get("default_quality") or (q_list[0] if q_list else None)
            self.FreeChildren(ID_COMBO_RATIO)
            for i, s in enumerate(r_list):
                self.AddChild(ID_COMBO_RATIO, i, _ratio_label(s))
            self.SetInt32(ID_COMBO_RATIO, self._pick_idx(
                r_list, old_r if keep else str(self.cfg.get("ratio") or ""), r_def))
            self.FreeChildren(ID_COMBO_QUAL)
            for i, s in enumerate(q_list):
                self.AddChild(ID_COMBO_QUAL, i, s)
            self.SetInt32(ID_COMBO_QUAL, self._pick_idx(
                q_list, old_q if keep else str(self.cfg.get("quality") or ""), q_def))
            self._param_model_idx = model_idx
            if keep and ((old_r is not None and old_r not in r_list)
                         or (old_q is not None and old_q not in q_list)):
                self.status("这个模型没有刚才那个比例/画质，已退回它的默认值")
            dbg("重建参数下拉 model=%d ratio=%r quality=%r keep=%s"
                % (model_idx,
                   r_list[self.GetInt32(ID_COMBO_RATIO)] if r_list else None,
                   q_list[self.GetInt32(ID_COMBO_QUAL)] if q_list else None, keep))
        except Exception as e:
            dbg("_rebuild_param_combos ERR model_idx=%r %s: %s"
                % (model_idx, type(e).__name__, e))
            traceback.print_exc()

    # ---------- 事件 ----------
    def Command(self, id, msg):
        dbg("Command id=%r" % (id,))
        try:
            return self._command(id, msg)
        except Exception as e:
            self.status("出错：%s" % e)
            dbg("Command EXC id=%r: %r" % (id, e))
            traceback.print_exc()
            return True

    # ---------- 事件回调 ----------
    def _on_settings_click(self):
        # r64：完整 dbg 诊断各阶段——确认 SetBtnArea.InputEvent 是否触发 _on_settings_click
        dbg("_on_settings_click called")
        try:
            self._open_settings()
        except Exception as e:
            dbg("_on_settings_click except %s" % e)
            self.status("设置打开失败：%s" % e)
            traceback.print_exc()

    def _wrap_prompt(self):
        """r128：提示词一键折行。原生 WORDWRAP 只按词边界断行、中文没空格不折，
        这里按框宽插硬换行（换行符对 AI 出图等同空白，不影响出图），让长提示词能整屏看。
        优先在标点/空格处断句，找不到就硬断。"""
        try:
            t = self.GetString(ID_PROMPT) or ""
        except Exception as e:
            # r326：以前直接 `return`，于是"点折行没反应"连一行日志都没有。
            _err_once("折行读提示词", e)
            self.status("折行没做成：读不到提示词框（%s），原因看 debug.log" % type(e).__name__)
            return
        if not t.strip():
            self.status("提示词为空，无需折行")
            return
        per = 44                                   # 显示宽度预算 ≈290px 框宽（半角为单位）
        brk = "，。、；！？：,.;:!? "

        def _w(ch):                                # 汉字/全角算 2 单位，半角算 1
            return 2 if ord(ch) > 0x2E80 else 1

        out = []
        line = ""
        lw = 0
        for ch in t:
            if ch == "\n":                         # 保留用户手动换行
                out.append(line)
                line = ""
                lw = 0
                continue
            line += ch
            lw += _w(ch)
            if lw >= per:
                cut = 0
                cw = 0
                # 回看最近 16 字符找标点/空格断点（英文不腰斩），且断点前至少留 8 单位
                for k in range(len(line) - 1, max(len(line) - 16, -1), -1):
                    cw += _w(line[k])
                    if line[k] in brk and (cw + 8) <= lw:
                        cut = k + 1
                        break
                if cut > 0:
                    out.append(line[:cut])
                    line = line[cut:]
                else:
                    out.append(line)
                    line = ""
                lw = sum(_w(c) for c in line)
        if line:
            out.append(line)
        try:
            self.SetString(ID_PROMPT, "\n".join(out))
            self.status("已按框宽折成 %d 行" % len(out))
        except Exception as e:
            self.status("折行失败：%s" % e)

    def Message(self, type, data):
        """r132：对话框级键盘探针。r129 实测自绘控件（GeUserArea）收不到 IME 中文字符；
        若输入法字符其实是发给**对话框**的，这里能抓到 → 自绘编辑器还能靠"对话框转发"救活。
        只记日志（限 30 条防刷屏），不改任何行为。
        **r286 删掉了 r283 加的"前 40 条消息号"取证**：它依赖导入期的 `c4d` 反查表（已一并删），
        而且 09-23 实测本 build 压根不调 `GeDialog.Message`（面板完整可用的会话里 `dlg.Message` 0 命中）。"""
        try:
            if type == c4d.BFM_INPUT_KEYBOARD:
                # r244：删掉了这里的 `_try_hotkey`（Alt+G / Alt+V）。领导拍板不做——
                # 它依赖本 build 不存在的 BFM_INPUT_KEYCODE，且对话框 Message 压根收不到键盘
                # （全量 debug.log `dlgKEY` / `hotkey key=` 均 0 命中），从 r164 起就没生效过。
                # 这里曾挂过对话框级 Delete 兜底（r219），已删：本 build 无 BFM_INPUT_KEYCODE，
                # 且 debug.log 全量 0 条 dlgKEY —— 对话框 Message 根本收不到键盘事件，
                # 所以"再补对话框级兜底"这条路是死的。删除只走 HistColumnArea -> _delete_key()。
                cnt = getattr(self, "_keylog_n", 0)
                if cnt < 30:
                    self._keylog_n = cnt + 1
                    vals = []
                    for kn in ("BFM_INPUT_CHANNEL", "BFM_INPUT_VALUE", "BFM_INPUT_KEYCODE",
                               "BFM_INPUT_ASCII", "BFM_INPUT_CHARACTER"):
                        k = getattr(c4d, kn, None)
                        if k is None:
                            continue
                        try:
                            vals.append("%s=%d" % (kn, data.GetInt32(k)))
                        except Exception:
                            pass
                    ch = "-"
                    try:
                        v = data.GetInt32(c4d.BFM_INPUT_CHANNEL)
                        if 0 < v < 0x110000:
                            ch = chr(v)
                    except Exception:
                        pass
                    dbg("dlgKEY n=%d " % (cnt + 1) + " ".join(vals) + " ch=%r" % ch)
        except Exception:
            pass
        return gui.GeDialog.Message(self, type, data)

    def _command(self, id, msg):
        # r177：切换模型 → 比例/分辨率(尺寸/画质)下拉按该模型能力表动态重建
        if id == ID_COMBO_MODEL:
            mi = self.GetInt32(ID_COMBO_MODEL)
            # r327：换模型**不该顺手把比例/画质选择改掉**（领导："都是分开渲的，不用联动"）。
            # `keep=True` = 保住眼下选着的那一项，新模型没有这个值才退回它的默认并说一句。
            self._rebuild_param_combos(mi, keep=True)
            # r248：只记模型。之前 `fill_combos()` 会读 cfg["model"] 恢复选中项，
            # 但**全文件没有任何地方往里写**（只有设置窗手填），所以在主面板换的模型
            # 下次开就丢了（领导："记住我上次选的模型，其他仍按默认"）。
            # 比例/画质/张数原本"故意不落盘"（r248 领导要它们保持自适应）——
        # **r305 改主意了**：领导 09-24 说"选好一直记忆吧，重启 C4D 也记忆"，见下面三个下拉的分支。
            try:
                if 0 <= mi < len(api.MODEL_CAPS):
                    self.cfg["model"] = api.MODEL_CAPS[mi]["name"]
                    self._mark_cfg("model")
                    if self._save_cfg("记模型"):
                        dbg("记住模型 cfg[model]=%s" % self.cfg["model"])
            except Exception as e:
                dbg("记模型失败 %s" % e)
            return True
        # r305：比例 / 画质 / 张数 一改动就写盘（原来只有模型写，这三样下次开就回默认）。
        if id in (ID_COMBO_RATIO, ID_COMBO_QUAL, ID_COMBO_COUNT):
            self._remember_params()
            return True
        # r65：ID_TAB_SET 改回走 _command 路径（AddButton 文字按钮，r4 阶段方式）。
        if id == ID_TAB_SET:
            self._open_settings()
            return True
        if id == ID_BTN_WRAP:          # r128：提示词一键折行（原生不折无空格中文）
            self._wrap_prompt()
            return True
        if id == ID_M_SPLIT:
            self._set_view_mode(0)
        elif id == ID_M_A:
            self._set_view_mode(2)
        elif id == ID_M_B:
            self._set_view_mode(1)
        elif id == ID_M_SWAP:
            self.bmp_result, self.bmp_sent = self.bmp_sent, self.bmp_result
            self._zoom_b = None   # r259：交换后 result 换人，存着的"B 基准"不能再拿来还原
            try:
                self.center_area.Redraw()
            except Exception:
                pass
        elif id == ID_ZOOM:
            # r209：slider 直接给数值倍率（原图基准，10%~1600%）；拖动即脱离自适应=None 落地。
            self.zoom = max(0.10, min(16.0, self.GetInt32(ID_ZOOM) / 100.0))
            self.zoom = round(self.zoom, 2)
            self._dbl_state = "100" if self.zoom == 1.0 else "fit"
            dbg("slider zoom=%.2f bmp_result=%s" %
                (self.zoom,
                 "yes" if getattr(self, "bmp_result", None) else "no"))
            self.update_status()
            self._redraw_canvas()
        elif id == ID_BTN_ADDREF:
            self._add_ref_file()
        elif id == ID_BTN_PASTE:
            self._paste_ref()
        elif id == ID_BTN_DELREF:
            i = self.ref_sel
            gone = self.ref_paths[i]
            gone_bmp = self.ref_bmps[i]        # ⚠ 必须在清空之前取，否则撤销回来是空格子
            self.ref_paths[i] = None
            self.ref_bmps[i] = None
            self._redraw_slots()
            # r318：以前不管那一格有没有图都报"已删除槽 N"，而放完图选中框会自动前进到
            # 下一个空格子（r270）——于是"粘一张、点删除"删的是空气，话却说删掉了。
            # 现在说真话，并把删掉的是哪张报出来（文件名是唯一能认出删了什么的线索）。
            if gone:
                # r327：**先记撤销栈，再谈回收**（顺序反了就撤不回来：`_reclaim_paste` 一旦
                # 把文件送进回收站，`_sent_slots()` 按 `os.path.exists` 会把这一槽剔掉）。
                self._push_undo([(i, gone, gone_bmp)])
                _back = self._reclaim_paste([gone])
                self.status("已删除槽 %d 的参考图（%s）%s%s"
                            % (i + 1, os.path.basename(gone), _back, self._undo_hint()))
            else:
                self.status("槽 %d 本来就是空的，没删任何东西" % (i + 1))
        elif id == ID_BTN_CLRREF:
            _old = [p for p in self.ref_paths if p]
            # r327：撤销栈存的是**六个槽整组**（清空是一次动作，撤销也该一次回到清空前）
            _snap = [(k, self.ref_paths[k], self.ref_bmps[k])
                     for k in range(6) if self.ref_paths[k]]
            self.ref_paths = [None] * 6
            self.ref_bmps = [None] * 6
            self._redraw_slots()
            if _snap:
                self._push_undo(_snap)
            self.status("参考图已清空%s%s"
                        % (self._reclaim_paste(_old), self._undo_hint()))
        elif id == ID_BTN_GEN:
            if self.busy:
                # r325：这颗按钮**不再充当「停止」**（领导 09-28 定："点了都要扣钱，那意义是啥"）。
                # 核过事实：选几张就是几个线程**同时**提交，点生成那一刻钱全部扣定，
                # 之后停止一分钱省不下来，只能"不再取图 + 解锁面板"，反而让人误以为能撤单。
                # 现在忙的时候只拒绝并说清在等什么；顺带把体检报告 S5（按钮写「生成」、点下去是「停止」）消掉。
                _t = getattr(self, "_gen_t0", None)
                self.status("上一张还在生成（已用 %s），等它跑完或等超时兜底再点"
                            % (self._fmt_hms(time.time() - _t) if _t else "--"))
                dbg("点生成被拒：上一单还在跑（r325 起无停止功能）")
                return True
            # r135：折行改自动——生成前先按框宽折行（长提示词可读；换行符不影响出图）
            self._wrap_prompt()
            self._start_gen()
        elif id == ID_BTN_OPENRESULT:
            e = self.current_entry
            res = (e.get("results") or []) if e else []
            hc = getattr(self, "hist_child", 0)
            path = res[hc] if 0 <= hc < len(res) else (res[0] if res else None)
            self._startfile(path, missing="先在右边历史里点一条记录，再打开大图")
        elif id == ID_BTN_OPENDIR:
            e = self.current_entry
            res = (e.get("results") or []) if e else []
            self._startfile(os.path.dirname(res[0]) if res else None,
                            missing="先在右边历史里点一条记录，再打开它所在目录")
        elif id == ID_BTN_RERUN:
            self._rerun_from_history()
        elif id == ID_BTN_GOCAM:
            self._go_camera()
        return True

    # ---------- 参考图 ----------
    def _advance_ref_sel(self):
        """r270：往槽里放完图之后，**选中框自动跳到下一个空格子**（领导："点击一个槽位上传了图片
        选择框自动跳到下个槽位"）。从当前格往后找、绕回开头；六个都满了就停在原地不动。
        必须在 `_redraw_slots()` **之前**调用，否则新格的选中框这一帧不亮。
        （多选「+参考」那条路本来就有这效果——`_fill_ref_paths` 结尾 `ref_sel = min(i, 5)`；
        缺的是 `_set_ref` 这一条，走的是「粘贴」进当前选中槽。）"""
        for k in range(1, 7):
            j = (self.ref_sel + k) % 6
            if not self.ref_paths[j]:
                self.ref_sel = j
                return

    def _set_ref(self, path):
        i = self.ref_sel
        bmp = load_bmp(path)
        if bmp is None:
            self.status("槽 %d：图片读不了（%s）" % (i + 1, os.path.basename(path)))
            return
        self.ref_paths[i] = path
        self.ref_bmps[i] = bmp
        self._advance_ref_sel()
        self._redraw_slots()
        self.status("槽 %d 已放参考图（选中框已到槽 %d）" % (i + 1, self.ref_sel + 1))

    def _add_ref_file(self):
        paths = clip.get_open_filenames()
        dbg("get_open_filenames -> %r last_err=%r" % (paths,
                                                      getattr(clip, "last_err", None)))
        if paths is None:
            try:
                p = c4d.storage.LoadFile()
            except Exception as e:
                self.status("文件选择失败：%s" % e)
                return
            paths = [p] if p else None
        if not paths:
            return
        self._fill_ref_paths(paths)

    def _fill_ref_paths(self, paths):
        """把给定图片路径按槽号顺序填入，已有图的槽跳过不覆盖。
        r318：**起点认你点中的那一格**（只要它是空的）。r164 写死"固定从槽1起"，
        于是「点槽5 → 粘贴（剪贴板里是复制的图片文件）」会落到第一个空格子（比如槽2），
        领导 09-26 报的就是这个。点过格子 = 明确表达了意图，优先于"从槽1排"这条便利规则。
        发送顺序仍然等于槽号顺序（`_sent_slots` 从小到大），所以从中间起填不会打乱话术编号。"""
        start = getattr(self, "ref_sel", 0)
        if not (0 <= start < 6) or self.ref_paths[start]:
            start = 0          # 选中格已有图（或没点过）→ 退回"从槽1找第一个空位"
        i = start
        n = 0
        for p in paths:
            while i < 6 and self.ref_paths[i]:
                i += 1
            if i >= 6:
                break
            bmp = load_bmp(p)
            if bmp is None:
                self.status("槽 %d：读不了(%s)" % (i + 1, os.path.basename(p)))
                i += 1
                continue
            self.ref_paths[i] = p
            self.ref_bmps[i] = bmp
            n += 1
            i += 1
        self.ref_sel = min(i, 5)
        self._redraw_slots()
        if n:
            self.status("已添加 %d 张参考图%s"
                        % (n, "，槽不够的没放下" if len(paths) > n else ""))

    # ---- r327：参考图「删除 / 清空」的撤销 ----
    # 键码凭据：`debug.log` 09-29 抓到 `按键[slot0] ch=86 val=1` —— 86 就是字母 **V** 的 ASCII，
    # 说明本 build 字母键在 `BFM_INPUT_CHANNEL` 里给的是 ASCII 大写。Z = 90。
    _Z_CHANS = (90, 122)
    # r330：Ctrl+V 粘贴用的同一套字母键码（86=V 有上面的凭据；118 是小写那一档，一起认）。
    _V_CHANS = (86, 118)
    UNDO_MAX = 10

    def _push_undo(self, items):
        """压一组撤销（一次删除/清空 = 一组，撤销时整组回去）。栈顶是最近的。"""
        if not items:
            return
        self._ref_undo.append(list(items))
        if len(self._ref_undo) > self.UNDO_MAX:
            self._ref_undo.pop(0)
        dbg("参考图撤销栈 -> %d 组（本次 %d 项）" % (len(self._ref_undo), len(items)))

    def _undo_paths(self):
        out = set()
        for grp in (self._ref_undo or []):
            for _i, p, _b in grp:
                if p:
                    out.add(p)
        return out

    def _undo_hint(self):
        """跟着删除提示一起说的那半句。**只说真做得到的事**：
        r328 起 Z 和 Ctrl+Z 都放行（`BFM_INPUT_MODIFIERS` 的 Ctrl 位值还没实测，
        现在要求 Ctrl 反而可能把他挡在外面），所以两句都写、两句都是真的。"""
        if not self._ref_undo:
            return ""
        return "｜按 Z 或 Ctrl+Z 撤回（栈里 %d 步）" % len(self._ref_undo)

    def _undo_ref(self):
        """撤销最近一次「删除 / 清空」参考图。返回 True=真的撤回了什么。"""
        if not self._ref_undo:
            self.status("没有可撤回的删除（撤销栈是空的）")
            dbg("撤销参考图：栈空，无事可做")
            return False
        grp = self._ref_undo.pop()
        for i, p, bmp in grp:
            if not (0 <= i < 6):
                continue
            self.ref_paths[i] = p
            self.ref_bmps[i] = bmp if bmp is not None else (load_bmp(p) if p else None)
        self._redraw_slots()
        _n = len(grp)
        self.status("已撤回：%s%s"
                    % ("槽 " + "、".join(str(i + 1) for i, _p, _b in grp) if _n <= 6
                       else "%d 张" % _n,
                       self._undo_hint()))
        dbg("撤销参考图 -> 恢复 %d 格，栈剩 %d 组" % (_n, len(self._ref_undo)))
        return True

    def _ref_keep_set(self):
        """"还有人要用"的参考图路径集合。**两个清理入口共用这一份**（撤下时的 `_reclaim_paste`、
        设置窗那颗「清理」的 `_sweep_refs`），判据一旦有两套，漏的那套就会把「载入这条」
        还要用的图送进回收站。三条来源一条都不能少：
        ① 六个槽现在插着的；② 历史条目里的 `refs` 与 `sent`；
        ③ 撤销栈里那些（r327 那条教训：撤回来发现文件已经在回收站，撤销就白做了）。"""
        keep = set(p for p in (self.ref_paths or []) if p)
        for e in (self.history or []):
            for p in (e.get("refs") or []):
                if p:
                    keep.add(p)
            if e.get("sent"):
                keep.add(e["sent"])
        keep |= self._undo_paths()
        return keep

    def _sweep_refs(self):
        """设置窗那颗「清理」：把整个 `refs/` 扫一遍，**没在用的粘贴图**送进回收站。
        治的是第二次体检第五节那条（09-30 实测 49 个 / 26MB 只增不减）。返回一句给人看的话。
        三条护栏：
        ① 判据与 `_reclaim_paste` **同一份**（`_ref_keep_set` + 只认 `paste_` 开头），
           用户自己「+参考」选进来的文件从来不在这个目录、更不碰；
        ② **生成中拒绝** —— worker 正按路径读 refs 上传，此刻送删等于拆正在跑的那一单；
        ③ 走 `recycle_paths`（`FOF_ALLOWUNDO`）不是 `os.remove`，救得回来 ——
           所以**不弹确认框**：可逆动作再拦一道，就是把"删了"演成"没删"那种假保险。"""
        if self.busy:
            dbg("refs 清理：生成中，拒")
            return "上一单还在生成，等它跑完再清理"
        d = api.refs_dir(self._data_root())
        keep = self._ref_keep_set()
        cand, csize, total, tsize = api.unreferenced_pastes(d, keep)
        dbg("refs 扫描 目录=%s 共 %d 个/%s，没在用的 %d 个/%s（keep %d 条）"
            % (d, total, api.human_size(tsize), len(cand),
               api.human_size(csize), len(keep)))
        if not cand:
            return "没有没用到的粘贴图（缓存里共 %d 个 / %s）" % (total, api.human_size(tsize))
        try:
            n = api.recycle_paths([p for p, _s in cand], log=dbg)
        except Exception as e:
            dbg("refs 清理 ERR %s: %s" % (type(e).__name__, e))
            return "清理失败：%s（文件一个没动）" % type(e).__name__
        left = len(cand) - n
        if left:
            msg = "已送 %d/%d 张进回收站，%d 张送删没成功（可能被占用）" % (n, len(cand), left)
        else:
            msg = "已把 %d 张没用到的粘贴图送进回收站（%s）" % (n, api.human_size(csize))
        dbg("refs 清理 -> %d/%d" % (n, len(cand)))
        return msg

    def _reclaim_paste(self, paths):
        """把「刚被从槽里撤下、而且再没人引用」的**粘贴图**送进回收站 → 返回一句要接在状态栏后面的话。
        治的是体检报告第五节那条 `refs/` 只增不减：以前每粘一次落一个新文件、永不回收
        （09-28 实测 39 个 / 20MB）。判据三条都要过，少一条就不许动：
        ① 文件名是 `paste_` 开头（用户自己「+参考」选的文件一律不碰）；
        ② 六个槽里没有任何一格还在用它；
        ③ 没有任何一条历史记录引用它（`refs` 或 `sent`）—— 否则「载入这条」之后再发单会找不到图。
        走 `recycle_paths`（`FOF_ALLOWUNDO`）而不是 `os.remove`：判据是"救不救得回来"，
        能进回收站的不算删。
        r331：那三条来源抽到 `_ref_keep_set()`，与设置窗那颗「清理」共用一份。"""
        keep = self._ref_keep_set()
        cand = []
        for p in paths or []:
            if not p or p in keep:
                continue
            if not os.path.basename(p).startswith("paste_"):
                continue
            cand.append(p)
        if not cand:
            return ""
        try:
            n = api.recycle_paths(cand, log=dbg)
        except Exception as e:
            dbg("回收粘贴图 ERR %s: %s" % (type(e).__name__, e))
            return ""
        dbg("refs 回收粘贴图 %d/%d（撤下 %d 张）" % (n, len(cand), len(paths or [])))
        return "｜%d 张没用到的粘贴图已进回收站" % n if n else ""

    def _paste_ref(self):
        # 1) 剪贴板里是位图（截图 / PS / C4D 复制的图）→ 落临时文件进当前选中槽
        b = clip.clipboard_image_bytes()
        if b:
            d = api.refs_dir(self._data_root())
            # r249：CF_DIB 拿到的是**未压缩 BMP**（实测一张 3.09MB），先无损转成真 PNG 再存，
            # 上传体积能小好几倍。转不动就照旧存原字节（`bmp_to_png` 失败只返回 None，不抛）。
            png = clip.bmp_to_png(b)
            if png:
                dbg("paste BMP->PNG %.2fMB -> %.2fMB"
                    % (len(b) / 1048576.0, len(png) / 1048576.0))
                b = png
            # r248：后缀跟着真实字节走。`clipboard_image_bytes()` 有两条来源——CF_DIB 拿到的是
            # **未压缩 BMP**，而微信/Snipaste/浏览器给的原始 "PNG"/"JPG" 才是真 PNG/JPEG。
            # 以前一律写死 .png，于是 BMP 也挂着 png 名字，`file_to_dataurl` 按后缀拼 MIME
            # 就会把 BMP 声明成 image/png 发给站点（领导 refs/ 里那批 paste_*.png 全是 BM 头）。
            # r326（体检报告 A6）：名字只到秒，**一秒内连粘两张会撞名** —— 两张变一张、
            # 两个槽指向同一个文件（refs/ 里那批 114629~114635 就是连拍留下的）。
            # r340：与结果图共用 `api.reserve_unique_path`（`O_EXCL` **原子占位**）——
            # 共用的同时把 check-then-write 那个窗口也关掉了：连按两次粘贴时，
            # 旧写法两个调用都算出同一条 `p`，后写的把前一张整张覆盖掉（静默丢图）。
            # 写失败时 `write_blob_reserved` 自己把 0 字节占位删掉，不留孤儿文件。
            p = api.reserve_unique_path(d, "paste_%s" % time.strftime("%H%M%S"),
                                        api.image_ext(b))
            try:
                api.write_blob_reserved(p, b)
            except Exception as e:
                self.status("写入剪贴板图失败：%s" % e)
                return
            self._set_ref(p)
            return
        # 2) 剪贴板里是复制的图片文件（资源管理器 Ctrl+C）→ 从槽1顺序填
        paths = clip.clipboard_file_paths()
        if paths:
            self._fill_ref_paths(paths)
            return
        # 3) 都没有 → 打印剪贴板实际格式帮定位（多数是只复制了文本/HTML，不是图片）
        summary = ""
        try:
            summary = clip.clipboard_format_summary()
        except Exception as e:
            dbg("paste 枚举剪贴板格式 ERR %s: %s" % (type(e).__name__, e))
        dbg("paste fail; clipboard formats = [%s] clip_err=%r"
            % (summary, getattr(clip, "last_err", "")))
        # r326：剪贴板里**确实有** CF_DIB 但我们拒收时，不能再谎称"没有可粘贴的图"。
        derr = str(getattr(clip, "last_err", "") or "")
        hint = ""
        if derr:
            hint = "（剪贴板里有位图但没接上：%s）" % derr
        elif summary:
            head = ", ".join(summary.split(", ")[:4])
            hint = "（剪贴板里是：%s）" % head
        self.status("剪贴板里没有可粘贴的图%s；请用「复制图片」而非选中文字，"
                    "或资源管理器里复制图片文件后粘贴" % hint)

    # r261：film 的角色名从「贴膜」改成「白膜」——领导确认槽1 一直放的是 C4D 白模渲染，
    # 不是贴膜效果参考图（旧名字会让状态栏和右键菜单误导人）。格子右上角那个角标仍是单字「膜」，
    # 由下面的 badge 单独控制，不跟着变长。
    _ROLE_CN = {"film": "白膜锁构图", "scene": "场景+默认光影", "material": "材质",
                "light": "独立光影(可选)", "free": "自由"}

    def _sent_slots(self):
        """**真正会发给站点的槽下标**（路径非空 且 文件还在），按槽号从小到大。
        发送序号、内置提示词里的"第N张"、格子左下角那个数字、refs 数组必须共用这一个判据——
        以前套话只判"路径非空"、收集 refs 还要多判一次 os.path.exists，
        槽里留着一条已被删掉的路径就会让两边差一位（r260 领导要看"到底发了什么"时才揪出来）。"""
        out = []
        for i, p in enumerate(self.ref_paths or []):
            try:
                ok = bool(p) and os.path.exists(p)
            except Exception as e:
                # r326：这一句决定"这一槽到底发不发"。判错 = 少发一张参考图，
                # 而内置合同里的图号是跟着"真发出去的"排的，整段话术就错位了。不能哑巴。
                ok = False
                _err_once("槽%d 存在性判断" % (i + 1), e)
            if ok:
                out.append(i)
        return out

    def _collect_refs(self):
        """→ (发给站点的 dataurl 列表, 这些图对应的**槽下标**)。
        某张图读不出来就**整槽剔掉**（不占序号），这样"第N张"永远等于数组下标，
        不会因为一张坏图让后面全体错位。以前是 `except: pass` 静默跳过 = 少发一张且没人知道。"""
        urls, idxs = [], []
        for i in self._sent_slots():
            try:
                urls.append(api.file_to_dataurl(self.ref_paths[i]))
                idxs.append(i)
            except Exception as fe:
                dbg("refs 槽%d 转 dataurl 失败 -> 这张不发、也不占序号：%s" % (i + 1, fe))
        return urls, idxs

    def _compose_ref_prompt(self, raw, sent_idx=None):
        """拼最终发出去的 prompt = **内置硬锁合同 + 用户原文**（合同末尾就是"用户原文："，直接续上）。
        r263 起**不再追加逐图套话**：合同里每句职责都点名了图号，`config.json` 那四句说的是同一件事，
        一起发白多两百字。套话字面留着没删，要恢复就把 `parts` 那套加回来。
        返回 (prompt, 状态栏映射文案)。`sent_idx` = 真正发出去的那些槽的下标
        （默认 `_sent_slots()`；`_start_gen` 传 `_collect_refs()` 的结果，两者严格同源）。
        **图号 = 发送顺序，不是槽号**：空槽不占位，所以白膜+材质两张时材质就是"图2"。
        程序不看图片内容，只认槽位角色。r269 起角色**写死在 `SLOT_ROLES`**；r351 分工为
        槽1白膜锁构图、槽2场景（槽4空时兼环境光）、槽3材质、槽4可选独立光影、槽5~6自由。
        不再有"改角色"这个操作——图该放哪个格子就放哪个。"""
        if self.free_mode:
            # r264：自由模式——合同、按角色的图号分工、反向提示全都不加，只发用户原文。
            # 状态栏那句"实际发送：图1=槽1(白膜)"也一并去掉：没有合同，角色就没有意义。
            return (raw or "").strip(), ""
        roles = SLOT_ROLES
        notes = []
        sent_roles = []
        for n, i in enumerate(self._sent_slots() if sent_idx is None else sent_idx, 1):
            role = roles[i] if i < len(roles) else "free"
            sent_roles.append(role)
            notes.append("图%d=槽%d(%s)" % (n, i + 1, self._ROLE_CN.get(role, role)))
        outline = ""
        if sent_roles[:4] == ["film", "scene", "material", "light"]:
            outline = uiutil.film_outline_note(load_bmp(self.ref_paths[0]))
        prompt = api.compose_prompt(sent_roles, raw, outline)
        note = ("实际发送：" + " ".join(notes)) if notes else ""
        return prompt, note

    def _rerun_from_history(self):
        """项2（按钮 r332 起叫「载入这条」，原名「原样重跑」）：把当前历史条目的参数、提示词与参考图填回面板。
        **r332 起到此为止** —— 发单是他自己点「生成」，这里不再替他点（以前是填完直接 `_start_gen`）。"""
        # r317：守卫必须放在**动手覆盖之前**。原来只有末尾 `_start_gen` 里那一道，于是生成中点一下
        # 重跑会先把当前提示词和六个槽冲掉、再生成被拒——丢的是用户正在做的东西，现象还是"没反应"。
        if self.busy:
            dbg("_rerun_from_history 被拒：上一张还在生成，未改动输入框与参考图")
            self.status("上一张还在生成，先等它跑完再载入")
            return
        e = self.current_entry
        if not e:
            self.status("先点选一条历史记录")
            return
        # r326（体检报告 S3）：回填**必须要么全成、要么不发单**。以前整段包在 `except: pass` 里，
        # 中途抛（记录字段缺、能力表结构变了）就只回填一半，然后照旧 `_start_gen()` ——
        # 发出去的是面板上当下的旧参数，花了钱、出的图和这条记录不是一回事，日志里还没有痕迹。
        # r332 起这一条**更要紧**：现在不发单了，但"半填的面板"照样会让他以为已经填回原样、
        # 顺手点下生成 —— 所以任何一步没成，宁可一个字都不改面板，直接中止并说清原因。
        # 顺序也跟着改：**提示词挪到参数核对通过之后再写**，跟 r317 那条"守卫要放在动手覆盖之前"
        # 是同一条理由 —— 中止时用户正在写的东西一个字都不该少。
        try:
            m = e.get("model")
            idx = next((i for i, c in enumerate(api.MODEL_CAPS)
                        if c["name"] == m), None)
            if idx is None:
                # 模型对不上也必须中止：下拉框会停在"上一次选的那个"，重跑就换成另一个模型了，
                # 那正是这条功能最不该犯错的地方（不同模型价不同、出图也不同）。
                dbg("_rerun 中止：记录里的模型 %r 不在能力表里，不能载入这条" % (m,))
                self.status("载入这条已中止：%s的模型「%s」已经不在下拉列表里，"
                            "发出去会换成别的模型" % (_unit_word(e)[0], (m or "未记录")))
                return
            self.SetInt32(ID_COMBO_MODEL, idx)
            self._rebuild_param_combos(idx)
            cap = api.MODEL_CAPS[idx]
            rlist, qlist = self._combo_lists(cap)
            r = e.get("ratio")
            # r327：历史记录里 `ratio` 存的是**显示串**（`_start_gen` 写的是 `ratio_disp`，
            # "auto" 在那儿是"自适应"），而候选表 `cap["ratios"]` 是**原始值** ——
            # 只比原始值的话，`auto` 这一档**从来没能填回去**（重跑时比例悄悄变成模型默认）。
            # 两种都认：先按原始值找，找不到再按显示串找。
            _rlab = [_ratio_label(x) for x in rlist]
            if r in rlist:
                self.SetInt32(ID_COMBO_RATIO, rlist.index(r))
            elif r in _rlab:
                self.SetInt32(ID_COMBO_RATIO, _rlab.index(r))
            q = e.get("quality")
            if q in qlist:
                self.SetInt32(ID_COMBO_QUAL, qlist.index(q))
            # 比例/画质也进核对表：填不回去就是"发出去的和记录不一致"，宁可中止也别花错钱
            _want_r = self.GetInt32(ID_COMBO_RATIO)
            _want_q = self.GetInt32(ID_COMBO_QUAL)
            if r and r not in rlist and r not in _rlab:
                dbg("_rerun 中止：记录里的比例 %r 这个模型没有" % (r,))
                self.status("载入这条已中止：%s的比例「%s」现在的模型不支持，"
                            "发出去会和记录不一致" % (_unit_word(e)[0], (r or "")))
                return
            if q and qlist and q not in qlist:
                dbg("_rerun 中止：记录里的画质 %r 这个模型没有" % (q,))
                self.status("载入这条已中止：%s的画质「%s」现在的模型不支持，"
                            "发出去会和记录不一致" % (_unit_word(e)[0], (q or "")))
                return
            c = e.get("count")
            if c in api.COUNTS:
                self.SetInt32(ID_COMBO_COUNT, api.COUNTS.index(c))
            # **回填完立刻读回下拉框核对**：`SetInt32` 在控件上不一定生效（本 build 没有断言），
            # 只比"我们想设的那个下标"没有意义，要比就比控件现在的值。
            _chk = [("模型", ID_COMBO_MODEL, idx),
                    ("比例", ID_COMBO_RATIO, _want_r), ("画质", ID_COMBO_QUAL, _want_q),
                    ("张数", ID_COMBO_COUNT, api.COUNTS.index(c) if c in api.COUNTS else None)]
            for _nm, _cid, _want in _chk:
                if _want is None:
                    continue
                _got = self.GetInt32(_cid)
                if _got != _want:
                    dbg("_rerun 中止：%s 没填回去（想 %r、控件里 %r）" % (_nm, _want, _got))
                    self.status("载入这条已中止：%s 没填回%s的值，"
                                "发出去会和记录不一致" % (_nm, _unit_word(e)[0]))
                    return
        except Exception as re_err:
            dbg("_rerun 回填 ERR %s: %s -> 不发单" % (type(re_err).__name__, re_err))
            traceback.print_exc()
            self.status("载入这条已中止：参数没填回去（%s），"
                        "先发会和%s不一致" % (type(re_err).__name__, _unit_word(e)[0]))
            return
        # 参数核对过了才动用户的输入框（这条往下任何一句 return 都不该已经改掉提示词）
        self.SetString(ID_PROMPT, e.get("prompt", ""))
        note = ""
        refs = e.get("refs")
        if refs is None:                      # 旧记录没存 refs 字段
            self.ref_paths = [None] * 6
            self.ref_bmps = [None] * 6
            note = "旧记录无参考图"
        else:
            self.ref_paths = [None] * 6
            self.ref_bmps = [None] * 6
            missing = 0
            for i, p in enumerate(refs[:6]):
                b = load_bmp(p) if p and os.path.exists(p) else None
                if b is None:
                    if p:
                        missing += 1
                    continue
                self.ref_paths[i] = p
                self.ref_bmps[i] = b
            if missing:
                note = "参考图 %d 张缺失已跳过" % missing
        self.ref_sel = 0
        self._redraw_slots()
        # r332：**填完就停，不替他按下「生成」**（领导 09-30："原样重跑我需要点了之后再点一次生成
        # 再开始，不要点了直接跑"）。以前这一行是 `_start_gen(note)` —— 点一下就发单扣钱，没有反悔的余地。
        # SPEC 项2 当年写的"按钮名即承诺、不二次确认"就此作废（已在 SPEC 里标注）。
        # 这**不是**加一道确认框：可逆动作不弹框那条判据照旧；是把"要不要发单"交回给他手里
        # 本来就存在的那颗「生成」。
        tip = "已载入%s：参数、提示词和参考图都摆好了" % _unit_word(e)[0]
        if note:
            tip += "（%s）" % note
        dbg("_rerun 只回填不发单：%s" % tip)
        self.status(tip + "；点「生成」才发送")   # r337：「发单」这词他读着别扭，改「发送」

    # ---------- 生成 ----------
    def _start_gen(self, note=""):
        # r278：这三条"生成不了"的出口以前**只往底部状态栏写一句、日志里一个字都没有**，
        # 领导 20:38 那次什么都没填点生成，日志只有一条 `Command id=2050` 然后就没了——
        # 现象是"没反应"，查的人根本分不清是没接到点击还是被哪条守卫挡了。
        # 现在每条都：打日志 + 写状态栏 + 该弹窗的弹窗（`_alert`）。
        if self.busy:
            dbg("_start_gen 被拒：上一张还在生成")
            self.status("上一张还在生成，稍等")
            return
        base_url = (self.cfg.get("base_url") or "").strip()
        api_key = (self.cfg.get("api_key") or "").strip()
        if not base_url or not api_key:
            dbg("_start_gen 被拒：缺 base_url 或 api_key")
            self.status("先在设置页填好中转站地址和 key 并保存")
            self._alert("还没有可用的中转站地址和 Key，生成不了。\n\n"
                        "请先点右上角「设置」填好并保存。")
            return
        prompt = (self.GetString(ID_PROMPT) or "").strip()
        if not prompt:
            dbg("_start_gen 被拒：提示词框是空的")
            self.status("先写提示词")
            self._alert("提示词是空的，生成不了。\n\n"
                        "请在「提示词」框里写下你要什么，再点生成。")
            return
        raw_prompt = prompt
        # r260：**先收参考图**（顺带得到"哪些槽真的发出去了"的下标），**再拼提示词**——
        # 两边共用同一份下标，格子上的数字 / 内置话术里的"第N张" / refs 数组三处不可能对不上。
        refs, _ref_idx = self._collect_refs()
        # r263：槽1 没放白膜 → 合同里"图N 是当前 C4D 视图…唯一构图与视角依据"那句就没着落了，
        # 出图的位置/透视基本不受控。领导要"给个窗口提示，看用户怎么选" → 是=照样生成、否=取消
        # （只有一档会花钱，符合"确认框必须留反悔出口"那条规矩）。
        # r264：自由模式不拦——合同都不发了，"缺少构图依据"这句话就不成立，拦没道理。
        # r279：改用 `ConfirmDialog`。r263 用的 `gui.QuestionDialog` **在本 build 不存在**
        # （r278 建插件日志实锤 `QuestionDialog=False`），下面的 except 一直在吞 AttributeError、
        # `_go` 恒为 True → **这个确认框从加上以来一次都没弹出来过**。
        # 弹窗自身出错时仍然**不拦、照常生成**（不能让一个提示框把出图功能搞挂），但日志要响。
        if 0 not in _ref_idx and not self.free_mode:
            try:
                _go = ConfirmDialog.ask(
                    "槽1 没有白膜（当前视图的素模渲染），模型缺少构图与视角依据，"
                    "出图的位置和透视可能不受控。\n\n仍要生成吗？\n（是 = 照样生成并扣费；否 = 取消）")
            except Exception as qe:
                # r339（P1-2）：以前这里默认 `_go = True`（照常生成并**扣费**）。
                # 判据要跟项目别处一致 —— `_purge_missing` 的确认框打不开时选的是
                # **"一条没删"**（3375-3377 行），不是"照删"。同一个项目里"确认不了"
                # 一次是"照删"、一次是"照花"，这是决策不一致，不是有意为之。
                # 定死判据：**花钱与删数据 alike —— 确认不了就不做。**
                # ⚠ 但绝不能静默 return：那样症状就是"点了生成没反应"，比扣错钱更难查。
                # 下面这两句必须让它变成"有话说"（弹窗 + 状态栏），这正是 r278 那批教训。
                dbg("白膜缺失提示 ERR %s -> 不生成（确认框坏了，不替他扣费）" % qe)
                self.status("提示框打不开，没能确认，本次没有生成（详情看 debug.log）")
                self._alert("要弹出「槽1 没有白膜」的确认框时它报错了。\n\n"
                            "为避免在你没确认过的情况下替你扣费，这次没有生成。\n"
                            "详情看 debug.log。")
                return
            if not _go:
                self.status("已取消：槽1 没放白膜")
                return
        prompt, map_note = self._compose_ref_prompt(raw_prompt, _ref_idx)
        caps = api.MODEL_CAPS
        mi = self.GetInt32(ID_COMBO_MODEL)
        if not (0 <= mi < len(caps)):
            mi = 0
        cap = caps[mi]
        ci = self.GetInt32(ID_COMBO_COUNT)
        count = api.COUNTS[ci] if 0 <= ci < len(api.COUNTS) else api.COUNTS[0]
        ri = self.GetInt32(ID_COMBO_RATIO)
        qi = self.GetInt32(ID_COMBO_QUAL)
        size = aspect_ratio = resolution = quality = None
        ratio_disp = res_disp = ""
        model_id = cap["id"]
        if cap["kind"] == "ar":
            rlist = cap["ratios"]
            aspect_ratio = rlist[ri] if 0 <= ri < len(rlist) else cap.get("default_ratio")
            rlist_q = cap.get("resolutions") or []
            if rlist_q:
                lbl, val = rlist_q[qi] if 0 <= qi < len(rlist_q) else rlist_q[0]
                if cap.get("res_mode") == "param":
                    resolution = val          # GPT/Seedream：分辨率作 resolution 参数发送，不拼后缀
                else:
                    model_id = cap["id"] + (val or "")   # r179：Banana 分辨率=model id 后缀
                res_disp = lbl
            ratio_disp = _ratio_label(aspect_ratio)
        else:
            slist = cap["sizes"]
            size = slist[ri] if 0 <= ri < len(slist) else cap.get("default_size")
            qlist = cap.get("qualities") or []
            if qlist:
                quality = qlist[qi] if 0 <= qi < len(qlist) else None
                res_disp = quality or ""
            ratio_disp = size or ""
        # r260：refs 已在拼提示词前收好（`_collect_refs`），这里只取"第一张真发出去的"当白膜
        sent = self.ref_paths[_ref_idx[0]] if _ref_idx else None
        # r165/207：记当时机位（全局矩阵 12 float: v1,v2,v3,off + 焦距），无相机则 None
        cam = None
        try:
            _doc = c4d.documents.GetActiveDocument()
            _bd = _doc.GetActiveBaseDraw()
            _op = _bd.GetSceneCamera(_doc) if hasattr(_bd, "GetSceneCamera") else None
            if _op is not None and _op.CheckType(c4d.Ocamera):
                _mg = _op.GetMg()
                cam = {"m": [_mg.v1.x, _mg.v1.y, _mg.v1.z,
                             _mg.v2.x, _mg.v2.y, _mg.v2.z,
                             _mg.v3.x, _mg.v3.y, _mg.v3.z,
                             _mg.off.x, _mg.off.y, _mg.off.z],
                       "fov": (float(_op[c4d.CAMERA_AFOV])
                               if getattr(c4d, "CAMERA_AFOV", None) is not None else 0.0)}
        except Exception as ce:
            # r326：机位没记上 = 这一单以后「回机位」按不了。以前 `cam = None` 一个字都不留，
            # 现象是"这条记录怎么没有机位"，查的人只会怀疑记录格式。
            cam = None
            _err_once("记机位", ce)
        params = dict(model_name=cap["name"], model_id=model_id,
                      base_url=base_url, api_key=api_key,
                      prompt=prompt, raw_prompt=raw_prompt,
                      size=size, aspect_ratio=aspect_ratio, resolution=resolution,
                      quality=quality, count=count, refs=refs, sent=sent,
                      ratio_disp=ratio_disp, res_disp=res_disp,
                      submit=cap.get("submit", "async"),
                      # r317：**按槽位存**（空位留 None）。以前这里压缩掉空格子，而回填是按位置摊开的，
                      # 于是"槽3+槽4"重跑会落到"槽1+槽2"，内置合同把材质说成场景、把光影说成材质
                      # ——白花钱还出错图。槽位信息一旦压缩就再也还原不了，只能存成对齐的。
                      ref_paths=list(self.ref_paths), camera=cam)
        # r224：生成开始即在历史顶部插一条"生成中"灰点占位行（对齐 PV），完成/失败再回填
        # r321：pid 改成**跨会话唯一**的字符串。以前是每进程从 1 递增的整数、又写进 history.json，
        # 于是每次重启都从 1 重数一遍 —— 盘上实测 09-28 的 pid=3 和 09-19 的 pid=3 同号，
        # 而停止/回填都按 pid 匹配，结果就是"按一次停止，历史少几条"（丢数据）。
        self._pid_seq = getattr(self, "_pid_seq", 0) + 1
        if getattr(self, "_pid_epoch", None) is None:
            self._pid_epoch = int(time.time())
        pid = "%d-%d" % (self._pid_epoch, self._pid_seq)
        # r318：本单的"身份证"。Timer 收到消息时拿它对一遍，迟到回包就不许动新单的状态。
        self._gen_pid = pid
        self._gen_phase = ""      # r318：状态栏那半句"排队中/下载结果中"的来源
        params["pid"] = pid
        # r326（体检报告·结构性 5）：数据目录**在主线程算好再交给 worker**。
        # 以前 worker 自己调 `self._data_root()` —— 那里面会 `makedirs`、会 `dbg`，
        # 等于 N 个后台线程各自去碰同一份配置和同一个日志文件（还会在设置窗刚改目录时读到半态）。
        params["root"] = self._data_root()
        pending = {"time": time.strftime("%m-%d %H:%M"), "model": cap["name"],
                   "ratio": ratio_disp, "quality": res_disp,
                   "size": res_disp or ratio_disp, "count": count,
                   "prompt": raw_prompt, "refs": list(self.ref_paths),   # r317：同上，按槽位存
                   "sent": sent, "results": [], "name": "",
                   "ok": None, "dur": None, "pid": pid}
        if cam:
            pending["camera"] = cam
        self.history.insert(0, pending)
        if len(self.history) > api.HIST_CAP:
            # r340：原来是无脑 `self.history[:api.HIST_CAP]`，而"最旧的那条"完全可能
            # 是刚判「已中断」、还带着站点任务号的那一单 —— 丢掉记录就等于丢掉
            # **那个唯一能把它已付费的图捞回来的凭据**（号挂不回任何记录，成了
            # `tasks.json` 里的永久孤儿）。改走 `trim_history`（优先丢已结算的）。
            self.history = api.trim_history(self.history)
        self._save_hist("开新单")   # 写失败 = 重启后这条"生成中"占位行会不见，标记已打
        self._load_history_ui()
        self.hist_sel = 0
        self.hist_child = 0
        self.hist_kind = "item"
        # r307：新单占位行插在最上面（history[0]），列表若还停在旧偏移上就看不见它，
        # 看着像"点了没反应" → 开新单先把历史列表滚回顶部。
        self.hist_scroll = 0
        self.busy = True
        msg = map_note if map_note else \
            "生成中…（%s %s %s %d张）" % (cap["name"], ratio_disp, res_disp, count)
        self.status(note + "｜" + msg if note else msg)
        # r182：点生成立刻把"白膜"(发送的参考图)铺到左大图查看器，出图后 Timer 再切结果
        self.bmp_sent = load_bmp(sent) if sent else None
        self.bmp_result = None
        self._peek_drop("开新单")                             # r322：同上，快照作废
        self.zoom, self.off_x, self.off_y = None, 0.0, 0.0   # r209：白膜铺满查看器=自适应起步
        self._zoom_b = None   # r259：同上新单，清掉上一单的 B 基准
        self._dbl_state = "fit"
        self.mode = 2 if self.bmp_sent is not None else 0
        self._redraw_canvas()
        self._redraw_toolbar_buttons()
        self._redraw_hist()   # r224：立刻刷新历史列，显示"生成中"灰点行
        self._gen_t0 = time.time()
        # r317：起线程失败必须当场解开状态锁——busy 已置 True，没人 put 就永远卡在"生成中"，
        # 而这个面板是单例，救不回来只能重启 C4D（红线里那条"状态锁每条退出路径都要复位"）。
        try:
            threading.Thread(target=self._work_gen, args=(params,), daemon=True).start()
        except Exception as te:
            dbg("_start_gen 起线程失败 %s: %s -> 复位 busy" % (type(te).__name__, te))
            self.busy = False
            self._gen_t0 = None
            self.status("起不了后台线程：" + str(te))

    # r318：`api.generate_async` 本来就在往外报 `GENPHASE …`（以前一律只进 debug.log）。
    # 这里顺手把最近一条翻成半句人话挂到状态栏，让"生成中 00:42"后面能看出卡在哪一步。
    # 认不出的一律沿用上一句，绝不把英文/技术串直接丢给用户。
    _PHASES = (("异步提交 ok", "已提交，等站点排队"),
               ("轮询 404", "任务还没入库，等一等"),
               ("轮询 HTTP 错", "查状态没回，重试中"),
               ("轮询 网络错", "查状态没回，重试中"),
               ("SUCCESS 但产物为空", "已出图，正在取结果"),
               ("结果走 URL", "下载结果中"),
               ("b64_json", "解析结果中"),
               ("第", "已收到结果"))

    def _gen_log(self, msg):
        dbg(msg)
        try:
            s = str(msg)
            if not s.startswith("GENPHASE"):
                return
            body = s[len("GENPHASE"):].strip()
            for mark, cn in self._PHASES:
                if body.startswith(mark) or (mark in body[:24]):
                    self._gen_phase = cn
                    return
        except Exception as e:
            dbg("_gen_log ERR %s: %s" % (type(e).__name__, e))


    def _work_gen(self, p):
        dbg("_work_gen start model=%s size=%s ar=%s res=%s q=%s n=%d refs=%d"
            % (p["model_id"], p.get("size"), p.get("aspect_ratio"),
               p.get("resolution"), p.get("quality"), p["count"],
               len(p["refs"] or [])))

        tasks = []   # 先给个空表：`_base_entry` 在 try 之前抛异常时也要能拼出失败条目

        def _base_entry():
            e = {"time": time.strftime("%m-%d %H:%M"), "model": p["model_name"],
                 "ratio": p.get("ratio_disp", ""),
                 "quality": p.get("res_disp", ""),
                 "size": p.get("res_disp", "") or p.get("ratio_disp", ""),
                 "count": p["count"],
                 "prompt": p.get("raw_prompt", p["prompt"]),
                 # r260：另存**最终发出去的完整文本**（内置段 + 原文 + 套话），只为排障时能回看
                 # 当时是哪一版内置话术；「载入这条」（原「原样重跑」）仍只读上面那个 raw 的 `prompt` 字段——
                 # 拿 sent_prompt 重跑会把套话和内置段再拼一遍（二次叠加，r207 就为这个踩过）。
                 "sent_prompt": p["prompt"],
                 "refs": p.get("ref_paths", []),
                 "sent": p.get("sent"), "results": [], "name": "",
                 "dur": None, "pid": p.get("pid")}
            # r326（体检报告 S4）：把这一单拿到的**站点任务号**一起存进历史记录。
            # 以前任务号只用来拼轮询 URL、既不进返回值也不落库，于是"超时 / C4D 崩了 / 关窗"
            # 这三种情况下没有任何凭据可以再问一次 —— 站点那边图出完了、钱扣了，我们只能重跑再扣一次。
            _tk = [t for t in (tasks or []) if t]
            if _tk:
                e["tasks"] = _tk
            # r332：这一单花了多少钱（**美元**）。多张是并发提交、各算一单（r252/r253 实测
            # "两行任务各 $0.100"），所以这里存的是各单之和。
            # 一单都没回花费就**不写这个键** —— 与 r 之前的老记录同形，UI 那边据此区分
            # "没记"（老记录）与"站点没回"（有任务号却没花费），不许显示 $0.00 假装免费。
            _cs = [c for c in (costs or []) if c is not None]
            if _cs:
                e["cost"] = round(sum(_cs), 4)
            if p.get("camera"):
                e["camera"] = p["camera"]
            return e
        try:
            # r247 阶段计时：站点后台的"花费时间"只记它自己那一段（本次 9.0s），
            # 我们这边 `dur` 是 23.6s——两头（上传参考图 / 结果回传）站点不记账。
            # 这三条 GENPHASE 日志就是用来拆那 14.6s 的：请求体多大、往返多久、回来多少字节。
            # r255 起走异步：`_t0.._t1` 这段 = 提交 + 若干轮轮询 + 最后一次拉结果图，
            # 站点记账只算它自己生成那一段，两头差值就是网络与轮询间隔（每轮 3 秒）。
            _rb = sum(len(x) for x in (p["refs"] or []))
            dbg("GENPHASE start refs=%d refs_bytes=%.2fMB prompt=%d字"
                % (len(p["refs"] or []), _rb / 1048576.0, len(p["prompt"] or "")))
            # r260：内置提示词界面上看不见（领导定的），所以**完整发出去的文本一律落日志**——
            # 不然"这次到底发了什么给模型"没有任何地方能查。N 张共用同一份文本，这里打一次就够。
            # r340：加长度上限。`debug.log` 是本项目**唯一的**取证通道，而 prompt 能到几千字，
            # 几份长文本就能把关键行冲散（"出图了但记录里没有尺寸"这类就查不到了）。
            # 头尾都留：合同在开头、用户原文在结尾，中间省掉的那段用字数说清楚。
            _ptxt = p["prompt"] or ""
            if len(_ptxt) > api.PROMPT_LOG_MAX:
                _k = api.PROMPT_LOG_MAX // 2
                _ptxt = "%s\n…（中间省略 %d 字，全文 %d 字）…\n%s" % (
                    _ptxt[:_k], len(_ptxt) - 2 * _k, len(_ptxt), _ptxt[-_k:])
                dbg("GENPHASE prompt 过长已截断（上限 %d 字）" % api.PROMPT_LOG_MAX)
            dbg("GENPHASE prompt 全文 ↓\n%s\nGENPHASE prompt 全文 ↑" % _ptxt)
            _t0 = time.time()
            # r252/r253：N 张 = **N 个并发请求，且每个都不带 n 字段**。
            # 依据一：发 n=2 时站点**按 2 张收 $0.200、只回 1 张**（14:39:18 那条），status 还写
            #        SUCCESS——`n` 在 comfly 上就是个坑，r253 起 api.generate 不再带它。
            # 依据二：领导用别的软件接同一令牌选 2 张，表里是**两行任务、各 $0.100、提交差 1 秒**
            #        （task_id 是纯 hex，不走我们这条 EMaster 同步转异步通道）——本来就是拆开发的。
            # 并发而不是串行：单张 33 秒时，2 张从 ~66 秒回到 ~33 秒。
            # 每个线程只写自己那一格 slots[k]，不共享可变对象；进度/失败只写日志——
            # 这里**不能**调 self.status()，SetString 只能留在主线程（Timer）做。
            want = max(1, int(p["count"] or 1))
            slots = [None] * want
            errs = [None] * want
            tasks = [None] * want   # r326：第 k 张的站点任务号（提交一拿到就写，见 `_job`）
            costs = [None] * want   # r332：第 k 张的花费（美元），轮询到 SUCCESS 时由站点响应带来

            # r255：**改走异步**（comfly/new-api 系原生支持）——提交 ?async=true 拿 task_id，
            # 每 3 秒轮 /v1/images/tasks/<id>，5 分钟兜底；站点若不认 async 参数会自动降级同步解析。
            # 附带好处：轮询是一段段小请求，中途可以打断（同步那条 POST 一挂 120 秒掐不断。r325 起 UI 不再提供「停止」，理由见 `docs/integrations.md`））。
            # r256 曾按渠道分流（Seedream 走同步 POST），**r263 已收回：全部模型走异步**——
            # 实测 comfly 网关约 66 秒就掐断同步长 POST，而 Seedream 同步要 96 秒（钱扣了图拿不到）。
            # 详见 api.MODEL_CAPS 上方注释与 docs/integrations.md。
            def _job(k):
                # r326（S4）：任务号要**当场**写进 `history/tasks.json`，不等到回填 ——
                # 需要捞钱的恰恰是"没回填成"那几种（超时 / C4D 崩 / 关窗）。
                # ⚠ **r339 更正**：r326 那版其实只做到了"抛异常时落盘"。
                # 它靠的是"`generate_async` 抛异常前已经 append 过了，而 `_note_tid()`
                # 紧跟在 except 后面"——所以**超时**这一路真的存上了，**崩溃/被强杀那一路
                # 存不上**（进程已经死了，except 根本不会执行）。也就是说 r326 声称修掉的
                # S4 只修了一半，而漏掉的正好是"钱已经扣了"最常见的那一半。
                # 现在靠 `on_task=_note_tid` 变成真正的"拿到号那一刻就落盘"，与后面死活无关。
                # `tid_out` 那个列表**保留**：它是 `on_task` 万一抛了异常时的兜底，
                # 也是 `tests/test_async.py` 验时序的抓手。
                tid_out = []
                cost_out = []      # r332：`generate_async` 在 SUCCESS 那一下 append

                def _note_tid(tid=None):
                    """把第 k 张的任务号**当场**落进 `history/tasks.json`。
                    r339（P0-1）把它从"空参数的事后补记"改成**幂等的事件回调**：
                    以前它只在 `generate_async` 返回/抛异常之后才被调，而号是提交成功那一刻
                    就拿到的 —— 中间那段（正是 C4D 会被强杀的那一段）里号只在内存里飘着，
                    **一次都没落过盘**。要捞钱的恰恰就是那段。
                    `tid` 由 `generate_async(on_task=…)` 传进来；不带参数调用时退回
                    `tid_out`（兜底：万一 `on_task` 抛了异常，这里还有一次机会）。
                    幂等（`tasks[k] == _t` 就直接回）—— 成功/失败两条出口还会各调一次空参数，
                    不幂等就会重复写盘一次。"""
                    _t = str(tid) if tid else (tid_out[0] if tid_out else "")
                    if not _t or tasks[k] == _t:
                        return
                    tasks[k] = _t
                    if api.record_task(p["root"], p.get("pid"), _t):
                        dbg("GENPHASE 第%d张 任务号已存 %s" % (k + 1, _t[:24]))
                    else:
                        # 以前写失败只有一句"best-effort"注释、调用方连返回值都不看。
                        # 它是**已经扣了钱**的凭据，丢了就得重跑再扣一次 —— 必须响。
                        dbg("GENPHASE 第%d张 任务号落盘失败 tid=%s（这一单取不回结果，"
                            "钱已经扣了；号还在内存里，回填时还有一次机会）"
                            % (k + 1, _t[:24]))

                def _note_cost():
                    # 和任务号同一个道理：站点已经扣钱了，**取图抛异常也得把钱记下来**。
                    # 所以成功与失败两条出口都要调它，不能只调成功那条。
                    if cost_out:
                        costs[k] = cost_out[0]
                try:
                    slots[k] = api.generate_async(p["base_url"], p["api_key"],
                                                  p["model_id"], p["prompt"],
                                                  p.get("size"), p["refs"] or None,
                                                  aspect_ratio=p.get("aspect_ratio"),
                                                  resolution=p.get("resolution"),
                                                  quality=p.get("quality"),
                                                  log=self._gen_log,
                                                  submit=p.get("submit", "async"),
                                                  tid_out=tid_out, cost_out=cost_out,
                                                  # r339：这条就是 P0-1 的修法本体。
                                                  # 少了它，`_note_tid()` 永远只在函数**返回后**
                                                  # 才被调，崩溃路径上一次都落不了盘。
                                                  on_task=_note_tid)
                    _note_tid()
                    _note_cost()
                    dbg("GENPHASE 第%d/%d次回来%d张" % (k + 1, want, len(slots[k])))
                except Exception as ge:
                    _note_tid()
                    _note_cost()
                    errs[k] = getattr(ge, "msg", None) or str(ge)
                    dbg("GENPHASE 第%d/%d次失败 %s" % (k + 1, want, errs[k]))

            ths = []
            for k in range(want):
                if k:
                    time.sleep(0.6)   # 起跑错开一点，别同一瞬间挤进同一个入口
                t = threading.Thread(target=_job, args=(k,), daemon=True)
                t.start()
                ths.append(t)
            for t in ths:
                t.join()
            blobs = []
            for k in range(want):
                if slots[k]:
                    blobs.extend(slots[k])
            _bad = [e for e in errs if e]
            # 对齐 allSettled 语义：**全部失败才抛，且抛第一个 rejected reason**。
            # 多条原因全塞进状态栏没法读，所以取第一条 + 一个失败计数。
            part_err = None
            if _bad:
                part_err = _bad[0] if len(_bad) == 1 else "%s（共 %d 次失败）" % (_bad[0], len(_bad))
            if not blobs:
                raise api.ApiError(part_err or "所有出图请求都失败")
            _t1 = time.time()
            dbg("GENPHASE 往返 %.1fs 共 %d 张 %.2fMB"
                % (_t1 - _t0, len(blobs), sum(len(b) for b in blobs) / 1048576.0))
            # r326：目录用主线程算好的 `p["root"]`，worker 不再自己碰 cfg/建目录（见 `_start_gen`）
            paths = [api.save_image_bytes(p["root"], b, "r%d" % i)
                     for i, b in enumerate(blobs)]
            dbg("GENPHASE 存盘 %.2fs 本线程合计 %.1fs"
                % (time.time() - _t1, time.time() - _t0))
            entry = _base_entry()
            if part_err:
                entry["part_err"] = part_err
            entry["results"] = paths
            # r337：真实宽高**当场写进记录**（`api.image_dims` 只读文件头，不解码整张图）。
            # 以前"分辨率"那一列只能现场量（量到的那份挂在内存 `hist_dims`），于是
            # 图一被删那一格就退回 `size`（下拉框的请求值 "2K"）—— 领导 10-01 问的就是这个。
            # 认不出来的那张写空表占位，保证 `dims[i]` 永远对得上 `results[i]`。
            entry["dims"] = [list(api.image_dims(b) or ()) for b in blobs]
            entry["name"] = os.path.basename(paths[0]) if paths else ""
            entry["ok"] = True
            self.q.put(("done", entry))
        except api.ApiError as e:
            dbg("_work_gen ApiError: %s" % e.msg)
            entry = _base_entry()
            entry["ok"] = False
            entry["err"] = e.msg
            self.q.put(("fail", entry))
        except Exception as e:
            dbg("_work_gen EXC: %r" % e)
            traceback.print_exc()
            entry = _base_entry()
            entry["ok"] = False
            entry["err"] = "未知错误：%s" % e
            self.q.put(("fail", entry))

    def _fmt_hms(self, sec):
        sec = int(max(0, sec))
        return "%02d:%02d:%02d" % (sec // 3600, (sec % 3600) // 60, sec % 60)

    def _settle_history(self, entry):
        """r224：把 worker 最终条目回填到 _start_gen 插入的"生成中"占位行（按 pid 匹配），
        找不到则插到顶部；截断 HIST_CAP 并落盘。"""
        # r321：匹配与截断挪进 api.settle_pending（可离线测）。旧写法按 pid 找到的第一条就整条覆盖，
        # 跨会话重号时会把上一轮的结果记录顶掉；现在只认还没结算的占位行。
        self.history = api.settle_pending(self.history, entry)
        # r326：这一单已经结算（成功或失败都算），它存在 `tasks.json` 里的任务号就没用了 —— 撤掉，
        # 否则那个文件只会一直长。撤早撤晚都不丢数据：号还在历史记录条目里（`entry["tasks"]`）。
        api.drop_task(self._data_root(), entry.get("pid"))
        self._save_hist("回填结果")   # 症状是"出图成功但重启后这条没了"，失败原因在 `_save_hist` 里

    # ---------- r337：开面板时把「已中断但站点可能已出图」的那几单捞回来 ----------
    # 领导 10-01 原话：「下次开面板时，对"已中断且有任务号"的记录在后台问站点一次，
    # 出图了就把已经付过钱的图取回来落盘——不花新钱。」
    # 三条规矩沿用 r327 撤「重取结果」按钮时定下的那版，写在 `docs/integrations.md`：
    # ① **只读**（GET 任务号，绝不重新提交 = 不会再扣一笔）；
    # ② 站点还没出图**不算失败**，那条记录原样留着，下次开面板再问；
    # ③ 没有任务号（r326 之前的老记录、提交本身没成的）根本不去问。
    _REFETCH_MAX = 12      # 一次开面板最多问多少个任务号：站点在 Cloudflare 后面，连发会撞同 IP 限流
    _REFETCH_GAP = 1.5     # 相邻两个号之间歇多久（秒），同上

    def _refetch_interrupted(self):
        """收集「已中断 + 有任务号 + 一张图都没落上」的记录，起**一个**后台线程去问站点。
        只在 `InitValues` 调一次（`_refetch_done` 那道闸：一个进程问一遍，别每次刷历史都去戳站点）。"""
        try:
            if getattr(self, "_refetch_done", False):
                return
            self._refetch_done = True
            base = (self.cfg.get("base_url") or "").strip()
            key = (self.cfg.get("api_key") or "").strip()
            if not base or not key:
                return
            jobs = []
            for e in (self.history or []):
                if not e.get("interrupted") or (e.get("results") or []):
                    continue
                tids = [str(t) for t in (e.get("tasks") or []) if t]
                if tids:
                    jobs.append((e.get("pid"), tids))
            if not jobs:
                return
            n = sum(len(t) for _p, t in jobs)
            dbg("自动重取：开面板问站点一次，%d 条中断记录 / %d 个任务号%s"
                % (len(jobs), n, "（只问前 %d 个）" % self._REFETCH_MAX if n > self._REFETCH_MAX else ""))
            threading.Thread(target=self._work_refetch,
                             args=(base, key, jobs, self._data_root()),
                             daemon=True).start()
        except Exception as e:
            dbg("自动重取 起线程 ERR %s: %s -> 这次不问" % (type(e).__name__, e))

    def _work_refetch(self, base, key, jobs, root):
        """后台线程：按任务号取回字节、当场落盘，**每处理完一条记录往 `q` 投一次回报**。
        这里只准碰盘和 `q.put`：调控件（`SetString` / `Redraw`）一律留在 Timer 主线程。
        不碰 `busy`、不碰 `_gen_pid` —— 这一趟没有任何"正在跑的单"。"""
        left = self._REFETCH_MAX
        for pid, tids in jobs:
            # 一条记录一整套 try：后台线程里没人接的异常会**静默死掉**（症状是"什么都没捞回来、
            # 日志也一条没有"，正是本项目那条红线针对的东西）。炸了也只丢这一条，其余照问。
            try:
                paths, dims, costs, errs = [], [], [], []
                for tid in tids:
                    if left <= 0:
                        break
                    left -= 1
                    cost_out = []
                    try:
                        blobs = api.refetch_task(base, key, tid, log=dbg, cost_out=cost_out)
                    except Exception as re_err:
                        # 没产物 / 站点查不到 / 网络错，三种都只算"这一次没捞回来"，不许当失败去改记录
                        msg = getattr(re_err, "msg", None) or str(re_err)
                        errs.append(msg)
                        dbg("自动重取 任务%s 没取回：%s" % (str(tid)[:16], msg))
                    else:
                        for b in blobs:
                            try:
                                p = api.save_image_bytes(root, b, "rf%d" % len(paths))
                            except Exception as se:
                                errs.append("存盘失败：%s" % se)
                                dbg("自动重取 存盘 ERR %s: %s" % (type(se).__name__, se))
                                continue
                            paths.append(p)
                            dims.append(list(api.image_dims(b) or ()))
                        if cost_out:
                            costs.append(cost_out[0])
                    time.sleep(self._REFETCH_GAP)
                dbg("自动重取 pid=%s 回来 %d 张 / %d 个号没取回"
                    % (str(pid)[:16], len(paths), len(errs)))
                self.q.put(("refetch", {"pid": pid, "results": paths, "dims": dims,
                                        "costs": costs, "errs": errs}))
            except Exception as we:
                dbg("自动重取 这一条整条 ERR %s: %s -> 跳过它，继续问剩下的"
                    % (type(we).__name__, we))

    def _apply_refetch(self, payload):
        """主线程：把捞回来的图落到那条「已中断」记录上。
        只往**还没有结果**的那条写 —— 期间他自己又跑了一单、或者那条已经被删了，就丢弃不覆盖。
        一张都没捞回来时什么都不动（站点还没出图是常态，不是错误，别拿状态栏去烦他）。"""
        try:
            paths = payload.get("results") or []
            if not paths:
                return
            pid = payload.get("pid")
            tgt = None
            for e in (self.history or []):
                if e.get("pid") == pid and not (e.get("results") or []):
                    tgt = e
                    break
            if tgt is None:
                dbg("自动重取 落点没找到（pid=%s 已回填/已删）-> 丢弃 %d 张" % (pid, len(paths)))
                return
            tgt["results"] = paths
            tgt["dims"] = payload.get("dims") or []
            tgt["name"] = os.path.basename(paths[0])
            tgt["ok"] = True
            tgt["err"] = None
            tgt["interrupted"] = False
            _cs = [c for c in (payload.get("costs") or []) if c is not None]
            if _cs:
                tgt["cost"] = round(sum(_cs), 4)   # 钱是站点在这一单 SUCCESS 时回的那个数，不是新扣的
            api.drop_task(self._data_root(), pid)  # 这一单结算了，`tasks.json` 里那行没用了
            if not self._save_hist("自动重取回填"):
                self.status("捞回来 %d 张图，但记录没写进盘（重启后这条会回到「已中断」）" % len(paths))
                return
            self._scan_missing()
            self._redraw_hist()
            _i = next((k for k, x in enumerate(self.history or []) if x is tgt), None)
            if _i is not None and _i == getattr(self, "hist_sel", None):
                self._show_entry(tgt, 0)           # 他正看着这条，画布跟着换成捞回来的图
            msg = "已取回 %d 张之前中断的图（没有再扣钱）" % len(paths)
            if payload.get("errs"):
                msg += "｜另有 %d 个任务号没取回（站点还没出图或已过期）" % len(payload["errs"])
            self.status(msg)
            dbg("自动重取 已回填 pid=%s %d 张" % (str(pid)[:16], len(paths)))
        except Exception as e:
            # 单独包一层：Timer 那圈 `except` 会把 `busy` 复位，正在跑的单会被它误解锁
            dbg("自动重取 回填 ERR %s: %s" % (type(e).__name__, e))

    _pos_err_n = 0
    _pos_logged = 0

    _pos_gap = 0.0          # r340：上次真去取坐标的时刻（低频兜底用）

    def _record_screen_pos(self, force=False):
        """把面板在屏幕上的左上角坐标存进 `AiCmd.last_pos`（r296，给"关掉再开回到我放的位置"
        与"设置窗贴着面板右上角开"用）。取的是 `Local2Screen()` 的返回值 = 对话框 (0,0) 的
        屏幕坐标；这个调用在 `_area_org`（r134 那套坐标换算）里已经用通，不是新 API。
        `_xy2` 负责从返回的字符串/字典里抠数字。

        ⚠ **r340 加 `force` 与节流**：原来这里是 `Timer` 每 300ms 一次**无条件**跨坐标换算
        （面板常驻 = 每秒 3.3 次），而这个坐标**只在用户拖动窗口时才变**。
        节流到 `_POS_GAP` 秒一次；真正需要最新位置的那一处（`_open_settings` 算落点）
        改成 `force=True` 现取现用 —— **把精度需求放在需要的那一刻，Timer 只做低频兜底**。
        `AiCmd.Execute` 的"关掉再开回原位"读的是上一轮记下的值，不受影响。"""
        if not force:
            _now = time.time()
            if _now - MainDialog._pos_gap < MainDialog._POS_GAP:
                return
            MainDialog._pos_gap = _now
        try:
            dx, dy = _xy2(self.toolbar_filler.GetDialog().Local2Screen())
        except Exception as e:
            if self._pos_err_n < 2:            # 只报前两次（节流后频率更低，但仍可能持续错）
                self._pos_err_n += 1
                dbg("记屏幕位置 ERR %s: %s" % (type(e).__name__, e))
            return
        if AiCmd.last_pos != (dx, dy):
            AiCmd.last_pos = (dx, dy)
            if self._pos_logged < 3:
                self._pos_logged += 1
                dbg("面板屏幕位置(%d,%d) 已记下 第%d次" % (dx, dy, self._pos_logged))

    _POS_GAP = 1.0          # r340：兜底刷新间隔（秒）。位置变化不需要 300ms 精度

    def Timer(self, *args):
        # r296：每拍顺手记一次面板在屏幕上的位置（C4D 不替我们记，见 `_record_screen_pos`）。
        self._record_screen_pos()
        # r293 撤掉了 r292 加的"开框后延时补绘两次"：那是猜"我们画完被 C4D 回贴盖住"时的动作，
        # 真因是 `PreviewArea._draw_rect` 纵向没裁剪、图片画到区外（见 `preview.py` 那段注释）。
        # r283 加、r284 收窄：**尺寸看门狗**。r282 挂在 `SizedArea.Resize` 上的补绘**一条都没触发过**
        # （日志 0 条 `.Resize`），而顶栏残帧还在——所以改成不依赖任何回调：每 tick 比一次尺寸签名，
        # 变了就把所有自绘区 Redraw 一遍。
        # r284：签名**只留 filler 宽高**（两个已验证的调用）。原来还把 `GetVisibleArea()` 的 repr 塞进来，
        # 那是"每 300ms 调一次没实测过的 API"，而且它若每次返回新对象，签名会永远不等 → 无限全窗重绘。
        # 那个 API 改成只在 `InitValues` 探一次。
        try:
            sig = self._size_sig()
            if self._size_sig_last is None:
                self._size_sig_last = sig          # 第一帧只记不刷，免得开局自己刷自己
            elif sig != self._size_sig_last:
                old = self._size_sig_last
                self._size_sig_last = sig
                self._size_chg_n += 1
                self._size_pending = True          # 刚变过；等它稳定一拍再动手
                if self._size_chg_n <= 20:         # 只报前 20 次，拖一次窗口就是几十 tick
                    dbg("尺寸签名变化(%d) %s -> %s" % (self._size_chg_n, old, sig))
            elif self._size_pending:
                # r287 曾在这里加 `self.LayoutChanged()`，**r288 撤掉**：真机报
                # `TypeError: Required argument 'id' (pos 1) not found`，查 SDK 2026.1 后确认
                # `LayoutChanged(id)` 的语义是"通知某个**动态 group** 的结构变了"（配合
                # `LayoutFlushGroup` 用），**不是整窗重绘入口**，我拿错了工具。
                # 真正的整区补绘入口是区级回调 `GeUserArea.Sized(w, h)`（r288 已挂上，见 `SizedArea`），
                # 这个看门狗从此只当兜底：`Sized` 万一在某些区不触发，稳定一拍后仍然逐区刷一遍。
                self._size_pending = False
                self._repaint_all()
        except Exception as e:
            dbg("尺寸看门狗 ERR %s: %s" % (type(e).__name__, e))
        # r160：撤销 r159 的开局权重守卫——守卫会在 C4D 重建布局的过程中插入
        # GroupWeightsLoad，与恢复流程互相踩踏导致右栏坍缩（导航器/历史消失）。
        # 权重只在 CreateLayout 时设置一次（r158 行为）。
        # r245：余额标签。开局拉一次，之后每次出图完成再拉（见 Timer 的 done 分支）。
        # 后台线程只写 self._bal_txt，SetString 留在这里（主线程）做，且只在文本真变了时调。
        try:
            if not getattr(self, "_bal_started", False):
                self._bal_started = True
                self._refresh_balance()
            else:
                _sg = ((self.cfg.get("base_url") or "").strip(),
                       (self.cfg.get("api_key") or "").strip())
                if _sg != getattr(self, "_bal_sig", None):
                    self._refresh_balance()   # 设置里换了地址/Key → 立刻重拉
            # r250 加、r282 扩到两个方向：usage / subscription **任一条没拿到**都先 4 秒后再试
            # （最多 4 次，之后才退回显示"已用"/"未知"）。
            _rt = getattr(self, "_bal_retry", 0.0)
            if _rt and time.time() - _rt > 4.0:
                self._bal_retry = 0.0
                self._refresh_balance()
            # r321：出图后排的补拉到点了就拉（站点账本滞后，见 `_bal_schedule_late`）
            _lt = getattr(self, "_bal_late", None)
            if _lt:
                _now = time.time()
                while _lt and _now >= _lt[0]:
                    # r339（P1-1）：以前是"先 pop 再拉"，而 `_refresh_balance` 第一行就有
                    # `if _bal_busy: return` —— 那一拍正好有余额请求在飞时，这一格被吃掉
                    # **而且永久丢失**（`_bal_late` 已经被清空），站点账本滞后的补拉就再也不会
                    # 发生。也就是 r321 专门为"出图了余额怎么不跟着变"装的机制，自己会静默失效。
                    # 现在挡住就留着，下一拍（300ms 后）再试。副作用是一次 tick 最多补拉一格 ——
                    # 两个点相差 75 秒，本来也不可能同时到点。
                    if getattr(self, "_bal_busy", False):
                        dbg("balance 补拉：上一拍还没回来，留到下一拍")
                        break
                    _lt.pop(0)
                    dbg("balance 补拉到点，再拉一次")
                    self._refresh_balance()
                self._bal_late = _lt or None
            _bt = getattr(self, "_bal_txt", None)
            if _bt and _bt != getattr(self, "_bal_shown", None):
                self._bal_shown = _bt
                # r261：余额改成自绘标签，更新不再是 SetString，而是写文本 + Redraw
                # （仍在 Timer 主线程做，跨线程调控件那条红线没动）。
                try:
                    self.balance_lbl.text = _bt
                    self.balance_lbl.Redraw()
                except Exception as be:
                    dbg("balance 自绘刷新 ERR %s" % be)
        except Exception as e:
            dbg("balance tick ERR %s" % e)
        # r183：生成中——左下角状态栏动态走秒（Ai 出图耗时）
        if self.busy and getattr(self, "_gen_t0", None):
            try:
                _ph = getattr(self, "_gen_phase", "")
                self.status("生成中… 用时 %s%s"
                            % (self._fmt_hms(time.time() - self._gen_t0),
                               ("｜" + _ph) if _ph else ""))
            except Exception as te:
                _err_once("生成中计时写状态栏", te)
        try:
            while True:
                kind, payload = self.q.get_nowait()
                dbg("Timer process kind=%s" % kind)
                # r337：**自动重取这一支必须排在迟到筛选之前**（`docs/integrations.md` 那条）。
                # 它拿的是上一世那单的任务号，天生"迟到"，过一遍 `_gen_pid` 会被永远丢掉；
                # 而且它**不碰 busy** —— 这一趟没有任何正在跑的单，那把锁不该被它动。
                if kind == "refetch":
                    self._apply_refetch(payload)
                    continue
                # r318：**迟到回包必须按任务号筛掉**。上一单还没回来就点下一张，那个慢线程
                # 回来的 done/fail 会把新单的 busy、占位行、状态栏一起顶掉
                # （现象：新单还在跑却显示"生成完成"，或"生成中"灰点行凭空消失）。
                if kind != "error":
                    _pid = payload.get("pid") if isinstance(payload, dict) else payload
                    if _pid != getattr(self, "_gen_pid", None):
                        dbg("Timer 忽略迟到消息 kind=%s pid=%s 当前单=%s"
                            % (kind, _pid, getattr(self, "_gen_pid", None)))
                        continue
                    self._gen_pid = None      # 一单只认一条终局消息
                if kind == "error":
                    self.busy = False
                    self._gen_t0 = None
                    self.status(payload)
                elif kind == "done":
                    self.busy = False
                    elapsed = (time.time() - self._gen_t0) \
                        if getattr(self, "_gen_t0", None) else 0
                    self._gen_t0 = None
                    payload["dur"] = elapsed
                    self._settle_history(payload)
                    self._load_history_ui()
                    self._sel_hist(0)
                    # r339（P0-3）：**必须喂表里那一条，不能喂 `payload`**。
                    # 上一行 `_load_history_ui()` 从盘重读并**整体替换** `self.history`，
                    # 里面全是**新对象**；`payload` 是刚被替换掉的那份，它的身份已经作废。
                    # 而 `_show_entry` 做的正是 `self.current_entry = e`，于是每次生成之后
                    # `current_entry` 都成了**不在 `self.history` 里的孤儿** ——
                    # `_miss_idx` 按对象身份找下标恒返回 None，「图已不在盘上」那句从此再也不出现。
                    # （r338 亲手写的身份判据，被这一处"整表替换"破坏掉了。）
                    if self.hist_sel >= 0:
                        self._show_entry(self.history[self.hist_sel], 0)
                    self._refresh_balance()   # r245：出图后立刻回拉账单，扣多少当场见数
                    self._bal_schedule_late("done")   # r321：站点账本滞后，+45s/+120s 各补拉一次
                    # r182：出图后从"白膜"切到"只看结果"（AI 图叠上），A/B/对比可再切
                    self.mode = 1
                    self._redraw_modepicker()
                    self._redraw_hist()
                    # r183：状态栏显示 用时 + 尺寸 + 文件大小
                    sz = fs = ""
                    try:
                        if self.bmp_result is not None:
                            sz = "  尺寸:%dx%d" % (self.bmp_result.GetBw(),
                                                  self.bmp_result.GetBh())
                        p0 = (payload.get("results") or [None])[0]
                        if p0 and os.path.exists(p0):
                            fs = "  %.1f KB" % (os.path.getsize(p0) / 1024.0)
                    except Exception:
                        pass
                    # r251/r252：少给图必须明说。r252 起我们本来就一次只要 1 张，
                    # 所以少图只有两种原因：某一次请求失败（part_err 带原因），或站点一次少吐。
                    _got = len(payload.get("results") or [])
                    _want = payload.get("count") or _got
                    _short = ""
                    if _want and _got < _want:
                        _short = "｜注意：只拿到 %d/%d 张" % (_got, _want)
                        if payload.get("part_err"):
                            _short += "（%s）" % payload["part_err"]
                        dbg("GENPHASE 少给图 want=%d got=%d err=%s"
                            % (_want, _got, payload.get("part_err")))
                    self.status("生成完成 %d 张｜用时 %s%s%s%s"
                                % (_got, self._fmt_hms(elapsed), sz, fs, _short))
                elif kind == "fail":
                    # r218：失败也入历史（R=红点、缩略图放白膜 sent）
                    self.busy = False
                    elapsed = (time.time() - self._gen_t0) \
                        if getattr(self, "_gen_t0", None) else 0
                    self._gen_t0 = None
                    payload["dur"] = elapsed
                    self._settle_history(payload)
                    self._load_history_ui()
                    self._sel_hist(0)
                    # r339（P0-3）：同上，喂表里那一条，别喂已被换掉的 `payload`。
                    if self.hist_sel >= 0:
                        self._show_entry(self.history[self.hist_sel], 0)   # results 空 → 只显白膜
                    self._refresh_balance()   # r245：失败也可能已计费，照样回拉一次
                    self._bal_schedule_late("fail")   # r321：同上
                    self.mode = 2 if self.bmp_sent is not None else 0
                    self._redraw_modepicker()
                    self._redraw_hist()
                    _err = payload.get("err") or "未知错误"
                    self.status("生成失败：%s" % _err)
                    # r318：失败原因以前只写 26px 底条那一行，长句子直接被裁掉，而且下一次点
                    # 工具条任何按钮都会把它覆盖掉——等他想起来看时已经没了。弹窗把原因留住。
                    # r327：「重取结果」按钮撤掉之后这里只剩一条路，那就别再提那颗钮；
                    # 但"这一单站点可能已经出图、任务号是什么"要照实说 —— 钱已经扣了，
                    # 拿着号去站点任务页能把图取下来，这比"再按一次重跑"省一笔。
                    _tk = [str(t) for t in (payload.get("tasks") or []) if t]
                    if _tk:
                        _hint = ("这条存了站点任务号：%s\n"
                                 "钱已经扣了，站点那边可能已经出图 —— 可以拿这个号去站点任务页看。\n"
                                 "想在我们这边再出一张：点它选中，再按「载入这条」，核对完点「生成」（会再扣一次钱）。"
                                 % "、".join(t[:16] for t in _tk[:4]))
                    else:
                        _hint = "想重试：在历史里点它，再按「载入这条」，核对完点「生成」（会再扣一次钱）。"
                    self._alert("生成失败：%s\n\n这条已经记进右边历史（红点）。\n%s"
                                % (_err, _hint))
        except queue.Empty:
            pass
        except Exception as e:
            self.busy = False
            self.status("出错：%s" % e)

    # ---------- 其它 ----------
    def Close(self):
        """r326（体检报告·结构性 4）：本类以前**没有** `Close`，关窗那一刻没人知道自己被关了 ——
        线程还在跑、`q.put` 进去没人取、占位行烂在 `history.json` 里（就是 A2 那一族）。
        现在至少做到两件事：① 日志里留下"关窗时还有哪一单在跑、任务号是什么"；
        ② `_gen_pid` **不清**——对账靠它区分"本进程活的"和"陈的"，而重启之后本来就没有活的，
        那条占位行会在下次开面板时被判"已中断"，任务号也已经在提交当场存进 `tasks.json`，
        号留在记录里，去站点任务页还能把已付费的图捞回来（面板上那颗按钮 r327 已按领导要求撤掉）。
        ⚠ **09-30 定案：本 build 根本不调到这里，整个方法是空挂的。**
        决定性凭据：`12:00:40` 正有一单在轮询，`12:00:44` 他关掉面板又重开
        （`AiCmd.Execute 非首次` + `CreateLayout begin`），而 r326~r332 全程日志里
        `MainDialog Close` **0 命中**。所以"关窗时留一句日志"这件事**从来没发生过**，
        他看到的"关窗也照样出图"就是这个空挂的直接后果（线程照跑、没人被通知）。
        别再往这里挂任何清理；要判窗存活只能在 `Timer` 里自己判。
        方法暂时留着当这块的说明书，**删掉也不改变任何行为**。"""
        try:
            _pid = getattr(self, "_gen_pid", None)
            if getattr(self, "busy", False) and _pid:
                _t = getattr(self, "_gen_t0", None)
                dbg("MainDialog Close：关窗时仍有一单在跑 pid=%s 已用 %s "
                    "-> 下次开面板会判「已中断」，任务号已存进这条记录"
                    % (_pid, self._fmt_hms(time.time() - _t) if _t else "--"))
            else:
                dbg("MainDialog Close")
        except Exception as e:
            dbg("Close ERR %s: %s" % (type(e).__name__, e))
        return gui.GeDialog.Close(self)

    def _data_root(self):
        """r277：出图 / 参考图 / 历史 这些数据现在写到设置里自选的文件夹（没选就还是插件目录）。
        **本方法只做路径判断、绝不碰控件**——`_work_gen` 在后台线程里也要拿它决定落盘位置，
        在这儿加一句 `self.status()` 就是跨线程调 UI（本文件红线）。要提示用户请回到主线程做。
        `config.json` 不受影响，永远留在插件目录。"""
        root = api.data_root(PLUGIN_DIR, self.cfg)
        want = str(self.cfg.get("data_dir") or "").strip()
        if want and os.path.normpath(want) != root:
            dbg("data_dir 不可用(%s) -> 退回 %s" % (want, root))
        return root

    def _open_settings(self):
        try:
            self.settings_dlg = SettingsDialog(self)
            # r64：回退 r63 的 unique pluginid（ID_CMD+1000）——用户反馈 r4 的 ID_CMD+subid
            # 才是正确做法。保留完整 dbg 诊断，看 debug.log 确认 Open 状态。
            # r61：-1,-1 → -3,-3 强制 default 位置。
            dbg("_open_settings before Open pluginid=%s subid=%s"
                % (ID_CMD, SUBID_SETTINGS))
            # r336：不再交 C4D 的 default 位置（-3,-3 = 走它自己那套布局恢复，落点由不得我们），
            # 改成**贴着面板右上角开**，坐标 = 面板屏幕原点 + `_SETTINGS_XY`。
            # 面板原点拿不到就退回 -3,-3 —— 宁肯位置普通，也别开成一个找不到的地方。
            xy = None
            try:
                # r340：**现取一次**再用，不再只读 Timer 顺带记下的那个值。
                # `Timer` 那边为省 CPU 节流到 1 秒一次（坐标只在拖动窗口时才变），
                # 而"贴着面板右上角开"需要的是**这一刻**的位置 —— 刚拖完就点设置时，
                # 读节流值可能还是一秒前的。`_record_screen_pos(force=True)` 无视节流。
                self._record_screen_pos(force=True)
                if AiCmd.last_pos is not None:
                    xy = (int(AiCmd.last_pos[0]) + _SETTINGS_XY[0],
                          int(AiCmd.last_pos[1]) + _SETTINGS_XY[1])
            except Exception as e:
                dbg("设置窗算位置 ERR %s: %s -> 退回默认位置" % (type(e).__name__, e))
            if xy is None:
                ok = self.settings_dlg.Open(c4d.DLG_TYPE_ASYNC, ID_CMD,
                                            -3, -3, 480, 150, SUBID_SETTINGS)
            else:
                dbg("设置窗 开在屏幕(%d,%d) = 面板(%d,%d)+%s"
                    % (xy[0], xy[1], AiCmd.last_pos[0], AiCmd.last_pos[1], _SETTINGS_XY))
                ok = self.settings_dlg.Open(c4d.DLG_TYPE_ASYNC, ID_CMD,
                                            xy[0], xy[1], 480, 150, SUBID_SETTINGS)
            dbg("_open_settings after Open ok=%s" % ok)
            if not ok:
                self.status("设置窗打开失败(Open 返回 false)")
        except Exception as e:
            dbg("_open_settings except %s" % e)
            self.status("设置窗打开失败：%s" % e)

    def _startfile(self, path, missing="文件不存在"):
        # r318：「还没点选历史记录」和「文件真的不在了」是两件事，以前都报"文件不存在"，
        # 新手会以为图被删了。文案由调用方给。
        if not path or not os.path.exists(path):
            self.status(missing)
            return
        try:
            os.startfile(path)
        except Exception as e:
            self.status("打开失败：%s" % e)

    def _first_camera(self):
        """r165：SPEC 项6 —— 场景第一个相机（沿用旧 _to_camera 的递归收集）。"""
        try:
            doc = c4d.documents.GetActiveDocument()
            cams = []

            def walk(o):
                for c in o.GetChildren():
                    if c.CheckType(c4d.Ocamera):
                        cams.append(c)
                    walk(c)
            for o in doc.GetObjects():
                if o.CheckType(c4d.Ocamera):
                    cams.append(o)
                walk(o)
            return cams[0] if cams else None
        except Exception as e:
            # r326：这里吞掉异常返回 None，`_go_camera` 就会说"场景里没有相机"——
            # 而真凶可能是遍历到一半抛的（对象失效、`CheckType` 不对）。那是句假话，
            # 所以先留痕，再把话交给调用方去区分（见 `_go_camera` 的 `_cam_err`）。
            self._cam_err = "%s: %s" % (type(e).__name__, e)
            _err_once("收集相机", e)
            return None

    def _go_camera(self):
        """r165：SPEC 项6 —— 把当前历史条目的机位还原到场景第一个相机。"""
        e = self.current_entry
        if not e:
            self.status("先点选一条历史记录")
            return
        cam = e.get("camera")
        if not cam:
            self.status("旧记录未存机位")
            return
        m = cam.get("m")
        if not m or len(m) not in (9, 12):
            self.status("机位数据不完整")
            return
        target = self._first_camera()
        if target is None:
            # r326：区分"真的没有相机"和"收集到一半抛了"——后者说"场景里没有相机"是假话。
            _e = getattr(self, "_cam_err", None)
            self._cam_err = None
            if _e:
                self.status("找相机时出错（%s），详情看 debug.log" % _e)
            else:
                self.status("场景里没有相机")
            return
        try:
            _off = (m[9], m[10], m[11]) if len(m) >= 12 else (0, 0, 0)
            mg = c4d.Matrix(v1=c4d.Vector(m[0], m[1], m[2]),
                            v2=c4d.Vector(m[3], m[4], m[5]),
                            v3=c4d.Vector(m[6], m[7], m[8]),
                            off=c4d.Vector(_off[0], _off[1], _off[2]))
            target.SetMg(mg)
            fov = cam.get("fov")
            if fov and getattr(c4d, "CAMERA_AFOV", None) is not None:
                target[c4d.CAMERA_AFOV] = fov
            c4d.EventAdd()
            self.status("已回到机位：%s" % target.GetName())
        except Exception as ex:
            self.status("回机位失败：%s" % ex)


class SettingsDialog(gui.GeDialog):
    """中转站地址 / Key 设置窗。
    r274：Key 改成**假遮罩 + 「显示 Key」按钮**——字段里默认放一串圆点，真值存在 `self._key_real`。
    为什么不直接用原生遮罩：r273 的取证确认 `c4d.EDITTEXT_PASSWORD` 这个常量**存在**，
    但它是建控件时一次性传进去的 flag，**运行中改不了**，那样就做不出"点眼睛看一眼"——
    而领导两个都要（"输入能全部变成圆"+"加个小眼睛点一下可以看到KEY"）。
    原生那个密码框的字形也由不得我们挑（C4D 自己是小方块），所以自己画点串反而更可控。
    r275 改两处：圆点**与密钥一一对应**（不再是定长 16 个，领导指名要这样，位数就此可见——
    这是他的选择，不再坚持防长度泄露那条）。圆点字形试过换大的 `⬤`(U+2B2F)，r276 判"太大"→
    退回 `●`(U+25CF)。原生输入框没有字号 API，"大一点/小一点"只能靠换字形（`c4d-api-reality.md` 布局节）。"""

    _EYE = 2114          # 「显示 Key / 隐藏 Key」按钮（跟在 Key 那格右边）
    _LBL_DIR = 2115      # 「出图保存」标签
    _EDIT_DIR = 2116     # 保存路径输入框（也可以手打，不一定要走「浏览」）
    _BROWSE = 2117       # 「浏览…」按钮：弹文件夹选择
    _PAD1 = 2118         # 地址行第三列的空占位（3 列网格里不填会串到下一行去）
    _LBL_REFCACHE = 2119   # r331：「参考图缓存」标签
    _TXT_REFCACHE = 2120   # r331：这一行中间的数（共几个/多大 · 没在用的几个/多大）
    _BTN_REFCLEAN = 2121   # r331：「清理」按钮：把没在用的粘贴图送进回收站
    _LBL_HISTREC = 2122    # r333：「出图记录」标签
    _TXT_HISTREC = 2123    # r333：这一行中间的数（共几条 · 几条的图已不在盘上）
    _BTN_HISTPURGE = 2124  # r333：「清掉没图的」按钮（删记录，先弹确认 + 备份）
    MASK_CH = "●"        # 遮罩字形，个数与密钥一一对应（见类 docstring：⬤ 试过，判"太大"退回 ●）

    def __init__(self, main):
        gui.GeDialog.__init__(self)
        self.main = main
        self._key_real = ""      # 真值。遮罩态下字段里是 `_mask_now`，不能当密钥用
        self._mask_now = ""      # 当前画进字段的那串圆点（长度=密钥长度），保存时用它判"用户没动过"
        self._key_shown = False

    def CreateLayout(self):
        self.SetTitle("设置")
        # r272~r274 排版（都按领导截图来）：
        # ① 左右不顶边——每组各 8px 内边距；
        # ② 「保存设置」贴右、右边留一个字距（13px；本项目"字距"一律按 CJK 字宽 ≈13px 折算）；
        # ③ 底部说明与按钮**同一行、底对齐**（r274），行上内边距见下面 r275 那条；
        # ④ 贴右不能用 `GroupBegin(..., BFH_RIGHT)`（本 build 不生效），照 r240 删除框：
        #    前面塞一根空的 `BFH_SCALEFIT` 静态文字吃掉余宽。
        # `BFV_BOTTOM` 本 build 从没用过，缺失就当没有（退回 BFV_FIT），不拿它冒险。
        _BOT = getattr(c4d, "BFV_BOTTOM", None) or c4d.BFV_FIT
        # r277：字段区改 3 列，多出一列放每行的附属按钮；地址行没有按钮，第三列填个空占位，
        # 否则 C4D 会把下一个控件顺延到下一行、整个网格错位。
        self.GroupBegin(2110, c4d.BFH_SCALEFIT, 3)
        self.GroupBorderSpace(8, 6, 8, 0)
        self.AddStaticText(2103, c4d.BFH_LEFT, 0, 0, "中转站地址", 0)
        self.AddEditText(ID_EDIT_BASE, c4d.BFH_SCALEFIT)
        self.AddStaticText(self._PAD1, c4d.BFH_LEFT, 0, 0, "", 0)
        self.AddStaticText(2104, c4d.BFH_LEFT, 0, 0, "Key", 0)
        self.AddEditText(ID_EDIT_KEY, c4d.BFH_SCALEFIT)
        self.AddButton(self._EYE, c4d.BFH_LEFT | _BOT, 68, 0, "显示 Key")
        self.AddStaticText(self._LBL_DIR, c4d.BFH_LEFT, 0, 0, "出图保存", 0)
        self.AddEditText(self._EDIT_DIR, c4d.BFH_SCALEFIT)
        self.AddButton(self._BROWSE, c4d.BFH_LEFT | _BOT, 68, 0, "浏览…")
        # r331：第四行「参考图缓存」——治第二次体检第五节那条 `refs/` 只增不减
        # （09-30 实测 49 个 / 26MB）。数在 `InitValues` 现算，所以点完「清理」它会跟着变小。
        # 按钮宽照 68：与「显示 Key」「浏览…」同一列，改宽会把整列撑开、上面两行的按钮跟着漂。
        # 标签五字与「中转站地址」同宽，第一列不会被顶动。
        self.AddStaticText(self._LBL_REFCACHE, c4d.BFH_LEFT, 0, 0, "参考图缓存", 0)
        self.AddStaticText(self._TXT_REFCACHE, c4d.BFH_SCALEFIT, 0, 0, "", 0)
        self.AddButton(self._BTN_REFCLEAN, c4d.BFH_LEFT | _BOT, 68, 0, "清理")
        # r333：第五行「出图记录」——你在资源管理器里把图删了，插件这边记录照旧绿点、
        # 张数照旧，只有点「打开大图」才蹦一句"文件不存在"。这一行让它先看得见、再给一个手动清的口。
        self.AddStaticText(self._LBL_HISTREC, c4d.BFH_LEFT, 0, 0, "出图记录", 0)
        self.AddStaticText(self._TXT_HISTREC, c4d.BFH_SCALEFIT, 0, 0, "", 0)
        # 这颗按钮宽度给 0（自然宽）不是随手：上面两行的「显示 Key」「浏览…」都是 68px 放四个字，
        # 这句五个字塞进 68 会被截成"清掉没图…"。第三列因此宽约 10px，同列那两颗是 BFH_LEFT
        # 不会跟着拉长，只是第二列的输入框窄一点点。
        self.AddButton(self._BTN_HISTPURGE, c4d.BFH_LEFT | _BOT, 0, 0, "清掉没图的")
        self.GroupEnd()
        self.GroupBegin(2111, c4d.BFH_SCALEFIT, 3)
        # r275：上内边距 20 → 13。r274 那个 20 名义上就是 1.5 字距，但领导看图判"有点宽"——
        # 因为 C4D 在两组之间自己还会留一道间距，20 是叠在它上面的。先降一档到 13（一个字距），
        # 加上那道天然间距正好落在 1.5 字距上下。再宽/再窄都只动这一个数。
        self.GroupBorderSpace(8, 13, 13, 6)
        self.AddStaticText(ID_SET_STATUS, c4d.BFH_LEFT | _BOT, 0, 0,
                           "key 只存在插件目录 config.json。", 0)
        self.AddStaticText(2113, c4d.BFH_SCALEFIT, 0, 0, "", 0)
        self.AddButton(ID_BTN_SAVE, c4d.BFH_LEFT | _BOT, 0, 0, "保存设置")
        self.GroupEnd()
        # r272 那个只放按钮的 2112 组已并入 2111，不再使用。
        # r277 取证、23:18 出答案：**`c4d.storage` 里没有任何选目录的接口**（`storage 选目录 API: []`），
        # 所以 `clip.pick_folder()` 那条 Win32 路是唯一办法、不是权宜。探测行留着，换版本再看。
        try:
            dbg("storage 选目录 API: %s" % [n for n in dir(c4d.storage) if 'FOLD' in n.upper()])
        except Exception as e:
            dbg("storage 探测 ERR %s" % e)
        return True

    def InitValues(self):
        try:
            self.SetString(ID_EDIT_BASE, self.main.cfg.get("base_url", ""))
        except Exception as e:
            dbg("设置窗 读地址 ERR %s" % e)
        try:
            self._key_real = str(self.main.cfg.get("api_key", "") or "")
            self._paint_mask()
        except Exception as e:
            dbg("设置窗 遮罩 Key ERR %s" % e)
        # r280：字段里显示**设置的那个**目录（不是退回之后的），两者不一致时把"其实正写到哪儿"
        # 写在下方状态行。否则用户以为图存在自己选的盘上、实际在插件目录里，找不着还以为是 bug。
        try:
            want = str(self.main.cfg.get("data_dir") or "").strip()
            eff = api.data_root(PLUGIN_DIR, self.main.cfg)
            self.SetString(self._EDIT_DIR, want or eff)
            if want and os.path.normpath(want) != eff:
                dbg("设置窗：自定义路径不可用 %s -> 实际写 %s" % (want, eff))
                self.SetString(ID_SET_STATUS, "自定义路径暂时用不了，现在写到：" + eff)
        except Exception as e:
            dbg("设置窗 读数据目录 ERR %s: %s" % (type(e).__name__, e))
        # r282：r276/r277 试的两次"取消预选中"（`SetFocus(False)`、`SetFocus(ID_BTN_SAVE)`）
        # **从来没跑通过**——本 build 的 `GeDialog` 没有 `SetFocus`，日志里三次
        # `设置窗 取消预选 ERR AttributeError`。死代码删掉。"打开设置别把地址整栏选中"这件事
        # 目前是**未解决**（见 BLOCKED ㊃）：能试的只剩"InitValues 里把内容清空再回填"这类绕法，
        # 得先确认选中态到底是不是焦点造成的。
        self._paint_refcache()      # r331：「参考图缓存」那一行的数
        self._paint_histrec()       # r333：「出图记录」那一行的数
        # r335：起一个只跑两拍的定时器，试把「中转站地址」那格的整条预选中弄掉（见 `Timer`）。
        # 这条从 r276 挂到现在，`SetFocus` 本 build 没有，所以是**实验不是修复** —— 成不成看他回话。
        self._unselect_ticks = 0
        try:
            self.SetTimer(200)
        except Exception as e:
            dbg("设置窗 起定时器 ERR %s: %s -> 取消预选这一招没处跑" % (type(e).__name__, e))
        return True

    def _refcache_txt(self):
        """「参考图缓存」那一行显示的数字：**只扫不删**。
        目录与"还有人要用"的集合都从主面板现拿，所以粘了新图、删过槽之后再开设置窗，
        看到的都是当下这一份，不是上次开窗时留下的。"""
        m = self.main
        try:
            d = api.refs_dir(m._data_root())
            cand, csize, total, tsize = api.unreferenced_pastes(d, m._ref_keep_set())
        except Exception as e:
            dbg("设置窗 扫参考图缓存 ERR %s: %s" % (type(e).__name__, e))
            return "读不出来"
        if not total:
            return "还没有粘贴过图"
        if not cand:
            return "共 %d 个 / %s，都在用" % (total, api.human_size(tsize))
        return "共 %d 个 / %s，其中没用到的 %d 个 / %s" % (
            total, api.human_size(tsize), len(cand), api.human_size(csize))

    def _paint_refcache(self):
        try:
            self.SetString(self._TXT_REFCACHE, self._refcache_txt())
        except Exception as e:
            dbg("设置窗 写参考图缓存数 ERR %s: %s" % (type(e).__name__, e))

    def _histrec_txt(self):
        """「出图记录」那一行显示的数字：**只扫不删**。
        三种话术必须分开，别把"目录没挂上"报成"你的记录烂了"：
        全都读不到 → 报目录可疑；有全缺的 → 报几条能清；只缺一两张 → 报缺数（那些不给清）。
        r337：量词跟着列表走 —— 一次出多张的那条在列表里就是**一组**，这里再说"条"
        就对不上他看到的画面（"设置里面的怎么还是条，不是组"）。见 `_unit_cnt`。"""
        m = self.main
        try:
            m._scan_missing()
            miss = getattr(m, "_miss", None) or {}
            hist = m.history or []
            with_img = [e for e in hist if (e.get("results") or [])]
            if getattr(m, "_miss_suspect", False):
                return "有图的 %s 全都读不到 —— 像是数据目录没挂上，先确认盘在不在" % _unit_cnt(with_img)
            gone = [hist[i] for i, (a, b) in miss.items() if a >= b]
            part = [hist[i] for i, (a, b) in miss.items() if a < b]
            if not miss:
                return "共 %s，图都在" % _unit_cnt(hist)
            txt = "共 %s" % _unit_cnt(hist)
            if gone:
                txt += "，其中 %s 的图已不在盘上" % _unit_cnt(gone)
            if part:
                txt += "%s%s缺了一两张" % ("，另有 " if gone else "，", _unit_cnt(part))
            return txt
        except Exception as e:
            dbg("设置窗 扫出图记录 ERR %s: %s" % (type(e).__name__, e))
            return "读不出来"

    def _paint_histrec(self):
        try:
            self.SetString(self._TXT_HISTREC, self._histrec_txt())
        except Exception as e:
            dbg("设置窗 写出图记录数 ERR %s: %s" % (type(e).__name__, e))

    def Timer(self, *args):
        """r335：试着把「中转站地址」那格开框时的整条预选中弄掉（本 build 没有 `SetFocus`）。
        ⚠ **r335 那版是失控的**：收尾写的是 `return n < 2`，以为"返回 False 定时器就停"——
        真机 09-30 11:42 一路打到**第 160 拍**，也就是每 200ms 把地址清空重填一次，
        他正在打字都会被抹掉。这 build 的 `Timer` 不看返回值。
        r336 改成三件事一起做：① 一个 `_unselect_done` 硬闸，做完就**直接 return**，
        定时器再响也不干活；② 显式 `SetTimer(0)` 请求关掉自己；③ 日志只在头两拍打，
        不再每拍刷。返回 False 仍然留着（万一哪天它生效）。"""
        if getattr(self, "_unselect_done", False):
            return False
        n = getattr(self, "_unselect_ticks", 0) + 1
        self._unselect_ticks = n
        try:
            cur = str(self.GetString(ID_EDIT_BASE) or "")
            self.SetString(ID_EDIT_BASE, "")
            self.SetString(ID_EDIT_BASE, cur)
            if n <= 2:
                dbg("设置窗 取消预选 第%d拍：重填走通（地址长度 %d）" % (n, len(cur)))
        except Exception as e:
            dbg("设置窗 取消预选 第%d拍 ERR %s: %s" % (n, type(e).__name__, e))
        if n >= 2:
            self._unselect_done = True
            try:
                self.SetTimer(0)
            except Exception as e:
                dbg("设置窗 关定时器 ERR %s: %s" % (type(e).__name__, e))
            return False
        return True

    def _paint_mask(self):
        # r275：圆点个数 = 密钥长度（领导："一个字符对应一个圆"），所以每次都要按真值重算
        self._mask_now = self.MASK_CH * len(self._key_real)
        try:
            self.SetString(ID_EDIT_KEY, self._mask_now)
        except Exception as e:
            dbg("设置窗 写遮罩 ERR %s" % e)

    def _toggle_eye(self):
        """显示 <-> 隐藏。收起时把字段里的明文收回 `_key_real`，所以"看一眼再收起"不会丢改动。"""
        if self._key_shown:
            try:
                self._key_real = str(self.GetString(ID_EDIT_KEY) or "")
            except Exception as e:
                dbg("eye 收起读字段 ERR %s" % e)
            self._key_shown = False
            self._paint_mask()
            label = "显示 Key"
        else:
            self._key_shown = True
            try:
                self.SetString(ID_EDIT_KEY, self._key_real)
            except Exception as e:
                dbg("eye 显示明文 ERR %s" % e)
            label = "隐藏 Key"
        try:
            self.SetString(self._EYE, label)
        except Exception as e:
            dbg("eye 按钮文字 ERR %s" % e)
        dbg("settings eye -> shown=%s" % self._key_shown)

    def _count_data(self, root):
        """数一下 root 下 history/ 与 refs/ 里有多少文件、多大（搬之前给领导看一眼规模）。"""
        n = 0
        size = 0
        for sub in ("history", "refs"):
            d = os.path.join(root, sub)
            for dirpath, _dirnames, filenames in os.walk(d):
                for fn in filenames:
                    try:
                        n += 1
                        # 用 dirpath 不是 d：目录里有子文件夹时按 d 拼路径 getsize 会抛，
                        # 异常被下面吞掉就等于**少算字节数**（弹窗上报给领导的 MB 会偏小）
                        size += os.path.getsize(os.path.join(dirpath, fn))
                    except Exception:
                        pass
        return n, size

    def _migrate_data(self, old_root, new_root):
        """把 `old_root` 下的 history/ 与 refs/ 搬到 `new_root`。
        **先复制、核对数量，全成才删源**：历史条目里存的是绝对路径，搬一半最糟
        （老记录会指向空文件，历史面板直接开天窗）。
        复制完顺手把 history.json 里的路径前缀整体换成新目录，再存到新位置，
        这样搬过去之后老记录仍然指得到新文件。
        返回 (搬走的文件数, 错误说明或 None)；出错时**源文件一个都没删**。"""
        moved = 0
        want, _size = self._count_data(old_root)
        try:
            for sub in ("history", "refs"):
                src = os.path.join(old_root, sub)
                if not os.path.isdir(src):
                    continue
                for dirpath, _dirnames, filenames in os.walk(src):
                    rel = os.path.relpath(dirpath, old_root)
                    dst_dir = os.path.join(new_root, rel)
                    if not os.path.isdir(dst_dir):
                        os.makedirs(dst_dir)
                    for fn in filenames:
                        s = os.path.join(dirpath, fn)
                        d = os.path.join(dst_dir, fn)
                        if os.path.normpath(s) == os.path.normpath(d):
                            moved += 1        # 本来就在目标位置（正常走不到，调用方已挡同目录）
                            continue
                        if os.path.exists(d):
                            # r280：同名但**内容不同** -> 立刻停手。删源是最后一步，现在退出源文件完好；
                            # 代价是新目录里留下几个刚复制过去的文件，所以要把文件名报清楚让人去删。
                            # r338：判据从"大小不同"换成"字节不同"（`api.same_file`）。以前两张
                            # 同大小、不同内容的图会被当成同一个文件放行，然后源那份跟着目录一起被删。
                            if not api.same_file(s, d):
                                return moved, ("目标里已有同名但内容不同的文件：%s；已停手，源文件没动" % fn)
                        else:
                            shutil.copy2(s, d)
                        moved += 1
            if moved < want:
                return moved, "只复制了 %d/%d 个文件，源文件没动" % (moved, want)
            # 历史里的绝对路径换成新目录（json 里路径只出现在字符串里，整串替换最省事也最稳）
            try:
                entries = api.load_history(old_root)
            except Exception as e:
                return moved, "历史路径改写失败(%s)，源文件没动" % e
            if entries is None:
                # r318：读不出来 != 没有历史。以前这里 `if entries:` 走假分支、
                # 一声不吭地继续往下**删源目录** —— 那正好把唯一一份能手工救的坏文件删了。
                return moved, "旧目录的 history.json 读不出来，源文件我没动，请先手工看看那份文件"
            if entries:
                txt = json.dumps(entries, ensure_ascii=False)
                txt = txt.replace(json.dumps(old_root, ensure_ascii=False)[1:-1],
                                   json.dumps(new_root, ensure_ascii=False)[1:-1])
                api.save_history(new_root, json.loads(txt))
            # 到这儿复制与历史都齐了，才敢删源
            for sub in ("history", "refs"):
                src = os.path.join(old_root, sub)
                if os.path.isdir(src):
                    shutil.rmtree(src, ignore_errors=True)
        except Exception as e:
            dbg("迁移数据 ERR %s: %s" % (type(e).__name__, e))
            return moved, "%s: %s（源文件没动）" % (type(e).__name__, e)
        return moved, None

    def _browse_dir(self):
        """「浏览…」：选一个文件夹填进路径框。走 Win32 是**查过之后的结论**，不是权宜——
        `debug.log:126` 那条 `storage 选目录 API: []` 实测本 build 的 `c4d.storage` 里没有任何选目录接口。
        r327：换成领导要的那种窗口（`IFileOpenDialog`，带地址栏和「选择文件夹」按钮），
        并且**把当前已经设的那个目录传进去**当起始位置。"""
        try:
            cur = str(self.GetString(self._EDIT_DIR) or "").strip()
        except Exception as e:
            dbg("浏览 读路径框 ERR %s: %s" % (type(e).__name__, e))
            cur = ""
        p = clip.pick_folder(initial=cur or None)
        # r319：以前只打返回值，于是"取不到"和"你按了取消"在日志里是同一句话。
        # 现在把 clip 那边的失败原因一起带上（`clip.last_err` 是本文件既有约定）。
        err = getattr(clip, "last_err", None)
        dbg("pick_folder -> %r clip_err=%r initial=%r" % (p, err, cur))
        if not p:
            # 取消就安静返回；**做不到**必须说，否则又是一次"点了没反应"
            if err:
                m = self.main
                if m is not None:
                    m.status("选文件夹没成功：%s（详情看 debug.log）" % err)
                self.status("选文件夹没成功，原因看 debug.log")
            return
        try:
            self.SetString(self._EDIT_DIR, p)
        except Exception as e:
            dbg("设置窗 写路径 ERR %s" % e)

    def Command(self, id, msg):
        if id == self._EYE:
            self._toggle_eye()
            return True
        if id == self._BROWSE:
            self._browse_dir()
            return True
        if id == self._BTN_REFCLEAN:
            # r331：「清理」= 把 `refs/` 里没在用的粘贴图送进回收站。不弹确认框是**想过**的：
            # 走的是回收站、救得回来，按本项目那条判据（"救不救得回来"而不是"改没改数据"）
            # 可逆动作再拦一道就是把它演成不可逆。看得见结果的地方是下面那句状态行 + 重扫的数。
            try:
                r = self.main._sweep_refs()
            except Exception as e:
                dbg("设置窗 清理参考图缓存 ERR %s: %s" % (type(e).__name__, e))
                r = "清理失败：%s（文件没动）" % type(e).__name__
            dbg("设置窗 清理 -> %s" % r)
            # 数**重扫**而不是拿刚才那句里的数改：有文件被占用时送删会少成几个，
            # 只有重扫才看得见"其实没清干净"。
            self._paint_refcache()
            try:
                self.SetString(ID_SET_STATUS, r)
            except Exception as e2:
                dbg("设置窗 写状态行 ERR %s: %s" % (type(e2).__name__, e2))
            return True
        if id == self._BTN_HISTPURGE:
            # r333：「清掉没图的」= 把图已经全不在盘上的记录从历史里去掉。
            # 确认框在 `_purge_missing` 里面弹（那里才知道几条、备份写到哪儿），这里只管报结果。
            try:
                r = self.main._purge_missing()
            except Exception as e:
                dbg("设置窗 清没图记录 ERR %s: %s" % (type(e).__name__, e))
                r = "清理没成：%s（一条没删）" % type(e).__name__
            dbg("设置窗 清没图 -> %s" % r)
            self._paint_histrec()      # 重扫拿当下真数，不拿刚才那句里的数改
            try:
                self.SetString(ID_SET_STATUS, r)
            except Exception as e3:
                dbg("设置窗 写状态行 ERR %s: %s" % (type(e3).__name__, e3))
            return True
        if id == ID_BTN_SAVE:
            m = self.main
            # r280：两处 `GetString` 以前没包 try——它一抛整个 Command 就死在 C4D 手里、连一行日志都没有，
            # 正是 r279 那批"静默失效"的同一种病。现在读不到就沿用 cfg 里的原值，并留痕。
            try:
                base_in = str(self.GetString(ID_EDIT_BASE) or "")
            except Exception as e:
                dbg("设置窗 读地址 ERR %s: %s -> 沿用原值" % (type(e).__name__, e))
                base_in = str(m.cfg.get("base_url") or "")
            m.cfg["base_url"] = base_in.strip().rstrip("/")
            try:
                txt = str(self.GetString(ID_EDIT_KEY) or "")
            except Exception as e:
                dbg("设置窗 读 Key ERR %s: %s -> 保持原值" % e)
                txt = self._mask_now if not self._key_shown else self._key_real
            if not self._key_shown and txt == self._mask_now:
                key = self._key_real      # 遮罩态没动过：绝不能把那串圆点当密钥存下去
            else:
                key = txt.strip()         # 明文态改过，或遮罩态下直接重打了一遍新 key
                self._key_real = key
            m.cfg["api_key"] = key
            # r277：数据目录。空 = 回到插件目录（存 ""，不留脏值）。
            # r280 修三个问题：
            #  ① 原来选「否（不搬）」会把 new_root 退成 old_root，等于**路径也没改**，
            #    跟弹窗里那句"否 = 只改保存路径，老文件留在原地"自相矛盾。现在"选定哪个目录"
            #    和"搬不搬"彻底分成两件事。
            #  ② 原来先写 `cfg["data_dir"]` 再去搬：搬失败时设置已经指向半空的新目录，
            #    紧接着又按新目录重载历史 → 面板直接空掉（老记录其实完好地在旧目录里）。
            #    现在**搬成功才提交新路径**。
            #  ③ 新旧目录互相嵌套时不搬（见 `_is_inside` 那条注释——真能丢文件）。
            old_root = api.data_root(PLUGIN_DIR, m.cfg)
            try:
                want_dir = str(self.GetString(self._EDIT_DIR) or "").strip()
            except Exception as e:
                dbg("设置窗 读保存目录 ERR %s: %s -> 目录不改" % (type(e).__name__, e))
                want_dir = ""
            plugin_norm = os.path.normpath(PLUGIN_DIR)
            chosen = os.path.normpath(want_dir) if want_dir else plugin_norm
            note = None      # 目录/搬迁的结论要留到最后一条状态里，否则会被"设置已保存"盖掉
            if want_dir and not os.path.isdir(chosen):
                try:
                    os.makedirs(chosen)
                except Exception as e:
                    # 建不出来就别改路径——否则 `_data_root()` 每次都会静默退回插件目录，
                    # 设置里显示的却是那个建不出来的地方，两边对不上更难查。
                    note = "保存路径建不出来：%s（目录保持原样）" % e
                    m.status(note)
                    chosen = old_root
            if chosen != old_root:
                n, size = self._count_data(old_root)
                _move = False
                if n:
                    try:
                        _move = ConfirmDialog.ask(
                            "把现有的 %d 个文件（约 %.1f MB）搬到\n%s\n\n"
                            "是 = 搬过去（搬完原文件夹里的会移走）\n"
                            "否 = 只改保存路径，文件留在原地\n"
                            "     ⚠ 记录本身也在 history 文件夹里，不搬的话**列表会先空掉**\n"
                            "     （老记录老文件都还在原地，改回原路径就重新看得见）"
                            % (n, size / 1048576.0, chosen))
                    except Exception as qe:
                        # 默认拒绝这个方向是对的（不搬最多少搬几个文件，路径照样改），但要留痕
                        dbg("迁移确认 ERR %s: %s -> 不搬" % (type(qe).__name__, qe))
                        _move = False
                    if _move and (_is_inside(old_root, chosen) or _is_inside(chosen, old_root)):
                        # 嵌套目录：搬 = 先复制再 `rmtree(旧/history)`。若新目录恰好在旧 history/refs
                        # 底下，那一步会把刚复制过去的东西连源一起删掉。宁可只改路径、不搬。
                        note = "新旧目录互相包含，只改路径不搬文件"
                        m.status(note)
                        _move = False
                if not _move:
                    m.cfg["data_dir"] = "" if chosen == plugin_norm else chosen
                    if note is None:
                        note = ("保存路径已改（原目录里没有要搬的文件）" if not n
                                else "文件没搬：列表已指向新目录（那儿还没有记录），"
                                     "老记录仍在原文件夹，改回原路径就看得见")
                else:
                    moved, err = self._migrate_data(old_root, chosen)
                    if err:
                        # err 自己已经说了"源文件没动"，这里只补一句路径未改，别把状态栏写重复
                        note = "换目录没做完：%s（保存路径未改）" % err
                        m.status(note)
                        dbg("迁移中断 old=%s new=%s moved=%s err=%s"
                            % (old_root, chosen, moved, err))
                    else:
                        m.cfg["data_dir"] = "" if chosen == plugin_norm else chosen
                        note = "已把 %d 个文件搬到 %s" % (moved, chosen)
                        m.status(note)
            # r340：**地址不是 https 时说一句**。`api._req` 把 `Authorization: Bearer <key>`
            # 明文放进请求头，而 base_url 是用户手填的、插件只做 `.rstrip("/")` ——
            # 填 `http://` 就是 API Key 明文过网（设置窗里那个假遮罩只挡屏幕，不挡网络）。
            # **只提示不拦**：有人就是走内网 http 中转站，拦住等于功能不能用。
            # 本机回环（localhost/127.0.0.1/::1）不算——那不出网。
            try:
                _bu = (m.cfg.get("base_url") or "").strip()
                _host = _bu.split("//", 1)[-1].split("/", 1)[0].split("@")[-1].split(":")[0]
                if _bu.lower().startswith("http://") and \
                        _host.lower() not in ("localhost", "127.0.0.1", "::1"):
                    note = ((note + "｜") if note else "") + \
                        "⚠ 中转站地址不是 https，API Key 会明文过网（确认这是内网/可信线路）"
                    dbg("设置窗 base_url 非 https host=%r" % _host)
            except Exception as e:
                dbg("设置窗 查 https ERR %s: %s" % (type(e).__name__, e))
            # r326（体检报告 S2 的**唯一**允许越闸的入口）：设置窗点保存 = 用户当面重新填过
            # 地址与 Key，这时可以写盘。但盘上那份既然读不动，就**先改名留底再写**，
            # 免得那可能是唯一一份带 Key 的文件被无声覆盖；留底失败就干脆不写。
            m._mark_cfg("base_url", "api_key", "data_dir", "model")
            if m.cfg_err:
                cf = api.config_path(PLUGIN_DIR)
                bak = cf + ".broken-" + time.strftime("%Y%m%d-%H%M%S")
                try:
                    os.replace(cf, bak)
                except Exception as e:
                    dbg("CONFIG 留底失败 %s: %s -> 不写盘（那份坏文件还是唯一线索）"
                        % (type(e).__name__, e))
                    note = "配置没写：盘上那份读不动、又留底失败（看 debug.log）"
                    m.status(note)
                else:
                    m.cfg_err = None
                    m._save_cfg("设置窗保存(读不动留底后)")
                    note = ((note + "｜") if note else "") + "原 config 读不动，已留底为 " \
                           + os.path.basename(bak)
                    m.status(note)
            elif not m._save_cfg("设置窗保存"):
                note = ((note + "｜") if note else "") + "配置没写进去，原因看 debug.log"
            if not self._key_shown:
                self._paint_mask()        # 存完按新长度重画圆点，别把刚打的明文留在框里
            # 只有目录真的换了才重读历史（新位置可能另有一份、或路径刚被改写）
            if api.data_root(PLUGIN_DIR, m.cfg) != old_root:
                try:
                    # r317：去掉这里那句直读赋值——`load_history` 现在可能返回 None（读不出来），
                    # 而下一行 `_load_history_ui()` 本来就会重载并处理 None，赋值纯属多余还会污染内存。
                    m._load_history_ui()
                except Exception as e:
                    dbg("设置窗 换目录后重载历史 ERR %s: %s" % (type(e).__name__, e))
            m.fill_combos()
            m.status("设置已保存" if note is None else "设置已保存｜" + note)
            # r277：领导要"点保存设置直接关窗"。`_open_settings` 每次都新建对话框，
            # 所以关掉不会留下脏状态，下次打开重新走 InitValues。
            self.Close()
        return True


class AiCmd(plugins.CommandData):
    dlg = None
    opened = False      # r248：本 C4D 进程内是否已经开过（进程重启即回 False）
    last_pos = None     # r296：本进程内面板在屏幕上的左上角坐标，由 `MainDialog` 的 Timer 记

    def Execute(self, doc):
        if AiCmd.dlg is None:
            AiCmd.dlg = MainDialog()
        first = not AiCmd.opened
        # r317：票要等首开真成功再吃（见下面 `if ok: AiCmd.opened = True`）。
        # 以前在这里就置 True，一旦首开抛异常或返回 False，本进程之后每次都走"非首次"分支
        # （宽高传 -1,-1 = 按布局最小值注册，这条语义是实测钉死的）→ 窗口永久塌成一小块。
        if first:
            # 本进程第一次：`-3,-3` + 1400x900。实测语义（别再混）：`-3,-3` = **吃**我们给的宽高、
            # 位置交给 C4D（它把首开算在屏幕中间，领导要保留这个）；`-1,-1` = **忽略**宽高、按最小布局注册
            # （r285 踩过，就是那次"初始窗口很小"）。
            # r286~r295 这里还连着调第二次 `Open`（当时以为首开"只注册不显示"、要点第二下）——
            # 那个真因是导入期扫懒加载的 `c4d`，r286 删掉后首开就已经建窗，**这轮把多余的第二次撤掉**。
            # 位置：r299 之前交给 C4D（`-3,-3`），领导 09-24 说"初始位置太上了"——日志实测它落在
            # 屏幕 (3013,82)（离顶只剩 82 像素）。改成自己算：**在鼠标所在那块屏的工作区里居中**
            # （他点命令时鼠标必然在 C4D 那块屏上，双屏因此不会算错屏；工作区 = 不含任务栏）。
            # 取不到矩形就退回 `-3,-3`（旧行为）。尺寸仍给 1400x900。
            rect = clip.cursor_monitor_rect()
            if rect is None:
                dbg("AiCmd.Execute 首次开 → 拿不到显示器矩形，位置交给 C4D (-3,-3)")
                x, y = -3, -3
            else:
                x = rect[0] + max(0, (rect[2] - rect[0] - 1400) // 2)
                y = rect[1] + max(0, (rect[3] - rect[1] - 900) // 2)
                dbg("AiCmd.Execute 首次开 → 屏工作区%s 内居中 @(%d,%d) 1400x900"
                    % (str(rect), x, y))
            # **分两步，因为这两个参数不能同时给**（14:05 实测：位置吃住了、尺寸塌成最小）：
            # `顶栏 filler：272x28` = 布局最小值，而 `面板屏幕位置(3140,250)` 正是算出来的那个坐标。
            # 语义就此钉死：`defaultw/defaulth` **只在 xpos/ypos = -3 时被采纳**，
            # 给正数坐标或 -1,-1 都按最小布局注册（r285 的 `-1,-1` 是同一件事）。
            # 所以：第一句 `-3,-3` + 1400x900 把尺寸注册进去（r286~r299 一直这么做，实测有效），
            # 第二句再显式给位置、宽高填 -1,-1（= 沿用刚注册的尺寸；r296 的"回到记好的位置"就是这句，已验通）。
            try:
                ok = AiCmd.dlg.Open(c4d.DLG_TYPE_ASYNC, ID_CMD, -3, -3, 1400, 900,
                                    SUBID_MAIN)
                dbg("AiCmd.Execute 首次开 注册尺寸 ok=%s" % ok)
            except Exception as e:
                dbg("AiCmd.Execute 首次开 注册尺寸 ERR %s: %s" % (type(e).__name__, e))
            try:
                ok = AiCmd.dlg.Open(c4d.DLG_TYPE_ASYNC, ID_CMD, x, y, -1, -1,
                                    SUBID_MAIN)
                dbg("AiCmd.Execute 首次开 挪到(%d,%d) ok=%s" % (x, y, ok))
            except Exception as e:
                dbg("AiCmd.Execute 首次开 挪位置 ERR %s: %s" % (type(e).__name__, e))
                ok = False
            if ok:
                AiCmd.opened = True      # r317：只有真开起来才算"本进程开过"
            return ok
        # 之后同一进程内再关再开：**位置自己存自己传**（r296）。
        # 领导 09-24 实测：`-5,-5` 在这个 build 里**不记位置** —— 首开在中间，关掉再开就回左上角，
        # 移动到别处再开还是左上角；尺寸它是记的。所以尺寸继续交给 C4D（`-1,-1`），位置显式给像素。
        pos = AiCmd.last_pos
        if pos is None:
            dbg("AiCmd.Execute 非首次 → 还没记到位置，退回 -5,-5")
            x, y = -5, -5
        else:
            dbg("AiCmd.Execute 非首次 → 回到记好的屏幕位置 (%d,%d)" % (pos[0], pos[1]))
            x, y = pos
        try:
            ok = AiCmd.dlg.Open(c4d.DLG_TYPE_ASYNC, ID_CMD, x, y, -1, -1, SUBID_MAIN)
        except Exception as e:
            dbg("AiCmd.Execute 非首次 ERR %s: %s" % (type(e).__name__, e))
            ok = False
        return ok


plugins.RegisterCommandPlugin(ID_CMD, "AI 生图", 0, None,
                              "AI 生图工作台（中转站生图/AB 对比/历史）", AiCmd())
