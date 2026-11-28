# -*- coding: utf-8 -*-
"""`api.generate_async` 的离线状态机测试：假 `_req` 走一遍 提交→轮询→成功 /
降级同步 / 取消 / 404 宽限 / 连续错上限 / 无 task_id / 超时。
不连网、不需要 C4D。跑法：`python tests/test_async.py`（全绿打印 ALL DONE，任何断言失败即非零退出）。"""
import os
import sys
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
try:    # Windows 控制台默认 GBK，print 中文会直接崩，先把 stdout 拉成 utf-8
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import api  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
# r318：`download_bytes` 多收了 `log`（重试要能进日志），假函数跟着收下就行
api.download_bytes = lambda u, t=120, log=None: PNG

SUBMIT_ID = {"data": "task-abc-123"}
RUNNING = {"data": {"status": "IN_PROGRESS"}}
SUCCESS = {"data": {"status": "SUCCESS",
                     "data": [{"url": "http://img/a.png", "b64_json": ""}]}}
FAILED = {"data": {"status": "FAILURE", "fail_reason": "上游 503 渠道无返回"}}
SYNC_SHAPED = {"data": [{"url": "http://img/a.png", "b64_json": ""}]}

calls = []


def fake_req(script):
    """script：每次 `_req` 该回的东西（列表耗尽后重复最后一项；异常项直接抛）。"""
    n = [0]

    def _f(url, key, payload=None, timeout=15, retries=4, log=None):
        # r318：真 `_req` 多了 `retries`（轮询单轮不重试）与 `log`（重试要可见），假函数跟着收。
        calls.append((url, payload, timeout))
        item = script[min(n[0], len(script) - 1)]
        n[0] += 1
        if isinstance(item, Exception):
            raise item
        return item
    return _f


def run(script, stop_after=None, submit="async"):
    """返回 (blobs 或 None, ApiError 消息 或 None)。"""
    del calls[:]
    hit = [0]

    def stop():
        hit[0] += 1
        return stop_after is not None and hit[0] > stop_after

    api._req = fake_req(script)
    try:
        return api.generate_async("http://x", "k", "m", "p", None, None,
                                  stop=stop, poll_sec=0, submit=submit), None
    except api.ApiError as e:
        return None, e.msg


print("--- 1 正常异步：提交 + 2 轮 IN_PROGRESS + SUCCESS ---")
out, err = run([SUBMIT_ID, RUNNING, RUNNING, SUCCESS])
assert out and len(out) == 1 and not err, err
assert calls[0][0].endswith("/v1/images/generations?async=true"), calls[0][0]
assert "/v1/images/tasks/task-abc-123" in calls[1][0], calls[1][0]
assert calls[1][2] == 60, "异步轮询每次是独立小请求，超时仍该用 60 秒（别跟着同步通道一起放大）"
print("  OK 提交 1 + 轮询 3，请求数=%d" % len(calls))

print("--- 2 兼容 data 是对象带 task_id / id ---")
for shape in ([{"data": {"task_id": "t9"}}, SUCCESS], [{"data": {"id": "t9"}}, SUCCESS],
              [{"task_id": "t9"}, SUCCESS]):
    out, err = run(shape)
    assert out and not err, err
print("  OK 三种 task_id 形态都能认出")

print("--- 3 FAILURE 抛站点给的 fail_reason ---")
out, err = run([SUBMIT_ID, RUNNING, FAILED])
assert out is None and "上游 503" in err, err
print("  OK -> %s" % err)

print("--- 4 站点忽略 async、提交就回图片数组：降级按同步解析 ---")
out, err = run([SYNC_SHAPED])
assert out and len(calls) == 1 and not err, err
print("  OK 一次请求就出图，没轮询")

print("--- 5 取消：stop() 从第 2 轮起返回 True ---")
out, err = run([SUBMIT_ID, RUNNING, RUNNING, SUCCESS], stop_after=1)
assert out is None and "已取消" in err, err
print("  OK -> %s" % err)

print("--- 6 404 宽限几轮（任务未入库），不算进连续错误额度 ---")
he = urllib.error.HTTPError("http://x", 404, "nf", {}, None)
out, err = run([SUBMIT_ID] + [he] * api.ASYNC_404_GRACE + [SUCCESS])
assert out and not err, err
print("  OK 连吃 %d 个 404 后仍拿到图" % api.ASYNC_404_GRACE)

print("--- 7 404 超过宽限期就该报（话术要说任务查不到，不是地址错）---")
out, err = run([SUBMIT_ID] + [he] * (api.ASYNC_404_GRACE + 6))
assert out is None and "查不到这个任务" in err, err
print("  OK -> %s" % err)

print("--- 8 网络错：单次静默跳过，连续到 ASYNC_ERR_LIMIT 才抛 ---")
ue = urllib.error.URLError("boom")
out, err = run([SUBMIT_ID] + [ue] * (api.ASYNC_ERR_LIMIT - 1) + [SUCCESS])
assert out and not err, err
out, err = run([SUBMIT_ID, ue, SUCCESS])
assert out and not err, err       # 单次错只跳过那一轮，下一轮成功就把计数归零
out, err = run([SUBMIT_ID] + [ue] * 9)
assert out is None and err, err
print("  OK 4 次错能扛、5 次抛 -> %s" % err)

print("--- 9 提交没给 task_id ---")
out, err = run([{"data": None}])
assert out is None and "task_id" in err, err
print("  OK -> %s" % err)

print("--- 10 超时兜底（max_wait 传 0 触发），话术不许是失败 ---")
api._req = fake_req([SUBMIT_ID, RUNNING])
try:
    api.generate_async("http://x", "k", "m", "p", None, None, poll_sec=0, max_wait=0)
    assert False, "没抛超时"
except api.ApiError as e:
    assert "后台跑" in e.msg, e.msg
    print("  OK -> %s" % e.msg)

print("--- 11 请求体与同步完全一致、且不带 n ---")
seen = {}
api._req = (lambda u, k, payload=None, timeout=15, retries=4, log=None:
            seen.update(p=payload) or SYNC_SHAPED)   # r318：签名跟着真 `_req` 走
api.generate_async("http://x", "k", "m", "p", "1024x1024", ["data:image/png;base64,x"],
                   aspect_ratio="1:1", resolution="2K")
body = seen["p"]
assert "n" not in body, body
assert body["image"] == ["data:image/png;base64,x"]
same = api._gen_payload("m", "p", "1024x1024", 1, ["data:image/png;base64,x"],
                        "1:1", "2K", None)
assert body == same, "异步 body 与同步 _gen_payload 不一致"
assert api._gen_payload("m", "p", None, 3).get("n") == 3, "同步 count>1 才写 n"
print("  OK body=%s" % sorted(body))

print("--- 12 同步通道（submit='sync'）：URL 不带 async、一次请求出图 ---")
SYNC_RESP = {"data": [{"url": "http://img/a.png", "b64_json": ""}]}
out, err = run([SYNC_RESP], submit="sync")
assert out and len(out) == 1 and not err, err
assert calls[0][0].endswith("/v1/images/generations"), calls[0][0]
assert len(calls) == 1, "同步通道不该轮询"
# r262：同步这一条 POST 要挂到图出完才回，超时必须比异步的 60 秒大得多，
# 否则站点在出图、我们先到点 = 钱扣了图拿不到（参照项目给同一端点 8 分钟）。
assert calls[0][2] >= api.SYNC_TIMEOUT, (calls[0][2], api.SYNC_TIMEOUT)
print("  OK POST=%s 超时=%ds" % (calls[0][0], calls[0][2]))

print("--- 13 同步通道 + 提交前已按停止 -> 一个请求都不发（不扣费）---")
out, err = run([SYNC_RESP], stop_after=0, submit="sync")
assert out is None and "不会扣费" in err, err
assert not calls, calls
print("  OK -> %s" % err)

print("--- 14 SUCCESS 但产物为空：宽限重查拿到图（渠道先置状态后写产物）---")
EMPTY_SUCCESS = {"data": {"status": "SUCCESS", "data": []}}
out, err = run([SUBMIT_ID, EMPTY_SUCCESS, EMPTY_SUCCESS, SUCCESS])
assert out and len(out) == 1 and not err, err
print("  OK 空 %d 次后拿到图，请求数=%d" % (api.ASYNC_EMPTY_GRACE, len(calls)))

print("--- 15 宽限用尽仍为空：抛错要把响应片段带上（否则没法判断是字段名不对还是真没出图）---")
out, err = run([SUBMIT_ID, EMPTY_SUCCESS])
assert out is None and "宽限重查 %d 次仍为空" % api.ASYNC_EMPTY_GRACE in err, err
assert "SUCCESS" in err, err
print("  OK -> %s" % err)

print("--- 16 产物字段多路径：data.data / data / output / 多套一层 ---")
assert api._product_items({"data": "task-id-str"}) == []          # 字符串是 task_id，不是产物
assert api._product_items({"data": [{"url": "u"}]}) == [{"url": "u"}]
assert api._product_items({"output": [{"url": "u"}]}) == [{"url": "u"}]
assert api._product_items({"data": {"status": "SUCCESS", "data": [{"url": "u"}]}}) == [{"url": "u"}]
out, err = run([SUBMIT_ID, {"data": {"status": "SUCCESS", "output": SYNC_RESP["data"]}}])
assert out and not err, err
print("  OK 产物在 output 字段也能出图")

print("--- 17 站点回的 cost 必须**当场**交出去（r332「这条花了多少钱」唯一的数据源）---")
COST_OK = {"data": {"status": "SUCCESS", "cost": 0.1,
                    "data": [{"url": "http://img/a.png", "b64_json": ""}]}}


def _boom(u, t=120, log=None):
    raise RuntimeError("取图炸了")


def run_cost(script, dl=None, submit="async"):
    """跑一遍 generate_async，只关心 cost_out 收到了什么（出图成不成都无所谓）。"""
    del calls[:]
    api._req = fake_req(script)
    old_dl = api.download_bytes
    if dl is not None:
        api.download_bytes = dl
    box = []
    try:
        api.generate_async("http://x", "k", "m", "p", None, None,
                           poll_sec=0, submit=submit, cost_out=box)
    except Exception:
        pass
    finally:
        api.download_bytes = old_dl
    return box


assert run_cost([SUBMIT_ID, RUNNING, COST_OK]) == [0.1], "正常异步要接到 cost"
assert run_cost([SUBMIT_ID, SUCCESS]) == [], "站点没回 cost 就是空列表，不许造个 0 出来"
assert run_cost([SUBMIT_ID, FAILED]) == [], "FAILURE 这一路没有花费可记"
assert run_cost([SUBMIT_ID, COST_OK], dl=_boom) == [0.1], \
    "钱在 SUCCESS 那一刻已经扣定了：后面取图抛异常，cost 也必须已经交出去"
print("  OK 接到 0.1 / 没回是空不是 0 / 失败不记 / 取图炸了也留得住")

print("--- 18 refetch_task：只问一次任务号、绝不重新提交（r337 开面板自动重取） ---")
# 这一组是补 r327 欠的账：`docs/integrations.md` 明写「`api.refetch_task` 自 r327 起既没有
# 调用方、也没有测试覆盖……复用时**先给它补一组测试**再接 UI」。r337 接了后台自动重取，
# 所以三条硬规矩逐条钉死：① 只 GET（POST generations = 重新提交 = 再扣一笔钱）；
# ② 站点还没出图那句不许写成"失败"；③ SUCCESS 才回字节，顺带把钱交出来。
def run_refetch(script, tid="t-1"):
    """返回 (blobs 或 None, ApiError 消息或 None, cost_out 收到的)。"""
    del calls[:]
    api._req = fake_req(script)
    box = []
    try:
        return api.refetch_task("http://x", "k", tid, cost_out=box), None, box
    except api.ApiError as e:
        return None, e.msg, box


out, err, box = run_refetch([COST_OK])
assert out and len(out) == 1 and not err, err
assert len(calls) == 1, "重取一条任务号就该是**一个**请求，别偷偷轮询：%s" % (calls,)
assert calls[0][0].endswith("/v1/images/tasks/t-1"), calls[0][0]
assert "generations" not in calls[0][0], "绝不许 POST 提交端点 —— 那是再扣一笔钱"
assert box == [0.1], "同一次 GET 里的 data.cost 要顺手接住，捞回来的那条也得有花费"
out, err, box = run_refetch([RUNNING])
assert out is None and "还没有产物" in err and "稍后再取" in err, err
assert box == [], "站点还没出图不许记花费"
out, err, box = run_refetch([FAILED])
assert out is None and "上游 503" in err, err
assert box == [], "FAILURE 这一路没有花费可记"
print("  OK 只 GET 一次不重提交 / 没产物那句不是失败 / cost 一起交出来")

print("ALL DONE")
