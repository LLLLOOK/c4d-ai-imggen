# -*- coding: utf-8 -*-
"""工具层（r341：ai_imggen.pyp 拆分第 1 刀，整块剪切自 .pyp 第 27~508 行，逻辑一个字符没改）。
装什么：dbg 日志族 / 全部控件 ID 与主题色常量 / 绘制原语（_pen/_text/_rect/_dot/_capsule）/
纯函数（load_bmp/_norm_colw/_unit_cnt 等）/ 自绘区基类 SizedArea。
纪律：本文件只许依赖系统库 + c4d/gui/bitmaps + api.rotate_log，**不许**反向 import 主对话框或入口；
主文件 `from uiutil import *` 按文件尾 `__all__` 取用（含下划线名），preview.py 显式 import 其中几个。"""
import os
import re
import time

import c4d
from c4d import gui, bitmaps

import api

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))

LOG_PATH = os.path.join(PLUGIN_DIR, "debug.log")

# r318：以前是 `set()` —— 同一条消息**第二次起永久静默**。排障时这最坑：
# 偶发错误只打第一条，看不出它到底发生了几次，还容易被误判成"就出过一次"。
# 改成每条最多 3 次（够看出频率，又不会被每帧日志刷满），并给字典封顶。
# r319 补一刀：光"最多 3 次"会把**文本恒定**的里程碑行砍断 ——
# `Command id=2050`、`Timer process kind=done` 每次文本一模一样，第 4 次点生成、
# 第 4 次出图完成就此隐形，而这两句恰恰是"点了到底有没有接到"的唯一凭据。
# 所以超过 3 次之后不再逐条打，但在第 4/8/16/32… 次补一条带次数的汇总：
# 既不刷盘，也看得出"这个事发生过不止三次"。
_LOGGED = {}
_LOG_MAX = 3
# r326：`debug.log` 以前**纯追加、永不轮转**（体检报告第五节最后一条）。它是本项目唯一的取证通道，
# 涨到几 MB 之后 grep 和整读都变慢，最要命的是关键行被冲散。现在每 200 次写入查一次大小，
# 过 2MB 就滚成 `debug.log.1`（最多再留一档 `.2`）。计数从 1 起，所以**导入那一次就查**，
# 不必等攒够 200 条。
_LOG_WRITES = [0]


def dbg(msg):
    try:
        n = _LOGGED.get(msg, 0)
        count = n + 1
        if len(_LOGGED) > 4000:      # 防无界增长（消息里带坐标/尺寸这类会变的内容）
            _LOGGED.clear()
        # r319 自己的一个坑：计数**必须加在提前 return 之前**。先 return 再赋值的话，
        # 第 4 次之后 `_LOGGED[msg]` 就永远停在 4，"2 的幂补一条"这条路一次都走不到 ——
        # 表现和改之前几乎一样（第 5 次起全静默），只是多打了一句谎话式的「累计第 4 次」。
        _LOGGED[msg] = count
        # n>=_LOG_MAX 之后只在做为 2 的幂的那一次放行（count & n == 0 <=> count 是 2 的幂）
        if n >= _LOG_MAX and (count & n) != 0:
            return
        tail = "" if count <= _LOG_MAX else "  [累计第 %d 次]" % count
        _LOG_WRITES[0] += 1
        if _LOG_WRITES[0] % 200 == 1:
            # 轮转**单独一个 try**：它一抛就把这一条日志一起带走了（本文件红线"一个 try 别堆
            # 多个副作用"）。`tests/test_dbg_dedup.py` 的隔离命名空间里根本没有 `api`，
            # 少了这层 try，那条测试第一次写入就会静默丢失 —— 它替我抓到了这个。
            try:
                api.rotate_log(LOG_PATH)      # 滚过之后这一句要写进新的 debug.log
            except Exception:
                pass
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s %s%s\n" % (time.strftime("%H:%M:%S"), msg, tail))
    except Exception:
        pass

ID_CMD = 1062001
SUBID_MAIN, SUBID_SETTINGS = 1, 3   # r320：独立大图窗删了，它那个 2 号一起退役，别再发给别的窗口（老用户的窗口布局里存过它）

ID_TAB_SET = 2002
ID_BALANCE = 2340      # r245：工具条「设置」左边的账单文字（原生 AddStaticText，SetString 更新）
ID_GRP_MAIN = 2004
ID_PROMPT = 2020
ID_BTN_ADDREF, ID_BTN_PASTE, ID_BTN_DELREF, ID_BTN_CLRREF = 2031, 2032, 2033, 2034
ID_COMBO_MODEL = 2040
ID_COMBO_RATIO, ID_COMBO_QUAL, ID_COMBO_COUNT = 2042, 2043, 2044
ID_BTN_GEN = 2050
ID_STATUS = 2060
ID_HISTCOL = 2070
ID_PREVIEW_MAIN = 2080
ID_M_SPLIT, ID_M_A, ID_M_B, ID_M_SWAP = 2085, 2086, 2096, 2097
ID_BTN_OPENRESULT, ID_BTN_OPENDIR = 2094, 2087  # r179：OPENRESULT 2092→2094（2092 是内容行 group，撞号）
ID_ZOOM, ID_ZOOMPC = 2099, 2088
ID_FIL = 2108
ID_BTN_RERUN = 2095  # r164：SPEC 项2（2096=ID_M_B，勿撞）。**r332 起按钮改叫「载入这条」**，
# 原名「原样重跑」—— 它现在只把参数摆回面板、不发单，名字里再带"跑"就骗人了。
ID_BTN_GOCAM = 2098  # r165：SPEC 项6「回机位」（SPEC 原文 2096 撞 ID_M_B/2097 撞 ID_M_SWAP，改 2098）
# r326 加过 `ID_BTN_REFETCH = 2109`（「重取结果」），**r327 按领导要求撤掉、2109 就此空出来**。
# 别急着复用这个号（同 2093 那条：老用户存过的窗口布局里可能有痕迹），复用前先 grep。
ID_EDIT_BASE, ID_EDIT_KEY, ID_BTN_SAVE = 2100, 2101, 2102
ID_SET_STATUS = 2107
# r48 新增
ID_GRP_SCROLLIN = 2301  # 滚动列内层内容组（原字面量 2020 与 ID_PROMPT=2020 撞号）
ID_GRP_ZOOMROW = 2302   # 右列顶部缩放行组（AddSlider + "100 %" + 三角）
ID_GRP_HISTIN = 2304    # 历史内框组（列头 + 列表区）
ID_ZOOMTXT = 2305       # 缩放行右侧 "100 %" 静态文本
# r52：HSplitLine 类 / ID_HSPLIT 删除。工具条底边只靠 GroupBorderNoTitle(2009) 提供（native 边框，跟 C4D 主题走）。
# 历史：r48 加 HSplitLine 是"自绘横线 + GroupBorderNoTitle 双保险"，但 (43,43,43) 自绘线在 (43,43,43) 背景上完全融合看不见。
# r50：r49 新增的 PV 装饰工具条已移除；右侧导航器面板（NavPanelArea + 缩放行）恢复（领导原意是去掉画布浮层）。
ID_NAV_PANEL = 2308     # 右侧上半段 group（导航器面板外框）
ID_NAV_AREA = 2309      # NavPanelArea 的 UserArea ID（导航器/柱状图 tabs + 内容）
ID_GRP_AI = 2310        # 右侧下半段 group（AI 生图 panel 外框）
ID_HSPLIT = 2306        # 自绘 1px 横线 HSplitLine（r60 定型：attach 在 2009 group 外，主 group GroupSpace(0,0) 消间距）
ID_GRP_PROMPTBOX = 2313  # r98：第三个包围框（提示词→生成整块）group
ID_BOTTOM_LINE2 = 2314   # r98：底部装饰贯穿线 HSplitLine 实例
ID_LBL_HIST = 2319       # r99：历史标签缩进组（对齐"暂无历史"）
ID_LBL_PROMPT = 2320     # r99：提示词标签缩进组
ID_LBL_REF = 2321        # r99：参考图标签缩进组
ID_SLOT_ROW = 2322       # r101：6 个参考图槽的横排 group（替代当年那单块自绘槽区，那个类 r320 已删）
ID_SLOT_BASE = 2400      # r101：6 个 SlotCell 的起始 ID（2400~2405）
ID_GRP_BOTTOMSTRIP = 2324  # r112：底部条 group（全宽线 + 100%，含 8px/3px 间距）
ID_ZOOMPC_WRAP = 2325      # r115：100% 左缩进 5px 的包装组（线保持全宽）
ID_GRP_GENREF = 2327       # r122：框3 内 参考图+生成 包装组（提示词下方分隔条拖它调提示词框高）
ID_GRP_HISTBOX = 2328      # r122：历史 列头+列表 的大包围框（不含 历史 标签和打开结果按钮）
ID_GRP_PGRID = 2329        # r123：框3 内层网格 [提示词|参考图+生成]（外层 PROMPTBOX 画边框——网格组画不出边框）
ID_HISTLBL = 2330          # r124：自绘「历史」加粗亮字标签（native 静态字改不了字重/颜色）
ID_BTN_WRAP = 2331         # r128：提示词「自动折行」按钮（原生 WORDWRAP 不折无空格中文，改插硬换行）
ID_GRP_TOP = 2332          # r152：方案A 上块子网格 [导航器|历史]（内分隔条只动这两框，提示词区在块外）
ID_CHK_FREE = 2337         # r264：「开启自由模式」勾选框（提示词标签行，跟在自动折行右边）
ID_LBL_FREEPUSH = 2338     # r266：同排的空 SCALEFIT 顶撑（把勾选框推到行尾，拖栏宽仍贴右）

# r62：工具条 5 个按钮之间的水平间距（px），0=紧贴（PV 原版观感）/ 2=轻微 / 4=明显。
# 作用于 2009 group 内部（GroupSpace），与主 group 的 GroupSpace(0,0) 是不同层级。
TOOLBAR_BTN_GAP = 2

COL_BG = (43, 43, 43)


def _theme_rgb(names, fallback):
    """查询 C4D 主题色（按 names 顺序试，常量不存在或抛错就用 fallback）。"""
    for n in names:
        cid = getattr(c4d, n, None)
        if cid is None:
            continue
        try:
            v = c4d.GetColorRGB(cid)
        except Exception:
            continue
        try:
            return int(v.x * 255), int(v.y * 255), int(v.z * 255)
        except Exception:
            continue
    return fallback


# 自绘 split/边框线色：跟 C4D panel 边框走，找不到再 fallback
COL_LINE = _theme_rgb(
    ("COLOR_PANEL_BORDER", "COLOR_BORDERGROUP", "COLOR_LINE"),
    (31, 31, 31),
)
# r55：领导要求 31 灰。fallback (31,31,31) 与背景 (43,43,43) 差 12 色阶，肉眼明显可见。
if COL_LINE[0] + COL_LINE[1] + COL_LINE[2] > 93:
    COL_LINE = (31, 31, 31)
# r184：历史列表选中行高亮色——对标 Picture Viewer 历史面板的蓝紫选中条（领导"选中是紫色高亮"）。
COL_HIST_SEL = (60, 66, 110)
COL_SEL = (255, 180, 50)

# r269：槽位角色**写死**，不再提供切换入口（领导："直接固定槽位角色，不做切换了"）。
# 槽1=白膜锁构图、槽2=场景（槽4空时兼环境光）、槽3=材质、槽4=可选独立光影、槽5/6=自由。
# r351 不改角色键，只收紧 scene 提示词；自由=只当一般参考，不进职责分工。
# `config.json` 里的 `slot_roles` 键从此**不再被读取**（值留着没删，恢复只需把读取改回来）。
SLOT_ROLES = ("film", "scene", "material", "light", "free", "free")
# 工具条专用底色：4 图标 + ToolBarFiller + 设置按钮整条一色
TOOLBAR_BG = (43, 43, 43)
# 工具条按钮激活态底色（C4D Picture Viewer 深色皮肤标准激活态：整片亮蓝色块，
# 强对比反馈"被选中"。COL_SEL 旧值 (255,180,50) 已废——它原本是上下 1-px 亮线的颜色，
# 视觉太弱被取代）。先用 C4D 2024 深色皮肤典型值 (80,105,145)，实际渲染如不符再调。
TOOLBAR_SEL_BG = (80, 105, 145)


def load_bmp(path):
    # r319：这里以前全静默返 None。"点历史里某条、大图区一片黑/缩略图一个灰圆"
    # 就是这么来的，而日志里一个字都没有 —— 分不清是文件没了、格式不认、还是解码失败。
    # 去重表按消息全文计数，所以同一个坏文件只会报几次，不会每帧刷。
    try:
        b = bitmaps.BaseBitmap()
        r = b.InitWith(path)
        if b.GetBw() > 0 and b.GetBh() > 0:
            return b
        dbg("load_bmp 解出空图 path=%s ret=%r exists=%s"
            % (path, r, os.path.exists(path) if path else None))
    except Exception as e:
        dbg("load_bmp ERR %s: %s path=%s exists=%s"
            % (type(e).__name__, e, path,
               os.path.exists(path) if path else None))
    return None


# 历史列表 4 条列分隔线的默认位置（领导 09-24 亲手拖好的那四个分数）
COLW_DEFAULT = (0.4006, 0.4647, 0.6442, 0.7019)
COLW_MIN, COLW_MAX, COLW_GAP = 0.02, 0.98, 0.03


def _norm_colw(vals):
    """把配置里那 4 个列宽分数修成"能用的"那一版 → `(分数元组, 是否动过)`。
    体检报告 B6：以前读盘只验"长度是 4、能转 float"，**非递增**的存值要靠绘制里
    `_seps()` 那句 `x = max(prev + 8, x)` 硬顶，极端时最后一根线越过 `cw-1`，
    `_clip`/`_hclip` 就变成反向矩形（行为未定义）。修在读盘这一道，不等绘制兜。
    规则与 `_drag_sep` 拖拽时用的是同一套：夹进 [0.02,0.98]、相邻至少留 0.03。"""
    if not isinstance(vals, (list, tuple)) or len(vals) != 4:
        # 没有这个键（首次运行）不算"动过"，别一开面板就往配置里写默认值
        return COLW_DEFAULT, vals is not None
    try:
        raw = [float(x) for x in vals]
    except Exception:
        return COLW_DEFAULT, True
    fr = [max(COLW_MIN, min(COLW_MAX, x)) for x in raw]
    for i in range(1, 4):
        if fr[i] < fr[i - 1] + COLW_GAP:
            fr[i] = min(COLW_MAX, fr[i - 1] + COLW_GAP)
    return tuple(fr), tuple(fr) != tuple(raw)


_ERR_N = {}


def _err_once(tag, e=None, limit=3):
    """异常日志的**限流**出口：同一个 `tag` 只报前 `limit` 次。
    r326（体检报告"静默异常还有很大一片"那条）：本文件一百多个 `except` 里有一批是绘制/刷新路径
    —— 直接给每个都加一行 `dbg` 会把 `debug.log` 刷爆，而它是本项目**唯一的取证通道**，
    毁了比不报更糟。所以：报，但每个位置只报前几次。计数在模块级，重启归零。"""
    try:
        n = _ERR_N.get(tag, 0)
        if n >= limit:
            return
        _ERR_N[tag] = n + 1
        if e is None:
            dbg("%s ERR（本进程第%d次）" % (tag, n + 1))
        else:
            dbg("%s ERR（本进程第%d次）%s: %s" % (tag, n + 1, type(e).__name__, e))
    except Exception:
        pass


def _as_xy(v):
    """从 `Screen2Local()` / `Local2Screen()` 的返回值里抠出两个整数。
    r133 实测：本 build 这两个调用返回的是**字符串/字典**（不是 Vector），所以只能抠数字。
    抠不到就抛 —— 调用方（`HistLabelArea._to_local`）要靠"抛异常"区分"换算失败"和"换算成 (0,0)"，
    返回 (0,0) 那种旧写法会让越界点击被当成命中区域左上角。"""
    m = re.findall(r"-?\d+\.?\d*", str(v))
    if len(m) >= 2:
        return int(float(m[0])), int(float(m[1]))
    raise ValueError("bad xy %r" % (v,))


def _unit_cnt(recs):
    """一批历史记录 -> 给人看的那句「N 组 M 条」。判据与列表里的组行**同一条**：
    结果图 ≥2 张的算一组，其余（单张、失败行、中断行）算一条。
    r336 只把状态栏那句"这一条"改成"这一组"，r337 领导又指着设置窗的「共 6 条」问
    "怎么还是条，不是组" —— 计数从此走这里，别再各写一份。"""
    rs = list(recs or [])
    grp = sum(1 for e in rs if len(e.get("results") or []) >= 2)
    sgl = len(rs) - grp
    if grp and sgl:
        return "%d 组 %d 条" % (grp, sgl)
    return ("%d 组" % grp) if grp else ("%d 条" % sgl)


def _unit_word(e):
    """一条记录在人话里是「这一组」还是「这条记录」。**判据与组行、与 `_unit_cnt` 同一条**
    （结果图 ≥2 张 = 一组）。返回 `(长式, 短式)`：长式当主语（"删除这条记录？"），
    短式接在时间后面（"09-30 12:01 这条没有图"）。r338 起这类句子只准从这里取量词。"""
    if len((e or {}).get("results") or []) >= 2:
        return "这一组", "这一组"
    return "这条记录", "这条"


def film_outline_note(bmp):
    """估读白底灰模在图1里的剪影。彩色、触边或前景太淡时沿用普通提示词。"""
    if bmp is None:
        return ""
    rows = {}
    try:
        w, h = bmp.GetBw(), bmp.GetBh()
        if min(w, h) < 50:
            return ""
        # 50×50 格的中心恰好落在 1%、3%……99%，无需依赖图像处理库。
        for y in range(1, 100, 2):
            xs = []
            for x in range(1, 100, 2):
                rgb = bmp.GetPixel(x * w // 100, y * h // 100)[:3]
                if min(rgb) >= 242:
                    continue
                if max(rgb) - min(rgb) > 12 or x in (1, 99) or y in (1, 99):
                    return ""
                if max(rgb) <= 205:
                    xs.append(x)
            if xs:
                rows[y] = (min(xs), max(xs))
    except Exception as e:
        dbg("白模轮廓采样失败：%s" % e)
        return ""
    if len(rows) < 6 or len(rows) != (max(rows) - min(rows)) // 2 + 1:
        return ""
    levels = sorted(rows)
    slices = []
    for fraction in (0.2, 0.5, 0.8):
        y = levels[round((len(levels) - 1) * fraction)]
        left, right = rows[y]
        slices.append("距顶%d%%处，左右边缘约在距左%d%%和%d%%" % (y, left, right))
    return ("【图1白模轮廓】以整张图左上角为原点，轮廓从距顶约%d%%延伸至%d%%。%s。"
            "沿这个剪影给现有可见面上材质，保持各部件在画面里的朝向。让手和道具适配产品的原姿态。"
            % (levels[0], levels[-1], "；".join(slices)))


def compute_hist(bmp):
    bins = [0] * 256
    try:
        bw, bh = bmp.GetBw(), bmp.GetBh()
        # r327：采样网格 128×128 → 64×64。`GetPixel` 每次都是一个 Python→C 调用，
        # 16384 次在 4K 图上实测就是"点一下历史要等一下"的那一段；直方图只有 256 个桶，
        # 4096 个点足够把形状画对（导航器里那 32 根柱每根摊到上百个点）。
        sx = max(1, bw // 64)
        sy = max(1, bh // 64)
        for y in range(0, bh, sy):
            for x in range(0, bw, sx):
                px = bmp.GetPixel(x, y)
                v = (px[0] + px[1] + px[2]) // 3
                bins[max(0, min(255, v))] += 1
    except Exception as e:
        dbg("hist err %s" % e)
        return None
    return bins


def _is_inside(a, b):
    """`b` 在 `a` 里面（含相等）？用于换保存目录时判断新旧目录互相嵌套——
    嵌套还去"复制完删源"是会丢文件的（新目录若落在旧的 history/ 底下，删源等于把刚复制的也删掉）。
    两个路径都先 normpath；不同盘符时 `commonpath` 会抛，按"不包含"处理。"""
    try:
        na, nb = os.path.normpath(a), os.path.normpath(b)
        return os.path.commonpath([na, nb]) == na
    except Exception:
        return False


_PEN_ERR_N = {}


def _pen(area, rgb):
    """设画笔色。**两路都失败必须打日志**（r290）：09-23 17:25 那张截图量到工具条 filler 画成
    **(0,0,0) 纯黑**而不是 (43,43,43)，而 `DrawMsg` 确实被调了（日志 `ToolBarFiller.DrawMsg#2 区=1113x28
    rect=(0,0,1113,28)`）—— 只剩"设色没生效、`DrawRectangle` 拿默认黑画笔"这一种解释。
    原来这里两层 `except` 全是 `pass`，正好违反本页「except 里必须显式打日志」那条。
    本函数在 `DrawMsg` 里、每帧都调，所以**按区类名各限 3 条**。"""
    try:
        area.DrawSetPen(c4d.Vector(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0))
        return
    except Exception as e1:
        s1 = "%s: %s" % (type(e1).__name__, e1)
    try:
        area.DrawSetPen(rgb)
        return
    except Exception as e2:
        k = type(area).__name__
        n = _PEN_ERR_N.get(k, 0)
        if n < 3:
            _PEN_ERR_N[k] = n + 1
            dbg("DrawSetPen 两路都失败 %s｜Vector 路 %s｜tuple 路 %s: %s（默认画笔=黑，画出来就是黑条）"
                % (k, s1, type(e2).__name__, e2))


def _text(area, x, y, s):
    try:
        area.DrawText(s, x, y)
    except Exception:
        try:
            area.DrawText(x, y, s)
        except Exception:
            try:
                area.DrawText(x, y, 0, s)
            except Exception as e:
                dbg("DrawText fail %r %s" % (s, e))


def _rect(area, x1, y1, x2, y2):
    try:
        area.DrawLine(x1, y1, x2, y1)
        area.DrawLine(x2, y1, x2, y2)
        area.DrawLine(x2, y2, x1, y2)
        area.DrawLine(x1, y2, x1, y1)
    except Exception as e:
        dbg("DrawLine fail %s" % e)


def _dot(area, cx, cy, r, rgb, y_bot=None):
    """r224：逐行画实心圆点（R 状态列）。用像素中心亚像素采样让边缘更圆。
    r312：`y_bot` = 允许画到的最后一行——列表底边切到半行时靠它自裁，不依赖 C4D 的裁切原语。"""
    try:
        import math
        _pen(area, rgb)
        for dy in range(-r, r + 1):
            if y_bot is not None and cy + dy > y_bot:
                continue
            half = int(math.floor(math.sqrt(max(0.0, r * r - dy * dy)) + 0.5))
            area.DrawLine(cx - half, cy + dy, cx + half, cy + dy)
    except Exception as e:
        dbg("dot fail %s" % e)


def _capsule(area, x1, y1, x2, y2, rgb):
    """竖向胶囊（两端半圆的圆角矩形）：**逐行 `DrawLine`，端部按半圆收进**。
    不用 `DrawRoundRect`——本 build 有没有这个原语至今没在真机验过（当年 `TextBtnArea._body` 那个
    那个探针从没挂载过），而 `DrawLine` 是 `_dot`/`_rect` 一直在用的已验通原语。
    代价约 30~60 次调用/帧（一个 24px 高的 `_dot` 就要 11 次），历史面板这个量级无所谓。"""
    try:
        import math
        _pen(area, rgb)
        bw = x2 - x1 + 1
        n = y2 - y1 + 1
        if bw < 3 or n < 1:
            area.DrawLine(x1, y1, x2, y2)
            return
        R = bw / 2.0
        cx = x1 + (bw - 1) / 2.0
        c_top = y1 + R - 0.5        # 顶半圆圆心所在行
        c_bot = y2 - R + 0.5        # 底半圆圆心所在行
        for y in range(y1, y2 + 1):
            if y < c_top:
                dy = c_top - y
            elif y > c_bot:
                dy = y - c_bot
            else:
                dy = 0.0
            if dy >= R:             # 矮胶囊两端半圆会重叠，圆外的行直接跳过
                continue
            half = math.sqrt(max(0.0, R * R - dy * dy)) - 0.5
            xa, xb = int(round(cx - half)), int(round(cx + half))
            if xb < xa:
                xb = xa
            area.DrawLine(xa, y, xb, y)
    except Exception as e:
        dbg("capsule fail %s" % e)


def _xy2(v):
    """从 `Screen2Local()` / `Local2Screen()` 的返回值里抠出两个数。
    r133 实测这俩返回的是**带数字的字符串/字典**（不是元组），正则抠最稳。抠不出来就抛。"""
    import re as _re
    m = _re.findall(r"-?\d+\.?\d*", str(v))
    if len(m) >= 2:
        return int(float(m[0])), int(float(m[1]))
    raise ValueError("bad xy %r" % (v,))


def _area_org(area):
    """本区在**对话框**里的原点 (x, y)。换算式在历史区上实测验通（r134，见
    `HistColumnArea._conv_one`）：`Screen2Local()` = 屏幕(0,0) 在本区局部的位置（=本区屏幕原点取负），
    `GetDialog().Local2Screen()` = 对话框(0,0) 的屏幕位置，两者相加取负即本区的对话框坐标。
    拿不到就返回 None——这只是取证，绝不能把绘制带崩。"""
    try:
        ax, ay = _xy2(area.Screen2Local())
        dx, dy = _xy2(area.GetDialog().Local2Screen())
        return -ax - dx, -ay - dy
    except Exception:
        return None


# ---------- r286：r283 那套"消息号 → BFM_ 名"反查表**整块删掉** ----------
# 它是 r283 唯一在 `Open()` **之前**执行的新代码（导入期对懒加载的 `c4d` 连做 26 次 `getattr`）。
# 时间线：r249~r282 共 27 次会话"第一下就开框"，10:29 起 r283 的 7 次重启**连 `AiCmd.Execute` 都没打**
# （= 导入本身就没走完），10:37 之后退化成"Execute 有、`CreateLayout` 没有"。
# 本页早就记着"导入期 `hasattr(gui, X)` 不可靠、`c4d`/`gui` 属性是懒加载的"——
# 那就不能在导入期去扫它。唯一消费者是 `MainDialog.Message` 的取证，而那个回调本 build 根本不触发。
# **r290 退回 `True`。** 这个开关是 r285 为「卡图」做的试验（假设：离屏缓冲建得太早 → 新露出的条带不补画）。
# 真机把假设否掉了两半：r286 关着它卡图照旧；r289 关着它**工具条 filler 画成纯黑 (0,0,0)**（逐像素量的）。
# 也就是说关掉它没治好病，还添了新病 → 恢复原状，卡图另找。r341 前 preview.py 还有一份平行副本，拆分后**全项目只剩这一份**。
_USE_OFFSCREEN = True


def _use_offscreen(area):
    """自绘区离屏缓冲总开关。**r285 试验性关掉**（改回 True 即一字符退回旧行为）。
    原先 13 个区全是在**第一次 `DrawMsg` 里**才 `OffScreenOn()`，而 C4D 在 `CreateLayout`
    之后还会再做一次布局恢复（见 r159 那段），于是"建缓冲那一刻的尺寸"必然小于最终尺寸
    ——多出来的条带 C4D 不再问我们要画面，就一直显示旧像素。这解释了同一族三个症状：
    开框即残（他没动过窗口）、拉动一下才消失、以及只有 `BalanceLabelArea` 是新的（Timer 里主动 Redraw）。"""
    if _USE_OFFSCREEN:
        area.OffScreenOn()


class SizedArea(gui.GeUserArea):
    """**尺寸一变就强制整区重绘**的自绘区基类（r282 建，r288 才把回调名挂对）。

    `GeUserArea` 被拉宽/放大时，新露出来的条带不会自动补画，旧画面盖到新位置上
    = 屏幕上一块"卡出来的画面"，要再拉动一下才消失。同一个症状本项目踩了四回：
    r211 `PreviewArea`、r217 `HistColumnArea`、r282 收进本基类、09-23 领导又报。

    **r288 的关键更正：回调真名是 `Sized(self, w, h)`，`GeUserArea` 根本没有 `Resize` 这个方法**
    （Python SDK 2026.1 `c4d.gui.GeUserArea`：`Sized` = "Called when the user area is resized"，
    文档推荐的补绘做法就是在 `Sized()` 里调 `Redraw()`；同页**没有** `Resize` 条目）。
    所以 r211/r217/r282 那三次"挂了 `Resize` 之后症状消失"**全是空挂**，
    `debug.log` 里 `.Resize` 0 命中也不是"本 build 不发尺寸事件"，而是**名字写错了**——
    我前几轮把它当成环境限制写进了 `c4d-api-reality.md`，那条已一并纠正。
    日志每个实例只报前 3 次（拖拽时 `Sized` 是连发的，逐条打会刷满 debug.log；r289 从 1 次放宽到 3 次是为了看时序）。
    """

    # 计数一律走**类属性**兜底：离线 stub 的 GeUserArea 带 `__getattr__`（缺属性返回假函数=恒真），
    # 用 `getattr(self, "_sz_n", 0)` 兜不住，只有类属性才能让离线测试真的走进那条分支。
    # 报"前 3 次"而不是 1 次（r289）：一次就报完看不出**时序**——要判的是"`Sized` 之后 C4D 有没有
    # 回头调本区 `DrawMsg`"，必须能看到连着几条的先后。
    _sz_n = 0

    def Sized(self, w, h):
        report = self._sz_n < 3
        if report:
            self._sz_n += 1
        try:
            gui.GeUserArea.Sized(self, w, h)
        except Exception as e:
            if report:
                dbg("%s.Sized 基类 ERR %s: %s（不影响下面强制 Redraw）"
                    % (type(self).__name__, type(e).__name__, e))
        try:
            self.Redraw()
        except Exception as e:
            if report:
                dbg("%s.Redraw ERR %s: %s" % (type(self).__name__, type(e).__name__, e))
        if report:
            try:
                dbg("%s.Sized#%d(%dx%d) -> 已调 Redraw" % (type(self).__name__, self._sz_n, w, h))
            except Exception as e:
                dbg("%s.Sized 取证行 ERR %s: %s" % (type(self).__name__, e))

__all__ = [
    "LOG_PATH", "_LOGGED", "_LOG_MAX", "_LOG_WRITES", "dbg", "ID_CMD",
    "SUBID_MAIN", "SUBID_SETTINGS", "ID_TAB_SET", "ID_BALANCE", "ID_GRP_MAIN", "ID_PROMPT",
    "ID_BTN_ADDREF", "ID_BTN_PASTE", "ID_BTN_DELREF", "ID_BTN_CLRREF", "ID_COMBO_MODEL", "ID_COMBO_RATIO",
    "ID_COMBO_QUAL", "ID_COMBO_COUNT", "ID_BTN_GEN", "ID_STATUS", "ID_HISTCOL", "ID_PREVIEW_MAIN",
    "ID_M_SPLIT", "ID_M_A", "ID_M_B", "ID_M_SWAP", "ID_BTN_OPENRESULT", "ID_BTN_OPENDIR",
    "ID_ZOOM", "ID_ZOOMPC", "ID_FIL", "ID_BTN_RERUN", "ID_BTN_GOCAM", "ID_EDIT_BASE",
    "ID_EDIT_KEY", "ID_BTN_SAVE", "ID_SET_STATUS", "ID_GRP_SCROLLIN", "ID_GRP_ZOOMROW", "ID_GRP_HISTIN",
    "ID_ZOOMTXT", "ID_NAV_PANEL", "ID_NAV_AREA", "ID_GRP_AI", "ID_HSPLIT", "ID_GRP_PROMPTBOX",
    "ID_BOTTOM_LINE2", "ID_LBL_HIST", "ID_LBL_PROMPT", "ID_LBL_REF", "ID_SLOT_ROW", "ID_SLOT_BASE",
    "ID_GRP_BOTTOMSTRIP", "ID_ZOOMPC_WRAP", "ID_GRP_GENREF", "ID_GRP_HISTBOX", "ID_GRP_PGRID", "ID_HISTLBL",
    "ID_BTN_WRAP", "ID_GRP_TOP", "ID_CHK_FREE", "ID_LBL_FREEPUSH", "TOOLBAR_BTN_GAP", "COL_BG",
    "_theme_rgb", "COL_LINE", "COL_HIST_SEL", "COL_SEL", "SLOT_ROLES", "TOOLBAR_BG",
    "TOOLBAR_SEL_BG", "load_bmp", "COLW_DEFAULT", "COLW_MIN", "COLW_MAX", "COLW_GAP",
    "_norm_colw", "_ERR_N", "_err_once", "_as_xy", "_unit_cnt", "_unit_word",
    "compute_hist", "_is_inside", "_PEN_ERR_N", "_pen", "_text", "_rect",
    "_dot", "_capsule", "_xy2", "_area_org", "_USE_OFFSCREEN", "_use_offscreen",
    "SizedArea",
]
