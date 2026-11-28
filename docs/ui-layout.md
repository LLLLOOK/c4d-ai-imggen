# 窗口布局与网格权重

> 现役结构。逐版怎么演进来的看 `PROGRESS.md`（索引）→ 它指向的区间文件。

## 主对话框骨架

```
# 本进程第一次点击（AiCmd.opened 为 False）—— 连着两句，不是笔误，见下面的注
AiCmd.dlg.Open(DLG_TYPE_ASYNC, ID_CMD, -3, -3, 1400, 900, SUBID_MAIN)   # 注册初始尺寸
AiCmd.dlg.Open(DLG_TYPE_ASYNC, ID_CMD, -5, -5,  -1,  -1, SUBID_MAIN)   # 紧接着显示
# 同一进程内之后再开：只有第二句
```

**r248 窗口记忆**：`AiCmd.opened` 是类属性，标记"本 C4D 进程内是否已开过"。
第一次开用 `-3,-3` + 1400x900（强制初始尺寸，忽略偏好里缓存的旧拖动值）；
同一进程内关掉再开改用 `-5,-5,-1,-1` → 让 C4D 沿用它自己记住的位置与大小。
C4D 重启会重新 import 模块、`opened` 回 False → 又回到初始 1400×900。正是领导要的"记住到我重开 C4D 为止"。

> **`Open()` 位置/宽高参数的实测语义（r285/r286/r300/r301 四轮钉出来的定论，别再混用）**：
> - `defaultw/defaulth` **只在 `xpos/ypos = -3,-3` 时被采纳**。位置给 `-1,-1`（r285）或给正数像素坐标（r300），
>   尺寸都按**布局最小值**注册 —— 两次"窗口突然变小"是同一个坑，r300 的日志是铁证：
>   `面板屏幕位置(3140,250)`（位置照做）＋ `顶栏 filler：272x28`（尺寸塌了）。
> - `-5,-5` + `-1,-1` = 位置**不记**（这个 build 只记尺寸）、尺寸记。r296 起位置改由我们自己存自己传。
> - 所以要"指定尺寸 + 指定位置"必须**分两句**：先 `Open(-3,-3, w, h)` 注册尺寸，再 `Open(x, y, -1, -1)` 挪位置。
> - 证据同一条取证行：`-3,-3` 那次 `顶栏 filler：1112x28`，塌掉那两次只有 `272x28`。

- **顶部工具条 `2009`**：group **7 列** = 4 图标按钮（对比 / A / B / 交换）+ `ToolBarFiller`(SCALEFIT 吃余宽)
  + **账单文字 `ID_BALANCE=2340`**（r245，原生 AddStaticText，贴右）+ 「设置」图标按钮（`BFH_RIGHT` 贴最右）。
  同色 `(43,43,43)`，`TOOLBAR_BTN_GAP=2`，底边 1px 自绘 `HSplitLine`。
  加子项**必须同步改 `GroupBegin` 的列数**，否则多出来的子项会被挤掉。
- **内容区 `2090`** = 网格组 2 行：
  - 行 1 `2092`（2 列 + `ALLOW_WEIGHTS`）：左画布 `PreviewArea` ｜ 右栏**固定 316px 负权重**
  - 行 2 `ID_GRP_BOTTOMSTRIP`(2324) 底部条：全宽 1px 线 + 4px + 左下 `100%`（左缩 5px）+ 3px ≈ 线到窗口底 26px；`2090` 权重 `[1.0, -26.0]`
- **子窗口**：设置窗 480×**150**（180→200 两行说明；r273 一句收回 150；r274 说明与按钮并一行收 120；r275 间距再收 112；**r277 多一行「出图保存」又抬回 150**）；全部用 `-3,-3` 强制 default 位置。
  设置窗结构（r277）：两组。`2110` **3 列**网格三行——`[中转站地址][输入框][空占位 2118]`、
  `[Key][输入框][显示 Key 2114]`、`[出图保存 2115][路径框 2116][浏览… 2117]`
  （**3 列网格每行必须凑满 3 个控件**，地址行没按钮就塞一根空静态文字，否则后面的控件会串位）；
  `2111` 底部一行 3 列 `[说明][空 BFH_SCALEFIT 顶撑 2113][保存设置]`，都挂底对齐
  （`BFV_BOTTOM` 本 build 从没用过 → `getattr` 守卫，缺就退回 `BFV_FIT`），
  行上内边距 **13px** + C4D 两组之间那道天然间距 ≈ 1.5 字距（r274 直接写 20 反而偏宽，见下）、右边 13px = 一个字距。
  r272 那个只放按钮的组 `2112` 已停用。贴右不能用 `GroupBegin(..., BFH_RIGHT)`，那条在本 build 不生效。
  **点「保存设置」= 保存 + 直接关窗**（r277 领导要求；`_open_settings` 每次都新建对话框，关掉不留脏状态）。
  数据目录那一行见 `integrations.md`「数据保存目录」。
  **Key 字段是假遮罩**：默认画一串 `●`（个数与密钥长度一一对应，领导指名要这样，位数就此可见、不再坚持"定长防长度泄露"；
  r275 换过更大的 `⬤`，r276 判"太大"退回 `●`——原生输入框没有字号 API，圆的大小只能换字形），
  真值存 `SettingsDialog._key_real`，「显示 Key」按钮切明文。保存时"遮罩态且字段仍等于当前那串点"= 用户没动过 → 沿用真值，
  **绝不把圆点串写进 `api_key`**；空密钥就留空、不会画出孤点。七条路径离线跑过（PROGRESS r275）。
  **打开设置窗不预选中任何输入框**（领导 r276 提，**至今没解决，且已确认此路没有 API**）：本 build 一开对话框就把焦点给第一个输入框、
  整串值被选中，直接敲键盘就把中转站地址覆盖掉。
  ① r276 `SetFocus(False)`、② r277 `SetFocus(ID_BTN_SAVE)` ——**两次都不是"没生效"，是压根没执行**：
  r282 查日志实锤，本 build 的 `GeDialog` **没有 `SetFocus`**，设置窗那句三次重启都抛
  `AttributeError: 'SettingsDialog' object has no attribute 'SetFocus'`（被自己的 `except` 吞掉，当时误记成"调用不抛异常"）。
  两处死调用 r282 已删。剩下的路子（未试）：`InitValues` 里"读到值 → 清空 → 下一次 `BFM_INPUT_FOCUS`/首帧再回填"，
  或按 `AddButton` 高亮那招放一个不画东西的自绘 `GeUserArea` 当焦点 absorber —— **先取证选中态到底是不是焦点造成的，再动手**。

> 底部条曾被误叫"2096"——**2096 是 `ID_M_B`**，已全线纠正。

## 右栏 = 两级网格（结构与权重必须严格对应，见 `_apply_frame_weights()`）

```
外层 2 行  [ 上块 +1 吃剩余 | 框3 -230 锁高贴底 ]
ID_GRP_TOP 内层 2 行  [ 框1 导航器 -160 锁高贴顶 | 历史 +1 吃本块剩余 ]
```

即**两端锁、中间活**：导航器 160 贴顶（r243，原 180）、框3 230 贴底、历史自动填满。
**数值只认 `_apply_frame_weights()` 一处**（`ai_imggen.pyp`），本文件抄的号仅供理解结构，改初始高度就动那三行、别在这里另立一份。

三行平铺混号（负+正+负）实测**不可靠**——`+1` 吃不到剩余，剩余堆在末尾成死空间。所以必须两级嵌套。

## 网格权重铁律

- `GROUPWEIGHTS_PERCENT_H/W_VAL`：**负值 = 绝对像素固定**（`-26` 底部条、`-316` 右栏、`-160` / `-230` 框1/框3），正值 = 按比例吃剩余。
- **固定行旁边的分隔条必然不可拖**（C4D 网格语义，不是 bug）。拖它只会让内容整体挪位、控件不涨缩。
  这就是"拖提示词下方那根条、框不变高、里面的字往上跑"的根因：`ID_GRP_PGRID` 是 `[+1 | -160]`，行 1 固定。
  **r234 试过把两行都改成正比例 `[70 | 160]`（默认外观不变）——实测更糟，拖它变成整块内容跟着挪，r235 已退回。**
  此路到此为止，别再试；想给提示词更多高度就拖窗口整体高度或改框3 的 `-230`。
  附带实测：**本 build `GeDialog` 无 `GetChildRect`**（探针日志 `PROMPTGEOM 本 build 无 GetChildRect`），
  所以子控件矩形没法在真机上量出来，这类问题只能靠现象判断。
- 一个网格里**只能放一个正权重吸收者**（指"想吃掉剩余"的那种 `+1`；上面 r234 那次两个正比例权重是另一种用法，已证不可行）。
- 固定高控件排在 scalefit 兄弟**后面**会被挤成 0 高不画（底部线就是这么救活的）。
- `ALLOW_WEIGHTS` 网格组**不渲染** `GroupBorderNoTitle` → 要边框必须 **plain 外壳画框 + 内层网格承载可拖分隔条**。
- **C4D 布局恢复会覆盖 `CreateLayout` 的权重**：开窗约 8 秒后全部 UserArea 被 re-attach 并应用上次拖拽状态。这是"初始布局总被改回"的根因。
  两种堵法都会把右栏搞坍（重写 `RestoreLayout`——本 build 无此方法；Timer 里比对重申——在 C4D 重建过程中插权重互相踩踏）。
  **现行结论：权重只在 `CreateLayout` 设一次，接受该限制，勿再堵**（代码里留了警告注释）。

## 间距：三个层级，极易用错

| API | 管什么 |
|---|---|
| `GroupBorderSpace(l,t,r,b)` | group **内容到边界**的 padding（**消除不了子项间距**） |
| `GroupSpace(x,y)` | group 内**子项之间**的间距 |
| 父 group 的 `GroupSpace` | 决定**两个子 group 之间**的间距（子 group 自己的 GroupBorderSpace 管不到） |

实操：主 group 加 `GroupSpace(0,0)` 让工具条 group 与 `HSplitLine` 紧贴；工具条 group 内单独 `GroupSpace(TOOLBAR_BTN_GAP, 0)` 调按钮间距——两个层级互不影响。

`HSplitLine` 必须放在工具条 group **外**（`GroupEnd` 之后、内容区 `GroupBegin` 之前）。放在 group 内部（无论 rows=1 还是 rows=2）都会破坏列布局或间距。

## "间距"的四种来源（排查时先分清）

1. 图标 vs 按钮的内边距 —— 我可控（`IconBtnArea.ICON` 常量）
2. C4D 多列 group 的 **column gap** —— native 行为，跟 Picture Viewer 一致，**不是 bug**；要消除得拆嵌套 group 减列数
3. panel 之间的 `GroupBorderNoTitle` 边框 —— native 样式
4. **色差伪装的间距**（最隐蔽）—— 图标背景色 ≠ 按钮底色，看着像空隙，实际是背景方块

## 边框

- C4D 无法给 group 画自定义颜色边框。`GeUserArea` 无法"包住"其他控件，自绘 4 周线只能画在自己那块区域。
- 要 group 4 周框只能用 `GroupBorderNoTitle(c4d.BORDER_THIN_IN / BORDER_BLACK / BORDER_GROUP_IN)`，颜色跟主题走，**要不到固定 31 灰**。要固定色只能整块自绘一个 GeUserArea 当面板。
- 区分「1 根线」vs「4 周框」：`BORDER_BLACK` / `BORDER_THIN_IN` / `GroupBorderNoTitle` / `AddStaticText+BORDER_THIN_IN` 全是 **4 周框**。C4D 无"只画底边 1 根线"的 native API —— 必须自绘 `HSplitLine`（`DrawLine`）。
- `GroupBorderSpace` 的 `BORDER_GROUP_IN` 每侧占 2px；有 gutter，内部自绘线贴不到最左，要贴边得把线画进面板 UserArea。

## 模态弹窗的位置（r294~r298 定，r323 起分两种锚点，r334 起三种）

三颗模态框都走同一个出口 `_open_modal(dlg, w, h, anchor=None)`，**位置算法只此一份**：
`NameDialog.ask`（改组名）、`DeleteDialog.ask`（历史删除的三键框）、`ConfirmDialog.ask`（确认/通知框，`_alert` 也走它）。
系统那套 `gui.MessageDialog` r282 就换掉了（浅灰框跟删除框两套样子），**换成自建框才谈得上定位** —— 坐标是我们自己传给 `Open(xpos=,ypos=)` 的。

| anchor | 用在 | 算法 | 微调常量 |
|---|---|---|---|
| `None`（默认） | 除删除框以外全部 | `_popup_xy()`：水平取参考图那 6 个槽的中心，竖直取「提示词」行与槽行的中点 | `_POPUP_DXY = (-221, 28)` |
| `"hist_row"` | **删除确认框**（r323 他要求"选哪条就在哪条附近"） | `_popup_xy_hist_row()`：水平取历史列表**内容区**中心（扣掉右侧那条永久留白，不压滚动条），竖直取**选中那一行**的中心；`sel - hist_scroll` 换算成可视行，滚出视口就夹到看得见的第一/最后一行 | `_POPUP_HIST_DXY = (0, 0)` |
| `"hist_list"` | **清空历史**（r334 报"不要在下面"，r336 按他拖出来的位置定死） | `_popup_xy_hist_list()`：**整张表的动作落在整块列表正中**，不是某一行。水平与删除框同一根中心线，竖直 = 历史区原点 + 区高/2，跟着列表被拖多高走 | **`_POPUP_HIST_LIST_DXY = (-87, -178)`** —— 10-01 他把框拖到满意处截图，量出框左上角在面板内 (955,170)、居中算出来是 (1042,348)，差值就是它 |

**共同纪律**：任何一环拿不到（面板位置没记到、控件原点取不到、区域没了）就返回 `None`，
调用方退回 C4D 默认位置 —— **宁肯弹在鼠标上，也不要弹到屏外**。删除框那条还多一层：
历史锚点自己算不出来时**退回右栏通用锚点**，不是退回默认。
`_POPUP_DXY` 那个 `(-221, 28)` 是拿日志对出来的（r299 实际落点 vs 他手绘框的位置），**要挪只改这一行**，别动公式。
⚠ **分工记清**：删某一条 → 跟着那一行（`hist_row`）；清整张表 → 跟着整块列表（`hist_list`）。别把整表动作塞回默认锚点 —— 那个位置是 r298 给"提示类"弹窗定的，落在提示词与参考图那两行上，对历史的动作来说视线不对（这就是 r334 那条反馈的根因）。
另：从**设置窗**里再开模态框不是新风险，r280 那颗「搬不搬」就是嵌套着用的（`SettingsDialog.Command` 里）。
**设置窗自己**（r336）：以前 `_open_settings` 传 `-3,-3` = 交给 C4D 的布局恢复，落点由不得我们；现在算 `AiCmd.last_pos + _SETTINGS_XY(843, 15)` 显式开在面板右上角（他 10-01 拖好后截图定的）。面板原点拿不到仍退回 `-3,-3`。
离线：`tests/test_popup_anchor.py` 16 组（偏移常量进了断言，改常量测试会跟着报，不是死数字）（对准第 N 行 / 滚动换算 / 上下夹取 / 不压留白 / 清空框落在列表正中 / 三种退回路径 ×2）。

## 控件 ID 纪律

- **分配新 ID 前先 grep 现有常量**。本 build `20xx` 段并非空：`ID_M_B=2096` / `ID_M_SWAP=2097` / `ID_ZOOM=2099` 已占。曾经 SPEC 起草时拍脑袋写的 `ID_BTN_GOCAM=2096` 会撞模式切换按钮，实际改成 `2098`。
- **同一对话框内 group 的 ID 与控件（按钮 / UserArea）ID 不能同值**，否则 `GroupWeightsLoad/Save` 与命令路由错乱。例：`ID_NAV_PANEL=2308`（group 外框）与 `ID_NAV_AREA=2309`（UserArea）分开编号。
- `SetString` 对没 `Add` 进布局的 id **静默无效**。

## 现役类清单

`MainDialog`（工作台主对话框）+ `AiCmd`（CommandData，Open 入口）。

**现役 GeUserArea**：`SlotCell`（6 个独立可点参考图槽，取代当年那单块自绘槽区，那个类 r320 已删；**r322 起支持双击看大图**，见 `preview-viewer.md` 的 peek 态节）/ `HistColumnArea` / `HistLabelArea`（自绘加粗亮字「历史」标签 + 右侧「清空历史」）/ `IconBtnArea` / `SetBtnArea` / `ToolBarFiller` / `HSplitLine` / `ZoomLabelArea`（85×18 平面圆角百分比标签，无描边居中）/ `FreeChkArea`（提示词行右侧「开启自由模式」勾选框，见 `integrations.md` 自由模式节）/ `BalanceLabelArea`（工具条「设置」左边的账单文字，`ID_BALANCE=2340`）。
除 `PreviewArea`/`NavPanelArea`（在 `preview.py`）外，**这些全都挂在公共基类 `SizedArea` 上**（r282）——
覆写的是 **`Sized(self, w, h)`**（不是 `Resize`；r211/r217/r282 那三次"挂 `Resize` 之后残留没了"全是空挂，
真名 r288 才纠正，`debug.log` 里 `Sized` 命中数百条已是硬凭据）。
残帧这条线现在真正在跑的是 `MainDialog` 的尺寸看门狗，详见 `preview-viewer.md`「顶栏残帧的实测几何」。

**行结构（r271）**：缩放行 `ID_GRP_ZOOMROW` = **2 列** `[100 %][slider SCALEFIT]`；底部条 `ID_ZOOMPC_WRAP` = **2 列** `[100 %][状态文字 SCALEFIT]`。
（r268~r270 曾各挂一个倒三角、变 3 列并让滑杆缩 24px，r271 领导判"好丑"全撤 → 回到 r87 的形状。）

**已删的零实例类与死常量（r320，2026-09-28）**：`SlotArea`、`SpacerArea`、`VSplitLine`、`NavPanelBorderArea`、
`TextBtnArea` 五个类**连同 `ID_SLOTAREA` 等 16 个只定义不使用的 ID 常量、`TOOLBAR_FG` 一起删掉**（判据：`class` 定义了从没被 `X(` 调用过，常量除定义行零引用）。
其中 `TextBtnArea` 特殊 —— 它在 `CreateLayout` 里被实例化成 `self.btn_addref` 但**从没 `attach_area`，所以永不上屏**
（r168「+参考 换成自绘圆角钮」只做了一半就停了，现役「+参考」是原生 `AddButton`）。
要重开圆角钮这条：**参数是 半径 10 / 宽 52 / 高 22，字号跟原生按钮走**，正解见 `c4d-api-reality.md`
（原生按钮没有圆角/字号 API；`DrawRoundRect` 至今无真机凭据）。
（更早的同类清理：`TriBtnArea` 与 `ID_TRI_ZOOM`/`ID_TRI_ZOOM_B`、`_zoom_menu`/`ZoomMenuDialog` **r281 已彻底删除**，
领导原话「死代码删干净」；来回史见 `preview-viewer.md` 缩放节）
**还留着没删的两处**（都嵌在活代码里，删的风险大于收益）：`sync_split()` 是空函数但仍被 `MainDialog` 与 `preview.py` 调用；
`hist_area.py` 里（r344 起，原在 `.pyp`）`dot_ok = True` 恒真、下面两个 `if dot_ok:` 永不分流 —— 要动就在改那块绘制时顺手，别单开一轮。

`GeUserArea` 实例**必须挂成 owner 属性**——临时对象被 GC 会导致控件消失。

`guihelp.py` 提供两步挂载兼容层：`AddUserArea(id, flags, w, h)` 先建控件，`AttachUserArea(ua, id)` 再分配实例。单调 `AttachUserArea` 因控件不存在永远返回 `False`。
