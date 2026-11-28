# -*- coding: utf-8 -*-
"""反向验证：服务在→绿；服务停→友好报错且不崩。
r340：原来调的 `api.generate()` 已删（生产零调用方），改调现役的
`generate_async(submit="sync")` —— 同一套 `_submit_sync` 解析，测的东西不变。"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_api import start_server
import api

srv = start_server()
base = "http://127.0.0.1:%d" % srv.server_address[1]
blobs = api.generate_async(base, "k", "m", "p", "1024x1024",
                           submit="sync", sync_timeout=10)
print("GREEN: 服务在时生成成功, %d 字节" % len(blobs[0]))
srv.shutdown()
time.sleep(0.3)
try:
    api.generate_async(base, "k", "m", "p", "1024x1024",
                       submit="sync", sync_timeout=5)
    print("RED_MISSING: 服务停了居然没报错")
    sys.exit(1)
except api.ApiError as e:
    print("RED_OK: 服务停了报友好错误且进程不崩 ->", e.msg)
print("REVERSE_OK")
