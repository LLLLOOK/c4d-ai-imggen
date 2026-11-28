# -*- coding: utf-8 -*-
"""静态守卫：每个自绘区的 `DrawMsg` 里必须**真的画了东西**。

来历（09-23 r289）：给 `ToolBarFiller.DrawMsg` 加取证日志时，一次编辑把紧跟在后面的
`_pen(...)` + `DrawRectangle(...)` 两行吞掉了 —— 编译照过、测试照绿、`DrawMsg` 照被调用，
但那一行什么都不画，屏幕上就是一条纯黑带，白跑了两次重启还差点把"设色 API 不通"当成结论。
`py_compile` 抓不到这类丢失（函数还是合法的），所以单独设一道静态检查。

r326 **重写**（体检报告第六节"名字叫 paint，从不 paint"）：旧版是**纯文本正则**，
它只看"这一行长得像不像绘制调用"，所以把绘制行**整行注释掉**它照样绿 ——
实测 16 个区里只报得出 2 个。现在改成走 `ast`：
① 注释掉的、塞进 `if 0:` / `if False:` 的、删掉的，统统不算数；
② 只认**真调用节点**（`self.DrawXxx(...)` / `_pen(...)` / `_text(...)` 那一族）；
③ 认**一层委托**：本区没有直接绘制、但调用了"自己会画"的辅助函数
   （如 `NavPanelArea.DrawMsg` → `draw_overlay_hist(...)`），照样算通过。

r341（拆分第 1 刀）：绘制原语（`_pen`/`_text`/`_rect`/`_dot`/`_capsule`）与 `SizedArea` 搬进了
`uiutil.py`，两点跟着变：① `SOURCES` 把 uiutil.py 收进监控名单——新文件不在名单里 = 守卫静默失效，
正是本测试要防的 r289 模式；② drawers 改成**跨全部 SOURCES 的并集**——委托目标可以住在别的模块
（如 `.pyp` 的 DrawMsg 调 `_rect(`，而 `_rect` 本人在 uiutil.py），按文件各自建 drawers 会把
这种跨文件委托误判成"0 个绘制"。
"""
import ast
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
# r342：dialogs.py 进名单（拆分第 2 刀）。它现役全是原生控件、没有 DrawMsg，
# 但"新文件不在名单里 = 守卫静默失效"正是本测试要防的 r289 模式——以后谁在弹窗里加自绘，守卫必须跟得上。
# r343：areas_simple.py 进名单（拆分第 3 刀）——9 个自绘小控件的 DrawMsg 全搬过去了，
# 不进名单的话这 8 个 DrawMsg 的守卫当场静默失效，正是 r289 演过一次的失败模式。
# r344：hist_area.py 进名单（拆分第 4 刀）——HistColumnArea.DrawMsg 搬过去了，同一个 r289 模式。
SOURCES = ["ai_imggen.pyp", "preview.py", "uiutil.py", "dialogs.py", "areas_simple.py", "hist_area.py"]   # r341：uiutil.py 必须进名单（见文件头）

# 直接绘制副作用长什么样：`self.DrawRectangle(...)` / `DrawBitmap` / `DrawLine` / `DrawText`…，
# 或走本项目的封装 `_pen(...)` / `_ovpen(...)` / `_text(...)` / `_ovtext(...)` / `_capsule(...)`。
# （`_ovpen`/`_ovtext` 已随 r341 删除——副本并入 uiutil 的 `_pen`/`_text`；名字留在名单里无害。）
DRAW_HELPERS = {"_pen", "_ovpen", "_text", "_ovtext", "_capsule", "_hline", "_vline"}


def _is_draw_call(node):
    f = node.func
    if isinstance(f, ast.Attribute):
        return f.attr[:4] == "Draw" and len(f.attr) > 4 and f.attr[4].isupper()
    if isinstance(f, ast.Name):
        return f.id in DRAW_HELPERS
    return False


def _calls_in(body):
    """函数体里所有真调用节点。**跳过 `if 0:` / `if False:` 这一支**——
    旧版正则连这种都算"有绘制"，正是它挡不住事故的原因。"""
    out = []

    def walk(nodes):
        for n in nodes:
            if isinstance(n, ast.If):
                t = n.test
                if isinstance(t, ast.Constant) and not t.value:
                    continue          # 死代码：这一支里的 DrawXxx 一行都不作数
                walk(n.body)
                walk(n.orelse)
                continue
            if isinstance(n, ast.Call):
                out.append(n)
                walk(list(ast.iter_child_nodes(n)))
                continue
            walk(list(ast.iter_child_nodes(n)))
    walk(body)
    return out


def _funcs(tree):
    """全模块的 FunctionDef（含类里的），返回 [(名字, 节点)]。"""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            out.append((node.name, node))
    return out


def _direct_drawers(funcs):
    """自己体内就有直接绘制调用的函数名 —— 委托给这些函数算"真的画了"。"""
    return set(nm for nm, node in funcs if any(_is_draw_call(c) for c in _calls_in(node.body)))


def _owner_of(tree, want):
    """找出函数定义在哪个类里（只为报错时好看）。"""
    for cls in ast.walk(tree):
        if isinstance(cls, ast.ClassDef):
            for m in cls.body:
                if isinstance(m, ast.FunctionDef) and m is want:
                    return cls.name
    return "-"


def _clip_guards():
    """第二组（r340 加）：**画布纵向裁切不许塌** —— `PreviewArea._draw_rect`。

    为什么单开一组：r293 那个"卡图族"（滚轮放大后四周卡着、缩小到装得下再拉一下就恢复）
    的根**不在重绘时序**，就在这个函数：它以前**只裁横、纵向一行没裁** →
    放大时 `_fit_rect` 给的 `dy` 是负的、`dh` 比区高还大，图片上半截画到工具条那一行上
    （09-23 截图里"半个人偶头"就是它），下半截画到下面几行。r293~r295 为此撤掉过
    "开框后补绘两次"的补丁、r284 还加过尺寸看门狗 —— **全是在治症状**。
    现在根因已修（纵向夹到 `[0, ah]`），就得钉住它不许再塌回去。

    断言写法上有个坑要避开：`ast.unparse` **丢注释但保留 docstring**，所以直接在
    源码里 `in` 搜关键字会被注释/文档骗（`test_task_ledger.py` 那边栽了两次，见那个文件
    文件头）。这里一律拿 `ast.unparse(节点)` 比，并且**只看 AST 节点**（赋值语句、调用实参），
    不做全文搜索。
    """
    bad = []
    path = os.path.join(ROOT, "preview.py")
    tree = ast.parse(io.open(path, encoding="utf-8").read(), filename=path)
    dr = next((nd for nm, nd in _funcs(tree) if nm == "_draw_rect"), None)
    if dr is None:
        return ["preview.py 里没有 `_draw_rect`（改名了？这组守卫就废了）"]

    def _assign_src(name):
        nd = next((n for n in ast.walk(dr)
                   if isinstance(n, ast.Assign)
                   and any(getattr(t, "id", "") == name for t in n.targets)), None)
        return ast.unparse(nd.value) if nd is not None else ""

    # ① 得先拿到本区尺寸，否则没有"上界"可夹
    txt = ast.unparse(dr)
    for fn in ("GetWidth", "GetHeight"):
        if fn not in txt:
            bad.append("_draw_rect 没调 %s —— 没有本区尺寸，纵向那条界无处可夹" % fn)
    # ② 纵向两条边都要夹到 [0, ah]。不夹 `0` 或不夹 `ah` 就是 r293 复现。
    vy1, vy2 = _assign_src("vy1"), _assign_src("vy2")
    if "0" not in vy1:
        bad.append("vy1 必须夹下界 0（现在是 %r）—— dy 为负时图片会画到区上方" % vy1)
    if "ah" not in vy2:
        bad.append("vy2 必须夹上界 ah（现在是 %r）—— **不夹就是 r293 复现**："
                   "放大时 dh 比区高还大，图片下半截糊到下面几行，"
                   "溢出像素只能等邻区重绘才盖掉" % vy2)
    # ③ 退化时必须早退，不能拿反向矩形去画（`_clip`/`_hclip` 反向矩形行为未定义）
    if "vy2 - vy1 < 1" not in txt:
        bad.append("空矩形（`vy2 - vy1 < 1`）必须早退 —— 反向矩形的绘制行为未定义")
    # ④ **最要紧的一条**：DrawBitmap 的目标宽高必须用**裁切后**的差，不能用未裁切的 dh/dw。
    db = next((n for n in ast.walk(dr)
               if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "DrawBitmap"), None)
    if db is None:
        bad.append("_draw_rect 里没有 DrawBitmap 调用（绘制路被拆了？）")
    else:
        args = [ast.unparse(a) for a in db.args]
        if not any("vy2 - vy1" in a for a in args):
            bad.append("DrawBitmap 的目标高必须用裁切后的 `vy2 - vy1`，现在是 %r" % (args,))
        if not any("vx2 - vx1" in a for a in args):
            bad.append("DrawBitmap 的目标宽必须用裁切后的 `vx2 - vx1`，现在是 %r" % (args,))
        for a in args:
            if a.strip() in ("dh", "dw"):
                bad.append("DrawBitmap 目标矩形不许直接用未裁切的 `%s`（arg=%r）—— "
                           "那正是 r293「图片画到区外、四周卡着」的根" % (a, args))
    return bad


def main():
    bad, checked = [], 0
    # r341：drawers 是**跨全部 SOURCES 的并集**——委托目标可以住在别的模块
    # （`_rect`/`_dot` 已搬进 uiutil.py），按文件各自建 drawers 会把跨文件委托误判成没画。
    parsed = []
    for fn in SOURCES:
        path = os.path.join(ROOT, fn)
        tree = ast.parse(io.open(path, encoding="utf-8").read(), filename=path)
        parsed.append((fn, tree, _funcs(tree)))
    drawers = set()
    for _, _, funcs in parsed:
        drawers |= _direct_drawers(funcs)
    # r344 收官（第二轮审查 M3b 坐实的盲点）：`checked==0` 元守卫只防"全灭"，防不住
    # "某个文件里的 DrawMsg 被**整个删掉**"——方法级删除后 AST 里根本没这个节点，
    # 一个都数不着、测试照样绿。按文件钉死现役数量：整删/搬走 DrawMsg 当场报红点名文件；
    # 以后新增自绘区，同步把这里的数改对（改错这里 = 守卫误报，一样会被发现）。
    EXPECTED = {"ai_imggen.pyp": 0, "preview.py": 2, "uiutil.py": 0,
                "dialogs.py": 0, "areas_simple.py": 8, "hist_area.py": 1}
    per_file = dict((fn, 0) for fn in SOURCES)
    for fn, tree, funcs in parsed:
        for nm, node in funcs:
            if nm != "DrawMsg":
                continue
            checked += 1
            per_file[fn] += 1
            calls = _calls_in(node.body)
            direct = any(_is_draw_call(c) for c in calls)
            # 一层委托：调用了"自己会画"的辅助函数（模块函数或本区方法都认）
            delegated = set()
            for c in calls:
                f = c.func
                key = f.attr if isinstance(f, ast.Attribute) else (
                    f.id if isinstance(f, ast.Name) else None)
                if key and key in drawers:
                    delegated.add(key)
            if not direct and not delegated:
                bad.append("%s:%d  %s.DrawMsg  体内 %d 个调用、0 个绘制"
                           % (fn, node.lineno, _owner_of(tree, node), len(calls)))
    print("DrawMsg 定义共 %d 个" % checked)
    if not checked:
        print("一个 DrawMsg 都没找到 —— 守卫本身失效了，别当通过")
        return 1
    for fn in SOURCES:
        if per_file[fn] != EXPECTED[fn]:
            bad.append("%s 的 DrawMsg 数量是 %d、钉的是 %d —— 有 DrawMsg 被整个删掉/搬走，"
                       "或新增自绘区忘了同步本测试的 EXPECTED 表" % (fn, per_file[fn], EXPECTED[fn]))
    clip_bad = _clip_guards()
    if clip_bad:
        print("纵向裁切守卫报 %d 条：" % len(clip_bad))
        for b in clip_bad:
            print("   ", b)
        return 1
    print("纵向裁切守卫 OK（_draw_rect 夹到 [0,ah]、空矩形早退、DrawBitmap 用裁切后的差）")
    if bad:
        print("以下 DrawMsg 里没有任何绘制调用（多半是被编辑吞了行、注释掉、或塞进了 if 0:）：")
        for b in bad:
            print("   ", b)
        return 1
    print("OK 每个 DrawMsg 都含真绘制调用（注释掉/删掉/if 0 都算不画）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
