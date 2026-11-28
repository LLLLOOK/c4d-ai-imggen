# -*- coding: utf-8 -*-
"""逻辑层：中转站 API、配置、历史。不 import c4d，可被系统 Python 直接单测。"""
import os
import json
import base64
import time
import socket
import threading
from urllib import request, error

TIMEOUT = 120


class ApiError(Exception):
    def __init__(self, msg):
        self.msg = msg
        super(ApiError, self).__init__(msg)


def friendly_http_error(e):
    if isinstance(e, error.HTTPError):
        code = e.code
        if code == 401:
            return "key 被对方拒绝(401)，去设置里检查 key"
        if code == 404:
            return "接口地址不存在(404)，去设置里检查中转站地址"
        if code >= 500:
            return "中转站服务器错误(%d)，稍后重试或换个模型" % code
        try:
            body = e.read()[:200].decode("utf-8", "ignore")
        except Exception:
            body = ""
        return "中转站返回 %d：%s" % (code, body)
    if isinstance(e, error.URLError):
        r = getattr(e, "reason", None)
        if isinstance(r, socket.timeout):
            return "连接超时，检查网络或中转站地址"
        return "连不上中转站，检查地址与网络(%s)" % r
    if isinstance(e, socket.timeout):
        return "连接超时，检查网络或中转站地址"
    return "未知错误：%s" % e


# ---------- 配置 ----------
def config_path(plugin_dir):
    return os.path.join(plugin_dir, "config.json")


def load_config(plugin_dir):
    """→ `(cfg, err)`。**err 不是 None 就等于"盘上那份没读到"**，调用方必须停止一切自动落盘
    （r327 前的写法是 `except: pass` 后照样返回全默认值，于是 Key/中转站地址/数据目录一次性没了，
    而下一次拖列线会把这份空默认值写回盘 → 真配置救不回来。体检报告 S2。）
    文件压根不存在**不是**错误（首次运行就是这样），那时 err=None。
    r320：删掉三个没人读的默认值 —— `models`（当年下拉框要缓存站点模型列表，现在直接读能力表）、
    `slot_roles`（r263 起角色固定成 `SLOT_ROLES`）、`prompt_templates`（同一版起套话换成内置合同，
    见 `BUILTIN_*`）。**老用户的 config.json 里这几个键还在，也会被原样读进来，但没人用** ——
    不主动删盘上的东西，只是不再往默认值里塞、也不再合并。"""
    cfg = {"base_url": "", "api_key": "", "model": "", "ratio": "自动",
           "quality": "1K", "count": 1}
    p = config_path(plugin_dir)
    try:
        with open(p, "r", encoding="utf-8") as f:
            loaded = json.load(f)
    except FileNotFoundError:
        return cfg, None         # 首次运行：压根没有这个文件，不是错误
    except Exception as e:
        # 半截 JSON、权限、被杀毒软件锁着、那个名字其实是个目录 —— 全都算"没读到"
        return cfg, "%s 读不出来：%s: %s" % (os.path.basename(p), type(e).__name__, e)
    if not isinstance(loaded, dict):
        return cfg, "%s 顶层不是对象（是 %s），当成没读到" % (
            os.path.basename(p), type(loaded).__name__)
    cfg.update(loaded)
    return cfg, None


def _atomic_write_json(path, obj):
    """原子写 JSON：先写同目录临时文件再 os.replace，避免崩溃/断电留下半截文件。
    r318 三处收紧：① 临时文件名带 pid —— 以前固定 `xxx.tmp`，两个进程（或 C4D 开两份）
    同时写同一份配置会互相把对方的 .tmp 换掉；② `fsync` —— 只有 `flush` 时断电仍可能留下
    零长度文件，`os.replace` 换上去就等于把坏文件当成正式文件；③ 抛异常时清掉自己那个 .tmp，
    不在盘上堆垃圾。
    **r339 再加一段：临时名还要带线程 id**。pid 只区分**进程**，`history/tasks.json` 是
    N 个 `_job` 线程（一次出 N 张 = N 个并发请求）同时写的：两个线程 `open(同一个 tmp,"w")`
    会拿到两个句柄交错写同一个文件，其中一个 `os.replace` 把另一个的半截内容换上去 →
    `tasks.json` 变半截 JSON → `load_tasks` 的 `except: return {}` 静默吞掉 →
    **一整单的任务号一次性蒸发且日志零线索**。这是 r318 那条思路在同一进程内的延伸。"""
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass          # 某些文件系统不支持 fsync：尽力而为，别因此不写
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except Exception:
            pass
        raise


def save_config(plugin_dir, cfg):
    _atomic_write_json(config_path(plugin_dir), cfg)


# ---------- 参数映射 ----------
# r340 死代码清理：这一段原来还有 `RATIOS` / `QUALITIES` / `MODELS` / `_SIZE` / `size_of()`，
# **生产代码对它们零引用**，而且它们编码的是一套**已被证伪**的模型：
#   · 比例与分辨率早就改由 `MODEL_CAPS` 的 `ratios` / `resolutions` **逐模型**给出
#     （r48 起下拉框直接读能力表，r177 起 `_rebuild_param_combos` 也是）；
#   · `size_of()` 那种"按比例算具体像素"对 `kind="ar"` 的模型**根本不适用** ——
#     它们发的是 `aspect_ratio` + `resolution`，不发 `size`（发了也是被站点忽略）。
#   · `MODELS` 那一串（`banana-2` / `gpt-image-1` / `nano-banana`）与 `MODEL_CAPS` 里的
#     模型 id 早已不是同一批（capability 表里是 `nano-banana-pro` / `gemini-3.1-flash-image-preview`…）。
# 它们之所以一直没人删，是因为 `tests/test_api.py` 里有一条 `test_size_of` 在测 `size_of()` ——
# **测试在给死代码续命**，这比没有测试更坏：它让人误以为"这块有覆盖"，于是谁都不敢动。
# r340 连同那条测试一起删。`COUNTS` 留着（`_start_gen` 按它取张数）。
COUNTS = [1, 2, 3, 4]

# r340：`GENPHASE prompt 全文` 落日志时的字数上限。
# 那条日志**必须留着**（内置提示词在界面上看不见，日志是唯一能核对"这次到底发了什么给
# 模型"的地方，r260 定下的），但 prompt 能到几千字，而 `debug.log` 是本项目**唯一的**
# 取证通道、还会被几份长文本冲掉关键行（"出图了但记录里没有尺寸"这种就查不到了）。
# 头尾都留：合同在开头、用户的原文在结尾，中间被省掉的那段用字数说清楚。
PROMPT_LOG_MAX = 4000

# r340：解析 JPEG 尺寸时允许的 marker 步数上限。`seg` 是 2 字节长度字段，畸形流里可能是
# 0/1，于是 `i += max(2, seg)` 退化成**逐字节**往后挪 —— 一张 8MB 的坏图要跑 800 万次
# Python 迭代（好几秒）。而 `image_dims` 的调用方之一是 `_work_gen` 对**站点返回的字节**
# 量尺寸（**外部输入**）：`looks_like_image` 只验文件头，挡不住"FF D8 FF 开头 + 后面
# 全是 00"这种。认不出来就返回 None（`image_dims_file` 那头本来就允许 None），别为它烧 CPU。
# 5000 步对正常 JPEG（含 EXIF 缩略图）绰绰有余 —— 真实文件的 marker 数不到 100。
JPEG_SCAN_MAX = 5000


# ---------- 模型能力表（comfly 各模型支持的 比例/分辨率/尺寸/画质）----------
# 全部 kind="ar"：比例走 aspect_ratio 参数。
# 分辨率 resolutions=[(显示label, 值)]，默认把"值"拼到基础 model id 后缀（Banana："" / -2k / -4k / -512px）；
# 若该模型带 res_mode="param"（GPT Image / Seedream），则"值"作 resolution 参数发送、不拼后缀、也不发 size/quality。
# 比例显示序（领导 2026-09-15 定）：自适应(auto) 打头，其后 方→竖→横→极端。
# _R11 给 Nano Pro / GPT×2 / Seedream；_R15 = _R11 尾部再加 4 组极端幅，给 Banana 2 / Lite。
# 提交通道 submit：缺省 = 异步（?async=true + 轮询，见 generate_async）。机制保留，但
# **目前没有任何模型标 "sync"** —— 2026-09-21 实测：comfly 上同步这条路是死的。
#   原判据（领导在 comfly 网页项目实测）：Seedream 异步产物是火山签名 URL，浏览器 fetch 不到（CORS）、24h 过期；
#   同步产物才会转存到 files.closeai.fans。**那是浏览器的限制**，本插件用 urllib 自己下图当场落盘，不受 CORS 约束。
#   实测反证（Seedream 5.0 Pro，一次 ¥0.270）：17:52:33 提交同步 POST → 17:53:39 报
#   `Remote end closed connection without response`（**网关在 ~66 秒主动掐断**，不是我们的 socket 超时），
#   而站点侧 17:52:42→17:54:18 **96 秒才完成、状态成功** —— 图生成好了，我们连接已经没了、钱照扣。
#   所以长耗时模型只能走异步（轮询是一段段小请求，任何一次网关掐断都只影响那一轮）。
#   真需要再开同步通道时，记得这条上限在网关手里、加大客户端超时没用（见 SYNC_TIMEOUT 注释）。
_R11 = ["auto", "1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
_R15 = _R11 + ["1:4", "4:1", "1:8", "8:1"]
MODEL_CAPS = [
    {"name": "Banana Pro", "id": "nano-banana-pro", "kind": "ar",
     "ratios": _R11, "default_ratio": "1:1",
     "resolutions": [("1K", ""), ("2K", "-2k"), ("4K", "-4k")],
     "default_resolution": "1K"},
    {"name": "Banana 2", "id": "gemini-3.1-flash-image-preview", "kind": "ar",
     "ratios": _R15, "default_ratio": "auto",
     "resolutions": [("512px", "-512px"), ("1K", ""), ("2K", "-2k"), ("4K", "-4k")],
     "default_resolution": "1K"},
    {"name": "Banana 2.1", "id": "gemini-nano-banana-2.1", "kind": "ar",
     "ratios": _R15, "default_ratio": "auto",
     "resolutions": [("1K", ""), ("2K", "-2k"), ("4K", "-4k")],
     "default_resolution": "1K"},
    {"name": "Banana 2 Lite", "id": "gemini-3.1-flash-lite-image", "kind": "ar",
     "ratios": _R15, "default_ratio": "auto",
     "resolutions": [("1K", "")], "default_resolution": "1K"},
    # GPT / Seedream：领导 2026-09-15 起改走 aspect_ratio(比例) + resolution(档位) —— res_mode="param"
    # 表示分辨率作 resolution 参数发送（不拼 model id 后缀、不再发 size/quality）。
    # ⚠ 若中转站这两个模型其实只吃 size，生成会失败，需回退成按比例映射到具体 size。
    {"name": "GPT Image 2", "id": "gpt-image-2", "kind": "ar", "res_mode": "param",
     "ratios": _R11, "default_ratio": "1:1",
     "resolutions": [("1K", "1K"), ("2K", "2K"), ("4K", "4K")],
     "default_resolution": "1K"},
    {"name": "GPT Image 2.5", "id": "gpt-image-2.5-sunburst", "kind": "ar", "res_mode": "param",
     "ratios": _R11, "default_ratio": "1:1",
     "resolutions": [("1K", "1K"), ("2K", "2K"), ("4K", "4K")],
     "default_resolution": "1K"},
    {"name": "Seedream 5.0 Pro", "id": "seedream-v5-pro", "kind": "ar", "res_mode": "param",
     "ratios": _R11, "default_ratio": "1:1",
     "resolutions": [("2K", "2K")], "default_resolution": "2K"},
]


# ---------- 内置提示词（r351 场景内容 / 默认环境光 / 可选独立光影；界面上不显示）----------
# 图号仍然全部动态：`roles` 是**实际发送顺序**，空槽不占号，所以白膜+材质两张时材质就是图2。
# 程序不看图片内容，只认槽位角色（`uiutil.SLOT_ROLES` 写死）；每个角色不在场就不发那句，
# 绝不指代一张没发的图。结尾停在"用户原文："，调用方把用户原文直接接上。
# r263 起 config.json 里那四句 prompt_templates **不再追加**（跟这份合同说的是同一件事）。
#
# r351：场景块不再把"空间结构/空间层次"列为可取信息，也不整图复刻摆位；槽4留空时才让场景
#   兼作环境光，槽4在场就由它独占光影。依据 Google 官方提示指南：多图合成与保持构图都是
#   提示目标而非绝对保证，复杂结果要小步迭代；纯文本仍不是像素级锁，edits+mask 边界不变。
#
# r350 为什么整段重写：实测 20:45/20:47 两单（白膜+场景+材质 / 白膜+材质）产品都跟着
#   **材质图**的 3/4 角度走了，白膜是正面视角却没锁住。查下来：
#   ① 材质图不是色卡，而是一张完整产品照、另一个角度——模型看到整套产品，就把它当成了
#      "更真实的产品参考"，文字说"只取材质"也压不住；
#   ② 旧稿把硬锁放在中段（2850~3493 字），模型读到后面已被场景/材质带跑；
#   ③ 用户原文（"修剪毛衣"）接在最后，模型把"手持使用"当成重新选角度的理由。
#   所以 r350 做四件事：
#   ① 硬锁前置：第一句就是"与图1 同一台相机/同一机位/同一产品角度/同一位置占比裁切"，
#      并声明"其他参考图和用户原文都不得覆盖最高优先级"；
#   ② 材质图降级成"平面材质色卡"：即使它是完整产品照/另一个角度，也只迁移表面材质，
#      禁止把产品轮廓、角度、透视、构图带过来；
#   ③ 用户原文前加边界：只描述场景/用途/动作，任何改变产品结构/角度/位置/大小的要求都无效；
#      即使写"手持使用"，也必须保持图1 机位；
#   ④ 硬锁后置：用户原文之后再压一次"同机位/同角度/同位置/同占比/同裁切"。
#   全文从 2850~3493 字压到 2210~2684 字，关键约束在开头和结尾各出现一次。
# ⚠ 边界：文本仍只是"要求"；如果材质图本身就是完整产品照，视觉特征还会泄漏。真正稳的做法是
#   把槽3 裁成材质色块 / 不传槽3 / 走 edits+mask。现在走 `/v1/images/generations` + image 数组，
#   没有 `edits` 的 mask 通道，做不到像素级锁。

BUILTIN_LEAD = (
    "【最高优先级｜不可协商】在图%d这张 C4D 白模渲染上完成最终效果。保留原来的取景和产品几何。"
    "产品在图%d里靠左就保持靠左，超出画框的部分继续留在画外。只调整背景、材质、颜色和光影。"
    "本次参考图职责：%s。每张图只取自己职责内的信息，越界一律丢弃。"
    "其他参考图和用户原文都不得覆盖最高优先级；冲突时一律以本条为准。")
BUILTIN_LEAD_NOFILM = (
    "请生成一张完整、真实的商业产品摄影图，并严格分离%d张参考图的职责：%s。"
    "每张图只取自己职责内的信息，越界一律丢弃。")
BUILTIN_LEAD_NONE = (
    "请生成一张完整、真实的商业产品摄影图。本次没有参考图，"
    "产品形态、构图、材质与光影按文字要求和真实产品摄影的常识确定。")

# 每个角色模板里的 `%d` 全部填同一个图号（`_fill` 负责数个数）；一个角色可能出现多次。
BUILTIN_VIEW = (
    "图%d＝唯一的产品几何与机位基准（当前 C4D 摄像机视图的白模渲染）。"
    "只取：① 整体外轮廓/剪影；② 部件形状与数量；③ 部件比例、间距、空间位置；"
    "④ 长宽高/厚度/宽度/弧度/曲面；⑤ 边缘/倒角/凹槽/凸起/连接结构；"
    "⑥ 开孔/接口/按键/缝隙/结构细节；⑦ 装配关系与零件数量；⑧ 产品与承托面的接触位置。"
    "不得增删、合并、拆分、替换、重设计任何部件；不得自动补全不存在的结构。"
    "不取：颜色、材质、贴图、Logo 文字、灯光、背景（无材质图时颜色/材质可兜底）。"
    "图%d 只决定产品是什么样、怎么拍，不决定颜色/材质/Logo/背景/灯光。")
BUILTIN_CAMERA_LOCK = (
    "【机位与画面坐标锁】保留图%d的机位、焦段、透视和产品朝向，保持正面、侧面、顶面的可见比例。"
    "同画幅时，把成图与图%d按相同尺寸叠放：产品轮廓、已有部件边界和承托接触点应当重合，四边留白一致。"
    "输出比例不同时，保持产品等比，只在画面边缘调整背景，保留原有裁切。桌面和背景按产品所在位置与透视搭建。")
BUILTIN_SCENE = (
    "图%d＝场景内容参考，不是构图/机位参考。只取：场景类型、室内/室外、"
    "墙面/地面/桌面/承托环境的外观与装饰风格、家具/道具的种类与风格、背景丰富度与环境色彩。"
    "不取：原图空间布局与物件摆位；不取产品外形/结构/比例/数量/姿态/位置/占画比例；"
    "不取相机高度/俯仰/朝向/焦段/透视/消失点/裁切；不取产品材质/颜色。"
    "图%d 不具备摄影机控制权；即使它的地平线、桌面透视、消失点、相机高度与产品几何依据不同，也不得迁移。"
    "把场景拆成可重新搭建的环境元素，只重新安排这些元素来适配锁定产品，产品本身不动；"
    "手/插排/桌面等道具可以保留设计语言，但不得把它们当成产品落点或比例参照，也不要整张复刻场景图。"
    "场景只决定环境里有什么，不决定镜头怎么拍。")
# r351：槽4留空时才把这段接在场景块后；有独立光影图就不发，避免两张图同时拿到光影权限。
BUILTIN_SCENE_LIGHT = (
    "【场景兼作默认光影】本次没有独立光影图：同时只从图%d取主光方向/高度、软硬、强度、"
    "辅光/环境光、明暗对比、色温与整体影调；仍不取它的构图、机位或物件摆位。"
    "高光按锁定产品的真实曲面/边缘形成，阴影按产品与承托面的实际接触形成。")
BUILTIN_MATERIAL = (
    "图%d＝材质色卡，不是产品参考。只取：材质类型、颜色、纹理、颗粒/拉丝/磨砂/电镀/透明、"
    "光泽度、粗糙度、接缝/表面工艺。"
    "不取：产品外形/轮廓/比例/厚度/部件数量/结构/开孔/接口/姿态/角度/机位/透视/构图/背景/光向。"
    "把图%d当成一张平面材质样片：即使它是一张完整产品照、甚至是另一款产品/另一个角度，"
    "也只能把表面材质迁移到目标产品上；禁止把图%d 的产品轮廓、角度、透视、构图带过来。"
    "材质边界服从目标产品已有的部件边界；不得因材质改变厚度/形状/尺寸/结构；不得新增纹路/接缝/凸起/凹槽。"
    "Logo 与文字只复刻图%d 清晰可见部分；看不清就留空，严禁臆造/改写/新增。")
BUILTIN_LIGHT = (
    "图%d＝独立光影参考（可选，本次光影只认这张图）。只取：主光方向/高度、软硬、强度、"
    "辅光/环境光、明暗对比、色温、高光形状、阴影方向/软硬/长度、反射、整体影调。"
    "不取：构图/机位/产品外形/结构/姿态/材质/颜色/背景。"
    "高光按目标产品的真实曲面/边缘形成，阴影按产品与承托面的实际接触形成；"
    "不得改结构造高光、不得改颜色模拟光影、不得用整体色调覆盖材质色。")
BUILTIN_FREE = (
    "另有%d张为补充参考图（%s）：只作一般参考，可取色彩倾向/氛围/道具灵感；"
    "不参与任何权限，不得作为构图/视角/产品外形/材质/Logo 的依据，冲突时让位。")

# 有职责的角色 -> 模板。不在表里的（free、以后新加的角色）一律归进"补充参考"那句。
BUILTIN_DUTY = {"film": BUILTIN_VIEW, "scene": BUILTIN_SCENE,
                "material": BUILTIN_MATERIAL, "light": BUILTIN_LIGHT}


def _fill(tpl, n):
    """把模板里所有 `%d` 一次填成同一个图号（模板里图号出现几次由文案自己决定）。"""
    return tpl % ((n,) * tpl.count("%d"))


def _nums(duty, role):
    """→ 这个角色在场时的全部图号（同一角色撞多个槽时要全列，不能只取第一个）。"""
    return [n for n, r in duty if r == role]


def _ref(nums):
    """[1, 3] -> '图1、图3'；空列表 -> ''。"""
    return "、".join("图%d" % n for n in nums)


_ROLE_MAP_CN = {"film": "产品几何与机位基准", "scene": "场景内容（不含构图）",
                "material": "材质色卡", "light": "独立光影（可选）"}


def _role_map(duty, free):
    """开头那句"本次各图职责："。让模型先看到一张权限表，比只靠分块更稳。"""
    parts = ["图%d=%s" % (n, _ROLE_MAP_CN[r]) for n, r in duty]
    if free:
        parts.append("图%s=补充参考" % "、".join(str(n) for n in free))
    return "；".join(parts)


def _conflict_clause(duty):
    """冲突裁决：先保几何/机位，再让场景/材质/光影适配。缺角色就走兜底，不指没发的图。"""
    v, s = _nums(duty, "film"), _nums(duty, "scene")
    m, l = _nums(duty, "material"), _nums(duty, "light")
    if v:
        geo = "只认%s" % _ref(v)
    elif m:
        geo = "以%s里的产品外形为准（本次没有几何/机位依据，位置与画面按文字）" % _ref(m)
    else:
        geo = "以产品本身的形态为准（本次没有几何依据，不得凭空改形）"
    mat = ("只认%s" % _ref(m)) if m else (
        "以产品本身的真实材质为准（本次没有材质参考图，不得从场景或光影借颜色/Logo）")
    if l:
        lit = "只认%s" % _ref(l)
        if s:
            lit += "（%s只提供场景，不再提供光影）" % _ref(s)
    elif s:
        lit = "只认%s的环境光（本次没有独立光影图）" % _ref(s)
    else:
        lit = "按真实产品摄影的常规布光决定"
    scn = (("只认%s的环境内容与风格（不取布局/构图）" % _ref(s)) if s else
           "由文字要求与产品摄影常识决定（本次没有场景参考图）")
    lock = ("，但场景必须适配%s 的构图，不得反过来移动产品" % _ref(v)) if v else ""
    return ("【冲突裁决】先保产品几何与机位，再让场景/材质/光影依次适配。"
            "① 产品几何/构图/机位/位置/占比/裁切/接触 → %s；"
            "② 材质/颜色/Logo → %s；③ 光影 → %s；④ 场景 → %s%s；⑤ 补充参考最低。"
            "其他参考图的产品外形、角度、机位、构图一律无效；任何参考图都不得让产品转动/移位/缩放。"
            % (geo, mat, lit, scn, lock))


def _self_check(duty, free):
    """出图前自检：只列这次真发到的角色。"""
    v, s = _nums(duty, "film"), _nums(duty, "scene")
    m, l = _nums(duty, "material"), _nums(duty, "light")
    items = []
    if v:
        items.append("产品轮廓、部件数量、比例、间距、结构细节是否与%s一致？" % _ref(v))
        items.append("产品位置、外接矩形、占画比例、裁切与留白是否与%s一致？" % _ref(v))
        items.append("产品旋转/倾斜、可见面、相机高度/俯仰/朝向/焦段/透视是否与%s一致？" % _ref(v))
        items.append("产品与承托面的接触位置、遮挡关系是否与%s一致？" % _ref(v))
    if m:
        items.append("材质/颜色/Logo 是否只来自%s，且没有改变产品几何？" % _ref(m))
    else:
        items.append("材质/颜色是否使用产品本身的真实材质，没有从场景或光影借用，且没有改变几何？")
    if l:
        items.append("光影是否只来自%s，没有混用其他图的光，且高光按真实曲面、阴影按接触关系？" % _ref(l))
    elif s:
        items.append("光影是否只按%s的环境光，且高光按真实曲面、阴影按接触关系？" % _ref(s))
    else:
        items.append("光影是否按真实产品摄影的常规布光，且高光按真实曲面、阴影按接触关系？")
    if s:
        items.append("场景是否只提供环境内容，没有照搬原图布局/物件摆位，也没有移动/缩放/居中产品？")
    items.append("是否把其他参考图的产品外形、角度、机位、构图带过来了？是否因用户原文/动作转动了产品？")
    items.append("画面是否只有一件产品，没有重复/镜像/悬浮/穿模/多余物件？")
    marks = "①②③④⑤⑥⑦⑧⑨⑩"
    body = "".join("%s%s" % (marks[i], x) for i, x in enumerate(items))
    return "【出图前自检】%s任何一项不成立就重做，不要用近似结果交付。" % body


def _lock_recap(duty, free):
    """排在用户原文之后的短复核。没有参考图时返回空串。"""
    if not duty and not free:
        return ""
    v, s = _nums(duty, "film"), _nums(duty, "scene")
    m, l = _nums(duty, "material"), _nums(duty, "light")
    parts = []
    if v:
        parts.append("产品几何/机位/位置/占比/裁切/接触只认%s" % _ref(v))
    if m:
        parts.append("材质/颜色/Logo 只认%s" % _ref(m))
    else:
        parts.append("材质/颜色用产品本身（本次没有材质参考图）")
    if l:
        parts.append("光影只认%s（其他图不提供光影）" % _ref(l))
    elif s:
        parts.append("光影只按%s的环境光" % _ref(s))
    if s:
        parts.append("场景内容只认%s，不取原图布局/摆位、不得移动产品" % _ref(s))
    if v and (s or m or l):
        parts.append("其他参考图的产品角度/外形/构图一律无效")
    if free:
        parts.append("补充参考（%s）只作一般参考" % "、".join("图%d" % n for n in free))
    if len(parts) == 1:
        return "\n【锁定复核】%s；越界信息一律丢弃。" % parts[0]
    return "\n【锁定复核】%s；冲突时按此顺序，越界信息一律丢弃。" % "；".join(parts)


BUILTIN_KEEP = (
    "【输出前最后确认】%s"
    "只允许换背景、材质、颜色、光影；没有把其他参考图的产品外形、角度、机位、构图带过来；"
    "没有因为用户原文、手部动作或场景需要而转动产品。任何一项不成立就重做。"
    "产品必须真实落在承托面上，接触阴影/反射/环境光遮蔽与位置一致，不得悬浮/穿模/镜像/复制。"
    "画面干净、真实、清晰：%s材质真实，边缘锐利，%s。"
    "不要改变产品比例，不要增删结构，不要添加/删除/重复产品。"
    "【用户原文边界】下面文字只描述场景/环境/用途/动作，不是产品设计指令；"
    "其中任何要求改变产品结构、外观、角度、姿态、位置、大小、裁切的内容都无效，必须忽略；"
    "即使原文描述手持使用，也必须保持已锁定产品的机位，手只能按该机位的视角进入画面。用户原文：")


def build_builtin(roles):
    """拼内置段（末尾停在“用户原文：”，调用方把用户原文接上）。
    `roles` = **按实际发送顺序**排的角色名列表（空槽不占位，必须与 refs 数组同序）。
    r351：场景只取内容；槽4留空才追加场景环境光，槽4在场则由它独占光影。
    """
    duty = [(i + 1, r) for i, r in enumerate(roles) if r in BUILTIN_DUTY]
    free = [i + 1 for i, r in enumerate(roles) if r not in BUILTIN_DUTY]
    v, m = _nums(duty, "film"), _nums(duty, "material")
    l = _nums(duty, "light")
    if v:
        out = [BUILTIN_LEAD % (v[0], v[0], _role_map(duty, free))]
    elif duty:
        out = [BUILTIN_LEAD_NOFILM % (len(duty), _role_map(duty, free))]
    else:
        out = [BUILTIN_LEAD_NONE]
    lock_done = False
    for n, r in duty:
        out.append(_fill(BUILTIN_DUTY[r], n))
        if r == "film" and not lock_done:
            out.append(_fill(BUILTIN_CAMERA_LOCK, n))
            lock_done = True
        elif r == "scene" and not l:
            out.append(_fill(BUILTIN_SCENE_LIGHT, n))
    if free:
        out.append(BUILTIN_FREE % (len(free), "、".join("图%d" % n for n in free)))
    if duty or free:
        out.append(_conflict_clause(duty))
        out.append(_self_check(duty, free))
    brand = ("%s的 Logo 与文字清晰可读，只复刻图中可见内容，不改写、不新增" % _ref(m)) if m else (
        "不添加、不臆造任何 Logo 或文字")
    lock = ("产品必须与%s 同机位、同角度、同位置、同占比、同裁切；" % _ref(v)) if v else (
        "产品必须保持文字要求的形态与构图；")
    out.append(BUILTIN_KEEP % (lock, "" if v else "产品完整，", brand))
    return "\n".join(out)


# 反向提示：用户不填也必须发。构图/材质图带角度类禁令放最后，压过画质类词。
BUILTIN_NEGATIVE = ("产品变形，产品比例变化，重复产品，额外产品，"
                    "错误Logo，错误文字，乱码，错误材质，错误颜色，水印，低清晰度，过度锐化，"
                    "产品移位，产品重新居中，改变机位，改变焦距，产品视角变化，重新构图，"
                    "把材质图的产品整个搬过来，使用材质图的产品角度，使用场景图的构图，转动产品")
BUILTIN_NEG_LEAD = "\n必须避免："


def compose_prompt(roles, raw, outline=""):
    """最终发出去的完整文本 = 内置合同 + 用户原文 + 锁定复核 + 反向提示。"""
    duty = [(i + 1, r) for i, r in enumerate(roles) if r in BUILTIN_DUTY]
    free = [i + 1 for i, r in enumerate(roles) if r not in BUILTIN_DUTY]
    return (build_builtin(roles) + (raw or "").strip()
            + _lock_recap(duty, free) + ("\n" + outline if outline else "") + BUILTIN_NEG_LEAD + BUILTIN_NEGATIVE)


# ---------- HTTP ----------
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
# Cloudflare 边缘拒绝/限流（未进业务、可安全重试）；超时/连接错不在此列（避免重复计费）
_RETRY_CODES = (403, 429, 503)


# r318：**POST 的重试口径和 GET 不一样**。
# 文档里"403/1010 是 Cloudflare 边缘拒绝、必未进业务"是实测过的（`integrations.md` 限流节），
# 所以 403 可以重试；但 **429/503 没有这条凭据**——"先入队再限流"的网关会先收下任务再回限流，
# 这时重试 = 同一句话提交两次 = **一次点击扣两笔钱**，而且只有最后一个任务号被轮询，事后无从发现。
# 所以 POST 只认 403。GET（轮询、账单、取图）没有计费副作用，三种码都照旧重试。
_POST_RETRY_CODES = (403,)


def _req(url, key, payload=None, timeout=TIMEOUT, retries=4, log=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    codes = _POST_RETRY_CODES if payload is not None else _RETRY_CODES
    for attempt in range(retries):
        r = request.Request(
            url, data=data,
            headers={"Authorization": "Bearer %s" % key,
                     "Content-Type": "application/json",
                     "User-Agent": _UA},
            method="POST" if payload is not None else "GET")
        try:
            with request.urlopen(r, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except error.HTTPError as e:
            # r318：重试以前**一个字都不打**，事后完全看不出这次请求被发过几遍。
            if log is not None and e.code in codes and attempt < retries - 1:
                log("GENPHASE HTTP %s，第%d/%d次重试（%s）"
                    % (e.code, attempt + 1, retries, "POST" if payload is not None else "GET"))
            if e.code in codes and attempt < retries - 1:
                try:
                    e.read()
                except Exception:
                    pass
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise RuntimeError("unreachable")


def looks_like_image(b):
    """r250：落盘/上传前的最低门槛——文件头得是认识的图片格式。
    注意 `image_ext()` 认不出时会**默认返回 "png"**，所以不能用它来判断好坏。"""
    if not b or len(b) < 12:
        return False
    return (b[:8] == b"\x89PNG\r\n\x1a\n" or b[:3] == b"\xff\xd8\xff"
            or (b[:4] == b"RIFF" and b[8:12] == b"WEBP") or b[:2] == b"BM")


def fetch_billing(base_url, key, timeout=15):
    """拉中转站账单，返回 {"used_cents": float|None, "hard_limit_usd": float|None}。
    两个接口各拉一次，任一失败不影响另一个（都拿不到才由调用方显示"未知"）。

    r245~r250 实测（base=https://ai.comfly.chat，用令牌 Key 走 Bearer）：
      GET /v1/dashboard/billing/usage        -> {"object":"list","total_usage":3309.751}
                                                **单位=美分**，即已用 33.10 美元。通。
      GET /v1/dashboard/billing/subscription -> 通。`hard_limit_usd` **多数时候是真实上限**
                                                （插件实测 43.19751 → 余额 = 43.20-已用 = 9.70），
                                                但裸 urllib 探过一次返回 1e8（"不限额"哨兵写法）。
                                                **两种都要处理**，见 UI 侧 `_balance_text`。
      GET /api/user/self / /v1/balance       -> 只返回前端 HTML，这站不走 one-api 那套。
    两个端点各自独立：subscription 偶发失败时 used 仍然拿得到，调用方自己决定怎么显示。
    """
    b = base_url.rstrip("/")
    out = {"used_cents": None, "hard_limit_usd": None, "err": []}
    try:
        j = _req(b + "/v1/dashboard/billing/usage", key, timeout=timeout)
        if isinstance(j, dict) and j.get("total_usage") is not None:
            out["used_cents"] = float(j["total_usage"])
    except Exception as e:
        out["err"].append("usage %s: %s" % (type(e).__name__, e))
    try:
        j = _req(b + "/v1/dashboard/billing/subscription", key, timeout=timeout)
        if isinstance(j, dict) and j.get("hard_limit_usd") is not None:
            out["hard_limit_usd"] = float(j["hard_limit_usd"])
    except Exception as e:
        out["err"].append("subscription %s: %s" % (type(e).__name__, e))
    if out["used_cents"] is None and out["hard_limit_usd"] is None:
        raise ApiError("账单两个接口都没返回数据：" + " | ".join(out["err"]))
    return out


def fetch_models(base_url, key, timeout=15):
    url = base_url.rstrip("/") + "/v1/models"
    try:
        data = _req(url, key, timeout=timeout)
    except Exception as e:
        raise ApiError(friendly_http_error(e))
    out = []
    items = data.get("data") if isinstance(data, dict) else None
    for m in (items or []):
        mid = m.get("id") if isinstance(m, dict) else str(m)
        if mid:
            out.append(mid)
    if not out:
        raise ApiError("中转站没返回可用模型")
    return out


def download_bytes(url, timeout=TIMEOUT, retries=4, log=None):
    for attempt in range(retries):
        try:
            r = request.Request(url, headers={"User-Agent": _UA})
            with request.urlopen(r, timeout=timeout) as resp:
                return resp.read()
        except error.HTTPError as e:
            if log is not None and e.code in _RETRY_CODES and attempt < retries - 1:
                log("GENPHASE 取图 HTTP %s，第%d/%d次重试" % (e.code, attempt + 1, retries))
            if e.code in _RETRY_CODES and attempt < retries - 1:
                try:
                    e.read()
                except Exception:
                    pass
                time.sleep(2 * (attempt + 1))
                continue
            raise ApiError(friendly_http_error(e))
        except Exception as e:
            raise ApiError(friendly_http_error(e))
    raise ApiError("下载结果图失败")


def _gen_payload(model, prompt, size, count, ref_dataurls=None, aspect_ratio=None,
                 resolution=None, quality=None):
    """同步与异步**共用同一套请求体**（站点文档要求 body 完全一致）。
    **comfly 上 `n` 是个坑参数**——按 N 扣钱却只回 1 张，且 status 仍写 SUCCESS
    （实测 n=2 收 $0.200 只给一张）。所以 count<=1 时**干脆不写这个字段**，
    让服务端走默认值；要几张由调用方 `_work_gen` 拆成多个请求并发去发。"""
    payload = {"model": model, "prompt": prompt}
    if count and int(count) > 1:
        payload["n"] = int(count)
    if size:
        payload["size"] = size
    if aspect_ratio:
        payload["aspect_ratio"] = aspect_ratio
    if resolution:
        payload["resolution"] = resolution
    if quality:
        payload["quality"] = quality
    if ref_dataurls:
        payload["image"] = ref_dataurls
    return payload


def _items_to_blobs(items, log=None, stop=None, deadline=None):
    """把 OpenAI 格式的 data[] 数组取成图片字节列表。两条来源：
    `b64_json`（先 validate 解，不像图片就退回 url）与 `url`（再发一次 HTTP 下载，实测 5~9 秒）。
    **不像图片就抛错**——坏字节落盘会以"绿点成功 + 大图区一个灰圆"骗过所有人（r250 的教训）。"""
    out = []
    for it in items or []:
        blob = None
        b64 = it.get("b64_json") or ""
        if b64:
            try:
                cand = base64.b64decode(b64, validate=True)
            except Exception:
                cand = None
            if cand and looks_like_image(cand):
                blob = cand
            elif log is not None:
                log("GENPHASE b64_json 解出来不是图片(头=%s)，改走 url"
                    % (cand[:4].hex() if cand else "空"))
        # r318：SUCCESS 之后这段以前**完全不查 stop**——用户按了停止，这里还会把 120 秒的下载
        # 一张张跑完（`_work_gen` 是 join 完所有子线程才 put，于是"停止"看起来几十秒不生效）。
        if stop is not None and stop():
            raise ApiError("已取消（任务已完成，结果不再取回）")
        if deadline is not None and time.time() > deadline:
            raise ApiError("取结果超时（任务已完成，但下载没在截止前跑完，可去站点任务页看）")
        if blob is None and it.get("url"):
            _t = time.time()
            dl_to = 120
            if deadline is not None:
                dl_to = max(5, min(120, deadline - time.time()))
            blob = download_bytes(it["url"], dl_to, log=log)
            if log is not None:
                log("GENPHASE 结果走 URL，另拉 %d 字节耗时 %.1fs"
                    % (len(blob), time.time() - _t))
        if not looks_like_image(blob):
            raise ApiError("中转站返回的结果不是可识别的图片（字段或链接内容异常）")
        out.append(blob)
    return out


def _product_items(obj, _depth=0):
    """从站点响应里**挖出产物数组**，认这三种形态（都是实测见过的）：
      同步        {"data": [ {url|b64_json}, ... ]}
      异步 SUCCESS {"data": {"status": "SUCCESS", "data": [...]}}   ← 多套一层
      少数渠道    {"output": [...]}
    只认 list 且非空才算挖到；`data` 是字符串（异步 task_id）或 dict（任务对象）都跳过。
    挖不到返回 []，**由调用方决定**是宽限重查还是报错——这里不抛，同一个响应宽限期还会再问。"""
    if not isinstance(obj, dict):
        return []
    for key in ("data", "output"):
        v = obj.get(key)
        if isinstance(v, list) and v:
            return v
    if _depth < 3:
        for key in ("data", "output"):
            v = obj.get(key)
            if isinstance(v, dict):
                got = _product_items(v, _depth + 1)
                if got:
                    return got
    return []


def _submit_sync(b, key, payload, timeout, log=None):
    """**不带 async** 的那条 POST（站点内部再转异步池）。只由
    `generate_async(submit="sync")` 调用，**解析不许各写一份**。
    ⚠ **现役没有任何模型走这条**（`MODEL_CAPS` 里已无 `submit` 键，理由见本文件 129 行那段）；
    机制留着是为了真出现"只有同步通道可用"的模型时不必重写解析。

    📌 **两条被证伪的历史结论钉在这里**（r340 从被删的 `generate()` 搬过来——那是它仅剩的价值。
    别再重新发明一遍）：
      · **不主动带 `response_format`**：r248 试过要 `b64_json`，站点**收下不报错但回的数据解不出
        图片**，把一次正常出图搞坏（r250 已撤）。老实走 url。
      · **不写 `n`**：comfly 上 `n` 是个坑参数 —— 按 N 扣钱却只回 1 张、status 仍写 SUCCESS
        （实测 n=2 收 $0.200 只给一张）。要几张由调用方 `_work_gen` 拆成多个并发请求去发。
      · 但**同步链路的 comfly 会自己给 Seedream 补 `response_format=b64_json`**（产物才能转存到
        files.closeai.fans），所以这条路上确实可能收到 `b64_json` ——
        `_items_to_blobs` 先验文件头，不像图片就改走 url。
    """
    try:
        resp = _req(b + "/v1/images/generations", key, payload, timeout)
    except Exception as e:
        raise ApiError(friendly_http_error(e))
    items = _product_items(resp)
    if not items:
        # 带上响应片段：否则界面上只剩"没返回图片"一句没用的话，站点后台任务详情也懒得翻
        raise ApiError("中转站没返回图片(data 为空)（响应=%s）" % str(resp)[:300])
    return _items_to_blobs(items, log)


ASYNC_POLL_SEC = 3.0      # 轮询间隔（站点文档也是 3 秒）
ASYNC_MAX_WAIT = 300.0    # 5 分钟兜底：超时不代表失败，任务可能还在后台跑
ASYNC_ERR_LIMIT = 5       # 轮询期**连续**网络错多少次才放弃（单次静默跳过）
ASYNC_404_GRACE = 4       # 404（任务还没入库）单独宽限几轮，不计进上面的额度
ASYNC_EMPTY_GRACE = 2     # SUCCESS 但产物数组为空时额外重查几次（渠道竞态，见 _take_products）
# **同步通道（Seedream 系）专用超时**。别沿用异步那 60 秒：异步的 60 秒只是"单次小请求"的上限，
# 而同步这一条 POST 要一直挂到图出完才回——comfly 是"同步接口转异步池"，排队+出图常常好几分钟。
# 60 秒到点 = 我们报"连接超时"、站点那边钱照扣图照出，只是我们拿不到。
# 参照项目给同一个端点设 8 分钟，注释写的就是这条原因（constants.py: DOUBAO_GENERATION_TIMEOUT_SECONDS）。
SYNC_TIMEOUT = 480.0


def _take_products(resp, url, key, timeout, poll_sec, log=None, stop=None, deadline=None):
    """把 SUCCESS 任务的产物取回来。
    **渠道有竞态：先把 status 置成 SUCCESS、产物数组还没写进去**（comfly 的 GPT Image 2.5 实测踩过），
    所以空数组不许当场判失败——宽限重查 `ASYNC_EMPTY_GRACE` 次。
    仍为空才抛，并且把响应片段带上（不然排查只能靠猜是字段名不对还是真没出图）。"""
    items = _product_items(resp)
    grace = 0
    while not items and grace < ASYNC_EMPTY_GRACE:
        grace += 1
        if log is not None:
            log("GENPHASE SUCCESS 但产物为空，宽限重查 %d/%d（渠道可能先置状态后写产物）"
                % (grace, ASYNC_EMPTY_GRACE))
        time.sleep(poll_sec)
        # r318：宽限期同样要认停止与截止时间（这段以前是"闷头等完"）
        if stop is not None and stop():
            raise ApiError("已取消（任务已完成，结果不再取回）")
        if deadline is not None and time.time() > deadline:
            break
        try:
            resp = _req(url, key, None, timeout, retries=1, log=log)
        except Exception as e:
            # 宽限期的网络错**不**计入轮询那 5 次额度、也不在这里抛——
            # 在这儿抛会把一次本来能救回来的重查说成网络故障，跳过等下一轮更准。
            if log is not None:
                log("GENPHASE 宽限重查失败，跳过第%d次：%s" % (grace, e))
            continue
        items = _product_items(resp)
    if not items:
        raise ApiError("任务 SUCCESS 但没返回图片（宽限重查 %d 次仍为空，响应=%s）"
                       % (grace, str(resp)[:300]))
    return _items_to_blobs(items, log, stop, deadline)


def generate_async(base_url, key, model, prompt, size, ref_dataurls=None,
                   aspect_ratio=None, resolution=None, quality=None,
                   log=None, stop=None, poll_sec=ASYNC_POLL_SEC,
                   max_wait=ASYNC_MAX_WAIT, timeout=60, submit="async",
                   sync_timeout=SYNC_TIMEOUT, tid_out=None, cost_out=None,
                   on_task=None):
    """**出图主入口**。`submit` 按 MODEL_CAPS 的渠道规则选：
      "async"（默认）提交拿 task_id，再每 3 秒轮一次任务状态；
      "sync"  走**不带 async 的同步 POST**，等 POST 自己回来（Seedream 系专用）。

    提交  POST {base}/v1/images/generations?async=true   body 与同步完全一致（不带 n）
    响应  {"data": "<task_id>"}，也兼容 data.task_id / data.id 这几种形态
    轮询  GET  {base}/v1/images/tasks/{task_id}
          data.status: IN_PROGRESS 继续等 / FAILURE 抛 fail_reason / SUCCESS 产物在 data.data[]

    `stop`：可调用，返回 True 就中止 —— 异步轮询天然支持（每轮开头检查一次），
    同步那条 POST 一挂就是 120 秒阻塞、`urlopen` 中途掐不断，所以只有**提交前**那一次机会。
    ⚠ **r325 起 UI 侧没人传这个参数了**：「停止」按钮被去掉（N 张是 N 个线程同时提交，
    钱在点「生成」那一刻就扣定，停止省不下一分钱，详见 `docs/integrations.md` 与 `BLOCKED.md` ㊥）。
    参数与各检查点**保留**：将来接上站点"取消任务"接口就能直接复用。

    降级：若提交响应里**直接带图片数组**（站点不理 async 参数、按同步返回），
    就走同步解析路径，两种站点通用。
    ⚠ 走降级这条路（以及 `submit="sync"` 那条）**不会**往 `cost_out` 里放东西——
    降级响应里没有那个字段。所以"这一单花了多少"拿不到时，调用方要说"站点没回花费"，别显示 $0.00。

    `cost_out`：列表，轮询到 SUCCESS 时把站点回的 `data.cost`（**美元**）append 进去。
    与 `tid_out` 同一套理由：钱要当场留证，后面取图抛异常也不能丢。

    `on_task`：**r339 新增，也是 P0-1 的正解**。`tid_out` 那个"往列表里塞一个号"的写法
    只能事后读——而唯一的消费者以前挂在**调用方等这个函数返回之后**才去读，于是
    "C4D 在轮询途中被强杀/崩溃"（恰恰是最需要捞钱的那种）这一单**一次都没落过盘**，
    r337 那个"开面板自动把已中断的图捞回来"在崩溃路径上必然 0 命中。
    `on_task(tid)` 是**事件**契约：拿到号那一刻就调，与后面轮询成败、进程死活都无关。
    回调抛异常只记日志、绝不影响本次生成（调用方仍可用 `tid_out` 兜底）。"""
    b = base_url.rstrip("/")
    payload = _gen_payload(model, prompt, size, None, ref_dataurls,
                           aspect_ratio, resolution, quality)
    if str(submit or "").lower() == "sync":
        if log is not None:
            log("GENPHASE 该模型按站点规则走同步通道（提交期间无法取消）")
        if stop is not None and stop():
            raise ApiError("已取消（尚未提交，这次不会扣费）")
        return _submit_sync(b, key, payload, sync_timeout, log)
    try:
        sub = _req(b + "/v1/images/generations?async=true", key, payload, timeout, log=log)
    except Exception as e:
        raise ApiError(friendly_http_error(e))
    if not isinstance(sub, dict):
        raise ApiError("异步提交响应不是对象：%s" % str(sub)[:160])
    d = sub.get("data")
    _pre = _product_items(sub)
    if _pre:
        # 站点忽略了 async，直接给了图片 → 降级走同步解析
        if log is not None:
            log("GENPHASE 站点忽略 async 参数，按同步响应解析")
        out = _items_to_blobs(_pre, log, stop, time.time() + max_wait)
        if out:
            return out
    tid = ""
    if isinstance(d, str):
        tid = d
    elif isinstance(d, dict):
        tid = d.get("task_id") or d.get("id") or ""
    if not tid:
        tid = sub.get("task_id") or sub.get("id") or ""
    if not tid:
        raise ApiError("异步提交没返回 task_id（响应=%s）" % str(sub)[:200])
    # r326（体检报告 S4）：任务号**必须当场交出去**。以前它只用来拼轮询 URL、既不进返回值也不落库，
    # 于是"超时/关掉 C4D/拿不到结果"这三种情况下没有任何凭据可以再问一次 ——
    # 站点那边图出完了、钱扣了，我们只能重跑再扣一次。`tid_out` 是一个列表，拿到就立刻 append，
    # 之后即使这一路抛异常，调用方也手里有号。
    if tid_out is not None:
        try:
            tid_out.append(str(tid))
        except Exception:
            pass
    # r339（P0-1）：**当场**把号交出去。原来只有上面那个 `tid_out` 列表，而唯一的消费者
    # `_work_gen._note_tid()` 挂在 `generate_async` 返回/抛异常**之后**才去读它 ——
    # 于是"提交成功、开始轮询、C4D 途中被强杀或崩溃"这一单，号一次都没落过盘。
    # 那恰恰是**最需要这个号**的场景（站点那边图出完了、钱扣了），却是唯一落不了盘的。
    # r337 的"开面板自动重取"依赖 `history/tasks.json` 里有号，所以它此前只在
    # "超时抛异常"那一条路上偶然成立，崩溃路径上必然 0 命中。
    # `on_task` 是**事件**而不是"事后读列表"：拿到号这一刻就调，与轮询成败、进程死活无关。
    # 它抛异常只记日志 —— 生成这一路照常走，调用方还有 `tid_out` 兜底。
    if on_task is not None:
        try:
            on_task(str(tid))
        except Exception as oe:
            if log is not None:
                log("GENPHASE on_task 回调失败（生成继续，号仍在 tid_out 里）%s: %s"
                    % (type(oe).__name__, oe))
    if log is not None:
        log("GENPHASE 异步提交 ok task=%s" % str(tid)[:24])
    t0 = time.time()
    # r318：`max_wait` 以前只在**每轮开头**查一次，而每轮是 `_req(timeout=60, retries=4)` ——
    # 单轮最坏 4×60+12 ≈ 252 秒，于是"5 分钟兜底"实际能挂到二十来分钟。现在：
    # ① 轮询这种小请求单轮不重试（下一轮本来就是重试，额度另有 errs 管）；
    # ② 每次请求的超时被"离截止还剩多久"卡住；③ 取图阶段也带同一个截止时间。
    deadline = t0 + max_wait
    errs = 0
    miss = 0
    url = b + "/v1/images/tasks/" + str(tid)
    while True:
        if stop is not None:
            # stop() 自己抛错不算取消（api.py 没有日志函数，只能咽掉——
            # 但**不能**让它把整次生成带崩，所以单独包一层）
            try:
                _want_stop = bool(stop())
            except Exception:
                _want_stop = False
            if _want_stop:
                raise ApiError("已取消（任务 %s 可能仍在后台跑，可到站点任务页看结果）"
                               % tid)
        if time.time() > deadline:
            # r326：任务号**别再截断**。这句是让人去站点任务页找结果的，给个查不到的 16 位
            # 等于把人支去白跑一趟（体检报告 S4）。
            raise ApiError("等了 %d 分钟还没完成，任务可能仍在后台跑，"
                           "去站点任务页看结果（task=%s）"
                           % (int(max_wait / 60), tid))
        time.sleep(poll_sec)
        try:
            r = _req(url, key, None, max(1.0, min(timeout, deadline - time.time())),
                     retries=1, log=log)
            errs = 0
        except error.HTTPError as he:
            if he.code == 404 and miss < ASYNC_404_GRACE:
                miss += 1
                if log is not None:
                    log("GENPHASE 轮询 404（任务未入库，宽限 %d/%d）" % (miss, ASYNC_404_GRACE))
                continue
            errs += 1
            if log is not None:
                log("GENPHASE 轮询 HTTP 错 连续%d/%d %s" % (errs, ASYNC_ERR_LIMIT, he))
            if errs >= ASYNC_ERR_LIMIT:
                if he.code == 404:
                    # 404 问满宽限期后仍 404，**别**报"地址不存在"——那是 `friendly_http_error`
                    # 对普通接口 404 的说法，会把人引去检查 base URL，而真正的问题是任务查不到。
                    raise ApiError("站点查不到这个任务（404，已问了 %d 次），"
                                   "可能任务已过期或这个站不支持异步" % errs)
                raise ApiError(friendly_http_error(he))
            continue
        except Exception as ge:
            errs += 1
            if log is not None:
                log("GENPHASE 轮询网络错 连续%d/%d %s" % (errs, ASYNC_ERR_LIMIT, ge))
            if errs >= ASYNC_ERR_LIMIT:
                raise ApiError(friendly_http_error(ge))
            continue
        dd = (r.get("data") if isinstance(r, dict) else None) or {}
        status = str(dd.get("status") or "").upper()
        if status == "FAILURE":
            raise ApiError(dd.get("fail_reason") or "站点返回 FAILURE")
        if status == "SUCCESS":
            # r332：站点在**这个响应**里就把这一单的钱给了（`data.cost`，单位美元），
            # 我们以前只挖产物、整行扔掉，于是"这条记录花了多少钱"只能靠总余额相减。
            # 凭据：09-30 用现存任务号 GET 一次，回的是 `data.cost = 0.1` + `usage` + `model`；
            # 单位美元另有 r252/r253 那两条实测注释（"发 n=2 收 $0.200""两行任务各 $0.100"）。
            # 和 `tid_out` 同一个理由：**当场 append**，后面取图那一段抛异常也留得住。
            if cost_out is not None:
                try:
                    c = dd.get("cost")
                    if c is not None:
                        cost_out.append(float(c))
                except Exception as ce:
                    # 花费只是给人看的附加信息，读不动**不许**把已经出好的图带崩
                    if log is not None:
                        log("GENPHASE cost 字段读不动 %s: %r" % (type(ce).__name__,
                                                                 dd.get("cost")))
            return _take_products(r, url, key, timeout, poll_sec, log, stop, deadline)
        if log is not None and status not in ("IN_PROGRESS", "PENDING", "QUEUED", ""):
            log("GENPHASE 轮询到未知状态 %r，继续等" % status)


def task_status(base_url, key, tid, timeout=30, log=None, cost_out=None):
    """问一次 `/v1/images/tasks/<id>`，返回 (status, 产物数组)。不轮询、不抛"还没好"——
    没出结果就是 ("IN_PROGRESS"/"PENDING"…, [])，调用方自己决定等多久。
    查不到/网络错才抛 `ApiError`（这是「重取结果」的入口，报错要能直接翻给人看）。
    `cost_out`：SUCCESS 时把 `data.cost`（**美元**）append 进去 —— 与 `generate_async`
    同一个字段、同一次 GET，**不多发请求**（r337：后台自动重取要顺带把钱记上，
    否则捞回来的那条永远显示"站点没回花费"）。"""
    url = base_url.rstrip("/") + "/v1/images/tasks/" + str(tid)
    try:
        r = _req(url, key, None, timeout, retries=2, log=log)
    except Exception as e:
        raise ApiError(friendly_http_error(e))
    dd = (r.get("data") if isinstance(r, dict) else None) or {}
    status = str(dd.get("status") or "").upper()
    items = _product_items(r)
    if status == "FAILURE":
        raise ApiError(dd.get("fail_reason") or "站点说这一单失败了")
    if cost_out is not None and status == "SUCCESS":
        try:
            c = dd.get("cost")
            if c is not None:
                cost_out.append(float(c))
        except Exception:
            # 花费只是给人看的附加信息，读不动不许把已经出好的图带崩（同 654 行那条）
            pass
    return status, items


def refetch_task(base_url, key, tid, log=None, timeout=30, deadline=None, cost_out=None):
    """按任务号**再取一次已经付过钱的结果**。→ 图片字节列表。
    站点那边任务已完成而本地没落上（超时、C4D 崩了、关窗）时用它，不用重跑再扣一次钱。
    还没出结果抛 `ApiError("站点还没出图…")`，让调用方原样显示、稍后再点。
    ⚠ 三条硬规矩（r327 撤按钮时定下的，r337 接后台自动重取时照旧成立）：
    ① **只读**，不重新提交、不再扣钱；② 没产物不是失败；③ 没有任务号就别调它。"""
    status, items = task_status(base_url, key, tid, timeout, log, cost_out=cost_out)
    if not items:
        raise ApiError("站点这一单还没有产物（状态=%s），稍后再取一次"
                       % (status or "未知"))
    if log is not None:
        log("重取 task=%s 状态=%s 产物%d条" % (str(tid)[:24], status, len(items)))
    return _items_to_blobs(items, log, None, deadline)


def file_to_dataurl(path):
    with open(path, "rb") as f:
        b = f.read()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "png"
    if ext == "jpg":
        ext = "jpeg"
    return "data:image/%s;base64,%s" % (ext, base64.b64encode(b).decode("ascii"))


# ---------- 历史 ----------
def data_root(plugin_dir, cfg):
    """**用户数据**（出图、参考图/白膜、历史目录）的根目录。
    r277：设置里可以自己选文件夹（`cfg["data_dir"]`），不选就留在插件目录。
    `config.json` **不在其中**——那是插件自己的状态，跟着插件走。
    选的路径暂时不在（可移动盘没插、文件夹被挪走）就先试着建回来，建不回来就退回插件目录，
    **绝不因为一个失效路径把面板搞崩**。返回值一律 normpath，调用方可以直接和 cfg 里的串比对。
    历史条目里存的是**绝对路径**，所以换目录后老记录仍指向老文件、照常显示；
    要不要把文件搬走是设置窗里另一次带确认的操作（`SettingsDialog._migrate_data`）。"""
    want = str((cfg or {}).get("data_dir") or "").strip()
    if not want:
        return os.path.normpath(plugin_dir)
    try:
        if not os.path.isdir(want):
            os.makedirs(want)
    except Exception:
        return os.path.normpath(plugin_dir)
    return os.path.normpath(want)


def history_dir(root):
    return os.path.join(root, "history")


def history_path(root):
    return os.path.join(history_dir(root), "history.json")


def load_history(root):
    try:
        with open(history_path(root), "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        # 只保留 dict 元素，防坏/手改的 history.json（[null]/[1,2]）让下游 e.get 崩
        return [e for e in data if isinstance(e, dict)]
    except FileNotFoundError:
        return []          # 真的还没有历史：空表是正确答案
    except Exception:
        return None        # 读不动/JSON 坏了：不能当成"没有历史"，调用方要保留内存并拒绝回写


def save_history(root, entries):
    d = history_dir(root)
    os.makedirs(d, exist_ok=True)
    _atomic_write_json(history_path(root), entries)


HIST_CAP = 200   # 历史上限（超出丢最旧记录，但图片文件不自动删，本地手动清）


def trim_history(history, cap=None):
    """超上限时裁到 `cap` 条 —— 但**优先丢已经结算的**，把"还没结算"的留住。

    r340：以前两处都是无脑 `history[:cap]`（`history[0]` 是最新，所以丢的是最旧的）。
    问题不是"丢记录"本身（`HIST_CAP` 的约定就是丢最旧、图片留着），而是**丢的可能是
    刚被判「已中断」、并且带着站点任务号的那一条** ——
    记录被丢 → `history.json` 里再没有那个 pid → `_load_history_ui` 那个"把 `tasks.json`
    里的号挂回记录"的循环挂不上去 → 那个号成了 `tasks.json` 里的**永久孤儿**：
    **钱已经扣了、图还在站点、用户再也找不回来**（面板上没有任何入口能拿到它）。
    这比"多留几条记录"严重得多，所以宁可让上限被少量突破。
    只有当**全部**记录都是未结算的（连着崩了很多次）才退化成普通截断。
    判据与 `reconcile_pending` 同源：`ok is None` = 还没结算。"""
    out = list(history or [])
    cap = HIST_CAP if cap is None else cap
    if len(out) <= cap:
        return out
    n = len(out) - cap
    doomed = set()
    # ⚠ `out` 是「新 → 旧」（`history[0]` 最新，见 `settle_pending`），
    #   而 `history[:cap]` 的语义是**丢最旧的、留最新的**。所以必须**倒序**扫（`reversed`）——
    #   正序扫会把**刚生成的**记录先丢掉，症状就是"出了图，历史列表里那条 newest 没了"。
    #   （这个方向错误是 `tests/test_api.py::test_trim_history_keeps_unsettled` 当场抓出来的。）
    for e in reversed(out):
        if n <= 0:
            break
        if e.get("ok") is not None:    # 已结算的优先丢
            doomed.add(id(e))
            n -= 1
    if n > 0:                          # 全是未结算的 → 继续从**最旧**那头丢
        for e in reversed(out):
            if n <= 0:
                break
            if id(e) not in doomed:
                doomed.add(id(e))
                n -= 1
    return [e for e in out if id(e) not in doomed]


# r326：**删掉 `add_history`**（体检报告第六节"假安全感"那条）。它装着 r317 那条
# "读不出来不许覆盖"的守卫，而生产 6 个写盘点**全走 `save_history`** —— 也就是说这个守卫
# 在产品代码里一次都没被执行过，只有 `test_api` 在测它。现在这条不变式挪到了真正写盘的地方
# （`MainDialog._save_hist` / `_load_history_ui` 的写失败标记），回归测试在 `test_hist_scroll.py`。


def settle_pending(history, entry):
    """把 worker 的最终条目回填进占位行：按 pid 找，**但只认还没结算的那条**；
    找不到就把新条目插到顶部。截断到 `HIST_CAP`。同 r321 的理由 —— 按 pid 找到的第一条
    就整条覆盖，跨会话重号时会把上一轮的结果记录顶掉。"""
    out = list(history)
    pid = entry.get("pid")
    hit = False
    if pid is not None:
        for i, e in enumerate(out):
            if e.get("ok") is None and e.get("pid") == pid:
                out[i] = entry
                hit = True
                break
    if not hit:
        out.insert(0, entry)
    if len(out) > HIST_CAP:
        out = trim_history(out)      # r340：不是无脑截断，优先丢已结算的（见 trim_history）
    return out


# 崩溃/关窗时那一单还挂在"生成中"灰点上的说法。写成常量是为了测试与界面都引用同一句。
# r327：原来这句结尾是「选中它按『重取结果』试试」，而那颗按钮已按领导要求撤掉 ——
# 界面不许承诺做不到的事，所以改成只说清"发生了什么、图能不能自己回来"，不指一个不存在的入口。
INTERRUPTED_ERR = "C4D 在这单跑完之前就关掉或崩了，结果没取回。" \
                  "站点那边可能已经出图，可去站点任务页看（任务号存在这条记录里）。"


def reconcile_pending(history, live_pids):
    """对账（体检报告 A2）：把**本进程没有线程在跑**的 `ok is None` 占位行判成"已中断"。
    以前全仓没有任何一处清理这类行 —— C4D 生成中被关掉，那条灰点就永久躺在历史最上面，
    谁也不知道它是什么意思，只能整张清空。
    `live_pids` = 当前真的还在跑的 pid 集合（不传就当没有）。返回 `(history, 改动条数)`；
    有改动时调用方要落盘，否则下次开面板还要再判一遍。就地改 dict，不复制整表。"""
    live = set(live_pids or ())
    n = 0
    for e in history or []:
        if e.get("ok") is not None:
            continue
        if e.get("pid") in live:
            continue
        e["ok"] = False
        e["err"] = INTERRUPTED_ERR
        e["interrupted"] = True
        n += 1
    return history, n


def tasks_path(root):
    return os.path.join(history_dir(root), "tasks.json")


# r339（P0-2）：`tasks.json` 是**多线程共写**的 —— 一次出 N 张就是 N 个 `_job` 线程各自
# 提交、各自拿到自己的 task_id，于是 N 次 "load → 改 → 写" 撞在一起。以前没锁：
#   ① 后写者拿的是**旧的** `cur`（read-modify-write 丢更新）→ 少一个号；
#   ② 叠加 r339 之前的"临时名只带 pid" → 同名临时文件被两个句柄交错写 → 半截 JSON
#      → `load_tasks` 静默返回 {} → **一整单的任务号全丢**。
# 它是**花钱买回来的凭据**（超时/崩/关窗时唯一的捞钱依据），不能用"best-effort"糊过去，
# 所以 `record_task` / `drop_task` 整个读改写段落都在这把锁里。
# ⚠ 锁的粒度是**单个文件**（按 normpath 认进程内唯一），不是一把全局大锁 ——
# 不同数据目录互不相干时不该互相等。`load_tasks` 故意**不**加锁：它只读，而写方已持锁，
# 再加一把就是自己等自己（`threading.Lock` 不可重入）。
_TASKS_LOCKS = {}
_TASKS_LOCKS_GUARD = threading.Lock()


def _tasks_lock(path):
    k = os.path.normpath(path)
    with _TASKS_LOCKS_GUARD:
        lk = _TASKS_LOCKS.get(k)
        if lk is None:
            lk = threading.Lock()
            _TASKS_LOCKS[k] = lk
        return lk


def record_task(root, pid, tid):
    """把"这一单的任务号"写进 `history/tasks.json`（pid → [tid,…]）。
    为什么单独一个文件而不等历史记录回填：回填发生在**出图之后**，而恰恰是"没出图就断了"
    这一种情况最需要任务号去把钱捞回来（超时 / C4D 崩 / 关窗）。
    best-effort：写失败只返回 False 让调用方打日志，绝不因此不出图。
    ⚠ 但"best-effort"说的是**不因此不出图**，不是"丢了没关系"—— 它是已经扣了钱的凭据，
    调用方（`_work_gen._note_tid`）在返回 False 时必须打日志，见那条的 r339 改动。
    r339：整段读改写进锁（见上面 `_tasks_lock` 的注释）。重复写同一个号是幂等的，
    幂等判断在锁内做，所以"N 线程各写各的"不会互相踢掉。"""
    if not pid or not tid:
        return False
    try:
        d = history_dir(root)
        if not os.path.isdir(d):
            os.makedirs(d)
        p = tasks_path(root)
        with _tasks_lock(p):
            cur = load_tasks(root)
            got = cur.get(str(pid))
            if got is None:
                cur[str(pid)] = [str(tid)]
            elif str(tid) not in got:
                got.append(str(tid))
            _atomic_write_json(p, cur)
        return True
    except Exception:
        return False


def load_tasks(root):
    """读 `history/tasks.json`；读不出来一律当空表（它只是捞钱的凭据，坏了不该影响开面板）。
    r339：这一条是**只读**，故意不进 `_tasks_lock` —— 写方已持锁，这里再拿一次就是自锁。
    它读到的可能是"某个线程正改到一半"的旧文件，但**写方是原子替换**，读到的永远是
    某一个完整版本（不是半截），所以并发读本身是安全的。"""
    p = tasks_path(root)
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            j = json.load(f)
    except Exception:
        return {}
    if not isinstance(j, dict):
        return {}
    return {str(k): [str(t) for t in v if t]
            for k, v in j.items() if isinstance(v, (list, tuple))}


def drop_task(root, pid):
    """这一单已经结算（成功或失败都算），从 `tasks.json` 里撤掉它的号。
    r339：同样进锁 —— 它常被 `_settle_history`（主线程）在 worker 还在跑时调到，
    正好是最容易和 `record_task` 撞上的时刻。"""
    try:
        p = tasks_path(root)
        with _tasks_lock(p):
            cur = load_tasks(root)
            if str(pid) in cur:
                cur.pop(str(pid))
                _atomic_write_json(p, cur)
        return True
    except Exception:
        return False


def missing_results(history, budget=1200):
    """扫一遍历史，看每条记录的**结果图文件还在不在** → `({记录下标: (缺几张, 共几张)}, 用掉的次数)`。

    治的是"你在资源管理器里把图删了，插件这边毫无反应"：记录照旧绿点、张数照旧，
    只有点「打开大图」时才蹦一句「文件不存在」。

    三条口径，少一条就会误报：
    - **只看 `results`**（出图本身）。`sent`（白膜）与 `refs`（参考图）没了不影响
      "这张出图还在不在"，把它们算进来会把好记录标成坏的。
    - `results` 为空的记录**不进结果**：失败行与生成中的占位行本来就没有图，那不是"图丢了"。
    - `budget` 是给"数据目录压根没挂上"那种情况兜底：stat 次数用完就停手返回，
      别在外接盘/网络盘上把开面板卡死。调用方那边配套有一条判定 ——
      **有图的记录全都缺 = 目录读不到，不是记录烂了**，那种时候一条都不许标、更不许清。

    只做 `os.path.exists`，不读文件内容、不写盘。"""
    out, used = {}, 0
    for i, e in enumerate(history or []):
        res = [p for p in (e.get("results") or []) if p]
        if not res:
            continue
        if used >= budget:
            break
        miss = 0
        for p in res:
            used += 1
            try:
                if not os.path.exists(p):
                    miss += 1
            except Exception:
                miss += 1      # 连判都判不了（权限/路径烂）也按"不在"算，宁可多报不可漏报
        if miss:
            out[i] = (miss, len(res))
    return out, used


def rotate_log(path, max_bytes=2 * 1024 * 1024, keep=2):
    """日志过档：`debug.log` 超过 `max_bytes` 就滚成 `debug.log.1`（旧的依次往后挪，最多留 `keep` 份）。
    它是本项目**唯一的取证通道**（UI 效果本机跑不了，全靠它），纯追加涨到几 MB 之后
    grep 和整读都会变慢，最要命的是关键行被冲散。体检报告第五节最后一条。
    返回 True=真的滚了。任何异常都吞掉返回 False —— **记日志的东西不许把日志搞挂**。"""
    try:
        if not os.path.isfile(path):
            return False
        if os.path.getsize(path) < max_bytes:
            return False
        for i in range(keep - 1, 0, -1):
            src = "%s.%d" % (path, i)
            if os.path.isfile(src):
                os.replace(src, "%s.%d" % (path, i + 1))
        os.replace(path, "%s.1" % path)
        return True
    except Exception:
        return False


def recycle_paths(paths, log=None):
    """把文件送进 Windows 回收站（FOF_ALLOWUNDO，不永久删）。返回成功送删的个数。
    空/不存在的路径跳过；SHFileOperationW 要求 pFrom 以双空字符结尾、多路径用 \\0 分隔。

    ⚠ **r340 加 `log`，因为原来的失败是纯静默的**，两个洞：
      ① `except: return n` —— 送删几个之后炸了，调用方只看到"少了几个"，**分不清"没删成"与
         "已经删掉了但没走完"**。这两种的操作建议完全相反（前者重试，后者别再动）。
      ② `SHFileOperationW` 的**非 0 返回码从来没被看过**。`FOF_NOERRORUI` 把错误对话框
         吞了，错误码是这个 API 唯一的失败凭据：`0x71` 无效文件 / `0x75` 拒绝访问
         （文件被 C4D 或看图器占用）/ `0x74` 被取消。逐条失败现在都进 `log`。
    逐个送删（不是多路径一次调用）：单个失败（锁定/权限）不该让其余全废。"""
    import ctypes
    from ctypes import wintypes
    ps = [p for p in (paths or []) if p and os.path.exists(p)]
    if not ps:
        return 0
    FO_DELETE = 0x0003
    FOF_ALLOWUNDO = 0x0040
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_NOERRORUI = 0x0400

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND),
                    ("wFunc", wintypes.UINT),
                    ("pFrom", ctypes.c_wchar_p),
                    ("pTo", ctypes.c_wchar_p),
                    ("fFlags", ctypes.c_uint16),
                    ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", ctypes.c_wchar_p)]

    n = 0
    errs = []
    # 逐个送删，单个失败（锁定/权限）不影响其余
    for p in ps:
        try:
            op = SHFILEOPSTRUCTW()
            op.hwnd = None
            op.wFunc = FO_DELETE
            op.pFrom = p + "\0\0"
            op.pTo = None
            op.fFlags = FOF_ALLOWUNDO | FOF_SILENT | FOF_NOCONFIRMATION | FOF_NOERRORUI
            res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
            if res == 0 and not op.fAnyOperationsAborted:
                n += 1
            else:
                # r340：这条以前什么都不说。`0x75`=拒绝访问（文件正被 C4D/看图器占用）最常见，
                # 有了它就知道"等一会儿再清"而不是"文件坏了"。
                errs.append("%s res=%s%s" % (os.path.basename(p), res,
                                              " aborted" if op.fAnyOperationsAborted else ""))
        except Exception as e:
            errs.append("%s %s: %s" % (os.path.basename(p), type(e).__name__, e))
    if errs and log is not None:
        log("recycle_paths 送删 %d/%d 成功；失败明细：%s"
            % (n, len(ps), " | ".join(errs[:6]) + ("…" if len(errs) > 6 else "")))
    return n


def image_ext(blob):
    """按文件头判真实格式。中转站回的多半是 JPEG，而这里曾把扩展名写死 .png——
    于是盘上是 JPEG、名字叫 png，`file_to_dataurl` 按扩展名拼 MIME 就报成 image/png。"""
    b = blob or b""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    if b[:2] == b"BM":
        return "bmp"
    return "png"


def image_dims(blob):
    """图片字节 -> `(宽, 高)`，认不出来返回 None。**只读文件头，不 import 任何图像库。**

    为什么要有它：历史列表"分辨率"那一列以前只能现场解码量一次（结果挂在内存 `hist_dims`），
    文件一被删就量不到了，于是退回记录里那个 `size` 字段 —— 那是下拉框的**请求值**（"2K"），
    跟真实像素不是一回事（10-01 领导："这个我删掉的怎么分辨率变成 2K 了"）。
    现在落盘那一刻就把真实宽高写进记录（`dims`），图没了也还报得出来。"""
    b = blob or b""
    if len(b) < 12:                     # 与 `looks_like_image` 同一道门：太短连格式都判不出
        return None
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        if b[12:16] != b"IHDR" or len(b) < 24:
            return None
        w = int.from_bytes(b[16:20], "big")
        h = int.from_bytes(b[20:24], "big")
        return (w, h) if w > 0 and h > 0 else None
    if b[:2] == b"BM":
        if len(b) < 26:
            return None
        w = int.from_bytes(b[18:22], "little", signed=True)
        h = int.from_bytes(b[22:26], "little", signed=True)   # 负数=自上而下，取绝对值
        if w and h:
            return (abs(w), abs(h))
        return None
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        fourcc = b[12:16]
        if fourcc == b"VP8X" and len(b) >= 30:
            w = 1 + int.from_bytes(b[24:27], "little")
            h = 1 + int.from_bytes(b[27:30], "little")
            return (w, h)
        if fourcc == b"VP8L" and len(b) >= 25 and b[20:21] == b"\x2f":
            n = int.from_bytes(b[21:25], "little")
            return (1 + (n & 0x3FFF), 1 + ((n >> 14) & 0x3FFF))
        if fourcc == b"VP8 " and len(b) >= 30:
            w = int.from_bytes(b[26:28], "little") & 0x3FFF
            h = int.from_bytes(b[28:30], "little") & 0x3FFF
            return (w, h) if w and h else None
        return None
    if b[:3] == b"\xff\xd8\xff":
        # JPEG：宽高不在固定偏移，要顺着段（marker + 2 字节长度）往后走，
        # 前面常有 EXIF/缩略图。只有 SOF0~SOF15（跳过 DHT/CCE/RES）里带尺寸。
        # ⚠ r340：加了 `JPEG_SCAN_MAX` 步数上限。`seg` 是 2 字节长度字段，**畸形流里可能是
        # 0 或 1**，于是 `i += max(2, seg)` 退化成逐字节往后挪 —— 一张 8MB 的坏图要跑
        # 800 万次 Python 迭代（好几秒）。这不是理论风险：本函数的调用方之一是
        # `_work_gen` 对**站点返回的字节**量尺寸（外部输入），而 `looks_like_image`
        # 只验文件头 12 字节，挡不住"`FF D8 FF` 开头 + 后面全是 00"这种响应。
        # 认不出来就返回 None（`image_dims_file` / `dims` 那头本来就允许 None）。
        i, n = 2, len(b)
        steps = 0
        while i + 9 < n:
            steps += 1
            if steps > JPEG_SCAN_MAX:
                return None            # 畸形流：别为认一张图烧 CPU
            if b[i] != 0xFF:
                i += 1                       # 填充/噪声，一格一格找下一个 marker
                continue
            while i < n and b[i] == 0xFF:
                i += 1
            mk = b[i]
            i += 1
            if mk in (0x01, 0xD8) or 0xD0 <= mk <= 0xD7:
                continue                     # 独立 marker，没有长度字段
            if mk in (0xD9,):                # EOI：图到此为止
                break
            if i + 2 > n:
                break
            seg = int.from_bytes(b[i:i + 2], "big")
            if 0xC0 <= mk <= 0xCF and mk not in (0xC4, 0xC8, 0xCC):
                h = int.from_bytes(b[i + 3:i + 5], "big")
                w = int.from_bytes(b[i + 5:i + 7], "big")
                return (w, h) if w and h else None
            i += max(2, seg)                 # 段长含那 2 字节，不含 marker
        return None
    return None


def image_dims_file(path, head=65536, cap=8388608):
    """量一张**盘上**图片的真实宽高，只读文件头（默认 64KB；JPEG 的 SOF 若排在 EXIF 缩略图后面，
    再往后读到 `cap` 为止）。读不到、不是图片、路径没了 —— 一律 None。
    r338：给老记录补 `dims` 用的，所以**任何异常都不许往外抛**，量尺寸不该把开面板搞挂。"""
    try:
        with open(path, "rb") as f:
            b = f.read(head)
            d = image_dims(b)
            if d is None and len(b) < cap:
                more = f.read(cap - len(b))
                if more:
                    d = image_dims(b + more)
        return d
    except Exception:
        return None


def same_file(a, b, chunk=65536):
    """两个文件是否**逐字节相同**。先比大小（不同立刻 False，不用读盘），再分块比内容。
    r338：搬数据目录时"同名且同大小"以前直接当同一个文件放行，而源目录最后是整个删掉的 ——
    两张同名同大小、内容不同的图，那次就是**静默丢一张**。读不动按"不一样"算（宁可停手）。"""
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                ba = fa.read(chunk)
                bb = fb.read(chunk)
                if ba != bb:
                    return False
                if not ba:
                    return True
    except Exception:
        return False


def unique_path(dirpath, stem, ext):
    """目录里不撞名的完整路径：`stem.ext` 已存在就往后加 `-1`、`-2`…（最多 50 档）。
    名字只到秒的地方都会撞（多张是**并发**落的、粘贴能连按），所以结果图与参考图共用这一条。
    r326：以前只有 `save_image_bytes` 里有这段循环，粘贴那路各写一份、也就各漏一份（体检报告 A6：
    一秒内粘两张 → 两个槽指向同一个文件，第一张就此丢掉）。

    ⚠ **r340：它只是"算一个不撞的名字"，并不占位。** 判据是 `os.path.exists`，
    那是 check-then-write：两个线程可以**同时**算出同一条 `p`（都看见"不存在"），
    然后 `open(p,"wb")` 各写一次 —— **后写的把前写的整张覆盖掉，那张图就此静默丢失**。
    今天不撞**靠巧合**（结果图走 `r%d`、重取走 `rf%d`、粘贴在主线程），不是设计保证。
    真要落盘请用 `reserve_unique_path`（`O_EXCL` 原子创建，返回即占住）。
    本函数保留：它是**纯计算**、可离线断言，`test_api` 的撞名用例测的是它。"""
    p = os.path.join(dirpath, "%s.%s" % (stem, ext))
    n = 1
    while os.path.exists(p):
        p = os.path.join(dirpath, "%s-%d.%s" % (stem, n, ext))
        n += 1
        if n > 50:
            return p          # 50 档还撞就当没撞，让上层覆盖而不是无限找
    return p


def reserve_unique_path(dirpath, stem, ext):
    """**原子**占一个不撞名的路径（真在盘上建一个 0 字节文件），返回它。
    **拿到就等于占住了** —— 两个线程不可能拿到同一条，这是 `unique_path` 做不到的。

    r340 新增，替掉所有"算名字然后写"的调用点（`save_image_bytes` 与粘贴路）。
    用 `os.open(O_CREAT|O_EXCL)`：内核保证"创建成功"与"已存在"是互斥的判定，
    所以这里没有 check-then-write 那个窗口。
    拿到的是**0 字节占位文件**，调用方负责紧接着写内容；**写失败必须自己删掉占位**
    （否则盘上留一个 0 字节的 `.png`，正是"图裂了/少了一张"最难查的那种）。
    建不出来（目录不存在 / 没权限 / 网络盘）→ 退回 `unique_path` 的纯计算，
    与旧行为一致（宁可可能撞名，也不要在这一步就抛）。
    50 档还撞就返回**最初那条**并让上层覆盖（与 `unique_path` 同一档策略）。"""
    obin = getattr(os, "O_BINARY", 0)      # Windows：占位也是文件，别让文本模式改字节
    for n in range(0, 51):
        p = os.path.join(dirpath, ("%s.%s" % (stem, ext)) if n == 0
                         else ("%s-%d.%s" % (stem, n, ext)))
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY | obin)
        except FileExistsError:
            continue                       # 撞名，换下一档（这是**唯一**该重试的码）
        except OSError:
            return unique_path(dirpath, stem, ext)     # 建不出来 → 退回纯计算
        else:
            os.close(fd)
            return p
    return os.path.join(dirpath, "%s.%s" % (stem, ext))


def write_blob_reserved(path, blob):
    """把 `blob` 写进 `reserve_unique_path` 刚占下的那条路径。
    **写失败把占位删掉**（不留 0 字节孤儿）。返回 `path`。
    单独抽出来是因为有两条落盘路（结果图 / 粘贴图）都要这个收尾，漏一条就留一份垃圾。"""
    try:
        with open(path, "wb") as f:
            f.write(blob)
            try:
                f.flush()
                os.fsync(f.fileno())
            except Exception:
                pass
    except Exception:
        try:
            if os.path.exists(path) and os.path.getsize(path) == 0:
                os.remove(path)
        except Exception:
            pass
        raise
    return path


def save_image_bytes(root, blob, tag):
    d = history_dir(root)
    if not os.path.isdir(d):
        os.makedirs(d)
    # r244：扩展名跟着真实字节走（历史文件名格式 YYYYMMDD_HHMMSS_rN.<ext> 不变，
    # 只是后缀不再写死 png）
    # r326：撞名处理从各写一份改成共用
    # r340：改成**原子占位**（`reserve_unique_path` + `write_blob_reserved`）——
    # `unique_path` 那种 `os.path.exists` 判据是 check-then-write，并发落盘时两个线程
    # 会算出**同一条**路径、后写的把前写的整张覆盖掉（那张图就此静默丢失，日志零线索）。
    # 现在由内核的 `O_CREAT|O_EXCL` 保证"创建成功"互斥。写失败由 `write_blob_reserved`
    # 把 0 字节占位删掉，不留孤儿。
    p = reserve_unique_path(d, "%s_%s" % (time.strftime("%Y%m%d_%H%M%S"), tag),
                            image_ext(blob))
    return write_blob_reserved(p, blob)


def refs_dir(root):
    d = os.path.join(root, "refs")
    if not os.path.isdir(d):
        os.makedirs(d)
    return d


def human_size(n):
    """字节数 -> 给人看的那一句。不到 1MB 别写 "0.0 MB"（看着像没东西可清，其实有几百 KB）。"""
    n = max(0, int(n or 0))
    if n >= 1048576:
        return "%.1f MB" % (n / 1048576.0)
    return "%.0f KB" % (n / 1024.0)


def unreferenced_pastes(dirpath, keep):
    """`refs/` 里**没在用的粘贴图** → `([(路径, 字节)], 没在用的字节合计, 目录里总个数, 总字节)`。

    治的是第二次体检第五节那条「`refs/` 只增不减」：`_reclaim_paste` 只在"刚从槽里撤下"那一刻
    回收当次那几张，历史上攒下来的没人管（09-30 实测 49 个 / 26MB）。这一条是把同一个判据
    对着整个目录扫一遍。

    判据与 `MainDialog._reclaim_paste` **完全同一套，一条都不许放宽**：
    ① 文件名 `paste_` 开头 —— 用户自己「+参考」选进来的文件一律不碰；
    ② 不在 `keep` 里 —— keep 由调用方给（六个槽 + 历史条目的 refs/sent + 撤销栈），
       漏一项就会把「原样重跑」还要用的图送进回收站。

    **只列不删**：送删归调用方，走 `recycle_paths`（进回收站、能救回来），
    所以这里不碰剪贴板、不碰界面、纯文件系统，离线可测。
    目录不存在 = 还没粘过图，回空结果而不是抛。"""
    cand, csize = [], 0
    total, tsize = 0, 0
    # keep 里两种斜杠写法都要进表：历史条目存的是字符串路径，`C:\a\b.png` 与 `C:/a/b.png`
    # 指的是同一个文件。只比原文的话，写法不同的那张会被当成"没人在用"直接送进回收站
    # （这条是 r331 的测试 `test_unreferenced_pastes_only_lists_dead_pastes` 抓出来的）。
    kept = set()
    for kp in (keep or ()):
        if not kp:
            continue
        kept.add(kp)
        try:
            kept.add(os.path.normpath(kp))
        except Exception:
            pass
    if not dirpath or not os.path.isdir(dirpath):
        return cand, csize, total, tsize
    for fn in sorted(os.listdir(dirpath)):
        p = os.path.join(dirpath, fn)
        try:
            if not os.path.isfile(p):
                continue
            size = os.path.getsize(p)
        except Exception:
            continue          # 刚被别的进程删掉/没权限：算看不见，不许据此删别的东西
        total += 1
        tsize += size
        if not fn.startswith("paste_"):
            continue
        if p in kept or os.path.normpath(p) in kept:
            continue
        cand.append((p, size))
        csize += size
    return cand, csize, total, tsize
