# 参与贡献

## 提 Issue

带上这些信息，能省掉好几轮来回：

- Cinema 4D 版本（例如 `2027.0.0`）、Windows 版本
- 插件版本：窗口标题里的 `rNNN`
- 现象 + 复现步骤
- 插件目录下 `debug.log` 的相关片段

> ⚠ **发之前把 `debug.log` 里的 `api_key`、`sk-...` 和你的提示词删掉。**

## 提 PR

1. 先开个 Issue 说清楚要改什么，避免白写
2. 只改必要的文件；UI 改动请附「改前 / 改后」截图
3. 改完至少保证下面这些能过：

```bash
set PYTHONUTF8=1
python -m py_compile ai_imggen.pyp api.py preview.py hist_area.py areas_simple.py dialogs.py uiutil.py clip.py
python tests/test_api.py
python tests/test_async.py
python tests/test_hist_scroll.py
python tests/test_preview.py
```

4. 提交信息写清楚「改了什么、为什么」

## 开发须知

- 改 `.pyp` / `.py` 后必须**完全退出 C4D 再重开**，它不热重载
- 新增自绘区（`DrawMsg`）后跑 `tests/test_drawmsg_paint.py`
- 新增/修改静态守卫后要做一次 mutation 验证：把被守的代码改回原样，测试必须报红
- 详细纪律见 [AGENTS.md](AGENTS.md) 与 [docs/c4d-api-reality.md](docs/c4d-api-reality.md)
