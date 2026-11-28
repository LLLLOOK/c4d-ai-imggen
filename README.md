<div align="center">
  <img src="assets/banner.svg" width="100%" alt="AI 生图工作台 · Cinema 4D 插件">
</div>

<h1 align="center">AI 生图工作台</h1>

<p align="center">
  <b>在 Cinema 4D 里直接出效果图：白模垫图锁构图，场景 / 材质 / 光影分别喂参考，一句话生成、AB 对比、历史留档。</b><br>
  <sub>AI image generation workbench inside Cinema 4D — turn viewport clay renders into final visuals without leaving C4D.</sub>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea043.svg" alt="License MIT"></a>
  <a href="#兼容性"><img src="https://img.shields.io/badge/Cinema%204D-2026%20%7C%202027-1f6feb.svg" alt="Cinema 4D 2026 | 2027"></a>
  <a href="#兼容性"><img src="https://img.shields.io/badge/platform-Windows-0078d4.svg" alt="Windows"></a>
  <img src="https://img.shields.io/badge/python-3.x-3776ab.svg" alt="Python 3">
  <a href="../../releases"><img src="https://img.shields.io/github/v/release/LLLLOOK/c4d-ai-imggen?label=release&color=fb923c" alt="Release"></a>
  <a href="../../stargazers"><img src="https://img.shields.io/github/stars/LLLLOOK/c4d-ai-imggen?style=social" alt="Stars"></a>
</p>

> **这不是独立软件**，是跑在 Cinema 4D 里的 Python 插件。不用 pip，不装依赖，放对文件夹重启 C4D 就能用。
> 它需要你自己的 OpenAI 兼容中转站 / API Key（插件不自带、也不转卖额度）。

<div align="center">
  <img src="assets/screenshot-main.png" width="100%" alt="AI 生图工作台界面：左边白模、右边 AI 出图，中间是可拖动的 AB 对比分割线，右侧是历史列表与六个参考槽">
  <br>
  <sub>一张真实使用中的截图：左边白模、右边 AI 出图，中间那条竖线可以拖动做 AB 对比</sub>
</div>

## 目录

- [它解决什么问题](#它解决什么问题)
- [核心功能](#核心功能)
- [六个参考槽](#六个参考槽)
- [安装](#安装)
- [首次配置](#首次配置)
- [出图流程](#出图流程)
- [支持的模型](#支持的模型)
- [隐私与数据](#隐私与数据)
- [兼容性与已知限制](#兼容性与已知限制)
- [常见问题](#常见问题)
- [仓库结构](#仓库结构)
- [开发与测试](#开发与测试)
- [English](#english)

---

## 它解决什么问题

在 C4D 里做完白模，想快速看到"真实材质 + 真实场景"的效果，通常得这样绕一圈：

| 传统做法 | 用这个插件 |
|---|---|
| 视口截图 → 打开浏览器 → 上传到生图网站 | 在 C4D 里截图，直接拖进参考槽 |
| 每次都要重写一长串"保持构图 / 只换材质"的提示词 | 内置提示词合同，按槽位自动补，你只写"要什么" |
| 出图后下载、改名、存到项目文件夹、再拖回 C4D 对比 | 自动存进历史，点一下就打开大图或载回参数 |
| 想找回"上一版是什么参数"，靠翻聊天记录 | 参数、参考图、机位全部留档，一条记录一键回填 |

## 核心功能

**生图**
- 走 OpenAI 兼容接口，异步提交 + 轮询，生成时不卡 C4D 界面
- 一次可出多张（数量可选），多张在历史里自动成组
- 顶部实时显示中转站余额 / 账单（服务商支持时）

**参考图（这是它和"网页生图"最大的区别）**
- 6 个参考槽：白模 / 场景 / 材质 / 光影 / 两个自由槽，角色固定，提示词按实际发送的图片动态编号
- 拖文件、`+参考` 多选、直接从剪贴板粘贴（Ctrl+C 截的图直接可用）
- 双击槽位看大图，Esc 退出
- 槽 1 没放白模时会先问一句：照常生成（会扣费）还是取消

**对比与查看**
- 中间大画布，支持缩放 / 平移 / 适应窗口
- A / B 双图位 + 分割对比 + 一键交换
- Picture Viewer 风格的导航器与直方图，右侧有缩放滑杆
- 「打开大图」用系统看图器，「打开目录」直达文件位置

**历史**
- 自动记录每次出图：缩略图、时间、模型、分辨率、状态（生成中 / 成功 / 失败）
- 可拖动的列宽，横向滚动，行点击选中
- 每条都能「载入这条」（把提示词、参数、参考槽、机位整套载回界面）和「回机位」（相机回到出图时的位置）
- 出图目录可迁移：设置 →「出图保存」→ 浏览…，会问你要不要把老文件一起搬过去

## 六个参考槽

槽位角色是**固定**的，插件靠它决定"这张图该看什么、不该看什么"：

| 槽 | 角色 | 放什么 | 插件怎么用 |
|---|---|---|---|
| 1 | 白模 | C4D 视口的素模截图 | 最高优先级：锁构图、机位、产品角度、画面占比 |
| 2 | 场景 | 场景 / 环境参考图 | 取空间类型、承托面、背景与摄影光 |
| 3 | 材质 | 材质色卡或材质特写 | 只取表面材质，**禁止**带走它的角度与构图 |
| 4 | 光影 | 光影氛围图 | 取光线方向与影调；槽 2 在场时由它独占光影 |
| 5 | 自由 | 任意 | 按你的提示词理解 |
| 6 | 自由 | 任意 | 按你的提示词理解 |

槽位空着就不占图号：只放白模 + 材质两张时，材质自动是"图 2"。

## 安装

### 方式一：下载压缩包（推荐）

1. 到 [Releases](../../releases) 下载最新的 `ai-imggen-c4d-vX.Y.Z.zip` 并解压
2. 把解压出来的 `ai_imggen` 文件夹整个放进 C4D 的插件目录：
   - C4D 菜单 `编辑` → `设置` → 打开配置文件夹 → 进入 `plugins`
   - Windows 上一般是 `%APPDATA%\Maxon\C4D 20XX.X.X_XXXXXX\plugins\`
3. **完全退出 C4D，再重新打开**（插件只在启动时加载）
4. 顶部菜单 `扩展` → **`AI 生图`**

### 方式二：git clone

```bash
cd "%APPDATA%\Maxon\C4D 2027.0.0_XXXXXX\plugins"
git clone https://github.com/LLLLOOK/c4d-ai-imggen.git ai_imggen
```

然后同样重启 C4D。

> 目录名建议就用 `ai_imggen`。插件启动时会自己把所在目录加进 `sys.path`，所以同目录下的 `.py` 模块必须和 `.pyp` 放在一起，**不要只拷贝 `ai_imggen.pyp` 一个文件**。

## 首次配置

点界面右上角的齿轮「设置」：

| 字段 | 填什么 |
|---|---|
| 中转站地址 | 你用的 OpenAI 兼容服务地址，例如 `https://ai.comfly.chat`（不带 `/v1`） |
| Key | 你的 API Key |
| 出图保存 | 默认在插件目录，可以改成任意文件夹 |

保存后关闭设置窗即可。配置写在插件目录的 `config.json` 里，**只在本机**。

## 出图流程

<div align="center">
  <img src="assets/workflow.svg" width="100%" alt="工作流：白模截图 → 拖进参考槽 → 写提示词 → 生成与对比">
</div>

1. **把视口调成白模**（素模），截一张图，拖进第 1 个参考槽
   - 也可以在 C4D 里复制视图后，选中槽位点「粘贴」
2. 需要的话，把场景图 / 材质图 / 光影图拖进 2、3、4 号槽
3. 在「提示词」里写你要什么，例如：`米白背景，柔和自然光，材质是磨砂玻璃`
4. 选模型、比例、分辨率、张数 → 点「**生成**」
5. 出图后：中间画布看大图 → A/B 对比 → 满意就「打开目录」拿走文件

## 支持的模型

模型列表写在 `api.py` 的 `MODEL_CAPS` 里，每个模型自己声明支持的比例与分辨率档位：

| 显示名 | 说明 |
|---|---|
| Banana Pro | 1K / 2K / 4K |
| Banana 2 | 512px / 1K / 2K / 4K |
| Banana 2.1 | 1K / 2K / 4K |
| Banana 2 Lite | 1K |
| GPT Image 2 | 1K / 2K / 4K |
| GPT Image 2.5 | 1K / 2K / 4K |
| Seedream 5.0 Pro | 2K |

> 具体能跑哪些，取决于你的中转站有没有上架对应模型。想加新模型：在 `MODEL_CAPS` 里加一条，重启 C4D。

## 隐私与数据

- **API Key 只存在本机** `config.json`，插件不向作者的服务器发送任何东西，只连你自己填的中转站地址
- 出图、参考图都存本地（默认插件目录下 `history/`、`refs/`，可改）
- `debug.log` 只记运行日志，方便你排查问题；提 Issue 前请先删掉里面的 Key 与提示词
- ⚠ `config.json` 里有明文 Key，**不要**把它提交到 git、也不要直接发给别人

## 兼容性与已知限制

- **Cinema 4D 2026 / 2027 实测**可用；更老的版本未测（用到了 `c4d` 的一些新接口，不保证能跑）
- **仅 Windows**：剪贴板取图、多选文件框走的是 Win32 API（`clip.py`）
- **生成不可取消**：点「生成」那一刻 N 张就全部提交、费用已扣，服务商没有撤单接口。参数请先确认
- **不是像素级锁定**：提示词只是"要求"，参考图本身是完整产品照时，外观特征仍可能渗进来。要真正锁死需要 `edits` + mask 通道，插件当前走的通道做不到
- 界面为中文

## 常见问题

**菜单里找不到「AI 生图」？**
确认三件事：文件夹层级是 `plugins\ai_imggen\ai_imggen.pyp`（不是多套一层）、C4D 是**完全重启**而不是只关窗口、插件目录里能看到全部 9 个 `.py` 文件。

**点了没反应？**
打开插件目录的 `debug.log`，看最后一条 `=== import rNN ===`：
- 有这行、但后面没有 `CreateLayout begin` → 崩在开窗前，把最后 20 行日志提到 Issue 里
- 连这行都没有 → 插件根本没被加载，检查目录层级

**生成一直转圈 / 超时？**
先看 `debug.log` 搜 `GENPHASE`：`异步提交 ok task=...` 说明提交成功，问题在轮询或站点；`站点忽略 async 参数` 是自动降级成同步，属正常。5 分钟后会兜底超时。

**报 403 / 1010？**
多半是 Cloudflare 瞬时限流，等几十秒重试即可。

**出图存哪了？**
默认插件目录下的 `history/`，文件名是时间戳。想换位置：设置 →「出图保存」→ 浏览…。换成新目录时选「不搬」的话，旧记录的文件仍在原处，把路径改回去就能看见。

**白模从哪来？**
C4D 视口右上角把显示模式切成"素模 / 白模"，用系统截图或 C4D 的复制视图功能拿图即可。插件不会自动渲染，避免擅自占用你的渲染队列。

## 仓库结构

```
ai_imggen.pyp     插件入口：主窗口 + 设置窗 + 命令注册
api.py            中转站 HTTP（异步提交 / 轮询 / 降级）、模型能力表、历史落盘
preview.py        大画布 PreviewArea + 导航器 NavPanelArea（缩放 / 平移 / AB 对比）
hist_area.py      历史列表自绘区（列宽、滚动、状态点、成组折叠）
areas_simple.py   9 个自绘小控件（参考槽、工具条按钮、标签…）
dialogs.py        自绘弹窗（命名 / 删除 / 确认）+ 锚点定位
uiutil.py         日志、常量、绘制原语、SizedArea 基类
clip.py           Win32 剪贴板取图、多选文件框、选文件夹
guihelp.py        GeUserArea 挂载兼容层
resources/        工具条图标与历史状态点（运行时必需）
tests/            19 个离线测试 + 提示词穷举生成器
docs/             技术文档（API 现实、布局、历史面板、预览器、提示词案例…）
tools/            一键打包脚本
```

## 开发与测试

逻辑层可以完全离线跑，不需要 C4D，也不连外网：

```bash
set PYTHONUTF8=1
python tests/test_api.py
python tests/test_async.py
python tests/test_hist_scroll.py
python -m py_compile ai_imggen.pyp api.py preview.py hist_area.py
```

- 全部测试清单与「改哪块必须跑哪个」的接线表在 [AGENTS.md](AGENTS.md)
- 开发过程笔记（排障、版本流水账、踩过的坑）在 [docs/dev-notes.md](docs/dev-notes.md)
- 一键打包：`python tools/build_release.py --version 1.0.0`

⚠ 改 `.pyp` / `.py` 后必须**完全退出 C4D 再重开**，它不热重载。

## 参与

- 有 bug 或想要功能 → 提 [Issue](../../issues)
- 提 Issue 请带上：C4D 版本、插件版本（窗口标题里的 `rNNN`）、`debug.log` 相关片段（**先删 Key**）
- 欢迎 PR，但请先开 Issue 说明要改什么，UI 像素级改动请附截图

## License

[MIT](LICENSE) © 2026 LLLLOOK

---

## English

**AI Image Workbench for Cinema 4D** — a Cinema 4D Python plugin that turns viewport clay renders into final product visuals using any OpenAI-compatible image API (Nano Banana / GPT Image / Seedream).

- **Clay-render guided**: the first reference slot locks camera, composition and product angle
- **Role-based reference slots**: scene, material and lighting references are each used for exactly what they are
- **Built-in prompt contract**: you write one sentence, the plugin composes the professional part
- **A/B compare, history, camera restore**: every generation is logged with its prompt, references and camera position
- **No blocking**: async submit + polling, C4D stays responsive

**Install**: download the latest zip from [Releases](../../releases), extract `ai_imggen` into your C4D `plugins` folder, fully restart Cinema 4D, then open `Extensions → AI 生图`.

**Requirements**: Cinema 4D 2026 / 2027 on Windows, your own OpenAI-compatible endpoint and API key. UI is in Chinese.

**Keywords**: cinema 4d ai, c4d ai plugin, c4d image generation, clay render to final, nano banana c4d, gpt-image c4d, product visualization, archviz ai, 3d ai render, C4D 生图插件, 白模渲染, AI 效果图
