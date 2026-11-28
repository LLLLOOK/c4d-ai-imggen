# 本 build（C4D 2026.0.0）的 API 现实

> 受众：任何要改这个插件的人或 AI。这里记的都是**实测与本机文档不符**的地方。
> 踩之前先看这页，比猜三轮省时间。

## 铁律：别猜 API 名字，先探针

本 build 有一批 API **不存在或语义反直觉**。历史教训：坐标类问题连错三轮（`GetMouseState` → `GetGlobalOrigin` → `Screen2Local` 语义），最后靠打 `dir()` 与返回值日志才定位。

正确姿势：在 `dbg` 里记录「某 API 是否存在 / 返回什么形状」，**一次重启换一个确定事实**，不要一次改三处然后猜哪个生效。

访问可能缺失的常量一律用 `getattr(c4d, "X", None)` 守卫，缺就整体不介入（别拿默认值硬上，会误伤正常输入）。

### 导入期与回调都不许扫 `c4d` / `gui` 的属性（这一节写错过两次，现在是第三次）

同一段历史三个版本的说法，前两个都错，列出来是为了别再犯：
- **r283~r284**："在 `Message` 回调里 `dir(c4d)` 建反查表，把插件开崩成一片空白" —— 错。r284 删干净探针后症状 3/3 复现。
- **r285**："真凶是 `Open(..., -3, -3, 1400, 900, SUBID_MAIN)` 这个参数" —— 也错。换成 `-1,-1` 第一下照样不开
  （`Open` 返回 `ok=True`、`CreateLayout begin` 仍 0 行），只多造出一个"初始窗口很小"的副作用（见 `ui-layout.md`）。
- **r286（当前结论，**09-23 16:45 真机坐实**）：拿 `file-history` 里 **r282 的快照**（最后一次能开的那版）逐行 diff 到现役 ——
  r283 只**新增 150 行、删 3 行**（删的就是两处版本号），所以不是"删错了"；这 150 行里唯一在 `Open()` **之前**
  执行的就是**导入期**那段 `_MSG_KEYS` + `_build_msg_names()`（对懒加载的 `c4d` 连做 26 次 `getattr`），
  其余（看门狗 / `InitValues` 取证 / `Message` 取证 / `_area_org`）全在 `CreateLayout` 之后，拦不住开框。
  时间线对得上：r249~r282 共 27 次会话第一下全开；10:29 起 r283 的 7 次重启**连 `AiCmd.Execute` 都没打**
  （= 导入本身没走完的形态）；10:37 后退化成"有 Execute、没 CreateLayout"。
  → 本页那句"`hasattr(gui, X)` 在导入期不可靠"的延伸结论就是：**导入期根本不该扫模块属性**。r286 已把那段整块删除。
  **坐实的凭据**：r286 真机只点一次就开框，且 `CreateLayout begin` 落在 `首次开 ok=True` **之前** —— 说明第一回
  `Open` 就建了窗，r286 加的"自动开两回"兜底根本没轮到出场。初始尺寸同时回来（`顶栏 filler：1128x28` vs r285 的 272x28）。
  **那次崩框的原始日志留档在 `docs/_archive/debug-2026-09-23-r283崩.log`（1.2MB，别整读，按需 grep）**——
  上面那些"哪一版哪次重启打了什么行"的判据都是从这份里数出来的，删了就再没有第二份。

三条规矩（结论没变，变的是证据）：
1. **回调（`Message` / `DrawMsg` / `InputEvent` / `Timer`）里只准做已验证存在的轻调用**；一次性取证放 `InitValues`。
   **别踩反方向**：不是"回调不能做那就导入期做"——导入期同样不许 `dir()` 全扫或成批 `getattr` 懒加载模块。
   要常量就在**用到的那一处** `getattr(c4d, "X", None)` 单独取，缺即不介入。
   ⚠ **这条规矩在 `preview.py` 上被破了 33 个版本没人发现**（r319 才撤）：那文件模块顶层有一句
   `OV_LINE = _theme_rgb(("COLOR_PANEL_BORDER", ...), (70,70,70))`，函数里对 `c4d` 连做好几次 `getattr`
   再 `GetColorRGB`，而 `ai_imggen.pyp:25` 的 `import preview` 就会执行它。产物 5 个常量
   `OV_LINE/OV_BG/OV_SEL/OV_TAB_H/OV_TABS` **全仓零引用** —— 拿导入期的高风险换了 0 收益。
   **可复用的查法（不用 C4D、不用重启）**：拿 `ast` 只看模块**顶层**语句里对 `c4d`/`gui` 的属性访问，
   有输出就是破了这条：
   ```python
   t = ast.parse(io.open(fn, encoding="utf-8").read())
   [(n.lineno, ast.unparse(s)) for n in t.body
    if isinstance(n, (ast.Assign, ast.Expr, ast.If, ast.Try))
    for s in ast.walk(n) if isinstance(s, ast.Attribute)
    and isinstance(s.value, ast.Name) and s.value.id in ("c4d", "gui")]
   ```
   跑出来 `preview.py` 改前 1 处、改后 **0 处**；`ai_imggen.pyp` 本来就是 0（r286 那次清理没被污染）。
2. **绝不在 `GeUserArea` 上重写 `Message`**——本页「事件派发」节早就写着"重写 `Message` 会断掉自绘控件的绘制派发"。
3. 探针加完，**先想一遍"这条最坏情况卡在哪"**：卡在开框路径上 = 可能整窗打不开。
   r284 起三条取证全在 `InitValues`（开框跑一次，实测无害）。

### 回调名要对着 SDK 查：`GeUserArea` 的真名是 `Sized(w, h)`，没有 `Resize`（r288 定案）

**这一节原来的结论是错的，错在一个名字上。** 曾经写着"本 build 的 `GeUserArea.Resize` 不被调用"，
并据此把"尺寸变化只能 `Timer` 轮询"定成硬限制。查 `c4d.gui.GeUserArea`（SDK 2026.1）后：
- **`GeUserArea` 没有 `Resize` 这个方法**；尺寸回调真名是 **`Sized(self, w, h)`**（"Called when the user area is resized"），
  文档推荐的补绘做法正是"在 `Sized()` 里调 `Redraw()`"。r211/r217/r282 挂的 `Resize` 三次全是空挂，
  日志 0 命中是**我们写错了名字**，不是环境缺能力。r288 已全部改成 `Sized`。
- **`LayoutChanged(id)` 不是整窗重绘入口**：语义是"通知某个**动态 group** 的结构变了"（配 `LayoutFlushGroup` 用）。
  真机无参调用报 `TypeError: Required argument 'id' (pos 1) not found`。r287 误用过一次，r288 撤掉。
- **`GetVisibleArea(scrollgroup)` 是滚动组的可视区**，不是窗口尺寸：所以 310 宽的小窗和 1128 宽的正常窗
  返回同一个 `{'x1':0,'y1':0,'x2':310,'y2':68}`。**别拿它做尺寸签名。**
- **仍然成立的一条**：`GeDialog.Message` 在面板完整可用的会话里 0 命中（13:45 那次，生成/设置窗/余额日志都在）。
  这条现在只按"实测未命中"记，**不再升级成"本 build 收不到对话框消息"**——上面那条 `Resize` 的教训就是
  "0 命中"最便宜的解释往往是名字/签名不对，而不是环境没有。r132 那个键盘探针继续留着（它不伤），
  但要再动它，先对着 SDK 核签名。

## r326 挂上的两处探针：一处已定案、一处还挂着

按本页铁律"一次重启换一个确定事实"，这两处**都没有猜**，走的是守卫 + 只报一次日志的写法。
下表**最后一行仍未定案**，别当成"都查完了"。

| 事 | **结论** | 凭据 |
|---|---|---|
| `BaseBitmap.Resize(w,h,flags)` 在不在 | **不在**。r326 真机日志：`hist 缩略图：本 build 的 BaseBitmap 没有 Resize` | 所以缩略图降尺寸改成 `Init` + `GetPixel`/`SetPixel` 自己采样（见下条） |
| `GeDialog.Close(self)` 会不会被回调 | **已定案：不会。空挂。** `InitValues` 每次开窗都打 `GeDialog.Close 在否=True`（方法确实存在），但 r326~r332 全程日志 `MainDialog Close` **0 命中**。09-30 12:00 那次是**决定性一发**：`12:00:40 GENPHASE 轮询…继续等`（正有一单在跑）→ `12:00:44 AiCmd.Execute 非首次 + CreateLayout begin`（他关了面板又重开），中间和之后都没有那句 —— 原来并列的两种解释里 ②"他没在生成中关过窗"被排除，只剩 ①**本 build 不走虚函数覆写** | 别再往 `Close` 里挂任何清理。要知道"窗还活着吗"只能自己在 `Timer` 里判（或按 `busy`+`_gen_pid` 推），**关窗那一刻我们没有任何通知** |

### 位图缩放：本 build 只能自己采样（r327 定案）

没有 `Resize`，但 **`bitmaps.BaseBitmap().Init(w,h,depth)` + `GetPixel` + `SetPixel` 三件套可用** ——
这条不是猜的：`.workbuddy/tmp/export_pv_icons_v1*.py` 那批**在 C4D 脚本管理器里跑通过**的脚本
就是用它们逐像素拷图的（还用到 `GetBt()` / `AddChannel()` / `GetClonePart()`）。
所以 `HistColumnArea._shrink()` 走这条路把 4K 图采成 16px 缩略图。
⚠ 副作用要知道：**降过尺寸的位图不能再当"这张图多大"的依据** ——
`GetBw()` 拿到的是 16，不是 4096。要看真实尺寸得在解码当场另记一份（本项目是 `owner.hist_dims`）。

### 字母键的 `BFM_INPUT_CHANNEL` 给的是 ASCII 大写（r327 定案、r328 复验）

`按键[slot0] ch=86 val=1` —— 86 = 字母 **V**。所以字母键不用探键码表，`ord('Z')=90` 就是 Z。
这条已经**反向复验过**：按这个推断把撤销绑到 90，r327 真机日志就打出
`按键[slot2] ch=90 val=1` → `撤销参考图 触发（ch=90 来自 slot2）`，一次中。
（对比：功能键走另一套，Esc=61723、Delete=61823，从 61856=F1 连排。
 另外日志里还见过 `ch=61456`(0xF030)，**没定案**、别当键用。）

### 修饰键：`c4d.BFM_INPUT_MODIFIERS` **在**；**只分得出「有没有按」，拆不出是哪一位**（r328 探、09-30 定案）

探针那条 `修饰键探针: c4d 常量=['BFM_INPUT_MODIFIERS', …] gui 函数=[] BFM_INPUT_MODIFIERS=1768975727`
定住了两件事：① `gui` 里**没有** `GetInputMod` / `GetInputModifiers` / `CheckKeyboardMod` 这类函数；
② 但键盘消息里**有** `BFM_INPUT_MODIFIERS` 这个字段可以 `msg.GetInt32()` 读。
所以 Ctrl 是能读的。**09-30 两组真机反例把能证的部分证完了**：
裸 Z → `mods=0`，Ctrl+Z → `mods=258`（同日 Ctrl+V 也是 258）。
可证的是：**`mods` 可靠地区分「有没有按修饰键」**（r330 的 Ctrl+V 判据就是 `mods > 0`）；
**不可证的是哪一位是 Ctrl** —— 258 = 256+2，两个候选位都没有反例（从没采过 Alt+? / Shift+? 的样本）。
别拿"通常是 2"当结论（r257 把 F6 当 Delete 就是这么翻车的）。
两条实操结论：① 需要"按了修饰键"的绑定用 `mods > 0`，**不要用 `mods != 0`** ——
读失败时这 build 的代码里是 `-1`，非零会把"读不到"当成"按了 Ctrl"；
② Z 与 Ctrl+Z **两种都放行是定案、不是欠账**（他 09-30 明说"按 Z 可以撤回"，裸 Z 有用；
写死某一位反而可能把他现在能用的那一下挡掉）。

### `GeDialog.Timer()` 的返回值**不生效** —— 关掉它只能自己加闸（r336 实锤）

C4D 文档说定时器回调返回 `False` 就停止派发。**本 build 不看这个返回值。**
凭据是 r335 那次自伤：`SettingsDialog.Timer` 收尾写 `return n < 2`，打算跑两拍就停，
真机日志 `设置窗 取消预选 第N拍` **一路打到第 160 拍** —— 每 200ms 把地址框清空重填一次，
用户正在打字都会被抹掉。r336 的写法是三重收口，**三条都要**：
① 自己维护一个 `_unselect_done` 旗子，做完之后回调开头直接 `return`（定时器再响也不干活）；
② 显式 `self.SetTimer(0)` 请求关掉；③ 返回值照旧给 `False`（哪天它生效了也不冲突）。
推论：任何"跑 N 次就停"的定时器都按这个模式写，**别信返回值**。
顺带一条同族的：`Timer` 每拍都在跑，所以它里面**只准放已验证的轻调用**（本页开头那条红线），
本项目拿它做尺寸看门狗与 `last_pos` 记录，都是实测过的。

### 选文件夹：本 build 只能自己调 COM（r328 定案，附虚表槽号）

`c4d.storage` 里**没有任何选目录的接口** —— 凭据是 `debug.log` 里 `storage 选目录 API: []` 共 8 次采样。
所以走 Win32。两种窗口不是一回事：
`IFileOpenDialog` + `FOS_PICKFOLDERS` = 带地址栏/面包屑、底下有"文件夹:"输入框和「选择文件夹」按钮
（领导 09-29 指名要的那种）；`SHBrowseForFolderW` = 老那棵"浏览文件夹"树。现役走前者，后者留作退路。

用 ctypes 手搓 COM 的三条硬知识（都在本机验过，不是抄的）：
- **必须先 `CoInitializeEx`**。不初始化就 `CoCreateInstance` 返回 **`0x800401F0`（CO_E_NOTINITIALIZED）**。
  而 `S_FALSE(=1)` 表示"这个线程早就初始化过了" —— 那种情况下**不许** `CoUninitialize`，
  否则会把 C4D 自己的 COM 关掉。
- ctypes 没有 comtypes 的自动绑定，得自己按**虚表槽号**取函数指针：
  `cast(obj, POINTER(POINTER(c_void_p))).contents[slot]` 再包 `WINFUNCTYPE`（第一个参数是指针自己）。
  `IFileDialog` 的槽号（IUnknown 0-2、`IModalWindow::Show`=3 之后）：
  **9 SetOptions、10 GetOptions、12 SetFolder、17 SetTitle、20 GetResult**；
  `IShellItem` 是 **5 GetDisplayName**（配 `SIGDN_FILESYSPATH=0x80058000`，返回的串要 `CoTaskMemFree`）。
  验槽号最省事的办法：**没 Show 就调 GetResult**，槽号对会返回 `0x8000FFFF` 这种错误码，
  槽号错会当场访问违例 —— 用返回值当证据，别拿"看起来能跑"当证据。
- `BROWSEINFOW.pszDisplayName` 那个坑：**`create_unicode_buffer(260)` 是 `c_wchar_Array_260`，
  赋给声明成 `LPWSTR` 的字段会在赋值那一刻就抛 TypeError**（不是调用时），必须 `ctypes.cast(...)`。
  这条在同一个函数里挡了「浏览…」整整一个版本（r319 只修了导出名，没修到这行）。

### `GetString()` 对 ComboBox 拿不到选中项文字（r327 定案，代价是一版功能空转 22 版）

`self.GetString(ID_COMBO_RATIO)` 返回**空串**。真机凭据：`debug.log` 09-29 15:51:56
`记住参数 ratio='' quality='' count=1` —— 同一句里走 `GetInt32` 的 `count` 是对的，
走 `GetString` 的两个恒空。于是 r305 加的"记住比例/画质"从加上那天起一直在往配置里写空串，
现象是"重启就回默认"，而日志看起来"记了"。
**正解：`GetInt32(cid)` 拿选中下标 → 去我们自己的候选表里反查真实值**（本项目 = `MODEL_CAPS`）。
别去试 `GetChild`/`GetString(cid, child)` 那套，这条已经定案。

## 不存在的 API（直接取会抛 AttributeError）

| 名字 | 后果 |
|---|---|
| `gui.QuestionDialog` | **别用**（现役一律走自建 `ConfirmDialog`）。⚠ **这条结论的依据打过折，别再引用旧那句"实锤"**：r278 用导入期 `hasattr(gui,"QuestionDialog")` 打出 `False`，当时写成"不存在，且 `hasattr` 判模块属性可靠"；但**同一个 r282 里这行探测 10:00 / 10:01 打 `False`、10:18 打 `True`** → **导入期 `hasattr` 判 `gui` / `c4d` 属性不可靠**（懒加载），旧那句作废。r218~r278 三处调用（`_clear_history` / 槽1 没白膜确认 / r277 换目录搬文件确认）确实一次都没弹出来过，但**根因未坐实**。→ 处置不变：是/否与通知统一用自建 `ConfirmDialog`（照 `DeleteDialog` 的模态写法，r282 起 `yes_only=True` 当通知框，**这条真机已验通**：10:21:20 `alert 走 ConfirmDialog(yes_only)` + 截图）。`gui.MessageDialog` 确实有，但领导 09-23 否了：C4D 系统那种浅灰框（标题写"Cinema 4D"、按钮带焦点框），跟自建框两套样子。 —— **r324 再更正一次，这次有统计**：全 `debug.log` 这一句探测共 **56 次 = 11 次 False + 45 次 True**，分界线在版本上（**r304 及以前恒 False、r305 起恒 True**，同一行代码、同一个 build）。结论：**`hasattr(gui, X)` 在懒加载模块上连"同版本内一致"都保证不了**，它只反映"这一刻属性露出来没有"，拿它当"API 存不存在"的证据会做出误判（r279 那次"三处调用一直在抛 AttributeError"就是这么来的）。现役仍用自建 `ConfirmDialog`，但理由换成两条硬的：**只有是/否两档**（删除框要三档）+ **不吃我们传的坐标**（见 `ui-layout.md` 弹窗位置节）。 |
| `c4d.GetMouseState` / `GetInputNext` / `GetGlobalOrigin` / `GetScreenOrigin` | 不存在 |
| `BFM_INPUT_KEYCODE` / `BFM_INPUT_ASCII` / `BFM_INPUT_CHARACTER` | **不存在**（debug.log 实测 `无此常量`） |
| `c4d.FONT_REGULAR` | 不存在 → 用 `DrawSetFont(0)` |
| `DrawRoundRect` | GeUserArea 无此原语 → 自绘只能直角 |
| `GeUserArea.SetToolTip` | 不存在，且 `MouseMove` 不派发 → 做不了原生 hover 提示 |
| `GeUserArea.ClipRegion` | **这个名字不在，但能力在**——真名是 `SetClippingRegion` / `ClearClippingRegion`（r313 的 `dir()` 探测打出来：`['ClearClippingRegion', 'SetClippingRegion', ...]`，r314 已改用真名）。r312 我按 C++ 层的 `ClipRegion` 去 `getattr`，拿到 None 就写进了"本 build 没有裁切区"这条结论，**错了半天**。同类第三次：`Resize`→真名 `Sized`、`AddCheckBox`→真名 `AddCheckbox`。→ **判"某能力没有"之前，必须先 `dir()` 扫同义词，不能只试文档/记忆里的第一个名字**。**调用形状已定：四个整数**（12:30:31 日志 `hist 裁切区 ok 形状=xy`），`rect` 那一路只是备胎 |
| `GeDialog.RestoreLayout` | 本 build 无此基类方法，调用即打断恢复 |
| `GeDialog.GetChildRect` | 不存在（r234 探针实测打 `PROMPTGEOM 本 build 无 GetChildRect`）→ **子控件矩形在真机上量不出来**，布局类问题只能靠现象判 |
| `GeUserArea.RequestFocus` | 不存在（`HISTPROBE` 打出的 `dir()` 里只有 `SetFocus` / `HasFocus`）→ 想靠它抢焦点是空转，但点过该区后键事件仍进得到 `InputEvent` |
| `c4d.CUSTOMGUI_USERAREA` | 不存在 |
| `GeDialog.AddCheckBox`（大写 B）/ `GetCheckBox` / `SetCheckBox` | **不存在，但这是大小写坑不是能力缺失**：r264 照文档写 `AddCheckBox` 直接抛 `AttributeError`，当时误判成"本 build 没有勾选框"。r265 的 `dir()` 探测翻案——**真名 `AddCheckbox`（小写 b）**，`dir()` 里同族还有 `GetBool` / `SetBool`（**没看到 `GetCheckbox`/`SetCheckbox`**，取值大概就是这两个，签名未验）。现役勾选框是自绘 `FreeChkArea`（已实测能点能切），要换原生照这几个名字试 |
| `c4d.BFM_INPUT_SCREEN_X` / `BFM_INPUT_SCREEN_Y` | **不存在**（r264 取证日志：`SlotCell[1] InputEvent ERR AttributeError: module 'c4d' has no attribute 'BFM_INPUT_SCREEN_X'`）。→ 自绘区里**拿不到屏幕坐标**。r265 曾改投 `gui.ShowPopupDialog(bc)`，**那条是错的**（见下一行）。正解：屏幕坐标只能自己问 Win32（ctypes `GetCursorPos`，r266 在 C4D 外实测返回真实坐标）。r269~270 曾用在档位框的打开位置上，**r281 随那批死代码一起删了**；要再取屏幕坐标，照同文件里 `pick_folder` 的写法来（结构体字段 + `argtypes`/`restype` 全显式声明）。 |
| `gui.ShowPopupMenu` | **不存在**（r266 实测：`getattr(gui,'ShowPopupMenu',None)` 为 None，日志 `popup 本 build 无 gui.ShowPopupMenu`）。连同下面一行 → **本 build 没有任何"弹出一个菜单"的 API** |
| `gui.ShowPopupDialog(bc)` 当菜单用 | **签名不对**：r265 实测 `TypeError: argument 1 must be c4d.gui.GeDialog or None, not c4d.BaseContainer`，`__doc__` 就一个词 `'Private.'` —— 它是"把某个 GeDialog 当弹窗显示"，不是右键菜单。**而且传错参数它不一定当场抛**（r265 日志里 idx=1/2 两次只打了"弹出"、既没 ERR 也没"返回"，卡了 22 秒才回来 = 进了某个模态循环），别拿它试菜单。 |

**注意 `BFM_INPUT_CHANNEL` 和 `BFM_INPUT_VALUE` 是存在的**——键盘事件要读这两个，不是 KEYCODE。

## 抛异常但不报错的陷阱

- 一个 `try` 里堆多个绘制副作用（`DrawSetFont` + `DrawSetTextCol`）时，前面抛异常会**连带跳过后面**。表现＝"颜色改了没生效"，真因是上一行的常量缺失。设色与设字重要各拆独立 `try`。
- `traceback.print_exc()` **不进 `debug.log`**（后台线程和 GeUserArea 事件回调都一样）。`except` 里必须显式 `dbg(...)` 打印异常，否则崩溃原因完全看不到。
- **`except: return`（连异常名都不打）能把"功能压根没跑"伪装成正常功能**——最坏的一种：功能一次都没生效过，
  也没人知道。案例是 r218~r278 的 `gui.QuestionDialog`（**这个 API 到底存不存在至今没定论**，见上面缺失表那行的 ⚠；
  但"三处调用各自静默失败、其中「清空历史」点了没反应一直没人发现原因"是确定的）。
  **规矩：`except` 里至少打异常类型与消息；一个功能"看起来没反应"，先怀疑它其实一直在抛。**
- 各模块日志函数名不同：`preview.py` 只有 `dbg2`，其余模块用 `dbg`（r341 起 `dbg` 本人住 `uiutil.py`，`.pyp` 经 `from uiutil import *` 拿回；`uiutil.py`/`dialogs.py`/`areas_simple.py`/`hist_area.py` 直接用或自 uiutil 导入）。跨模块照搬名字 → `NameError` 在事件回调里被静默吞 → 整块功能失灵。
- `SetString` 对没 `Add` 进布局的 id **静默无效**。
- **`GeDialog.Open` 不认 `x` / `y` 关键字**：r269 实锤 `TypeError: 'x' is an invalid keyword argument for this function`
  （`dlgtype` / `defaultw` / `defaulth` 这些关键字是好用的，偏偏坐标不是）。正解是**按位置传**，
  顺序照本仓库已验证那句：`Open(dlgtype, pluginid, x, y, defaultw, defaulth, pluginsubid)`。
  模态框到底会不会停在给定坐标上仍未验，但至少不再抛。
- 同一对话框内 group 的 ID 与控件 ID 不能同值，否则 `GroupWeightsLoad` / 命令路由错乱。

## 布局标志：存在但不生效

`c4d.BFH_RIGHT` / `BFH_LEFT` **写在 `GroupBegin` 的 flags 上不改变摆放**（常量存在、不抛异常，只是没效果）。
实证：r239 删除框按钮组 `GroupBegin(id, c4d.BFH_RIGHT, 3, 1)`，截图里三钮仍从组的左边缘排起、右边空约 80px；
`NameDialog` 那个两钮组 `GroupBegin(3210, c4d.BFH_RIGHT, 2)` 同理（只是它俩几乎占满，没人看出来）。
**正解**：该组用 `BFH_SCALEFIT` 占满宽，**第 1 列塞一个空的 `BFH_SCALEFIT` 静态文字**吃掉余宽，
把后面的控件整体顶到右边（r240 删除框就是这么贴右的）。别再用 group 上的 `BFH_RIGHT`。

## 事件派发实况

### 双击
`BFM_INPUT_DOUBLE` **不派发**。debug.log 实证：双击只是两条同坐标 `ch=1` 事件。
正解：自判——存本区上次左键按下时间与坐标，两次间隔 <0.5s 且距离 <24px 即算双击（`preview.py: is_double()`）。命中后要清记录，防三连击被当两次双击。

### 悬停 —— 本 build 没有任何 hover 回调（r244 定论）

三条路全部实测封死：

- `MouseMove` **不被调用**（探针零输出）；重写 `Message` 会**断掉自绘控件的绘制派发**。
- `GeUserArea.SetToolTip` **不存在**：`IconBtnArea` 首绘时 `getattr(self,"SetToolTip",None)` 为 None，
  `debug.log` 里 5 个按钮各打 56 次 `IconBtn no SetToolTip API (tip=...)` → 原生气泡提示做不了。
- `GeUserArea.SetMousePointer` **不存在**：`_set_drag_cursor` 的一次性探针打出 `PA SetMousePointer=False`
  （即 `getattr` 拿到 None）。旧文档写的"只在拖动过程中生效"是错的。
- **`CheckCursor` 也不被调用**（r244 定论）：在 `IconBtnArea` 上加了 `CheckCursor`，一进本钮就该打
  `IconBtn CheckCursor ...`，领导把鼠标停在按钮上后 `debug.log` 里该标记 **0 命中**（同会话已确认加载 r244）。
  这推翻了 r205 的结论 —— `PreviewArea.CheckCursor` 里那套"拖分隔线换左右光标"的实现同样是死的，
  代码留着只为万一，别当它有效。

**唯一可行的替代**：点击时把说明写进底部状态栏（r245 已做：`IconBtnArea.InputEvent` 在 `on_click()` 之后
`owner.status(self._tip)`，顺序不能反，否则被动作自己的 status 盖掉）；或者图标下方常驻文字（占地方，未做）。

### 右键 —— 事件送得到自绘区，但 `return False` 会把 C4D 的面板菜单放出来（r265 定案）

`BFM_INPUT_MOUSERIGHT` **存在**，实测值 = 2（`BFM_INPUT_MOUSELEFT` = 1）；`SlotCell.InputEvent` 收得到 `ch=2`。
两条规矩：

- **处理完必须 `return True`**。返回 False = "本控件没吃这个事件"，C4D 接着把它自己的
  **面板右键菜单**（解锁 / 新建面板 / 新建分组窗口 / 命令管理器 / 关闭…）端出来。
  表现完全像"右键根本没进我们的代码"，领导 09-22 的截图就是这一张。
- r263~r264 追的"改不了槽位角色"真因就在这：右键事件到了、`ch=2` 也判对了，
  但下一行读 `c4d.BFM_INPUT_SCREEN_X`（本 build 没有，见上表）当场抛 → 走到末尾 `return False` → C4D 的菜单盖上来。
  **一个不存在的常量能把一个功能伪装成"事件没送到"**，所以缺常量的分支宁可显式打日志也不要静默 fallthrough。
- **修法（r269 定案）：这台 C4D 弹不出菜单，别再试第五种名字。** 取证链：缺 `BFM_INPUT_SCREEN_X`
  （r264）→ `ShowPopupDialog` 只收 GeDialog、`__doc__='Private.'`（r265，**而且传错参数不一定当场抛**，
  会进模态循环卡 20 秒再返回 None）→ `gui.ShowPopupMenu` **压根不存在**（r266）。现在两条路：
  ① **不需要列表的地方干脆不做交互**——槽位角色 r269 起写死在 `SLOT_ROLES`，右键只 `return True`
  把事件吃掉（返回 False 就会放出 C4D 的面板菜单）；
  ② **真需要列表就自建最小模态框**——`ZoomMenuDialog`（缩放档位）。从 `InputEvent` 里开模态框这条路
  是验证过的：历史「重命名组」就是 `HistColumnArea.InputEvent` → `_rename_group` → `NameDialog.ask`。
  当时打开位置用 ctypes `GetCursorPos` 取（C4D 外实测返回真实坐标）。
  差别要认：自建的带窗口标题栏，**做不到原生那种无边框浮层**。
  （中间态 r267~r268 曾把这两处做成"点击轮换"，领导 09-22 判掉：角色不用切换、档位要的是列表。）

### 键盘
Delete 键**能到达** `GeUserArea.InputEvent`：键码只在 `BFM_INPUT_CHANNEL` 里，本 build 实测 = **`61823`（`0xF17F`）**、`BFM_INPUT_VALUE=1`。
（证据：r231 会话 debug.log 18:02:19「点一行 → 同一秒按键」，且 r216/218/220/225 每次手测删除打出的都是 61823。）

> ⚠ 本节旧版把值写成 `61861`/`0xF1A5`，那是从另一条按键日志误认的——r231 照它实现，结果按 Delete 完全没反应也不报错。
> **r257 确认：61861 是 F6**，不是 Delete。`debug.log` 三条连号实锤：20:10:29 `ch=61861`（领导按 F6 弹出了删除框）、
> 20:10:40 `ch=61860`、20:10:41 `ch=61862` —— 功能键从 `61856`(`0xF1A0`)=F1 起连排，所以 61860/61861/61862 = F5/F6/F7。
> 现役 `_DEL_CHANS = (61823,)` **只收这一个**；r218~r256 期间"两个都收"的写法就是 F6 误弹删除框的根因。
> 推论（未实测，别当结论用）：本 build 功能键 F1~F12 的 channel 大概是 `61856 + (n-1)`。

两条硬事实：

- `BFM_INPUT_KEYCODE` / `BFM_INPUT_ASCII` / `BFM_INPUT_CHARACTER` 本 build **都不存在**（探针会打"无此常量"）。
  任何拿它们做守卫的分支都恒为假 = 死代码。
- **对话框级收不到键盘**：全量 debug.log `dlgKEY` **0 命中** → `MainDialog.Message(BFM_INPUT_KEYBOARD)` 从没被调用过。
  别指望在 `Message` 里补键盘兜底；`GeUserArea` 也没有 `RequestFocus`（`dir()` 里只有 `SetFocus`/`HasFocus`），
  但点过该区后键事件确实进得来。详见 `BLOCKED.md`。

**结论：要用键盘，比对 `msg.GetInt32(c4d.BFM_INPUT_CHANNEL) == <键码> and BFM_INPUT_VALUE == 1`，走 `GeUserArea.InputEvent`。**

- **`Escape` 实测 = `61723`（`0xF13B`），`val=1` = 按下**（r323 取证、r324 用上，`debug.log` 09-28 18:22）：
  只按 Esc 打了 20 条，全是这一个值，同一次会话没混进第二个键码。
- **按键只进"当前有焦点的那个自绘区"** —— 但**三个区实测都收到过**（`按键[canvas]` / `按键[hist]` /
  `按键[slot0]` 同一批日志里都有），所以"双击槽格之后画布收不到"这个担心不成立。
  做法：每个可能要接键的自绘区都把键盘事件转给 owner 的统一入口（现役是 `MainDialog._on_key`），
  别指望在 `MainDialog.Message` 里一处兜住（上一条：对话框级 0 命中）。

## 坐标系

- `GeUserArea.InputEvent` 里的 `BFM_INPUT_X/Y` 是**对话框坐标**，不是控件内坐标。
  历史重大 bug：代码写 `0 <= x < w`（w=28）判点击命中，而实测 `x=1361~1379` → 永远 False → 五个图标按钮全部点不出弹窗（r68 修）。
  **正解：`InputEvent` 被路由到本控件本身就说明点击落在控件上，只判 `ch == BFM_INPUT_MOUSELEFT`，不要判坐标范围。**
- `Screen2Local` / `Local2Screen` 是**无参原点获取器**，返回 `{'x','y'}` 字典，且语义反直觉：`区.Screen2Local()` = 屏幕 `(0,0)` 在本区局部坐标里的位置（原点的负值）。
- **可拖拽配方**：按下时用 `_to_local(msg)` 拿对话框坐标定基准；循环里**只累加** `c4d.gui.GetInputState` 的逐帧位移增量（`acc += lx - ref`）。恒定坐标偏移在相减中自动抵消，对窗口位置漂移免疫。
  **绝不能把 `GetInputState` 的绝对坐标再丢进 `_to_local`**——两套空间混用 → 值恒夹端点、画面卡死不跟手（导航器卡右下角就是这个坑）。
- `MouseDragStart` 会隐藏/挪动系统光标（"一点就弹鼠标"），**禁用**。

## 布局 API

- `GroupBorderNoTitle` 的签名是 `(borderstyle)`，**不是** `(id, borderstyle)`。历史代码 `GroupBorderNoTitle(2009)` 把 2009 当 borderstyle，C4D 容忍但 fallback 到 default → **边框从未真正画上**。
- `AddEditText` **无文本居中 API**：flags 里的 `BFH_LEFT` 是**控件**在 group 中的对齐，不是文本在控件中的对齐。AddEditText 文本固定左对齐。
  另坑：`AddStaticText` 用 `BFH_LEFT` + 空文本会塌成 0 宽看不见。
- **密码框遮罩：常量有，但做不出"点一下看一眼"**。r273 取证确认 `c4d.EDITTEXT_PASSWORD` 存在
  （同批还捞到一个不相干的 `ID_CA_CHARACTER_PROTECT_PASSWORD`）。它是**建控件时一次性传进去的 flag**，
  运行中改不了 → 一旦用它，就再没有"眼睛"可切明文。所以设置窗走的是**假遮罩**
  （字段放定长 `●` 串 + 真值另存 + 「显示 Key」按钮切换），见 `ui-layout.md` 设置窗节。
  顺带一条取证方法教训：那次过滤词写了 `PASS/MASK/HIDE` 三个，`dir(c4d)` 一下吐出 **1057 个名字、62KB 日志**，
  真正有用的就一个。**探针过滤词要一次只挑一个最贴的**（这里只要 `PASSWORD`），否则关键行被淹在噪声里。
- `BFV_BOTTOM` **本 build 从没用过、是否存在未知**（现役只见过 `BFV_FIT`/`BFV_CENTER`/`BFV_SCALEFIT`）→
  用 `getattr(c4d, "BFV_BOTTOM", None) or c4d.BFV_FIT` 守卫，缺了退回 FIT，不会把整个对话框带崩。
- `AddButton` **无圆角/底色/文字色/字号 API**，全走 C4D 主题绘制。要这些只能整颗自绘 `GeUserArea`，而自绘**只能直角、文字不能放大**。
- `AddButton` 点完**保留键盘焦点** → 一直高亮，无"点完即失焦"开关。**别指望"点完把焦点挪走"**（见下一条，没有这个 API）。
- **`GeDialog` 在本 build 根本没有 `SetFocus`**（r282 实锤，之前两条都记错了）：
  `SettingsDialog.InitValues` 里那句 `SetFocus(ID_BTN_SAVE)` 三次重启打出的是同一条
  `设置窗 取消预选 ERR AttributeError: 'SettingsDialog' object has no attribute 'SetFocus'`
  （09-22 20:20 / 23:18、09-23 09:22）。连带结论：
  ① r276 记的"`SetFocus(False)` 调用不抛异常"**是误判**——那句当时在 `except: pass` 里，异常被自己吞了；
  ② `NameDialog` 的 `SetFocus(True)` 也**从来没生效过**，编辑框能打字只是因为它是窗口第一个控件、默认就在焦点上；
  ③ "打开设置窗不预选中地址栏"这件事**至今没解决**，不是参数没试对，是这条路根本没有 API。
  `GeUserArea` 才有 `SetFocus`/`HasFocus`（`HISTPROBE self_dir` 实测），两者别混。r282 已把两处死调用删掉。
- 遮罩用的圆点字形：`●`(U+25CF) 与 `⬤`(U+2B2F) **在 C4D 的 UI 字体里都显示得出来**（r275 用 ⬤ 没变方框，
  只是领导判"太大"，r276 退回 ●）。原生输入框没有字号 API，圆的大小只能靠换字形调。
- `Begin` 的宽度参数只是**最小值**，实际宽 = 内容最大 min 宽（一行 4 个 `AddComboBox` ≈ 290）。要缩列只能降内容 min。
- `GroupBegin`/`GroupEnd` 静态配平时注意：`ScrollGroupBegin` 的 `except` 兜底分支里的 `GroupBegin(同ID)` 会被重复计数、虚报"差 1"，运行时二者互斥、实际配平，别被误导。
- 布局尺寸 API 易混：`GroupBorderSpace` = 内容到边界 padding；`GroupSpace` = 子项间距。详见 `ui-layout.md`。
- **`GroupBorderSpace` 的上边距是叠在 C4D 两组之间那道天然间距之上的**：领导说"给 1.5 字距"，
  直接把上内边距写成 20px（=1.5×13）实测**偏宽**（r274 设置窗；r241 删除框也犯过同一处）。
  要按"目标间距减去那道天然间距"来填，第一次先给 1 字距（13px）再看图微调。

## 绘制

- `GeUserArea.DrawText` 必须画背景矩形，且 `DrawSetTextCol(前景, 背景)` 的**第二参（背景）要 = 控件底色**，否则文字看起来带黑/白底。排查"文字黑底"先 grep 那个背景色值，别去改背景矩形。
- 纯灰要 R=G=B 严格相等，否则某些显示器看偏蓝紫。
- 离屏缓冲（`OffScreenOn`）区域：`GetWidth()` 比实际缓冲**窄约 1px**，背景刷 `w-1, h-1` 会漏刷最右/最下一列，留下上一帧的浅色 → 表现为"白边/右边卡"。刷到 `w, h` 覆盖缓冲最后 1px。
  **不要过刷**（`w+2000` 会盖住 `BORDER_GROUP_IN` 的组边框线，导致右边/下边边框线消失）。
- **尺寸回调的真名是 `Sized(self, w, h)`，`GeUserArea` 根本没有 `Resize`** —— 所以 r211/r217/r282
  那三次"`Resize` → `Redraw` 之后残留没了"**全是空挂**，而 `debug.log` 里 `.Resize` 0 命中也不是
  "本 build 不发尺寸事件"，是**名字写错了**。r288 挂对之后已有硬凭据：`debug.log` 里 `Sized` 命中数百条，
  09-25 也是靠 `HistColumnArea.Sized#1(312x333) -> 已调 Redraw` 这类行确认尺寸变化真的会回调。
  → 新自绘区一律挂 `SizedArea`（它覆写的是 `Sized`）。**别再引用"Resize 未证实"这个旧结论**，
  也别再往 `GeUserArea` 上写 `Resize`（写了就是静默空挂，比不写更坏）。
  区级 `Message` 探针仍然禁止（r283 那次崩框的真凶是**导入期扫懒加载的 `c4d`**，见上面那节，
  不是 `-3,-3` 开不起来——`-3,-3` 是实测好用的注册尺寸姿势）。`MainDialog._size_sig` 尺寸看门狗保留。
- 自绘 1px 横线颜色要与背景有明显色差（当前线 `(31,31,31)` vs 背景 `(43,43,43)`，差 12 色阶）。

## 相机

还原视角用 `GetMg/SetMg` 全局矩阵往返：`c4d.Matrix` 的 v1/v2/v3 是旋转基，**世界位移在 `.off`**。只存 9 float 会让 `SetMg` 的 off 归零 → 相机甩到世界原点只剩朝向。**存 12 float（v1,v2,v3,off）**，还原用 `c4d.Matrix(v1,v2,v3,off)`。焦距单独存 `CAMERA_AFOV`。

## ctypes 调 Win32

凡拿到句柄的函数都要显式声明 `restype` / `argtypes` 为 `c_void_p`：
`GetClipboardData.restype`、`GlobalLock` / `GlobalSize` / **`GlobalUnlock`** 的 `argtypes`、`DragQueryFileW.argtypes`。

- 漏 `GlobalUnlock` → 64 位句柄 `OverflowError` 在 `finally` 里抛出，把已取到的字节**整个吞掉**（表现＝粘贴无反应，其实是代码在崩）。`Unlock` 要包 `try/except`。
- 漏 `Lock`/`Size` → `CF_HDROP` 静默返回 0。
- 所有 `*W` 宽字符 API 传 `str` 前必须 `argtypes=[LPCWSTR]`，否则 Python 3 按 UTF-8 `c_char_p` 传入 → 拿到错误的格式 id（甚至越界读）。

## 状态锁

任何"进入置位、退出复位"的锁（`busy` / 计时 / 互斥），**成功、失败、异常每条 return 路径都要复位**。
历史 HIGH bug：`Timer` 的 `done` 分支清了 `self.busy`，`error` 分支漏清 → 一次生图失败后所有生成被守卫挡死；又因 `AiCmd.dlg` 是类属性单例、`InitValues` 不重置 busy，**关掉面板重开都救不回来，只能重启 C4D**。
