<div align="center">
  <img src="assets/banner.svg" width="100%" alt="AI 生图工作台：Cinema 4D AI 生图插件">
</div>

<h1 align="center">AI 生图工作台</h1>

<p align="center">
  <b>Cinema 4D AI 生图插件：用白模引导构图，把场景 / 材质 / 光影参考变成产品效果图。</b><br>
  <sub>AI Image Workbench for Cinema 4D — clay-render guidance, role-based references, A/B comparison and generation history.</sub>
</p>

<p align="center">
  <a href="https://github.com/LLLLOOK/c4d-ai-imggen/releases/latest"><img src="https://img.shields.io/github/v/release/LLLLOOK/c4d-ai-imggen?label=release&color=fb923c" alt="Latest release"></a>
  <a href="#兼容性与已知限制"><img src="https://img.shields.io/badge/Cinema%204D-2026%20%7C%202027-1f6feb.svg" alt="Cinema 4D 2026 | 2027"></a>
  <a href="#兼容性与已知限制"><img src="https://img.shields.io/badge/platform-Windows-0078d4.svg" alt="Windows"></a>
  <img src="https://img.shields.io/badge/python-3.x-3776ab.svg" alt="Python 3">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea043.svg" alt="License MIT"></a>
  <a href="../../stargazers"><img src="https://img.shields.io/github/stars/LLLLOOK/c4d-ai-imggen?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="https://github.com/LLLLOOK/c4d-ai-imggen/releases/latest"><b>下载最新版</b></a>
  ·
  <a href="#快速安装">快速安装</a>
  ·
  <a href="#核心功能">查看功能</a>
  ·
  <a href="#english">English</a>
</p>

> **Windows · Cinema 4D 2026 / 2027 · 中文界面**
> 无需 pip 或第三方依赖。需要你自己的 OpenAI 兼容中转站与 API Key；插件不附带生图额度。

<div align="center">
  <img src="assets/screenshot-main.png" width="100%" alt="C4D AI 生图插件真实界面：左侧白模与右侧 AI 产品效果图进行 AB 对比，右栏显示历史记录和六个参考槽">
  <br>
  <sub>真实使用截图：左边是 C4D 白模，右边是 AI 效果图；拖动中间分割线即可对比</sub>
</div>

## 快速安装

1. 打开 [最新 Release](https://github.com/LLLLOOK/c4d-ai-imggen/releases/latest)，下载 `ai-imggen-c4d-vX.Y.Z.zip` 并解压
2. 把解压出来的 **`ai_imggen` 整个文件夹**放进 C4D 插件目录：
   - C4D 菜单 `编辑` → `设置` → 打开配置文件夹 → 进入 `plugins`
   - Windows 上一般是 `%APPDATA%\Maxon\C4D 20XX.X.X_XXXXXX\plugins\`
3. **完全退出 C4D，再重新打开**（插件只在启动时加载）
4. 在顶部菜单 `扩展` → **`AI 生图`** 打开插件

> 正确层级是 `plugins\ai_imggen\ai_imggen.pyp`。同目录的 `.py` 模块和 `resources` 都是运行必需文件，**不要只拷贝 `ai_imggen.pyp`**。

<details>
<summary>开发者：使用 git clone 安装</summary>

```bash
cd "%APPDATA%\Maxon\C4D 2027.0.0_XXXXXX\plugins"
git clone https://github.com/LLLLOOK/c4d-ai-imggen.git ai_imggen
```

然后同样完全重启 C4D。

</details>

## 首次配置

点界面右上角的齿轮「设置」：

| 字段 | 填什么 |
|---|---|
| 中转站地址 | 你的 OpenAI 兼容服务地址，例如 `https://ai.comfly.chat`（不带 `/v1`） |
| Key | 你的 API Key |
| 出图保存 | 默认在插件目录，可以改成任意文件夹 |

保存后关闭设置窗即可。配置只写在本机插件目录的 `config.json` 里。

## 第一张效果图

<div align="center">
  <img src="assets/workflow.svg" width="100%" alt="C4D 白模转 AI 效果图工作流：白模截图 → 拖进参考槽 → 写提示词 → 生成与 AB 对比">
</div>

1. **把视口调成白模**（素模），截一张图，拖进第 1 个参考槽
   - 也可以在 C4D 里复制视图后，选中槽位点「粘贴」
2. 需要的话，把场景图 / 材质图 / 光影图拖进 2、3、4 号槽
3. 在「提示词」里写你要什么，例如：`米白背景，柔和自然光，材质是磨砂玻璃`
4. 选模型、比例、分辨率、张数 → 点「**生成**」
5. 出图后在中间画布查看、做 A/B 对比，满意后点「打开目录」拿走文件

## 核心功能

**C4D 内生图**
- 走 OpenAI 兼容接口，异步提交 + 轮询，生成时不卡 C4D 界面
- 一次可出多张，多张结果在历史里自动成组
- 顶部实时显示中转站余额 / 账单（服务商支持时）

**角色化参考图**
- 6 个参考槽：白模 / 场景 / 材质 / 光影 / 两个自由槽，各自承担不同作用
- 拖文件、`+参考` 多选、直接粘贴剪贴板截图
- 内置提示词合同按实际图片动态编号，你只写想要什么
- 双击槽位看大图；缺少白模时先确认，避免误扣费

**对比与查看**
- 大画布缩放 / 平移 / 适应窗口
- A / B 双图位 + 分割对比 + 一键交换
- Picture Viewer 风格导航器与直方图
- 「打开大图」用系统看图器，「打开目录」直达文件位置

**历史与机位**
- 自动记录缩略图、提示词、模型、真实分辨率与生成状态
- 可拖列宽、横向滚动、成组折叠
- 「载入这条」回填提示词、参数、参考槽与机位
- 「回机位」让相机回到出图时的位置；出图目录也可以安全迁移

## 六个参考槽

槽位角色是**固定**的，插件靠它决定“这张图该看什么、不该看什么”：

| 槽 | 角色 | 放什么 | 插件怎么用 |
|---|---|---|---|
| 1 | 白模 | C4D 视口的素模截图 | 最高优先级：引导构图、机位、产品角度与画面占比 |
| 2 | 场景 | 场景 / 环境参考图 | 取空间类型、承托面、背景与摄影光 |
| 3 | 材质 | 材质色卡或材质特写 | 只取表面材质，**禁止**带走它的角度与构图 |
| 4 | 光影 | 光影氛围图 | 取光线方向与影调；槽 2 在场时由它独占光影 |
| 5 | 自由 | 任意 | 按你的提示词理解 |
| 6 | 自由 | 任意 | 按你的提示词理解 |

槽位空着就不占图号：只放白模 + 材质两张时，材质自动是“图 2”。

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

<details>
<summary><b>菜单里找不到「AI 生图」？</b></summary>

确认三件事：文件夹层级是 `plugins\ai_imggen\ai_imggen.pyp`（不是多套一层）、C4D 是**完全重启**而不是只关窗口、插件目录里能看到 `ai_imggen.pyp`、全部 `.py` 模块和 `resources` 文件夹。

</details>

<details>
<summary><b>点了没反应？</b></summary>

打开插件目录的 `debug.log`，看最后一条 `=== import rNN ===`：

- 有这行、但后面没有 `CreateLayout begin` → 崩在开窗前，把最后 20 行日志提到 Issue 里
- 连这行都没有 → 插件根本没被加载，检查目录层级

</details>

<details>
<summary><b>生成一直转圈 / 超时？</b></summary>

先看 `debug.log` 搜 `GENPHASE`：`异步提交 ok task=...` 说明提交成功，问题在轮询或站点；`站点忽略 async 参数` 是自动降级成同步，属正常。5 分钟后会兜底超时。

</details>

<details>
<summary><b>报 403 / 1010？</b></summary>

多半是 Cloudflare 瞬时限流，等几十秒重试即可。

</details>

<details>
<summary><b>出图存哪了？</b></summary>

默认在插件目录下的 `history/`，文件名是时间戳。想换位置：设置 →「出图保存」→ 浏览…。换成新目录时选「不搬」的话，旧记录的文件仍在原处，把路径改回去就能看见。

</details>

<details>
<summary><b>白模从哪来？</b></summary>

C4D 视口右上角把显示模式切成“素模 / 白模”，用系统截图或 C4D 的复制视图功能拿图即可。插件不会自动渲染，避免擅自占用你的渲染队列。

</details>

## English

### AI Image Workbench for Cinema 4D

An open-source **Cinema 4D AI image generation plugin for Windows**. Turn viewport clay renders into product visuals with an OpenAI-compatible image API, without switching between C4D, a browser and a file downloader.

- **Clay-render guidance**: use a C4D viewport capture to guide composition, camera angle and product placement
- **Six role-based references**: separate slots for clay, scene, material, lighting and two free references
- **Image-to-image workflow**: built-in prompt composition numbers only the references you actually use
- **A/B comparison and history**: compare results, restore prompts and references, or return to the saved camera position
- **Responsive interface**: asynchronous submission and polling keep Cinema 4D usable while images are generated
- **Model support**: Nano Banana, GPT Image and Seedream models, depending on what your API provider offers

**Download & install**: get the latest zip from [Releases](https://github.com/LLLLOOK/c4d-ai-imggen/releases/latest), extract the whole `ai_imggen` folder into your Cinema 4D `plugins` directory, fully restart C4D, then open `Extensions → AI 生图`.

**Requirements**: Cinema 4D 2026 / 2027 on Windows, plus your own OpenAI-compatible endpoint and API key. No pip packages are required. The plugin UI is currently in Chinese.

## 参与

- 有 bug 或想要功能 → 提 [Issue](../../issues)
- 提 Issue 请带上：C4D 版本、插件版本（窗口标题里的 `rNNN`）、`debug.log` 相关片段（**先删 Key**）
- 欢迎 PR，但请先开 Issue 说明要改什么，UI 像素级改动请附截图

<details>
<summary><b>开发者：仓库结构与离线测试</b></summary>

```text
ai_imggen.pyp     插件入口：主窗口 + 设置窗 + 命令注册
api.py            中转站 HTTP、模型能力表、历史落盘
preview.py        大画布与导航器（缩放 / 平移 / AB 对比）
hist_area.py      历史列表自绘区
areas_simple.py   9 个自绘小控件
dialogs.py        自绘弹窗与锚点定位
uiutil.py         日志、常量、绘制原语、SizedArea 基类
clip.py           Win32 剪贴板与文件框
guihelp.py        GeUserArea 挂载兼容层
resources/        工具条图标与历史状态点（运行时必需）
tests/            19 个离线测试 + 提示词穷举生成器
docs/             技术文档
tools/            一键打包脚本
```

逻辑层可以完全离线跑，不需要 C4D，也不连外网：

```bash
set PYTHONUTF8=1
python tests/test_api.py
python tests/test_async.py
python tests/test_hist_scroll.py
python -m py_compile ai_imggen.pyp api.py preview.py hist_area.py
```

- 全部测试清单与「改哪块必须跑哪个」的接线表在 [AGENTS.md](AGENTS.md)
- 开发过程笔记在 [docs/dev-notes.md](docs/dev-notes.md)
- 一键打包：`python tools/build_release.py --version 1.0.0`

⚠ 改 `.pyp` / `.py` 后必须**完全退出 C4D 再重开**，它不热重载。

</details>

## License

[MIT](LICENSE) © 2026 LLLLOOK
