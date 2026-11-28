# AGENTS.md — ai_imggen（AI 生图工作台 C4D 插件）

## 定位
C4D 2026 的 Python 插件：中转站生图 + AB 对比 + 历史。UI 对标 C4D 原生 Picture Viewer（像素级对齐）。

## 接到任务后的第一件事（用户是新手，别让他挑文件）
- 用户只会说"我要改 XX"。**你自己对照下面的「深入文档」表挑该读的那一本**，不要反问用户该看哪个文件。
- 动手前用一句话回报你拿到了什么约束（例如"已知：改 .pyp 要重启 C4D；相关列宽逻辑在 HistColumnArea"）——用户据此判断你有没有真读到东西。
- **不要整读 `PROGRESS.md`**（它只是索引，正文按版本区间拆在两处：已结案的挪进了 `docs/_archive/progress/`、仍是现役的留在 `docs/progress/`），也不要整读 `debug.log` 全文、`resources/`。用户问"某一版改了什么"时：先查 `PROGRESS.md` 那张表定位区间文件，再 `grep -n "^rNNN（"` 拿行号按区间读。

## 红线（每次会话都必须看到）
- **改 `.pyp`/`.py` 必须完全退出 C4D 再重开**。常驻进程不热重载，旧代码继续跑 = "改了没生效"。只改 `resources/*.tif` 不用升版。
- **UI 效果一律靠用户在 C4D 亲验**。无头跑不了 GeDialog（`c4dpy` 卡许可证），只能 `py_compile` + stub import 验语法。没验过的改动**不许在文档里写成已完成**。
  唯一能自动验的是逻辑层 —— 接线清单在下面那张表里，**改完对号入座**。

### 接线清单（改了什么 → 必须跑哪个 → 它管的错）

| 改了什么 | 必跑 | 它管的错（这才是跑它的理由） |
|---|---|---|
| `api.py` 出图路（`generate_async` / `_gen_payload` / `_items_to_blobs` / `_product_items`） | `test_api` + `test_async` | 提交→轮询→成功/降级/取消/404 宽限/超时/连续错上限；**请求体不带 `n`**（comfly 的坑参数） |
| 任务号台账（`on_task`/`tid_out` · `record_task`/`drop_task` · `_atomic_write_json` 的临时名 · `_work_gen._job`） | `test_task_ledger` | **钱已经扣了、凭据还在不在**。第 3 组用 `KeyboardInterrupt` 模拟进程被硬中断；第 4 组 8 线程共写 |
| 历史列表几何 / 行号映射 / 落盘（`HistColumnArea`、`_load_history_ui`、`_save_hist`） | `test_hist_scroll` | 溢出判定/偏移夹取/滚轮方向/点击与绘制同源/占位行对账/列宽校验/写失败标记 |
| 任何自绘区（`DrawMsg`）**与画布纵向裁切**（`PreviewArea._draw_rect`） | `test_drawmsg_paint` | 绘制行被吞（r289，编译过测试绿但区是黑的）；**纵向不裁**（r293「卡图族」的根） |
| 模态弹窗位置（`_popup_xy` / `_popup_xy_hist_row` / `_popup_xy_hist_list` / `_open_modal` 的 `anchor`） | `test_popup_anchor` | 选中行滚出视口要夹回来、取不到锚点退回通用位置、清空框按拖出来的偏移落点。偏移常量 `_POPUP_HIST_LIST_DXY` / `_SETTINGS_XY` 进了断言 |
| 参考槽双击看大图（`_peek_ref` / `_peek_exit` / `_peek_drop` / `SlotCell.InputEvent`） | `test_peek_ref` | 退出必须还原进入前那六项、作废后不许再恢复、三连点幂等 |
| 槽位按键分发（`_on_key` / `_Z_CHANS` / `_V_CHANS`） | `test_slot_key` | 裸 V 不许粘贴、`BFM_INPUT_MODIFIERS` 读不到(-1) 也不许粘贴、裸 Z 与 Ctrl+Z 都放行 |
| `preview.py` 缩放 / 平移 / AB 尺寸匹配 | `test_preview` | `vis_bmp` 取哪张、A 换算成"显示宽等于 B"的百分比、上下限夹取、`clamp_off` 按可见那张夹 |
| `clip.py` 的 Win32 调用 | `test_clip_dll_symbols` | `ctypes` 的导出名是**调用时**才炸的，`py_compile` 与 import 都拦不住（r319 就这么静默到运行时） |
| `clip.py` 的 DIB→BMP 打包（`_dib_to_bmp`） | `test_clip_dib` | 像素起点/调色板长度/位域掩码（r326「花图」）。DIB 字段偏移相对 DIB 本身，没有 14 字节文件头 |
| `dbg` / `_LOGGED` / `_LOG_MAX` | `test_dbg_dedup` | 去重计数不许冻住（r319 第一版把赋值写在提前 return 之后） |
| 「换保存目录」（`_migrate_data` / `_count_data` / 那颗「浏览…」） | `test_migrate` | 全项目**唯一会删整个目录**的路径；同名同大小但内容不同必须停手 |
| **新写 / 改任何一条静态守卫** | 见下面「元红线」 | 守卫本身是不是假的 |

> **r341~r344 拆分地图**：改下表符号 = 改对应模块，接线清单该跑的测试不变。主文件一律
> `from xxx import *` 原样拿回；`dialogs.py` 要读 `AiCmd`/`HistColumnArea`，靠主文件那句
> **`dialogs._bind_host(globals())` 登记现取——这句登记不许删**（`.pyp` 不能按名 import、
> 反向 import 是循环引用；登记的是活字典，后进来的符号也取得到）。`areas_simple`/`hist_area`
> 对主对话框全走 `self.owner.xxx` 运行期现取，**没有** `_bind_host` 那类登记。
>
> | 模块 | 住着什么 |
> |---|---|
> | `uiutil.py`（r341） | `dbg`、全部 `ID_*`/`COL_*`/`TOOLBAR_*`/`COLW_*`/`SLOT_ROLES` 常量、绘制原语 `_pen`/`_text`/`_rect`/`_dot`/`_capsule`、`load_bmp`/`_norm_colw`/`_unit_cnt`/`_unit_word`/`_err_once`/`_as_xy`/`_xy2`/`_area_org`/`compute_hist`/`_is_inside`/`_use_offscreen`、`SizedArea` |
> | `dialogs.py`（r342） | `NameDialog`/`DeleteDialog`/`ConfirmDialog`、`_popup_xy` 族/`_open_modal`、`_POPUP_*`/`_SETTINGS_XY` 偏移常量 |
> | `areas_simple.py`（r343） | 9 个自绘小控件：`SlotCell`/`FreeChkArea`/`BalanceLabelArea`/`HistLabelArea`/`IconBtnArea`/`SetBtnArea`/`ToolBarFiller`/`HSplitLine`/`ZoomLabelArea` |
> | `hist_area.py`（r344） | `HistColumnArea` + `_DEL_CHANS`（`_ESC_CHANS`/`_KEY_LOGGED` **没搬**，消费方是主文件 `_on_key`） |

- ⚠ **跑测试一律用 `PYTHONUTF8=1 python tests/xxx.py`**：断言消息是中文，控制台默认 GBK 会把失败原因糊成乱码（r338 排 mutation 时就是这么瞎猜了一轮）。
- ⚠ **判断"全绿"只看退出码**：`test_api` 会起本地假 HTTP 服务，它的连接噪音会打到 stderr，用 `2>$null` 收输出会**连 unittest 自己的结论一起吞掉**（r339 据此误判过一次 FAIL）。反过来更重要：**全绿只说明"没报错"，不说明"它在守什么"** —— 见元红线。

### 元红线（r339 立，优先于上面每一条测试纪律）

**新写或改一条静态守卫，必须做一次 mutation 验证：把被它守着的那处代码改回原样，它要报红。**

2026-10-02 那次审查实测：`test_task_ledger.py` 第一版里**三条守卫是假的**（把 P0-1/P0-2/P0-3 的修复撤掉，测试仍然全绿），r340 那轮又抓出**三条**。六个原因值得记住，它们是同一族错误——**用文本近似代替结构判断**：

1. **探针本身会假绿** —— mutation 脚本 `io.open(p,"w").write(...)` 没有 `with`/`flush`/`fsync`，Windows 上内容还在用户态缓冲里，测试读到的是**没被改过的旧文件**。最坏的地方是你会因此去"修"本来正确的守卫。
2. **别用文本搜索找代码** —— 注释里提到一个名字 ≠ 代码里有它。查 `_tasks_lock` 命中了它自己那句注释；查 `== _t` 命中了它自己 docstring 里的 `` `tasks[k] == _t` ``。**一律走 `ast`**（`ast.Call` / `ast.Compare` / `ast.Subscript`）。
3. **mutation 的定位文本要精确** —— 写 `old="on_task=_note_tid"` 会先命中**上面注释里**同一串字面量；写 `old="self._show_entry(self.history[self.hist_sel], 0)"` 会先命中 3600 行 `_delete_selected` 里的**原有**同名调用。两次都是"mutation 打了空气、守卫根本没被测到"。
4. **列进 mutation 表 ≠ 有守卫** —— r340 把两条（F 的 `force=True`、D 的 prompt 上限）列进了表，跑出来是"绿"，查下去是**根本没写断言**。列进表只说明"我想防它被改回去"，防住要另有一条断言。
5. **时间阈值别单独用** —— r340 有一条用"8MB 畸形 JPEG < 1.5 秒"判"步数上限生效"，mutation 报绿：本机实测**关掉上限只要 0.452 秒**（Python 3.14 快得多），阈值根本没区分度。改成**相对判据**（"输入放大 8 倍、耗时不许跟着涨"：走上限比值≈1、逐字节扫比值≈8），对机器快慢不敏感，再加一条绝对上限兜底。
6. **弱判据会被自己人骗过** —— 同 r340：守卫写成 `"PROMPT_LOG_MAX" in unparse(函数)`，而截断分支里那句 `dbg("…上限 %d 字" % api.PROMPT_LOG_MAX)` 也含这个常量，判断被改成 `if False:` 照样命中。要断的是"**比较节点真的拿它当阈值**"，得去找 `if` 的 `test` 节点。
  **r337 起 `test_hist_scroll` 第 25 组是同一招的第二个用例**：拿 `ast` 断言**跑不了的接线**——
  `Timer` 里 `refetch` 支必须在 `_gen_pid` 迟到筛选之前、不许碰 `busy`，`InitValues` 必须真调了
  `_refetch_interrupted()` 且排在 `_load_history_ui()` 之后。改这几处（或以后给任何无头跑不了的回调接线）
  后再跑 `python tests/test_hist_scroll.py`。四条反向用例（删分支/换顺序/加 busy/不接线）验过都红。
  ⚠ 它只保证"线接对了"，**控件刷新没生效照样查不出来**，那半边仍然要真机。
- **"数几条记录"与"说这一组还是这条"各只有一个出口**：`_unit_cnt()`（r337，计数）与 `_unit_word()`
  （r338，量词）。判据与列表组行**是同一条**（`len(results)>=2` 就是一组）。
  在文案里各数一遍、各判一次 = 下一次"怎么还是条不是组"。`test_hist_scroll` 第 26 组末尾那条循环
  就是钉这两个函数与判据不许漂。
  同理**"分辨率"那一列只报真实像素**（记录里的 `dims`，`_work_gen` 落盘时写的），读不到文件就说 `—`，
  不许退回 `e["size"]`（那是下拉框的请求值 "2K"）。
- **排 UI 尺寸/坐标问题先看 `debug.log`**（项目根，与 `.pyp` 同级；各 `DrawMsg` 打了真实像素、`InputEvent` 打了坐标），比截图判读可靠。确认加载版本看最后一条 `=== import rNN ===`。
- **别猜 C4D API 名字**。本 build 缺一批常量和 API；先 `dbg` 打 `dir()` / 返回值 / 坐标，**一次重启换一个确定事实**，不要连猜三轮。缺常量一律 `getattr(c4d,'X',None)` 守卫，缺即不介入、不误伤正常输入。
  `dir(c4d)` 这类全量扫描、覆写 `GeUserArea.Message`，一律**不许进消息/绘制回调**，要探就放 `InitValues` 只跑一次（下一条是它在导入期的版本，代价同样实测过）。
- **排"打不开 / 没反应"，第一个问题永远是「多点一次会怎样」**（零成本取证：不重启、不用他懂技术）。r283~r285 那次症状就是"本进程第一下点不开、第二下正常"，日志特征 `AiCmd.Execute 首次开` 有、`CreateLayout begin` 没有；真凶 = **导入期对懒加载 `c4d` 成批 `getattr`**，r286 删除后已修。**别把"多点一次就好"记成环境限制** —— 我据此先冤枉了探针、又冤枉了 `Open()` 参数，白跑两轮。
- **导入期不许扫 `c4d`/`gui` 的属性**。`dir()` 全量、成批 `getattr` 都不行：属性是懒加载的，导入期动它轻则把 `Open()` 弄成"返回成功但不建窗口"，重则模块加载直接废（r283 那 7 次重启连 `AiCmd.Execute` 都没打）。要探就放 `InitValues` 只跑一次，回调里只做已验证的轻调用。
- **"某回调 0 命中"先怀疑名字写错了，再下环境结论**。r211/r217/r282 挂的 `GeUserArea.Resize` 一直是空挂——
  SDK 里真名是 **`Sized(self, w, h)`**（"Called when the user area is resized"，推荐在里面 `Redraw()`），
  `GeUserArea` 压根没有 `Resize`。这个错名让我把"本 build 不发尺寸事件"当成硬限制写进文档，绕了三轮。
  同理 `LayoutChanged(id)` 是"某个动态 group 结构变了"的通知、`GetVisibleArea(scrollgroup)` 是**滚动组**可视区，
  都不是整窗重绘/窗口尺寸入口。**挂回调或探 API 前先对一遍 `developers.maxon.net/docs/py/2026_1_0/`。**
- **`except` 里必须显式打日志**。`traceback.print_exc()` 不进 `debug.log`，异常在事件回调里被静默吞 = 整块功能失灵且查不到原因。一个 `try` 别堆多个绘制副作用（设字体抛异常会连带跳过设色）。
- **改可观察行为要同步升版本号**：`dbg("=== import rNN ===")` 和 `SetTitle("... rNN")` 两处一起改。
  **定号之前必须现场重跑** `grep "=== import r" debug.log | tail -1`——领导常在我们编辑的间隙重启 C4D，本轮开头读到的号过一小时就是废信息（r261/r262 各犯一次，把已加载的号又塞了一批改动）。
- `GeUserArea` 实例**必须挂成 owner 属性**（临时对象被 GC → 控件消失）。
- **分配新控件/group ID 前先 grep 现有常量**：同对话框内 group ID 与控件 ID 同值会导致权重加载与命令路由错乱。
- 任何状态锁（`busy` / 计时 / 互斥）**成功、失败、异常每条退出路径都要复位**，否则单例面板救不回来、只能重启 C4D。
- **`config.json` 与 `history.json` 各只有一个写盘出口**（r326 起）：`MainDialog._save_cfg(why)` / `_save_hist(why)`。
  绕开它俩直接 `api.save_config` / `api.save_history`，就是把体检报告 S2（读失败=没配置→下一次写把真配置抹掉）
  和结构性 2（写失败后回读覆盖内存）重新装回去。加新写点**只允许调这两个**，`why` 是给日志认的那一句。
  同理 `CreateLayout` 末尾的 `_ui_caches_reset()`：**任何"只在变了时才调控件"的差异缓存必须在那儿登记一行**，
  否则就是下一个 S5（状态挂在常驻对话框上、控件每次开窗被重建）。
- UI 微调别自己"激进"：领导说"图标小点"是相对当前撑满而言，不是让你持续往小改。拿不准就一次挪一档，或保持当前值先问。

## 深入文档（细节一律在这，本文件不重复）
| 文档 | 讲什么 |
|---|---|
| [README.md](README.md) | **对外首页（用户向）**：装 / 首次配置 / 出图流程 / 隐私 / FAQ / 英文段。改功能或版本时同步它 |
| [docs/dev-notes.md](docs/dev-notes.md) | **开发向**：原 README 的技术内容——测试清单、接线表、排障入口、目录说明 |
| [CHANGELOG.md](CHANGELOG.md) | 对外更新记录（发版时改；内部流水账仍在 `PROGRESS.md`） |
| [tools/build_release.py](tools/build_release.py) | 一键打包给别人用的 zip。**默认输出到 `%USERPROFILE%\WorkBuddy\ai-imggen-dist`**，不能输出到本插件目录内——C4D 递归扫描 plugins，第二份 `.pyp` 会被重复注册 |
| [tools/check_secrets.py](tools/check_secrets.py) | 提交前扫密钥。`config.json` 里有真实 Key，**永远不许进 git** |
| [docs/c4d-api-reality.md](docs/c4d-api-reality.md) | **本 build API 现实**：缺哪些常量、坐标语义、键盘与悬停事件真相、ctypes 规则、绘制陷阱 |
| [docs/ui-layout.md](docs/ui-layout.md) | 现役布局骨架、网格权重铁律、间距三层级 API、边框、ID 纪律、现役类 |
| [docs/preview-viewer.md](docs/preview-viewer.md) | 大图查看器：缩放语义、滚轮吸附、平移夹框、对比模式、导航器、白边族根因 |
| [docs/history-panel.md](docs/history-panel.md) | 历史面板：列模型、拖线平移模型、滚动（滚轮+胶囊+列宽扣减）、真裁切、状态圆点与 alpha、成组折叠、占位行 |
| [docs/integrations.md](docs/integrations.md) | 中转站与限流、**出图全走异步轮询（含"停止按钮为何被去掉"、降级、同步为何走不通）**、`MODEL_CAPS` 与 `res_mode`、**内置提示词合同（动态图号 + 反向提示）**、多张拆发、账单、prompt/相机存储纪律、剪贴板三格式、图标资源硬规范 |
| [docs/prompt-cases.md](docs/prompt-cases.md) | **六个参考槽所有摆法各自发出去的提示词**（自动生成的穷举表 + 代表全文；`tests/dump_prompt_cases.py` 重跑更新） |
| `PROGRESS.md` | 逐版流水账的**索引**（正文在 `docs/progress/rNNN-rMMM.md`，已结案的段落已挪进 `docs/_archive/progress/`），**所有"哪一版改了什么"只在这里查** |
| `BLOCKED.md` | 环境硬限制（已实测、不再尝试）+ 未决项 |
| [docs/audit-2026-09-26.md](docs/audit-2026-09-26.md) | 一次性体检报告（r317）：已改 8 条 / 待拍板清单（按"你最容易撞上"排序）/ 这个 build 做不到的事 / 建议的重启批次 |
| [docs/audit-2026-09-27.md](docs/audit-2026-09-27.md) | 第二次体检（交账于 r318）。**09-29 追记那张表是"哪条修在哪一版"的唯一入口**：第 0 轮 4 条于 r319、死代码与 `pv_native` 于 r320、**剩下的 B/C 两组于 r326~r328 清完**（含「浏览…」那条——它实际修了三轮，r319 只换对导出名）。仍没做的三条也写在同一张表末尾：per-record 账单要探端点、worker 共写只挪了一处、其余 130 多处静默 `except` |
| `SPEC.md` | 原始规格存档：作废/停用项在条目内标注（如项3 的套话 r263 停用）；有新待办再追加 |

## 当前状态
- 代码版本：以 `grep -n "SetTitle" ai_imggen.pyp` 实测为准（本文件不写死，避免每次升版都过期）。
- **每次收尾前核对这两者是否一致**：`grep -n "SetTitle" ai_imggen.pyp` 的号 vs `grep "=== import r" debug.log | tail -1` 的号。
  一致 = 代码已被真机加载（但仍可能要他确认像素）；**落后 = 最新一版根本没跑过**，文档里不许写"已验证"。
- 未决项与已知失效功能全部记在 `BLOCKED.md`，本文件不维护状态清单。
