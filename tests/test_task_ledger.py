# -*- coding: utf-8 -*-
"""任务号台账的**时序契约**与**并发**守卫（r339 新增）。

来历：2026-10-02 那次对抗性审查查出 P0-1 / P0-2 两条，都是"钱已经扣了、凭据却没了"：

  **P0-1** `api.generate_async` 把 task_id 塞进 `tid_out` 列表，而唯一的消费者
  `_work_gen._note_tid()` 挂在**函数返回/抛异常之后**才去读它。于是：
    · 超时抛异常 → except 分支调到 `_note_tid()` → 存上了 ✓
    · C4D 在轮询途中被强杀/崩溃 → **except 根本不会执行** → 一次都没存 ✗
  而"崩了"恰恰是钱已经扣了最常见的那一半。r326 声称修掉的 S4 只修了一半。
  `docs/integrations.md` 当时写的是"`_job` **立刻** `record_task`"——文档描述的是
  一个**代码里不存在**的时序。这种漂移能跨 8 个版本没人发现，是因为**没有任何一条
  断言在看这件事**。

  **P0-2** `record_task` 是无锁的 read-modify-write（一次出 N 张 = N 个 `_job` 线程），
  且 `_atomic_write_json` 的临时名只带 pid —— 同进程同名 → 两个句柄交错写同一文件
  → `os.replace` 把半截内容换上去 → `load_tasks` 的 `except: return {}` 静默吞掉
  → **整单任务号蒸发，零日志**。

所以这个文件的每一组断言都必须是**能在修之前报红**的那种，而不是"跑通就算过"。
第 3 组是本文件的核心：用 `KeyboardInterrupt`（`BaseException`，`except Exception`
**接不住**）模拟"进程被硬中断"，断言那时 `tasks.json` 里已经有号。
不这么模拟就测不出来：普通异常会走 except 分支，把 P0-1 的洞正好填上。

跑法：`python tests/test_task_ledger.py`（全绿打印 ALL DONE，失败非零退出）。不连网、不需要 C4D。

──────────────── 写这类守卫的四条教训（都是本文件自己踩出来的）────────────────
① **守卫必须做 mutation 验证**：把修复改回去，它要报红。全绿可能只是探针坏了。
   本文件第一版有 3 条守卫是假的（改掉修复仍然全绿），逐条查出来的原因在下面。
② **探针自己也会假绿**：mutation 脚本用 `io.open(p,"w").write(...)` 而没有
   `with`/`flush`/`fsync` —— Windows 上文件对象没析构前内容还在用户态缓冲里，
   测试进程读源文件拿到的是**没被改过的旧内容**，于是"mutation 后仍全绿"。
   看起来像守卫无效，其实是探针坏了。**这个坑最坏的地方是你会因此去改守卫**，
   把本来正确的守卫改坏。
③ **别用文本搜索找代码**：注释里提到一个名字 ≠ 代码里有它。本文件两次栽在这：
   - `load_tasks` 那条查 `"_tasks_lock" not in 函数源码` —— 而它自己的注释写着
     "故意不进 `_tasks_lock`"，守卫把自己人当成违规；
   - `_note_tid` 幂等那条查 `"== _t" in 函数源码` —— 而它自己的 **docstring** 里就写着
     ``幂等（`tasks[k] == _t` 就直接回）``，把整行判断删掉照样命中。
   两处都改成走 AST（`ast.Call` / `ast.Compare` / `ast.Subscript`）才真的有效。
   这与 `test_drawmsg_paint` 那个"基于名字的近似匹配会静默失效"是同一族错误。
④ **mutation 的定位文本要精确**：写 `old="on_task=_note_tid"` 会先命中**上面注释里**
   同一串字面量；写 `old="self._show_entry(self.history[self.hist_sel], 0)"`
   会先命中 3600 行 `_delete_selected` 里的**原有**同名调用。两次都导致"mutation 打了空气、
   守卫其实没被测到"。要带上代码独有的邻接文本（缩进、右括号、上一行）。
"""
import ast
import io
import os
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:    # Windows 控制台默认 GBK，print 中文会直接崩
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import api  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
_fails = []


def check(ok, why):
    if ok:
        print("  OK  %s" % why)
    else:
        _fails.append(why)
        print("  FAIL %s" % why)


_TMPROOT = os.path.join(tempfile.gettempdir(), "ai_imggen_task_ledger")
shutil.rmtree(_TMPROOT, ignore_errors=True)
os.makedirs(_TMPROOT, exist_ok=True)


def tmproot(name):
    """临时数据目录。放**系统 temp**，不在插件目录里落垃圾（跑一次测试不该改动插件目录）。"""
    d = os.path.join(_TMPROOT, name)
    os.makedirs(os.path.join(d, "history"), exist_ok=True)
    return d


SUBMIT_ID = {"data": "task-P0-1"}
RUNNING = {"data": {"status": "IN_PROGRESS"}}
SUCCESS = {"data": {"status": "SUCCESS",
                    "data": [{"url": "http://img/a.png", "b64_json": ""}]}}


# ────────────────────────────────────────────────────────────────────────
print("--- 1 on_task 必须在**轮询之前**就被调用（时序，不是有没有） ---")
# 判据是**调用顺序**：`on_task` 那一刻才允许落盘，这件事发生在第一次查任务状态**之前**。
# 反向用例：把 `on_task(...)` 挪到 `while True:` 之后（或者干脆改回"事后读列表"）→ 这里报红。
_order = []
_saved_req = api._req
_saved_dl = api.download_bytes


def _mk_req(script, tag=None):
    """假 `_req`。`script` 耗尽后**重复最后一项** —— 所以要模拟"中途硬中断"时，
    那个必须抛出来的东西得放在**中间**一项，不能指望它被取到。
    ⚠ 提交与轮询必须分开记：第一条 `_req` 是**提交**（`?async=true`），
    把它当轮询会让顺序断言整个反过来（第一版就栽在这里）。"""
    st = {"n": 0}

    def _f(url, key, payload=None, timeout=15, retries=4, log=None):
        _order.append(tag or ("submit" if "async=true" in url else "poll"))
        item = script[min(st["n"], len(script) - 1)]
        st["n"] += 1
        if isinstance(item, BaseException):
            raise item
        return item
    return _f


api.download_bytes = lambda u, t=120, log=None: PNG
try:
    api._req = _mk_req([SUBMIT_ID, RUNNING, RUNNING, SUCCESS])
    _box = []
    _out = api.generate_async("http://x", "k", "m", "p", None, None,
                              poll_sec=0, tid_out=_box,
                              on_task=lambda t: _order.append("on_task"))
finally:
    api._req = _saved_req

check(_out and len(_out) == 1, "假站点回一张图，该成功：%r" % (_out,))
check("on_task" in _order, "on_task 一次都没被调（等于没接）")
check("submit" in _order, "提交请求没发出去（结构变了？）")
if "on_task" in _order and "submit" in _order and "poll" in _order:
    check(_order.index("on_task") < _order.index("poll"),
          "on_task 必须排在**提交之后、第一次轮询之前**（提交成功那一刻就落盘），"
          "实际顺序=%s" % (_order,))
check(_box == ["task-P0-1"], "tid_out 兜底仍在（向后兼容 + on_task 抛异常时靠它）：%r" % (_box,))

print("--- 2 on_task 自己抛异常不许把这次生成带崩 ---")
api._req = _mk_req([SUBMIT_ID, RUNNING, SUCCESS])
try:
    def _boom(tid):
        raise RuntimeError("落盘失败就当抛给它看")

    _out2 = api.generate_async("http://x", "k", "m", "p", None, None,
                               poll_sec=0, on_task=_boom)
finally:
    api._req = _saved_req
check(_out2 and len(_out2) == 1,
      "回调抛异常后生成**仍要成功**（它只是附加信息，坏了不许连图一起丢）：%r" % (_out2,))

# ────────────────────────────────────────────────────────────────────────
# 本文件的核心。上面两组旧代码也能过（只要 on_task 存在），这一组不行。
print("--- 3 崩溃模拟：轮询途中进程被硬中断，号**必须已经落盘**（P0-1 正解） ---")
# 用 `KeyboardInterrupt` 模拟"C4D 被强杀"：它是 BaseException，
# `generate_async` 里的 `except Exception` 与 `_job` 的 `except Exception` **都接不住**，
# 所以旧代码下 `tasks[k]` 永远不会被赋值、`record_task` 永远不会被调 —— 这一组会报红。
# 这正是 P0-1 的实际形状：钱扣了、号在手、进程没了。
_d = tmproot("crash")
_pid = "1700-1"
_hits = []


def _on_task_crash(tid):
    _hits.append(tid)
    # 站在调用方的角度，这就是"当场写进 tasks.json"那一步
    api.record_task(_d, _pid, tid)


api._req = _mk_req([SUBMIT_ID, KeyboardInterrupt("模拟进程被强杀")])
_crashed = False
try:
    api.generate_async("http://x", "k", "m", "p", None, None, poll_sec=0,
                       on_task=_on_task_crash)
except KeyboardInterrupt:
    _crashed = True
finally:
    api._req = _saved_req

check(_crashed, "假站点在轮询时抛出 KeyboardInterrupt（模拟进程被硬中断）")
check(_hits == ["task-P0-1"], "on_task 在中断之前就该跑过：%r" % (_hits,))
_led = api.load_tasks(_d)
check(_led == {_pid: ["task-P0-1"]},
      "**中断之后** tasks.json 里必须已经有号 —— 这就是「崩溃了也不丢凭据」：%r" % (_led,))
# 反向用例说明：若把落盘挪回 except 分支，这里就是 {} —— 也就是 r326 那版的真实行为。
check(_led != {}, "空表 = 号只在内存里飘着 = 钱扣了找不回（P0-1 未修）")

# ────────────────────────────────────────────────────────────────────────
print("--- 4 并发 record_task：N 个 _job 线程各写各的，一个号都不许丢（P0-2） ---")
# 这条**只能**用真线程测。旧代码（无锁 + 临时名只带 pid）在这个用例下会丢号或写出半截 JSON。
_dc = tmproot("concurrent")
NT, EACH = 8, 12
errs = []


def _hammer(idx):
    for j in range(EACH):
        try:
            if not api.record_task(_dc, "1700-2", "tid-%d-%d" % (idx, j)):
                errs.append("record_task 返回 False (%d,%d)" % (idx, j))
        except Exception as e:
            errs.append("record_task 抛 %s: %s" % (type(e).__name__, e))


ths = [threading.Thread(target=_hammer, args=(i,)) for i in range(NT)]
for t in ths:
    t.start()
for t in ths:
    t.join()

check(not errs, "N 个线程写同一个 tasks.json 都不许抛/返回 False：%s" % (errs[:4],))
_led2 = api.load_tasks(_dc)
_got = _led2.get("1700-2") or []
check(len(_got) == NT * EACH,
      "%d 个号一个都不许丢，实际落盘 %d 个（read-modify-write 丢更新 = 又一次 P0-2）"
      % (NT * EACH, len(_got)))
check(len(set(_got)) == len(_got), "不许有重复的号")
check(isinstance(_led2, dict) and _led2, "文件必须还是一份能解析的整表（不是半截 JSON）")
# 半截 JSON 会被 load_tasks 的 except 静默变成 {} —— 那正是"号全蒸发且零日志"的现场
raw = io.open(api.tasks_path(_dc), "r", encoding="utf-8").read()
check(raw.strip().startswith("{") and raw.strip().endswith("}"),
      "盘上必须是完整 JSON（半截会被 load_tasks 静默吞掉 → 整单蒸发无日志）")
# 结算时撤掉这一单，同样不许把别的单带走
check(api.drop_task(_dc, "1700-2"), "drop_task 要成功")
check(api.load_tasks(_dc) == {}, "撤掉这一单后表应为空")

print("--- 5 临时文件名必须带线程 id（同名临时文件 = 半截 JSON 的源头） ---")
_src_api = io.open(os.path.join(ROOT, "api.py"), encoding="utf-8").read()
_api_tree = ast.parse(_src_api)
check("threading.get_ident()" in _src_api,
      "`_atomic_write_json` 的临时名要带线程 id（只带 pid 时同进程同名 → 半截 JSON）")
check("import threading" in _src_api, "api.py 要 import threading")
check("_tasks_lock(" in _src_api, "record_task/drop_task 必须走那把按文件粒度的锁")
# 锁不能是全局一把：不同数据目录互不相干时不该互相等
check("_TASKS_LOCKS" in _src_api and "_TASKS_LOCKS_GUARD" in _src_api,
      "锁要按 tasks.json 路径分桶（不是一把全局大锁）")
# load_tasks 故意不持锁（`Lock` 不可重入，写方已持锁时再拿一次就是自死锁）——
# 这条钉住那个决定。**必须看 AST 而不是文本**：docstring 里就写着"故意不进 `_tasks_lock`"，
# 用 `in` 去搜函数源码会把自己人当成违规（第一版就栽在这里）。
_loadfn = next((n for n in _api_tree.body
                if isinstance(n, ast.FunctionDef) and n.name == "load_tasks"), None)
check(_loadfn is not None, "api.py 里没有 load_tasks（改名了？守卫就废了）")
if _loadfn is not None:
    _lt_calls = [n.func.id for n in ast.walk(_loadfn)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    check("_tasks_lock" not in _lt_calls,
          "load_tasks 是只读、故意不进锁（写方已持锁，再拿一次就是自死锁）：%r" % (_lt_calls,))

# ────────────────────────────────────────────────────────────────────────
# 下面三条是**接线守卫**：那段代码离线跑不了（GeDialog 起不来），只能断言"线接对了"。
# 缺的就是这一类 —— P0-1 跨 8 个版本没人发现，正是因为没有任何断言在看时序。
print("--- 6 接线守卫：_work_gen._job 真的把 on_task 接上了 ---")
_src_pyp = io.open(os.path.join(ROOT, "ai_imggen.pyp"), encoding="utf-8").read()
_tree = ast.parse(_src_pyp)


def _find_func(tree, cls_name, fn_name):
    for c in ast.walk(tree):
        if isinstance(c, ast.ClassDef) and c.name == cls_name:
            for m in c.body:
                if isinstance(m, ast.FunctionDef) and m.name == fn_name:
                    return m
    return None


_wg = _find_func(_tree, "MainDialog", "_work_gen")
check(_wg is not None, "没找到 MainDialog._work_gen（改名了？守卫就废了）")
_job = next((n for n in ast.walk(_wg)
             if isinstance(n, ast.FunctionDef) and n.name == "_job"), None) \
    if _wg is not None else None
check(_job is not None, "_work_gen 里没有嵌套函数 `_job`（改名了？守卫就废了）")

if _job is not None:
    _ga = next((n for n in ast.walk(_job)
                if isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "generate_async"), None)
    check(_ga is not None, "_job 里没有调 api.generate_async —— 出图路被拆了？")
    if _ga is not None:
        _kw = [k.arg for k in _ga.keywords]
        check("on_task" in _kw,
              "**P0-1 就在这里**：generate_async 没传 on_task = 任务号永远只在返回后才落盘，"
              "崩溃路径上一次都存不上。keywords=%r" % (_kw,))
        check("tid_out" in _kw, "tid_out 那个列表要留着当兜底（on_task 抛异常时靠它）")
    # `_note_tid` 必须真的写盘，不能只是个空壳。
    # ⚠ 这三条一律走 **AST**，不用 `"record_task" in _nt_txt` 那种文本搜索：
    #   **第一版就是这么写的，而 `_note_tid` 的 docstring 里恰好写着
    #   `幂等（`tasks[k] == _t` 就直接回）`—— 于是把幂等判断整行删掉，文本搜索照样命中
    #   docstring 里的字面量，mutation 验出来是"绿"。**
    #   同一个错误我在 `load_tasks` 那条已经犯过一次（注释里写着"故意不进 `_tasks_lock`"，
    #   结果守卫把自己人当成违规），教训记在文件头：注释里提到一个名字，不等于代码里有它。
    _nt = next((n for n in ast.walk(_job)
                if isinstance(n, ast.FunctionDef) and n.name == "_note_tid"), None)
    check(_nt is not None, "_job 里没有 `_note_tid`")
    if _nt is not None:
        _nt_calls = [(n.func.attr if isinstance(n.func, ast.Attribute)
                      else getattr(n.func, "id", ""))
                     for n in ast.walk(_nt) if isinstance(n, ast.Call)]
        check("record_task" in _nt_calls,
              "_note_tid 里必须调 api.record_task（否则 on_task 收到号也落不了盘）：%r"
              % (_nt_calls,))
        _nt_sub = [n for n in ast.walk(_nt)
                   if isinstance(n, ast.Subscript)
                   and isinstance(n.value, ast.Name) and n.value.id == "tasks"]
        check(bool(_nt_sub),
              "_note_tid 必须把号写进 tasks[k]（回填时靠它进历史记录，`_base_entry` 从那儿取）")
        # 幂等：成功/失败两条出口还会各空参调一次，不幂等就重复写盘 —— 也就是白踩 r339 那个
        # 并发窗口。判据 = 体内有 `==` 比较节点（文本搜索会被 docstring 骗，见上）。
        _nt_eq = [n for n in ast.walk(_nt)
                  if isinstance(n, ast.Compare)
                  and any(isinstance(o, ast.Eq) for o in n.ops)]
        check(bool(_nt_eq),
              "_note_tid 要幂等（`if not _t or tasks[k] == _t: return`）"
              "——它会被调不止一次，每次都写盘就是白白地踩 r339 那个并发窗口")
    # 注释不许再声称那个不存在的时序
    _job_txt = ast.unparse(_job)
    check("on_task=_note_tid" in _job_txt.replace(" ", ""),
          "on_task 要接成 `_note_tid` 本身（不是包一层 lambda）")

print("--- 7 接线守卫：generate_async 里 on_task 的调用点在轮询循环之前 ---")
_ga_fn = next((n for n in _api_tree.body
               if isinstance(n, ast.FunctionDef) and n.name == "generate_async"), None)
check(_ga_fn is not None, "api.py 里没有 generate_async（改名了？守卫就废了）")
if _ga_fn is not None:
    _while = next((n for n in ast.walk(_ga_fn)
                   if isinstance(n, ast.While)), None)
    _ot = [n for n in ast.walk(_ga_fn)
           if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
           and n.func.id == "on_task"]
    check(bool(_ot), "generate_async 里没有调 on_task")
    check(_while is not None, "generate_async 里没找到轮询 while（结构大改？守卫要跟着改）")
    if _ot and _while is not None:
        _ot_line = min(n.lineno for n in _ot)
        check(_ot_line < _while.lineno,
              "on_task(...) 必须在 `while` 轮询循环**之前**（第%d行 vs 循环第%d行）"
              % (_ot_line, _while.lineno))
        # 它自己不许把生成带崩
        _par = next((n for n in ast.walk(_ga_fn)
                     if isinstance(n, ast.Try)
                     and any(isinstance(x, ast.Call) and isinstance(x.func, ast.Name)
                             and x.func.id == "on_task"
                             for x in ast.walk(n))), None)
        check(_par is not None, "调 on_task 必须包在 try 里（它抛异常不许影响出图）")

print("--- 8 接线守卫：P0-3 / P1-1 / P1-2 三条不许改回去 ---")
_tm = _find_func(_tree, "MainDialog", "Timer")
check(_tm is not None, "没找到 MainDialog.Timer（改名了？守卫就废了）")
if _tm is not None:
    _tm_txt = ast.unparse(_tm)
    # P0-3：_show_entry 的实参不许是裸 payload（那是已被整表替换掉的孤儿对象）
    _bad_show = [L.strip() for L in _tm_txt.splitlines()
                 if "_show_entry(" in L and "payload" in L
                 and "self.history" not in L]
    check(not _bad_show,
          "_show_entry 不许再喂 `payload`：%r —— 那是 `_load_history_ui()` 整表替换前的"
          "旧对象，`_miss_idx` 按身份找恒返回 None" % (_bad_show,))
    check("_show_entry(self.history[self.hist_sel]" in _tm_txt.replace(" ", " ")
            .replace("self.history[self.hist_sel]", "self.history[self.hist_sel]"),
          "要喂 `self.history[self.hist_sel]`（表里那一条）")
    # P1-1：_bal_late 那一段必须在 pop 之前判 _bal_busy
    _bal = _tm_txt.split("_bal_late")
    check(len(_bal) >= 2, "Timer 里没有 _bal_late 那段（r321 的补拉被删了？）")
    if len(_bal) >= 2:
        _seg = _bal[1]
        _i_busy = _seg.find("_bal_busy")
        _i_pop = _seg.find("pop(0)")
        check(_i_busy >= 0 and _i_pop >= 0 and _i_busy < _i_pop,
              "补拉那段要先判 _bal_busy 再 pop（第%d行 vs 第%d行）—— 否则那一格被吃掉且"
              "**永久丢失**，站点账本滞后的补拉再也不会发生" % (_i_busy, _i_pop))

# P1-2 在 _start_gen 里
_sg = _find_func(_tree, "MainDialog", "_start_gen")
check(_sg is not None, "没找到 MainDialog._start_gen")
if _sg is not None:
    _sg_txt = ast.unparse(_sg)
    _seg2 = _sg_txt.split("except Exception as qe")[1] if "except Exception as qe" in _sg_txt else ""
    check(bool(_seg2), "_start_gen 里找不到白膜确认框的 except 支（结构大改？）")
    if _seg2:
        # ⚠ 要检查**整段 except 块**（`if not _go:` 之前的全部），不能只看前几行：
        # `return` 之后还有好几行 `_alert(...)` 的续行，插在第 7 行的 `_go = True`
        # 会从前 6 行的窗口里溜过去（这版守卫第一版就窄在这里，是 mutation 验出来的）。
        _blk = _seg2.split("if not _go")[0]
        check("_go = True" not in _blk,
              "确认框打不开时**不许**默认 `_go = True`（那是替他扣费）。"
              "判据与 `_purge_missing` 的\"一条没删\"一致：确认不了就不做")
        check("return" in _blk,
              "确认框坏掉那一支必须 `return` 走人，不能顺流落到 `_start_gen` 继续发单")

print("--- 9 接线守卫：r340 其余几条不许改回去 ---")
# 这三条上一轮**被列进 mutation 表却没写守卫**，结果 mutation 报"绿"——探针说它们没被测到。
# 教训：**列进 mutation 表 ≠ 有守卫**。凡是要防"以后被改回去"的接线，都得有一条断言。
_pyp_tree = _tree                      # 第 6 组已 parse 过
_gs2 = _find_func(_pyp_tree, "MainDialog", "_open_settings")
_rp = _find_func(_pyp_tree, "MainDialog", "_record_screen_pos")
_wg2 = _find_func(_pyp_tree, "MainDialog", "_work_gen")
check(_gs2 is not None, "没找到 MainDialog._open_settings（改名了？守卫就废了）")
check(_rp is not None, "没找到 MainDialog._record_screen_pos（改名了？守卫就废了）")
if _gs2 is not None and _rp is not None:
    # F：设置窗算落点前必须**现取一次**。Timer 那边为省 CPU 节流到 1 秒一次
    #（坐标只在拖窗口时才变），读节流值会开在旧位置上。
    check("_record_screen_pos(force=True)" in ast.unparse(_gs2),
          "设置窗算落点前必须 `_record_screen_pos(force=True)` 现取一次 —— "
          "Timer 那边节流到 1 秒一次，读节流值会开在旧位置上")
    # 节流与现取是**两条路**，不许因为加了 force 就把节流删掉（那是每 300ms 一次
    # 无条件跨坐标换算，面板常驻就是每秒 3.3 次）
    _rp_txt = ast.unparse(_rp)
    check("force" in _rp_txt.split(")")[0],
          "_record_screen_pos 要保留 force 参数（节流兜底与现取是两条路）")
    check("_POS_GAP" in _rp_txt or "_pos_gap" in _rp_txt,
          "_record_screen_pos 里要有节流闸（`_POS_GAP` / `_pos_gap`）—— "
          "不许退回每 300ms 一次无条件 Local2Screen")
if _wg2 is not None:
    # D：prompt 全文日志必须走长度上限。全文照旧要落（内置合同界面上看不见，
    # 日志是唯一能核对"这次到底发了什么"的地方），但没上限就是拿唯一的取证通道当草稿纸。
    #
    # ⚠ 判据不能只是 `"PROMPT_LOG_MAX" in unparse(函数)` —— **mutation 验证时这么写假绿了**：
    # 截断分支里那句 `dbg("…上限 %d 字" % api.PROMPT_LOG_MAX)` 也含这个常量，
    # 哪怕把判断本身改成 `if False:`（上限彻底不生效），文本搜索照样命中。
    # 要断的是"**比较节点真的拿它当阈值**"，所以去找 `if` 的 test。
    def _cap_used(fn):
        for n in ast.walk(fn):
            if isinstance(n, ast.If):
                s = ast.unparse(n.test)
                if "api.PROMPT_LOG_MAX" in s and ">" in s:
                    return True
        return False
    check(_cap_used(_wg2),
          "**D**：必须有一个 `if … > api.PROMPT_LOG_MAX:` 的真判断（只看函数里出现过"
          "这个常量不算 —— 截断日志行里也有它，判断被改成 `if False:` 一样会命中）")
check("PROMPT_LOG_MAX" in _src_api and "JPEG_SCAN_MAX" in _src_api,
      "api.py 要同时有 PROMPT_LOG_MAX 与 JPEG_SCAN_MAX 两个上限常量")

api.download_bytes = _saved_dl
shutil.rmtree(_TMPROOT, ignore_errors=True)   # 跑一次测试不该在插件目录或 temp 里留东西

print("")
if _fails:
    print("FAIL %d 条：" % len(_fails))
    for f in _fails:
        print("   ", f)
    sys.exit(1)
print("ALL DONE  任务号台账 9 组断言全过（落盘时序 / 崩溃模拟 / 回调不拖垮生成 / "
      "并发写不丢号 / 临时名与锁 / _job 接线 / generate_async 里 on_task 在轮询之前 / "
      "P0-3·P1-1·P1-2 不许改回去 / r340 的 D·F 接线）")
