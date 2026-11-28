# ai_imggen — AI 生图工作台（C4D 2026 插件）

Cinema 4D 2026 的 Python 插件：走 OpenAI 兼容中转站生图，带 AB 对比、历史管理、参考图槽位。UI 对标 C4D 原生 Picture Viewer，像素级对齐。

## 5 分钟装好并跑起来

1. 把整个 `ai_imggen/` 目录放进 C4D 插件目录，典型路径：
   `%APPDATA%\Maxon\C4D 2026.0.0_<hash>\plugins\`
2. 启动 C4D → 菜单 `扩展插件` → **`AI 生图`**（注册名以 `plugins.RegisterCommandPlugin` 那行为准，当前是 `AI 生图`；`AI 生图工作台` 是窗口标题和帮助文字，不是菜单名）。
3. 首次使用点工具条最右的**设置**按钮，填中转站 base URL 与 API Key（存 `config.json`）。
4. 验证逻辑层（不需要 C4D 运行，也不连外网）：
   - `python tests/test_api.py` —— 同步出图 / 历史读写 / **内置提示词合同与反向提示** /
     **配置三态**（读到了 · 没文件 · 读不动，r326）、`unique_path` 撞名、陈旧占位行对账、任务号台账，
     用本地假 HTTP 服务跑。
   - `python tests/test_async.py` —— **异步出图**的状态机（提交、轮询三态、降级、`stop` 回调、404 宽限、超时、请求体不带 `n`），
     用假 `_req` 喂脚本化响应跑。改 `api.py` 的出图路后两条都要绿。
     ⚠ `stop` 只是 API 层能力，**UI 从 r325 起没人传它**（「停止」按钮已去掉，别把它读成"能取消"）。
   - `python tests/test_preview.py` —— **AB 尺寸匹配**的数学（`vis_bmp` 取哪张、A 换算成"显示宽等于 B"的百分比、
     上下限夹取、`clamp_off` 按可见那张夹），假 bmp + 假 owner 跑。改 `preview.py` 缩放/平移后跑它。
   - `python tests/test_drawmsg_paint.py` —— **静态守卫（r326 起是 `ast` 版）**：扫两个源文件里每个 `def DrawMsg`，
     断言函数体里至少有一次真实绘制调用。专抓「编辑把绘制行吞掉」（r289 吞过两行 → 工具条一条纯黑带，
     而编译和上面三个测试全绿）。为什么换成 `ast`：旧的纯文本正则实测在 16 个绘制区里只报得出 2 个，
     等于假守卫——把绘制行**注释掉**或塞进 `if 0:` 它都看不见。**改任何自绘区后必跑。**
   - `python tests/test_hist_scroll.py` —— **历史列表**的几何与行号映射，共 21 组（溢出判定 / 偏移夹取 /
     滚轮方向 / 点击与绘制同源 / 胶囊真实形状 / 底边不越界 / 缩略图按**路径**缓存且不整表清空 /
     F 列张数与分辨率取数 / 组行那批 Picture Viewer 实测像素值 / 占位行对账 / 写盘失败标记）。
     它把 `.pyp` 在临时目录里 exec，所以不写脏真 `debug.log`。
     改 `HistColumnArea` 的滚动、行命中或缩略图后跑它。
   - `python tests/test_clip_dll_symbols.py` —— **静态守卫**：把 `clip.py` 里每个 `windll.<dll>.<符号>`
     当场解析一遍。`ctypes` 的导出名是**调用时**才炸的，`py_compile` 与导入都拦不住（r319 之前那句
     `windll.ole32.SHGetPathFromIDListW` 就是这么一路静默到运行时）。改 `clip.py` 的 Win32 调用后跑它。
   - `python tests/test_clip_dib.py` —— **DIB→BMP 打包**的字节级断言（像素起点 / 调色板长度 / 位域掩码）。
     纯函数，不碰剪贴板。盯的是 r326 那类"花图"（体检报告 A7）：`BI_BITFIELDS` 那 12 字节掩码**只在 40 字节
     旧头之后**（V4/V5 头自己就装着掩码），以及 ≤8 位的 DIB **必须算上调色板**。
     顺带拦另一种错：DIB 字段偏移是**相对 DIB 本身**（没有 14 字节文件头），照 `bmp_to_png` 那套整体 +14 抄
     就是起点错 14 字节 —— 第一版真抄错了，这道测试当场报红。改 `clip._dib_to_bmp` 后跑它。
   - `python tests/test_dbg_dedup.py` —— **`dbg` 去重规则本身**的守卫（前 3 次逐条 / 第 4·8·16 次补
     `[累计第 N 次]` / 计数不许冻住）。r319 第一版就是被这道测试抓住的：赋值写在提前 return 之后，
     计数永远停在 4，手工只看"第 4 次打出来了"会当成改好了。改 `dbg`/`_LOGGED`/`_LOG_MAX` 后跑它。
   - `python tests/test_peek_ref.py` —— **双击参考槽看大图（r322 peek 态）**的状态机：空格子不进 /
     进入改了哪六项 / 退出全还原 / 切换不覆盖快照 / 作废后退出是空操作 / 三连点幂等，共 23 组。
     改 `_peek_ref` / `_peek_exit` / `_peek_drop` 或槽格 `InputEvent` 后跑它。
   - `python tests/test_popup_anchor.py` —— **弹窗锚点的几何**（r323 删除框改到"选中那行历史"附近）：
     对准第 N 行 / 滚动换算 / 滚出视口上下夹取 / 水平不压滚动条留白 / 三种取不到时退回通用锚点。
     改 `_popup_xy*` 或 `_open_modal` 的锚点参数后跑它。
   - `python tests/test_task_ledger.py` —— **任务号台账**（r339 起，8 组）：**"钱已经扣了、凭据还在不在"**
     唯一的自动化防线。① `on_task` 必须在**第一次轮询之前**被调（钉的是**顺序**，不是"有没有"）；
     ② 回调抛异常不许把这次生成带崩；③ **崩溃模拟** —— 用 `KeyboardInterrupt`（`BaseException`，
     `except Exception` 接不住）模拟"C4D 被强杀"，断言**那时 `tasks.json` 里已经有号**
     （r326~r338 恰恰是这里不成立：号只在抛异常那条路上落过盘，崩了的一次都没落）；
     ④ 8 线程 × 12 次 `record_task` 一个号都不许丢、文件不许变半截 JSON；⑤ 临时名要带线程 id、
     锁要按文件分桶、`load_tasks` 故意不进锁；⑥⑦⑧ `ast` 接线守卫（`_job` 传没传 `on_task`、
     `on_task(...)` 在不在轮询循环之前、P0-3/P1-1/P1-2 三条不许改回去）。
     改 `api.generate_async` 的 `on_task`/`tid_out`、`api.record_task`/`drop_task`、
     `api._atomic_write_json` 的临时名、或 `_work_gen._job` 后跑它。
     ⚠ **它自己被 mutation 验过**：10 条 mutation（逐条撤掉修复）全部报红。
     撤掉任一条修复后测试仍全绿 = 守卫失效了，别当通过。
   - `python tests/dump_prompt_cases.py` —— 不是测试，是**生成器**：把六个参考槽所有摆法各自发出去的
     提示词重跑一遍，写出 `docs/prompt-cases.md`。改了 `api.BUILTIN_*` 或 `SLOT_ROLES` 后跑一次。

## 改代码前必须知道的两件事

- **改 `.pyp` / `.py` 后必须完全退出 C4D 再重开。** C4D 的 Python 进程不热重载，旧代码会继续跑，表现就是"改了没生效"。
  例外：只改 `resources/*.tif` 不用升版本号，重启即生效（图标在启动时重读）。
- **UI 效果无法无头验证。** GeDialog 跑不了 headless（`c4dpy` 卡许可证），UI 侧只能 `python -m py_compile` 验语法 + stub import 验导入。**任何像素级效果都要在 C4D 里亲眼看。**
  逻辑层（`api.py` 的出图与历史、`preview.py` 的缩放数学、`hist_area.py` 的滚动几何）例外：
  `tests/` 下十三个离线测试（`test_api` / `test_async` / `test_preview` / `test_drawmsg_paint` /
  `test_hist_scroll` / `test_clip_dll_symbols` / `test_clip_dib` / `test_dbg_dedup` /
  `test_peek_ref` / `test_popup_anchor` / `test_slot_key` / `test_migrate` / `test_task_ledger`）可自动跑，
  不连网也不需要 C4D。⚠ **跑测试一律用 `PYTHONUTF8=1 python tests/xxx.py`**（断言消息是中文，
  控制台默认 GBK 会把失败原因糊成乱码）。**判断"全绿"只看退出码**：这些测试里
  `test_api` 会起本地假 HTTP 服务，它的连接噪音会打到 stderr，用 `2>$null` 收输出会连
  unittest 自己的结论一起吞掉（r339 踩过：据此误判过一次 FAIL）。
  ⚠ 反过来更重要：**新写一条静态守卫，必须做 mutation 验证**——把被它守的那处代码改回原样，
  它要报红。全绿只说明"没报错"，不说明"它在守什么"。详见 `AGENTS.md` 那条元红线。

## 排障入口

| 症状 | 先看哪 |
|---|---|
| 尺寸/坐标/点击命中不对 | `debug.log`（项目根，与 `.pyp` 同级）——各 `DrawMsg` 打了真实像素、`InputEvent` 打了坐标 |
| 改了代码没反应 | `debug.log` 里最后一条 `=== import rNN ===`，确认加载的是不是新版本 |
| **点「AI 生图」没反应** | 先看日志：有 `AiCmd.Execute 首次开…` 而**没有** `CreateLayout begin` = 崩在开框之前。r283~r285 有过这个毛病（真凶 = **导入期对懒加载的 `c4d` 成批 `getattr`**），r286 删掉就正常了。当时「多点一次就能开」只是表象，**别把它记成环境限制**。若新版本又出现，按同一条判据去查最近有没有往导入路径或回调里塞东西（规矩见 `docs/c4d-api-reality.md`） |
| 生图请求失败 | `debug.log` 搜 `GENPHASE`：`异步提交 ok task=...` 说明提交成功、问题在轮询或站点；`站点忽略 async 参数` 是降级按同步走（正常）；HTTP 段的 403/1010 是 Cloudflare 瞬时限流，重试即过 |
| 生成中想取消 | **做不到，也没有这个按钮**（r325 去掉了）：点「生成」那一刻 N 张就全部提交、钱全部扣定，站点没有撤单接口。忙时再点「生成」只会被拒并显示已用秒数，只能等它自己回来或 5 分钟兜底（详见 `docs/integrations.md`）。 |
| 粘贴图片没反应 | `clip.clipboard_format_summary()` 看剪贴板到底给了什么格式 |
| 想看这次到底发了什么提示词 | 内置合同界面上不显示；`debug.log` 搜 `GENPHASE prompt 全文`，从 `↓` 到 `↑` 就是完整文本（超过 4000 字会掐中间，头尾都留）。结构说明见 `docs/integrations.md` 的「内置提示词」节 |

## 深入文档

| 文档 | 讲什么 |
|---|---|
| [docs/c4d-api-reality.md](docs/c4d-api-reality.md) | **本 build 的 API 现实**——哪些常量/方法不存在、坐标语义、键盘与悬停事件真相、探针纪律 |
| [docs/ui-layout.md](docs/ui-layout.md) | 现役窗口布局、网格权重铁律、间距三层级 API、边框、控件 ID 分配纪律 |
| [docs/preview-viewer.md](docs/preview-viewer.md) | 大图查看器：缩放语义、平移夹框、对比模式、导航器、白边族根因 |
| [docs/history-panel.md](docs/history-panel.md) | 历史面板：列模型、可拖分隔线、**滚动（滚轮+胶囊+右侧永久空位）**、真裁切、状态圆点、成组与折叠 |
| [docs/prompt-cases.md](docs/prompt-cases.md) | 六个参考槽**所有摆法**各自发出去的提示词（`tests/dump_prompt_cases.py` 生成，别手改） |
| [docs/audit-2026-09-26.md](docs/audit-2026-09-26.md) | 第一次体检（r317）：已改 8 条 / 待拍板 / 本 build 做不到 / 重启批次（r318 已全部做完，看 ㊞） |
| [docs/audit-2026-09-27.md](docs/audit-2026-09-27.md) | 第二次体检（r318 交账）。**想知道"哪条修在哪一版"只看文末 09-29 追记那张表**：第 0 轮 4 条于 r319、死代码与 `pv_native` 于 r320、B/C 两组于 r326~r328 清完；表末尾还挂着三条没做的（per-record 账单要探端点、worker 共写只挪了一处、其余 130 多处静默 `except`） |
| [docs/integrations.md](docs/integrations.md) | 中转站与限流、**出图走异步轮询（含"为什么没有停止按钮"与降级）**、`MODEL_CAPS` 能力表、多张拆发、账单口径、剪贴板图片格式、图标资源硬规范 |
| `PROGRESS.md` | 逐版流水账的**索引**；正文按版本区间拆开：已结案的段落挪进 `docs/_archive/progress/`、现役那份在 `docs/progress/`，每版改了什么、待验什么 |
| `SPEC.md` | 已全量落地，现作存档 |
| `BLOCKED.md` | 环境硬限制（已实测、不再尝试）与未决项 |

## 目录

```
ai_imggen.pyp   插件入口：主对话框 MainDialog + SettingsDialog + AiCmd 入口（r341~r344 拆分后，
                工具层/弹窗/自绘区/历史面板已搬出，经 `from xxx import *` 原样拿回本命名空间）
uiutil.py       工具层（r341 起）：dbg 与日志去重、全部 ID_*/COL_* 常量、绘制原语、SizedArea 基类
dialogs.py      弹窗层（r342 起）：NameDialog/DeleteDialog/ConfirmDialog + _popup_xy 定位族
                ⚠ 靠 `dialogs._bind_host(globals())` 登记读宿主（.pyp 不能按名 import），那句登记不许删
areas_simple.py 9 个自绘小控件（r343 起）：SlotCell/FreeChkArea/BalanceLabelArea/HistLabelArea/
                IconBtnArea/SetBtnArea/ToolBarFiller/HSplitLine/ZoomLabelArea（全是依赖注入）
hist_area.py    历史面板 HistColumnArea（r344 起，含滚动几何/列宽/状态点；对主对话框走 self.owner.xxx）
preview.py      大图查看器 PreviewArea（中间画布）+ NavPanelArea（导航器），两个都嵌在主面板里。
                尾部原来那个独立弹窗 `PreviewDialog`（154 行）**r320 已删** —— 它从没被入口调过，
                「打开大图」走的是系统看图器；整段存档在 `docs/_archive/PreviewDialog.r319.py.txt`。
api.py          中转站 HTTP（异步提交+轮询为现役，同步留作降级）、MODEL_CAPS 能力表、历史落盘
                ⚠ **r340 删了 `RATIOS`/`QUALITIES`/`MODELS`/`_SIZE`/`size_of()` 与 `generate()`**
                （生产零引用，且编码的是已证伪的模型：比例早由 `MODEL_CAPS` 逐模型给出、
                `size_of` 对 `kind="ar"` 的模型不适用、`generate` 会写已证伪的 `n`）。
                它们一直没人敢删，是因为 `test_size_of` 在测 `size_of()` —— **测试给死代码续命**，
                比没有测试更坏。同类的还有 `unique_path`：它现在只是**纯计算**，
                真落盘走 `reserve_unique_path`（`O_EXCL` 原子占位，返回即占住）。
clip.py         Win32 多选图片框 + 剪贴板取图（含 BMP→PNG 无损转码）+ 选文件夹
                ⚠ 「浏览…」（选保存文件夹）**修了三轮才对**，别再把中间某一版当成"已修好"：
                ① r319 只修了导出名——`SHGetPathFromIDListW` 真身在 **shell32 不在 ole32**，而
                  `ctypes` 的属性名是**调用时**才解析的，于是编译与导入全绿、点下去才抛，又被 `except`
                  咽成 `None`，与"按了取消"同形、日志零线索（体检报告 S1）。**对话框照旧不弹。**
                ② r327 才找到挡在前面的那条：`BROWSEINFOW.pszDisplayName` 声明是 `LPWSTR`，
                  直接把 `create_unicode_buffer(260)` 赋给它，ctypes 在**赋值那一刻**就 TypeError，
                  `SHBrowseForFolderW` 根本没被调到（真机凭据：`debug.log` 09-29 15:42:56 起连点 8 次
                  全是 `clip_err='pick_folder TypeError: incompatible types, c_wchar_Array_260…'`）。
                  加上 `ctypes.cast` 后旧树形框才真弹出来。
                ③ r328 换成领导要的那种窗口：`IFileOpenDialog` + `FOS_PICKFOLDERS`（带地址栏和
                  「选择文件夹」按钮），旧树形框 `_pick_folder_tree` 留作退路，两条失败原因都写进 `clip.last_err`。
                  日志 `18:03:18 pick_folder -> None clip_err=''` = **弹出来了且干净地按了取消**
                  （取消与"做不到"分开是 S1 定下的规矩，做不到时状态栏也会说一句）。
                  仍未取到的凭据：**一次都没有"选中并返回路径"**——真换一次目录才算它端到端验过。
                新增两道离线守卫：`tests/test_clip_dll_symbols.py`（写错的导出名）、`tests/test_clip_dib.py`（DIB 打包）。
guihelp.py      GeUserArea 挂载兼容层（AddUserArea + AttachUserArea 两步式）
config.json     用户配置（API 地址、Key、布局状态）——**永远留在插件目录，不随数据目录搬**
                老键 `models` / `slot_roles` / `prompt_templates` 没有任何代码读（套话 r263 起换成内置合同），
                **r320 起连默认值都删了**；你盘上那份里若还留着它们，会被原样带着走、不影响任何东西（不主动删用户文件）。
history/        出图结果 + history.json（记录）。refs/ 粘贴与导入的参考图。
                **r277 起这两坨可以搬到自选文件夹**：设置 → 「出图保存」→ 浏览选目录，
                换目录时会问一句要不要把现有文件搬过去。**选「不搬」列表会先空掉**（账本 `history.json`
                就在 `history/` 里，不搬等于指向空账本），老记录老文件都在原地，**把路径改回去就看得见**。
                没设置过就还在插件目录里。细节见 `docs/integrations.md`「数据保存目录」。
resources/      工具条图标（7 张 `.tif` + 禁用态 `dim/`）与历史圆点 `dot_*.png` —— 只有这些是插件运行时要读的。
                其中**四张** `folder_open_n/s.tif` + `folder_closed_n/s.tif`（历史组行的文件夹图标：
                展开=空心 / 折叠=实心 × 普通行底 / 选中行底，**13×12**）由 `tests/make_hist_icons.py`
                烘那张**量出来的 13×12 灰度表**（脚本顶部 `GRID_OPEN` / `GRID_CLOSED`）到我们的两种行底色。
                ⚠ 别改成"从 48×48 资源图等比缩放"：PV 在 13px 上那一份**不是**大图的等比缩放
                （侧壁 2px、上下边 1px），任何单一缩放都凑不出来 —— r329/r330 两种方法都试过、都不对。
                改行底色 `COL_BG` / `COL_HIST_SEL` 要回来重跑这个脚本。
                ⚠ 对标 Picture Viewer 用的那批参考截图（64MB / 441 个文件，代码一行都不读）**r320 挪出了插件目录**，
                现在在 `C:\Users\LLLL\Documents\ai_imggen_ref\pv_native\`；三个图标生成脚本的输出路径已跟着改过去。
tests/          十三个离线测试（test_api / test_async / test_preview / test_drawmsg_paint /
                test_hist_scroll / test_clip_dll_symbols / test_clip_dib / test_dbg_dedup /
                test_peek_ref / test_popup_anchor / test_slot_key / test_migrate / test_task_ledger）
                + 提示词穷举生成器（dump_prompt_cases.py）+ 图标脚本（make_icons / make_hist_icons）+ stub c4d
                ⚠ 静态守卫类（test_drawmsg_paint / test_task_ledger / test_hist_scroll 第 25 组）
                都做过 **mutation 验证**：撤掉被守的那处代码必须报红。改守卫本身时照做，
                方法与三条踩过的坑见 `tests/test_task_ledger.py` 文件头 + `AGENTS.md` 元红线。
```

## 版本约定

改**可观察行为**就要升版本号，且 `dbg("=== import rNN ===")` 与 `SetTitle("... rNN")` **两处一起改**（r60 曾漏改 import 导致两边不一致）。当前版本以 `grep -n "SetTitle" ai_imggen.pyp` 实测为准，文档里不写死。
