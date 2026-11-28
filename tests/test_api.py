# -*- coding: utf-8 -*-
import os
import re
import sys
import json
import time
import base64
import shutil
import threading
import unittest
from unittest import mock
from http.server import HTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import api

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


class Handler(BaseHTTPRequestHandler):
    slow = False
    # 下面四个是"这一轮要模拟什么"的开关，由 `_count_posts` / `_count_gets` / 任务号那组测试设。
    # 挂在类上而不是实例上：`HTTPServer` 每个连接新建一个 Handler 实例，挂实例记不住次数。
    post_hits = 0
    post_code = 200
    get_hits = 0
    get_code = 200
    post_paths = []      # r337：「重取」那条测试要靠它证明**一次 POST 都没发**（POST = 再扣一笔钱）

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        if code in (403, 429, 503):
            return                      # 这些码我们只当"边缘拒绝"，不给 body
        self.wfile.write(b)

    def do_GET(self):
        if self.slow:
            time.sleep(3)
        if self.path.startswith("/retry"):
            # 重试策略取证：只记账 + 回那个码，绝不落到下面的正常分支
            Handler.get_hits += 1
            self._json(Handler.get_code, {})
            return
        if self.path.startswith("/sec/v1/models"):
            if self.headers.get("Authorization") == "Bearer good":
                self._json(200, {"data": [{"id": "mock-a"}]})
            else:
                self._json(401, {"error": "bad key"})
        elif self.path.startswith("/v1/models"):
            self._json(200, {"data": [{"id": "mock-a"}, {"id": "mock-b"}]})
        elif self.path.startswith("/v1/images/tasks/"):
            # 「重取结果」那条路：按任务号给三种站点状态
            tid = self.path.rsplit("/", 1)[-1]
            img = [{"url": "http://127.0.0.1:%d/img.png" % self.server.server_address[1]}]
            if tid == "t-pending":
                self._json(200, {"data": {"status": "IN_PROGRESS"}})
            elif tid == "t-fail":
                self._json(200, {"data": {"status": "FAILURE",
                                          "fail_reason": "敏感内容"}})
            else:
                self._json(200, {"data": {"status": "SUCCESS", "data": img, "cost": 0.1}})
        elif self.path.startswith("/img"):
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(PNG)))
            self.end_headers()
            self.wfile.write(PNG)
        else:
            self._json(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        Handler.post_paths.append(self.path)
        if self.path.startswith("/retry"):
            Handler.post_hits += 1
            self._json(Handler.post_code, {})
            return
        if self.path.startswith("/v1/images/generations"):
            cnt = body.get("n", 1)
            url = "http://127.0.0.1:%d/img.png" % self.server.server_address[1]
            self._json(200, {"data": [{"url": url}] * cnt})
        else:
            self._json(404, {})


def start_server(slow=False):
    h = type("H", (Handler,), {"slow": slow})
    s = HTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = start_server()
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        cls.tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmpdir")
        if not os.path.isdir(cls.tmp):
            os.makedirs(cls.tmp)
        for f in ("history.json", "config.json"):
            p = os.path.join(cls.tmp, f)
            if os.path.isfile(p):
                os.remove(p)
        hdir = os.path.join(cls.tmp, "history")
        if os.path.isfile(os.path.join(hdir, "history.json")):
            os.remove(os.path.join(hdir, "history.json"))

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        # 假图 / history.json / config.json 全是本次跑出来的产物，不清就会一轮轮堆成上百个文件
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_fetch_models_ok(self):
        self.assertEqual(api.fetch_models(self.base, "k"), ["mock-a", "mock-b"])

    def test_fetch_models_401(self):
        with self.assertRaises(api.ApiError) as c:
            api.fetch_models(self.base + "/sec", "wrong")
        self.assertIn("401", c.exception.msg)

    def test_fetch_models_timeout(self):
        slow = start_server(slow=True)
        b = "http://127.0.0.1:%d" % slow.server_address[1]
        try:
            with self.assertRaises(api.ApiError) as c:
                api.fetch_models(b, "k", timeout=0.5)
            self.assertIn("超时", c.exception.msg)
        finally:
            slow.shutdown()

    def test_generate_conn_refused(self):
        # r340：原来这里调的是 `api.generate()`——**生产代码零调用方**（现役全走
        # `generate_async`），它唯一的作用是让这条测试看起来有覆盖。改调现役的
        # `generate_async(submit="sync")`（同一套 `_submit_sync` 解析），测的东西不变。
        with self.assertRaises(api.ApiError) as c:
            api.generate_async("http://127.0.0.1:59999", "k", "m", "p", "1024x1024",
                               submit="sync", timeout=5)
        self.assertIn("连不上", c.exception.msg)

    def test_generate_and_history(self):
        # r340：同上，改走 `generate_async(submit="sync")`。
        # 顺带把判据换成**现役事实**并钉住它：sync 通道**不写 `n`**（comfly 的坑参数），
        # 所以假站点按 `body.get("n", 1)` 只回 1 张。以前这里是 `generate(..., count=2)`
        # 然后断言 2 张 —— 那测的是一条**已删**的入口 + 一个**已证伪**的 `n` 语义。
        blobs = api.generate_async(self.base, "k", "mock-a", "猫", "1024x1024",
                                   submit="sync", sync_timeout=10)
        self.assertEqual(len(blobs), 1, "sync 通道不带 n，假站点就该只回 1 张：%d" % len(blobs))
        paths = [api.save_image_bytes(self.tmp, b, "t%d" % i)
                 for i, b in enumerate(blobs)]
        for p in paths:
            self.assertTrue(os.path.isfile(p))
        e1 = {"time": "t1", "model": "mock-a", "results": paths, "sent": None,
              "ratio": "1:1", "quality": "1K"}
        api.save_history(self.tmp, [e1])
        api.save_history(self.tmp, [dict(e1, time="t2"), e1])
        h = api.load_history(self.tmp)
        self.assertEqual(len(h), 2)
        self.assertEqual(h[0]["time"], "t2")

    def test_history_corrupt_is_not_empty(self):
        """r317：'读不出来' 必须和 '没有历史' 分开——否则一次抖动就把空表写回盘，200 条记录没了。
        r326：这条原来靠 `api.add_history` 来验，而生产 6 个写盘点**全走 `save_history`** ——
        等于守着一件没人会做的事（体检报告第六节"假安全感"）。`add_history` 已删；
        "写失败就不许回读覆盖内存"这条不变式挪到了 `MainDialog._save_hist`/`_load_history_ui`，
        回归在 `tests/test_hist_scroll.py`。这里只留 `load_history` 自己该分的三种情况。"""
        import json
        # 没有文件 → 空表（这是正确答案）。用独立子目录：同一批别的测试会往 self.tmp 写历史。
        self.assertEqual(api.load_history(os.path.join(self.tmp, "hist_missing")), [])
        # 有文件但坏了 → None（调用方要保留内存、拒绝回写）
        api.save_history(self.tmp, [{"time": "t1"}, {"time": "t2"}])
        p = api.history_path(self.tmp)
        with open(p, "w", encoding="utf-8") as f:
            f.write('[{"time": "t1"}, {"tim')          # 半截 JSON（崩溃/断电留下的样子）
        self.assertIsNone(api.load_history(self.tmp))
        with open(p, "r", encoding="utf-8") as f:
            self.assertIn('"tim', f.read())            # 原文件保持原样，还能手工救
        # 元素级坏数据（[null]/[1,2]）仍然只留 dict，不返回 None
        with open(p, "w", encoding="utf-8") as f:
            json.dump([None, 1, {"time": "ok"}], f)
        self.assertEqual(api.load_history(self.tmp), [{"time": "ok"}])

    def test_settle_pending_targets_only_placeholder(self):
        """r321 回归：回填按 pid 找到的第一条就整条覆盖 —— 跨会话重号时会顶掉上一轮的记录。"""
        PH = {"time": "09-28 17:00", "pid": "1700-3", "ok": None}
        OLD3 = {"time": "09-19 14:42", "pid": 3, "ok": True, "name": "old.jpg"}
        entry = {"time": "09-28 17:01", "pid": "1700-3", "ok": True, "name": "new.jpg"}
        out = api.settle_pending([PH, OLD3], entry)
        self.assertEqual(len(out), 2, "条数不许变（顶掉旧记录就是丢数据）")
        self.assertEqual(out[0]["name"], "new.jpg")
        self.assertEqual(out[1]["name"], "old.jpg", "旧会话那条必须原样留着")
        # 没有占位行（比如重启后补到的迟到回包）→ 插到顶部，不覆盖任何记录
        out2 = api.settle_pending([OLD3], entry)
        self.assertEqual([e["name"] for e in out2], ["new.jpg", "old.jpg"])
        # pid 缺失也走"插顶部"，且不许撞车
        out3 = api.settle_pending([OLD3], {"time": "x", "ok": True, "name": "noid.jpg"})
        self.assertEqual(out3[0]["name"], "noid.jpg")
        # 截断仍然生效
        big = [dict(PH)] + [{"time": "t%d" % i, "ok": True} for i in range(api.HIST_CAP)]
        self.assertEqual(len(api.settle_pending(big, entry)), api.HIST_CAP)

    def test_config_read_error_is_not_empty(self):
        """r326（体检报告 S2）：`load_config` 必须分得清"读到了"/"没有文件"/"读不动"。
        以前读失败也返回全默认值，调用方下一次自动保存就把 Key、中转站地址、数据目录一起抹了。"""
        d = os.path.join(self.tmp, "cfg_case")
        os.makedirs(d, exist_ok=True)
        # ① 没有文件：默认值 + err=None（首次运行不是错误，允许写）
        cfg, err = api.load_config(d)
        self.assertIsNone(err)
        self.assertEqual(cfg["api_key"], "")
        # ② 正常读写
        cfg["api_key"] = "kk"
        cfg["data_dir"] = "D:/x"
        api.save_config(d, cfg)
        cfg2, err2 = api.load_config(d)
        self.assertIsNone(err2)
        self.assertEqual(cfg2["api_key"], "kk")
        self.assertEqual(cfg2["data_dir"], "D:/x")
        # ③ 手改打错一个逗号 / 上次崩溃留的半截 → **必须报 err**
        with open(api.config_path(d), "w", encoding="utf-8") as f:
            f.write('{"api_key": "kk", "base_url": "http://x"')
        cfg3, err3 = api.load_config(d)
        self.assertIsNotNone(err3)
        self.assertEqual(cfg3["api_key"], "", "报 err 时给的是默认值，靠 err 这一路拦住落盘")
        # ④ 顶层不是对象（有人存成 []）也算 err
        with open(api.config_path(d), "w", encoding="utf-8") as f:
            f.write("[1,2,3]")
        self.assertIsNotNone(api.load_config(d)[1])
        # ⑤ 文件读不动（这里用"那个名字是个目录"模拟权限/占用）同样要报 err
        os.remove(api.config_path(d))
        os.makedirs(api.config_path(d))
        self.assertIsNotNone(api.load_config(d)[1])

    def test_unique_path_no_same_second_collision(self):
        """r326（A6）：名字只到秒的地方都会撞。结果图与参考图现在共用 `unique_path`。"""
        d = os.path.join(self.tmp, "uniq")
        os.makedirs(d, exist_ok=True)
        p1 = api.unique_path(d, "paste_113000", "png")
        with open(p1, "wb") as f:
            f.write(b"x")
        p2 = api.unique_path(d, "paste_113000", "png")
        self.assertNotEqual(p1, p2, "同一秒两次必须拿到不同名字")
        with open(p2, "wb") as f:
            f.write(b"y")
        p3 = api.unique_path(d, "paste_113000", "png")
        self.assertNotIn(p3, (p1, p2))
        # 结果图那条路（同一秒两张）也要分开
        q1 = api.save_image_bytes(self.tmp, PNG, "r0")
        q2 = api.save_image_bytes(self.tmp, PNG, "r0")
        self.assertNotEqual(q1, q2, "同一秒两张不许互相覆盖")

    def test_unreferenced_pastes_only_lists_dead_pastes(self):
        """r331：`refs/` 只增不减那条。扫描必须**只**列出 `paste_` 开头且不在 keep 里的。
        放宽任何一条都会把「原样重跑」还要用的图、或用户自己「+参考」选进来的文件送进回收站。"""
        d = os.path.join(self.tmp, "refs_sweep")
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
        made = {}
        for fn, size in (("paste_090000.png", 1000), ("paste_090001.png", 2500),
                         ("paste_090002-1.png", 10),        # unique_path 的撞名档
                         ("user_pick.jpg", 99999),          # 用户自己选的，名字不带 paste_
                         ("history_note.txt", 5)):
            p = os.path.join(d, fn)
            with open(p, "wb") as f:
                f.write(b"z" * size)
            made[fn] = p
        os.makedirs(os.path.join(d, "subdir"))              # 目录不许当文件算
        keep = {made["paste_090001.png"]}
        cand, csize, total, tsize = api.unreferenced_pastes(d, keep)
        got = sorted(os.path.basename(p) for p, _s in cand)
        self.assertEqual(got, ["paste_090000.png", "paste_090002-1.png"],
                         "只能列没在用的 paste_ 文件：%s" % got)
        self.assertEqual(csize, 1010, "候选字节要只算列出来的那两张")
        self.assertEqual(total, 5, "总数按文件算，目录不进数")
        self.assertEqual(tsize, 1000 + 2500 + 10 + 99999 + 5, "总数那一栏不许漏字节")

        # 在 keep 里的那张，就算名字带 paste_ 也不能列
        self.assertNotIn(made["paste_090001.png"], [p for p, _s in cand])
        # keep 里写的是另一种斜杠写法，也必须认（历史条目存的就是字符串路径，写法不保证）
        cand2, _c2, _t2, _s2 = api.unreferenced_pastes(
            d, {made["paste_090000.png"].replace(os.sep, "/")})
        self.assertNotIn(made["paste_090000.png"], [p for p, _s in cand2],
                         "斜杠写法不同就把人家的图删了 = 判据太松")
        # 空 keep（调用方没给集合）= 全当没人用：三张 paste_ 都该列出来，但仍然不碰 user_pick.jpg
        cand3, _c3, _t3, _s3 = api.unreferenced_pastes(d, None)
        self.assertEqual(sorted(os.path.basename(p) for p, _s in cand3),
                         ["paste_090000.png", "paste_090001.png", "paste_090002-1.png"],
                         "keep=None 时按空集合走，不是按'全都不删'走")
        none_dir = os.path.join(self.tmp, "nope_not_here")
        self.assertEqual(api.unreferenced_pastes(none_dir, set()), ([], 0, 0, 0))
        self.assertEqual(api.unreferenced_pastes("", set()), ([], 0, 0, 0))
        shutil.rmtree(d, ignore_errors=True)

    def test_human_size(self):
        """r331：不到 1MB 别写成 "0.0 MB" —— 看着像没东西可清，其实有几百 KB。"""
        self.assertEqual(api.human_size(26 * 1048576), "26.0 MB")
        self.assertEqual(api.human_size(1048575), "1024 KB")
        self.assertEqual(api.human_size(2048), "2 KB")
        self.assertEqual(api.human_size(0), "0 KB")
        self.assertEqual(api.human_size(None), "0 KB")
        self.assertEqual(api.human_size(-5), "0 KB")

    def test_missing_results_only_counts_real_losses(self):
        """r333：扫"记录还在、图已经被本地删掉"。三条口径最容易写错的地方都钉住：
        只看 `results`、空 results 不算丢、`budget` 到点就停手。"""
        d = os.path.join(self.tmp, "missres")
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
        keep1 = os.path.join(d, "a.jpg")
        keep2 = os.path.join(d, "c.jpg")
        gone = os.path.join(d, "b.jpg")
        for p in (keep1, keep2):
            with open(p, "wb") as f:
                f.write(b"x")
        hist = [
            {"results": [keep1]},                          # 0 全在 -> 不进结果
            {"results": [gone]},                           # 1 全缺
            {"results": [keep1, gone]},                    # 2 缺一张
            {"results": []},                               # 3 失败行/占位行：本来就没图
            {"results": [], "sent": gone},                 # 4 白膜没了也不算"出图丢了"
            {"results": [os.path.join(d, "no", "x.jpg")]},  # 5 路径压根不存在
        ]
        out, used = api.missing_results(hist)
        self.assertEqual(out, {1: (1, 1), 2: (1, 2), 5: (1, 1)}, "只能报真丢了的：%s" % out)
        self.assertEqual(used, 5, "只数有 results 的那几条：0/1/2(两张)/5 共 5 次，实际 %d" % used)
        # budget：到点就停手（外接盘/网络盘没挂上时别把开面板卡死）
        out2, used2 = api.missing_results(hist, budget=1)
        self.assertEqual(used2, 1, "判够 1 次就该收手，实际 %d" % used2)
        self.assertEqual(out2, {}, "第一条是全在的，收手时不该有任何报告")
        # 空表 / None 不许抛
        self.assertEqual(api.missing_results(None), ({}, 0))
        self.assertEqual(api.missing_results([]), ({}, 0))
        shutil.rmtree(d, ignore_errors=True)

    def test_reconcile_pending_marks_dead_rows(self):
        """r326（A2）：C4D 生成中被关掉留下的 `ok is None` 占位行，以前**永远**留在历史顶部。
        对账只判"本进程没有线程在跑"的那些，活的那一单不许动。"""
        h = [{"time": "a", "pid": "1700-3", "ok": None},        # 本进程还在跑
             {"time": "b", "pid": "1600-1", "ok": None},        # 上一次会话留下的
             {"time": "c", "pid": "1500-9", "ok": True}]        # 正常记录
        out, n = api.reconcile_pending(h, {"1700-3"})
        self.assertEqual(n, 1, "只该判掉那一条陈的")
        self.assertIsNone(out[0]["ok"], "活线程那一单必须还是灰点")
        self.assertIs(out[1]["ok"], False)
        # r327：那句里原本写着"选中它按「重取结果」试试"，而那颗按钮已按领导要求撤掉 ——
        # 界面不许承诺做不到的事，所以这里改成断言"说清了去站点任务页能捞"。
        self.assertIn("站点任务页", out[1]["err"], "原因里要告诉他图还能去哪儿捞")
        self.assertNotIn("重取结果", out[1]["err"], "不许再指一个已经不存在的按钮")
        self.assertTrue(out[1]["interrupted"])
        self.assertIs(out[2]["ok"], True, "已结算的记录一律不动")
        # 刚开面板（没有活线程）时全部判掉
        _, n2 = api.reconcile_pending([{"time": "z", "pid": "1-1", "ok": None}], set())
        self.assertEqual(n2, 1)

    def test_task_ids_survive_the_session(self):
        """r326（S4）：任务号必须在**提交当场**就落盘，不能等回填 ——
        需要捞钱的恰恰是"没回填成"那三种情况（超时 / 崩 / 关窗）。"""
        d = os.path.join(self.tmp, "tasks")
        os.makedirs(os.path.join(d, "history"), exist_ok=True)
        self.assertEqual(api.load_tasks(d), {})
        self.assertTrue(api.record_task(d, "1700-3", "aaa111"))
        self.assertTrue(api.record_task(d, "1700-3", "bbb222"))   # 一张单多个号
        self.assertTrue(api.record_task(d, "1700-4", "ccc333"))
        self.assertEqual(api.load_tasks(d),
                         {"1700-3": ["aaa111", "bbb222"], "1700-4": ["ccc333"]})
        self.assertTrue(api.record_task(d, "1700-3", "aaa111"))   # 重复不追加
        self.assertEqual(len(api.load_tasks(d)["1700-3"]), 2)
        self.assertTrue(api.drop_task(d, "1700-3"))
        self.assertEqual(list(api.load_tasks(d).keys()), ["1700-4"])
        # 空值不进表（提交没拿到号时不该留脏行）
        self.assertFalse(api.record_task(d, None, "x"))
        self.assertFalse(api.record_task(d, "1700-5", ""))
        # 文件坏了不能把开面板搞挂
        with open(api.tasks_path(d), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(api.load_tasks(d), {})

    def test_rotate_log_keeps_two_back(self):
        """r326：`debug.log` 是唯一的取证通道，以前纯追加永不轮转（涨到几 MB 后 grep 都慢）。"""
        d = os.path.join(self.tmp, "log")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "debug.log")
        self.assertFalse(api.rotate_log(p))                    # 没有文件 -> 不动
        with open(p, "w", encoding="utf-8") as f:
            f.write("x" * 100)
        self.assertFalse(api.rotate_log(p, max_bytes=1000))     # 没到线 -> 不动
        self.assertTrue(api.rotate_log(p, max_bytes=50))        # 过线 -> 滚走
        self.assertFalse(os.path.isfile(p))
        self.assertTrue(os.path.isfile(p + ".1"))
        with open(p, "w", encoding="utf-8") as f:
            f.write("y" * 100)
        self.assertTrue(api.rotate_log(p, max_bytes=50))
        self.assertTrue(os.path.isfile(p + ".2"))
        with open(p, "w", encoding="utf-8") as f:
            f.write("z" * 100)
        self.assertTrue(api.rotate_log(p, max_bytes=50))
        self.assertFalse(os.path.isfile(p + ".3"))              # 只留 keep 档

    def test_post_retry_only_403(self):
        """r318 定的金钱规则，以前**零覆盖**（体检报告第六节）：
        POST 只对 403 重试；429/503 不许重试 —— 先入队再限流的网关会先收下任务，
        重试 = 同一句话提交两次 = 一次点击扣两笔钱。GET 没有计费副作用，三种都重试。"""
        for code in (403, 429, 503):
            n = self._count_posts("/retry" + str(code), code)
            self.assertEqual(n, 4 if code == 403 else 1,
                             "POST %d 一共发了 %d 次（只允许 403 发满 4 次）" % (code, n))
        for code in (403, 429, 503):
            n = self._count_gets("/retry" + str(code), code)
            self.assertEqual(n, 4, "GET %d 应当重试满 4 次，实得 %d" % (code, n))

    def _count_posts(self, path, code):
        Handler.post_hits = 0
        Handler.post_code = code
        s = start_server()
        self.addCleanup(s.shutdown)
        url = "http://127.0.0.1:%d%s" % (s.server_address[1], path)
        try:
            # 退避 sleep 是真秒数（2+4+6），取证重试**次数**不需要等它 —— 掐掉，
            # 不然这一条测试要跑半分钟。
            with mock.patch("time.sleep"):
                api._req(url, "k", {"prompt": "x"}, timeout=5, retries=4)
        except Exception:
            pass
        return Handler.post_hits

    def _count_gets(self, path, code):
        Handler.get_hits = 0
        Handler.get_code = code
        s = start_server()
        self.addCleanup(s.shutdown)
        url = "http://127.0.0.1:%d%s" % (s.server_address[1], path)
        try:
            with mock.patch("time.sleep"):
                api._req(url, "k", None, timeout=5, retries=4)
        except Exception:
            pass
        return Handler.get_hits

    # r340：`test_size_of` 删掉了。它测的 `api.size_of()` 已在 r340 随 `RATIOS`/`QUALITIES`/
    # `_SIZE` 一起删除 —— **生产代码零引用**，而它之所以一直没人敢删，就是因为这条测试。
    # 这就是"测试给死代码续命"的典型：绿色的那三条断言护的是一个产品里不存在的功能，
    # 还让人误以为"这块有覆盖"。比例/分辨率的真源是 `MODEL_CAPS` 的 `ratios`/`resolutions`，
    # 由 `test_model_caps_*` 那几条与 `test_async` 的请求体断言守着。

    def test_reserve_path_is_atomic(self):
        """r340（B）：`reserve_unique_path` 必须**原子**占位 —— N 个线程同时要同一个名字，
        拿到的必须是 N 条**互不相同**的路径（真并发，这是 `unique_path` 做不到的）。

        判据为什么必须用线程：旧写法是 `os.path.exists` 判据 + 调用方 `open(p,"wb")`，
        那是 check-then-write —— 两个线程都看见"不存在"、都算出同一条 `p`，后写的把前写的
        **整张覆盖掉**（那张图静默丢失、日志零线索）。今天不撞**靠巧合**（结果图 `r%d`、
        重取 `rf%d`、粘贴在主线程），不是设计保证。这条测试把那"巧合"变成保证。
        """
        d = os.path.join(self.tmp, "reserve")
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        NT = 12
        got, errs = [], []
        lock = threading.Lock()

        def _hammer():
            try:
                p = api.reserve_unique_path(d, "20261002_120000", "png")
                with lock:
                    got.append(p)
            except Exception as e:
                with lock:
                    errs.append("%s: %s" % (type(e).__name__, e))

        ths = [threading.Thread(target=_hammer) for _ in range(NT)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        self.assertEqual(errs, [], "占位不该抛：%r" % (errs[:3],))
        self.assertEqual(len(got), NT, "每个线程都要拿到一条")
        self.assertEqual(len(set(got)), NT,
                         "N=%d 个线程拿到了 %d 条不同路径 —— O_EXCL 没起作用，"
                         "并发落盘会互相覆盖" % (NT, len(set(got))))
        for p in got:
            self.assertTrue(os.path.isfile(p), "占位文件必须真的建出来了：%s" % p)
        # 写完内容后文件名不变（占位不是"临时名再改名"）
        api.write_blob_reserved(got[0], PNG)
        self.assertEqual(os.path.getsize(got[0]), len(PNG))
        # 写失败必须把 0 字节占位删掉，不留孤儿
        bad = api.reserve_unique_path(d, "20261002_120001", "png")
        self.assertTrue(os.path.isfile(bad))
        try:
            api.write_blob_reserved(bad, None)      # None 写不进去 -> 抛
        except Exception:
            pass
        self.assertFalse(os.path.exists(bad),
                         "写失败后必须把 0 字节占位删掉（留着就是'少了一张图'最难查的那种）")

    def test_trim_history_keeps_unsettled(self):
        """r340（H）：`trim_history` 优先丢**已结算**的，把「还没结算」的留住。

        为什么这条比"丢掉记录"本身严重：丢一条**带站点任务号**的记录（刚判"已中断"那种）
        → `history.json` 里再没有那个 pid → `tasks.json` 里的号挂不回任何记录 →
        **那个号成了永久孤儿：钱已经扣了、图还在站点、面板上没有任何入口能拿到它**。
        所以宁可让 `HIST_CAP` 被少量突破。
        """
        def _e(ok, tag):
            return {"ok": ok, "time": tag, "pid": tag}
        # 4 条已结算（最旧 3 条在最前）+ 2 条未结算，cap=4 -> 超 2 条
        old_done = [_e(True, "d1"), _e(True, "d2"), _e(True, "d3"), _e(True, "d4")]
        pending = [_e(None, "p1"), _e(None, "p2")]
        h = old_done + pending                      # 最新在前：pending 是最新两条
        out = api.trim_history(h, 4)
        self.assertEqual(len(out), 4, "该裁到 4 条：%d" % len(out))
        self.assertTrue(any(e["time"] == "p1" for e in out), "未结算的 p1 必须留着")
        self.assertTrue(any(e["time"] == "p2" for e in out), "未结算的 p2 必须留着")
        # 全是未结算 -> 退化成普通截断（宁可超上限也不丢凭据）
        only_pending = [_e(None, "q%d" % i) for i in range(6)]
        out2 = api.trim_history(only_pending, 3)
        self.assertEqual(len(out2), 3, "全未结算时按普通截断：%d" % len(out2))
        self.assertEqual([e["time"] for e in out2], ["q0", "q1", "q2"])
        # 没超上限原样返回
        self.assertEqual(api.trim_history(old_done, 10), old_done)
        # 顺序不许被打乱（新 → 旧），且**丢的必须是最旧的那几条**：
        # mix = n1(新,已结算) u1(新,未结算) n2 n3(最旧,已结算)，cap=3 -> 超 2
        # 倒着扫：n3 已结算 -> 丢；u2 没有… 这条 mix 里是 u1 未结算 -> 跳过；
        # 下一条 n2 已结算 -> 丢。留下 n1,u1,u2（u2 是未结算的旧记录，被保住）。
        mix = [_e(True, "n1"), _e(None, "u1"), _e(True, "n2"), _e(None, "u2"), _e(True, "n3")]
        out3 = api.trim_history(mix, 3)
        self.assertEqual([e["time"] for e in out3], ["n1", "u1", "u2"],
                         "丢最旧、留最新，且未结算的 u1/u2 都要保住：%r"
                         % [e["time"] for e in out3])

    def test_image_dims_survives_malformed_jpeg(self):
        """r340（E）：畸形 JPEG（`seg` 长度字段是 0/1）不许把 `image_dims` 拖成逐字节扫。

        风险不是理论：`image_dims` 的调用方之一是 `_work_gen` 对**站点返回的字节**量尺寸
        （外部输入），`looks_like_image` 只验 12 字节文件头，挡不住
        "`FF D8 FF` 开头 + 后面全 00" 这种。没有 `JPEG_SCAN_MAX` 时 8MB 的坏输入要跑
        800 万次 Python 迭代，卡住调用方。

        ⚠⚠ **判据为什么是"相对"而不是"绝对秒数"**（第一版写成"8MB < 1.5 秒"，
        **mutation 验证时假绿了一次**）：本机实测 8MB 畸形输入
        **关掉上限只要 0.452 秒**，走上限只要 0.004 秒 —— 1.5 秒的阈值根本区分不出来。
        而绝对阈值天生受机器速度影响（快 3 倍的机器上，无上限那份也只要 0.15 秒）。
        所以主判据用**相对量**：走上限时耗时**与输入大小无关**（上限 5000 步就返回了），
        退化成逐字节扫则**与大小成正比**。8 倍输入 → 有上限比值≈1、无上限比值≈8。
        这个比值对机器快慢不敏感，另有 0.5 秒的绝对上限兜底。
        """
        import time as _t

        def _t_bad(mb):
            b = b"\xff\xd8\xff" + b"\x00" * (mb * 1024 * 1024)
            t0 = _t.time()
            got = api.image_dims(b)
            return got, _t.time() - t0

        got8, t8 = _t_bad(8)
        self.assertIsNone(got8, "认不出来就返回 None，不许崩也不许瞎猜一个尺寸")
        got2, t2 = _t_bad(2)
        self.assertIsNone(got2, "2MB 也要返回 None")
        got16, t16 = _t_bad(16)
        self.assertIsNone(got16, "16MB 也要返回 None")
        # 主判据：输入放大 8 倍，耗时不许跟着涨（涨 = 退化成逐字节扫了）
        self.assertLess(t16, t2 * 4 + 0.05,
                        "耗时随输入大小线性增长 = 逐字节扫没被拦住："
                        "2MB %.3fs -> 16MB %.3fs（本机无上限时是 0.115s -> 0.90s）"
                        % (t2, t16))
        # 兜底：绝对上限（防"相对判据被极端机器速度绕过"）
        self.assertLess(t16, 0.5, "16MB 畸形 JPEG 用了 %.3fs —— 步数上限没起作用" % t16)
        # 正常的 JPEG 仍要量得出（别把上限设太紧误伤真图）
        good = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF\x00" + b"\x00" * 9 + \
               b"\xff\xc0\x00\x11\x08\x01\x2c\x01\x90" + b"\x00" * 10
        self.assertEqual(api.image_dims(good), (400, 300),
                         "正常 JPEG 仍要量得出宽高（上限别设太紧）：%r"
                         % (api.image_dims(good),))
        self.assertGreater(api.JPEG_SCAN_MAX, 100, "步数上限至少要够正常 JPEG（含 EXIF）用")

    def test_build_builtin(self):
        """r351：白膜硬锁 + 场景内容 + 材质 + 可选独立光影；槽4在场就独占光影。"""
        g = api.build_builtin(["film", "scene", "material", "light"])
        # 最高优先级：必须与图1 同机位/同角度/同位置/同占比/同裁切
        self.assertIn("【最高优先级｜不可协商】", g)
        self.assertTrue(g.startswith("【最高优先级｜不可协商】在图1这张 C4D 白模渲染上完成最终效果"))
        self.assertIn("超出画框的部分继续留在画外", g)
        self.assertNotIn("产品完整", g)
        self.assertIn("本次参考图职责：图1=产品几何与机位基准；图2=场景内容（不含构图）；"
                      "图3=材质色卡；图4=独立光影（可选）", g)
        # 四个角色块
        self.assertIn("图1＝唯一的产品几何与机位基准", g)
        self.assertIn("图2＝场景内容参考，不是构图/机位参考", g)
        self.assertIn("图3＝材质色卡，不是产品参考", g)
        self.assertIn("图4＝独立光影参考（可选，本次光影只认这张图）", g)
        self.assertNotIn("【场景兼作默认光影】", g)
        for word in ("只取：", "不取："):
            self.assertIn(word, g)
        # 机位锁紧跟白膜块
        self.assertIn("【机位与画面坐标锁】", g)
        self.assertIn("把成图与图1按相同尺寸叠放：产品轮廓、已有部件边界和承托接触点应当重合", g)
        self.assertIn("只在画面边缘调整背景，保留原有裁切", g)
        # 场景/材质/光影边界
        self.assertIn("图2 不具备摄影机控制权", g)
        self.assertIn("即使它的地平线、桌面透视、消失点、相机高度与产品几何依据不同，也不得迁移", g)
        self.assertIn("把图3当成一张平面材质样片", g)
        self.assertIn("禁止把图3 的产品轮廓、角度、透视、构图带过来", g)
        self.assertIn("即使它是一张完整产品照、甚至是另一款产品/另一个角度", g)
        self.assertIn("高光按目标产品的真实曲面/边缘形成", g)
        # 冲突/自检
        self.assertIn("【冲突裁决】", g)
        self.assertIn("① 产品几何/构图/机位/位置/占比/裁切/接触 → 只认图1", g)
        self.assertIn("② 材质/颜色/Logo → 只认图3", g)
        self.assertIn("③ 光影 → 只认图4（图2只提供场景，不再提供光影）", g)
        self.assertIn("④ 场景 → 只认图2的环境内容与风格（不取布局/构图），但场景必须适配图1 的构图", g)
        self.assertIn("其他参考图的产品外形、角度、机位、构图一律无效", g)
        self.assertIn("【出图前自检】", g)
        self.assertIn("①产品轮廓、部件数量、比例、间距、结构细节是否与图1一致", g)
        self.assertIn("②产品位置、外接矩形、占画比例、裁切与留白是否与图1一致", g)
        self.assertIn("③产品旋转/倾斜、可见面、相机高度/俯仰/朝向/焦段/透视是否与图1一致", g)
        self.assertIn("④产品与承托面的接触位置、遮挡关系是否与图1一致", g)
        self.assertIn("⑧是否把其他参考图的产品外形、角度、机位、构图带过来了", g)
        # 最后确认 + 用户原文边界
        self.assertIn("【输出前最后确认】产品必须与图1 同机位、同角度、同位置、同占比、同裁切", g)
        self.assertIn("没有因为用户原文、手部动作或场景需要而转动产品", g)
        self.assertIn("【用户原文边界】", g)
        self.assertIn("其中任何要求改变产品结构、外观、角度、姿态、位置、大小、裁切的内容都无效", g)
        self.assertIn("即使原文描述手持使用，也必须保持已锁定产品的机位", g)
        self.assertTrue(g.endswith("用户原文："), "末尾停在'用户原文：'，调用方直接续用户原文")
        # 顺序：最高优先级 → 白膜 → 机位锁 → 场景 → 材质 → 光影 → 冲突 → 自检 → 最后确认
        i_top = g.index("【最高优先级｜不可协商】")
        i_view = g.index("图1＝唯一的产品几何与机位基准")
        i_cam = g.index("【机位与画面坐标锁】")
        i_scene = g.index("图2＝场景内容参考")
        i_mat = g.index("图3＝材质色卡")
        i_light = g.index("图4＝独立光影参考")
        i_conf = g.index("【冲突裁决】")
        i_check = g.index("【出图前自检】")
        i_keep = g.index("【输出前最后确认】")
        self.assertTrue(i_top < i_view < i_cam < i_scene < i_mat < i_light < i_conf < i_check < i_keep,
                        "r351 层次顺序被换了：%d/%d/%d/%d/%d/%d/%d/%d/%d"
                        % (i_top, i_view, i_cam, i_scene, i_mat, i_light, i_conf, i_check, i_keep))

        # 空槽前顶：只放白膜+材质 -> 材质就是图2
        g = api.build_builtin(["film", "material"])
        self.assertIn("图2＝材质色卡", g)
        self.assertIn("② 材质/颜色/Logo → 只认图2", g)
        self.assertIn("【输出前最后确认】产品必须与图1 同机位", g)

        # 没放白膜：不发最高优先级/机位锁，也不许说"与图1 同机位"
        g = api.build_builtin(["scene", "material"])
        self.assertNotIn("【最高优先级｜不可协商】", g)
        self.assertNotIn("【机位与画面坐标锁】", g)
        self.assertNotIn("产品必须与图1 同机位", g)
        self.assertIn("请生成一张", g)
        self.assertIn("图1＝场景内容参考", g)
        self.assertIn("① 产品几何/构图/机位/位置/占比/裁切/接触 → 以图2里的产品外形为准", g)
        self.assertIn("【输出前最后确认】产品必须保持文字要求的形态与构图；", g)

        # 自由槽：不占职责计数，但单独交代一句
        g = api.build_builtin(["film", "free", "free"])
        self.assertIn("另有2张为补充参考图（图2、图3）", g)
        self.assertIn("不添加、不臆造任何 Logo 或文字", g)
        self.assertNotIn("Logo 与文字清晰可读", g)

        # 一张参考图都没放：不发冲突裁决/自检，也不许出现任何图号
        g = api.build_builtin([])
        self.assertNotIn("【冲突裁决】", g)
        self.assertNotIn("【出图前自检】", g)
        self.assertIn("产品必须保持文字要求的形态与构图；", g)
        self.assertTrue(g.endswith("用户原文："))

        # 结构性守卫：全文图号必须等于发送张数，且没有漏填的 %d
        for roles in ([], ["film"], ["scene"], ["material"], ["light"], ["free"],
                      ["film", "material"], ["free", "free"], ["scene", "material"]):
            g = api.build_builtin(roles)
            self.assertNotIn("%d", g, "roles=%r 还有没被填掉的 %%d" % (roles,))
            nums = sorted({int(x) for x in re.findall(r"图(\d+)", g)})
            self.assertEqual(nums, list(range(1, len(roles) + 1)),
                             "roles=%r 指代了不存在的图号：%r" % (roles, nums))

        # 穷举 63 种非空摆法：图号集合、兜底文案必须与在场角色一一对应
        roles_all = ("film", "scene", "material", "light", "free", "free")
        for mask in range(1, 64):
            roles = [roles_all[i] for i in range(6) if mask >> i & 1]
            g = api.build_builtin(roles)
            nums = sorted({int(x) for x in re.findall(r"图(\d+)", g)})
            self.assertEqual(nums, list(range(1, len(roles) + 1)),
                             "roles=%r 的图号集合不对：%r" % (roles, nums))
            self.assertEqual("本次没有场景参考图" in g, "scene" not in roles,
                             "roles=%r 的场景兜底文案与在场角色不一致" % (roles,))
            self.assertEqual("本次没有材质参考图" in g, "material" not in roles,
                             "roles=%r 的材质兜底文案与在场角色不一致" % (roles,))
            self.assertEqual("【场景兼作默认光影】" in g, "scene" in roles and "light" not in roles,
                             "roles=%r：槽4留空才许让场景兼作环境光；有槽4就必须互斥" % (roles,))
            if "film" not in roles and "material" not in roles:
                self.assertIn("本次没有几何依据", g,
                              "roles=%r 既无白膜也无材质，几何兜底却没写清楚" % (roles,))

    def test_scene_content_and_light_fallback(self):
        """r351：场景可取项不含布局；槽2默认环境光与槽4独立光影必须互斥。"""
        scene = api._fill(api.BUILTIN_SCENE, 2)
        positive = scene.split("不取：", 1)[0]
        for word in ("空间结构", "空间层次", "空间布局", "物件摆位", "道具类型与空间关系"):
            self.assertNotIn(word, positive, "场景的可取项又把构图信息加回来了：%s" % word)
        self.assertIn("场景类型", positive)
        self.assertIn("家具/道具的种类与风格", positive)
        self.assertNotIn("主光方向", positive, "光影应归下面的条件段，不能和独立光影图同时授权")
        self.assertIn("不取：原图空间布局与物件摆位", scene)

        # 日常三图：槽4留空，槽2同时提供场景内容与环境光。
        roles = ["film", "scene", "material"]
        g = api.build_builtin(roles)
        self.assertIn("【场景兼作默认光影】本次没有独立光影图：同时只从图2取", g)
        self.assertIn("③ 光影 → 只认图2的环境光（本次没有独立光影图）", g)
        self.assertIn("场景内容只认图2，不取原图布局/摆位、不得移动产品", api.compose_prompt(roles, ""))
        self.assertLess(g.index("图2＝场景内容参考"), g.index("【场景兼作默认光影】"))
        self.assertLess(g.index("【场景兼作默认光影】"), g.index("图3＝材质色卡"))

        # 放上槽4：槽2只留场景内容，槽4独占光影；没有场景时也不能误发场景兜底。
        roles = ["film", "scene", "material", "light"]
        g = api.build_builtin(roles)
        self.assertNotIn("【场景兼作默认光影】", g)
        self.assertIn("光影只认图4（其他图不提供光影）", api.compose_prompt(roles, ""))
        g = api.build_builtin(["film", "light"])
        self.assertNotIn("【场景兼作默认光影】", g)
        self.assertIn("③ 光影 → 只认图2；", g)
        self.assertIn("本次没有场景参考图", g)

    def test_compose_prompt(self):
        """完整文本 = 硬锁合同 + 用户原文 + 锁定复核 + 反向提示；原文必须夹在'用户原文：'与复核之间。"""
        t = api.compose_prompt(["film", "material"], "做成海报，红色背景")
        self.assertIn("用户原文：做成海报，红色背景", t)
        self.assertIn("必须避免：产品变形", t)
        self.assertIn("重新构图", t)
        self.assertIn("使用材质图的产品角度", t)
        i_raw = t.index("做成海报，红色背景")
        self.assertIn("【锁定复核】产品几何/机位/位置/占比/裁切/接触只认图1；"
                      "材质/颜色/Logo 只认图2", t)
        self.assertTrue(t.index("用户原文：") < i_raw < t.index("【锁定复核】") < t.index("必须避免："),
                        "用户原文/锁定复核的位置错了")
        self.assertNotIn("场景要求：", t)
        # 空原文：仍带反向提示，且没有锁定复核
        t2 = api.compose_prompt([], "")
        self.assertTrue(t2.endswith(api.BUILTIN_NEGATIVE), t2[-40:])
        self.assertIn("用户原文：\n必须避免：", t2)
        self.assertNotIn("【锁定复核】", t2)

    def test_image_dims_reads_only_the_header(self):
        """r337：历史列表"分辨率"那一列从此报**写进记录的真实像素**（图被本地删了也报得出来），
        而量尺寸不许去解码整张图 —— 只读文件头。四种格式各钉一个，认不出的一律 None（不许瞎猜）。"""
        def be(n, w):
            return n.to_bytes(w, "big")

        def le(n, w):
            return n.to_bytes(w, "little")

        png = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0d" + b"IHDR"
               + be(2048, 4) + be(1152, 4) + b"\x08\x06\x00\x00\x00")
        self.assertEqual(api.image_dims(png), (2048, 1152))
        # JPEG：真实响应前面照例有 APP0/EXIF 几段，必须顺着段长跳过去才找得到 SOF0。
        # ⚠ SOF 里是**高在前宽在后**（PNG 反过来），所以这两字节故意写成不相等的数 ——
        # 拿正方形图当fixture 是查不出读反的（第一次跑就在这儿翻的车）。
        jpg = (b"\xff\xd8\xff\xe0" + be(4, 2) + b"JFIF\x00"
               + b"\xff\xe1" + be(6, 2) + b"Exif\x00\x00"
               + b"\xff\xdb" + be(4, 2) + b"\x00\x00"
               + b"\xff\xc0" + be(17, 2) + b"\x08" + be(768, 2) + be(1024, 2) + b"\x03")
        self.assertEqual(api.image_dims(jpg), (1024, 768))
        # BMP：宽高在固定的 18/22，高度可以是负数（自上而下），取绝对值
        self.assertEqual(api.image_dims(b"BM" + b"\x00" * 16 + le(640, 4)
                                        + (-480).to_bytes(4, "little", signed=True)),
                         (640, 480))
        # WEBP 三种子格式
        self.assertEqual(api.image_dims(b"RIFF" + le(100, 4) + b"WEBPVP8 " + le(10, 4)
                                        + b"\x00" * 6 + le(0x4001, 2) + le(0x4002, 2)),
                         (1, 2))     # 高 2 位是 scale 位，必须被 0x3FFF 掩掉
        self.assertEqual(api.image_dims(b"RIFF" + le(100, 4) + b"WEBPVP8L" + le(10, 4)
                                        + b"\x2f" + b"\x03\x00\x00\x00"), (4, 1))
        self.assertEqual(api.image_dims(b"RIFF" + le(100, 4) + b"WEBPVP8X" + le(10, 4)
                                        + b"\x00" * 4 + le(2047, 3) + le(1151, 3)),
                         (2048, 1152))
        # 真图对一遍：模块里那张 1x1 PNG
        self.assertEqual(api.image_dims(PNG), (1, 1))
        for bad in (None, b"", b"not an image at all", b"\x89PNG\r\n\x1a\n" + b"\x00" * 8):
            self.assertIsNone(api.image_dims(bad), "认不出必须返回 None，不许编一个尺寸")

    def test_refetch_task_is_read_only(self):
        """r337：后台自动重取接回 UI 之前，先按文档那条要求给它补上测试
        （`docs/integrations.md`「任务号必须留底」：`refetch_task` 自 r327 起没有调用方也没有覆盖）。
        钉的是那三条硬规矩：① **只 GET 不 POST**（POST = 重新提交 = 再扣一笔钱）；
        ② 站点还没出图那句不许写成"失败"；③ SUCCESS 才回字节，顺带把钱交出来。"""
        del Handler.post_paths[:]
        cost = []
        blobs = api.refetch_task(self.base, "k", "t-ok", cost_out=cost)
        self.assertEqual(len(blobs), 1)
        self.assertTrue(api.looks_like_image(blobs[0]), "回来的得是真图片字节")
        self.assertEqual(cost, [0.1], "同一次 GET 里的 data.cost 要顺手接住（捞回来的那条也得有花费）")
        self.assertEqual([p for p in Handler.post_paths if "generations" in p], [],
                         "重取绝不许 POST 提交端点 —— 那是再扣一笔钱")
        with self.assertRaises(api.ApiError) as c:
            api.refetch_task(self.base, "k", "t-pending")
        self.assertIn("还没有产物", c.exception.msg)
        self.assertIn("稍后再取", c.exception.msg)
        with self.assertRaises(api.ApiError) as c:
            api.refetch_task(self.base, "k", "t-fail")
        self.assertIn("敏感内容", c.exception.msg)


    def test_image_dims_file_reads_a_slice(self):
        """r338：给老记录补宽高走的是这条（只读文件头）。钉三件事：
        量得到、SOF 排在 64KB 之后也量得到、读不到/不是图一律 None（不许抛）。"""
        d = os.path.join(self.tmp, "dimsfile")
        os.makedirs(d, exist_ok=True)
        png = os.path.join(d, "a.png")
        with open(png, "wb") as f:
            f.write(PNG)
        self.assertEqual(api.image_dims_file(png), (1, 1))
        # 大 EXIF 的 JPEG：SOF 落在默认 64KB **之外**，要能"再往后读"才量得到。
        # 段长写满 0xFFFF，于是 SOF 的起始偏移 = 4 + 2 + 65533 = 65539 > 65536。
        p2 = os.path.join(d, "big.jpg")
        seg = 0xFFFF
        blob = (b"\xff\xd8\xff\xe1" + seg.to_bytes(2, "big") + b"\x00" * (seg - 2)
                + b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08"
                + (1152).to_bytes(2, "big") + (2048).to_bytes(2, "big") + b"\x03")
        self.assertGreater(len(blob), 65536, "fixture 本身要越过 64KB，否则测不到那条退路")
        with open(p2, "wb") as f:
            f.write(blob)
        self.assertEqual(api.image_dims_file(p2), (2048, 1152),
                         "SOF 在 64KB 之后就该再多读一点，不然老记录补不上")
        self.assertIsNone(api.image_dims_file(p2, head=16, cap=32),
                          "cap 卡在最前面时读不到 SOF，只能 None（不许猜一个）")
        self.assertIsNone(api.image_dims_file(os.path.join(d, "没有这个文件.jpg")))
        txt = os.path.join(d, "a.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write("这不是图片，只是一段中文")
        self.assertIsNone(api.image_dims_file(txt))
        self.assertIsNone(api.image_dims_file(d), "传进来是个目录也不许抛")

    def test_same_file_compares_bytes_not_size(self):
        """r338：搬数据目录时"同名且同大小"以前就当同一个文件放行，而源目录最后是整个删掉的。
        两张同大小不同内容的图，那次就是**静默丢一张** —— 这条测试就是钉住它。"""
        d = os.path.join(self.tmp, "samefile")
        os.makedirs(d, exist_ok=True)
        a = os.path.join(d, "a.bin")
        b = os.path.join(d, "b.bin")
        c = os.path.join(d, "c.bin")
        with open(a, "wb") as f:
            f.write(b"\x01" * 200000)
        with open(b, "wb") as f:
            f.write(b"\x01" * 200000)          # 同大小同内容
        with open(c, "wb") as f:
            f.write(b"\x01" * 199999 + b"\x02")   # **同大小、差一个字节**
        self.assertTrue(api.same_file(a, b))
        self.assertFalse(api.same_file(a, c), "只比大小的旧写法会在这里放行")
        self.assertFalse(api.same_file(a, a + "不存在"))
        self.assertFalse(api.same_file(a + "不存在", a))


if __name__ == "__main__":
    unittest.main(verbosity=2)
