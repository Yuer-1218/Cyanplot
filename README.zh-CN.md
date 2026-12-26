<div align="center">

# Cyanplot

<p><a href="README.md">English</a> &nbsp;|&nbsp; <strong>简体中文</strong></p>

**AI 写代码，你来给图定稿。**<br/>
从 Codex 或 Claude Code 打开 Matplotlib 图表，拖动图例、点选换色，或直接在画布下方让内嵌 AI 调整字号。

<p>
  <a href="#全平台安装指南windows--macos--linux"><strong>安装</strong></a>
  &nbsp;·&nbsp;
  <a href="#快速上手">快速上手</a>
  &nbsp;·&nbsp;
  <a href="#ai-agent-与-mcp-深度联动">AI Agent 联动</a>
  &nbsp;·&nbsp;
  <a href="#类-drawio-画布交互与快捷键">画布操作指南</a>
  &nbsp;·&nbsp;
  <a href="#cli-命令速查">CLI 速查</a>
</p>

<p>
  <a href="https://github.com/Yuer-1218/Cyanplot/releases/download/v0.1.0/cyanplot-demo-1080p.mp4">
    <img src="docs/cyanplot-demo.webp" width="864" alt="Cyanplot 演示，从 Codex 打开图表，手动拖动图例，用内嵌 AI 修改字号"/>
  </a>
</p>

<p>
  <a href="https://github.com/Yuer-1218/Cyanplot/releases/download/v0.1.0/cyanplot-demo-1080p.mp4"><strong>下载 25 秒演示视频</strong></a>
  &nbsp;·&nbsp; 1080p MP4 &nbsp;·&nbsp; 6.6 MB
</p>

<p>
  <a href="https://github.com/Yuer-1218/Cyanplot/actions/workflows/ci.yml">
    <img src="https://github.com/Yuer-1218/Cyanplot/actions/workflows/ci.yml/badge.svg" alt="CI Status"/>
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-161E26?style=flat-square&color=2C626C" alt="Windows | macOS | Linux"/>
  <img src="https://img.shields.io/badge/Python-%E2%89%A5%203.9%20%C2%B7%20Matplotlib-161E26?style=flat-square&color=3FA89A" alt="Python >= 3.9 · Matplotlib"/>
  <img src="https://img.shields.io/badge/Version-v0.1.0-4DC9DE?style=flat-square&labelColor=161E26" alt="v0.1.0"/>
  <img src="https://img.shields.io/badge/UI%20%26%20Figures-English%20%2F%20%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-4DC9DE?style=flat-square&labelColor=161E26" alt="English / 简体中文"/>
  <img src="https://img.shields.io/badge/License-MIT%20(excl.%20Anthropic)-75B9FE?style=flat-square&labelColor=161E26" alt="MIT License (excluding Anthropic)"/>
</p>

</div>

---

## 核心特性

- **类 draw.io 无网格直拖、8 向缩放、方向键微调与动态参考线**：采用 `1000+ FPS` 原生 Qt 叠加层，点击任意文本（X/Y/右 Y 轴标题、子图标题、总标题、`(a)(b)` 子图标号、标注）、图例、局部放大框或单个子图即亮起蓝色选中框；子图脱离 `GridSpec` 限制支持全画布无网格自由拖放与 8 点缩放，靠近画布中线或兄弟元素边缘自动弹出磁吸参考线，选中后可直接用 **`↑ ↓ ← →` 方向键像素级微调**。
- **原地精调 + 毫秒级左右对比（采纳覆盖 / 放弃还原）**：告别反复 Fork 杂乱文件，支持 `< 15 ms` 改前/改后瞬时对比、完整 `Ctrl+Z` / `Ctrl+Y` 撤销栈，以及面向人机并发编辑的三方结构化合并与 CAS 原子保存保护。
- **谁唤起就联动谁（深度宿主 AI 协同）**：从 **Claude Code**、**Codex CLI**、**Antigravity** 或 **Cursor** 启动 `cyanplot open` 时，桌面端底部命令栏自动识别并绑定该宿主（支持 Windows / Linux / macOS 三平台进程链与环境变量识别），简单改字号/换配色 `< 10 ms` 本地即时生效并写入宿主事件流，复杂需求无缝回传原对话继续处理。
- **SHA-256 科研数据防篡改审计**：原始 CSV / Excel / JSON / NPZ / MAT 文件全程只读锁定指纹；导出前可运行 `cyanplot audit` 自动排查数据漂移、NaN 与坐标轴静默裁切。
- **中英双文图一键无损切换 & 跨平台字体方案**：内置 7 套学术混排字体方案，跨平台自动匹配中文字体（Windows `SimSun/微软雅黑` · macOS `Songti SC/PingFang SC` · Linux `Noto Serif/Sans CJK SC`），混合中文与 `$LaTeX$` 公式零方框缺字；工作台界面也支持右上角一键切换 `EN / 中文`。
- **21 套顶刊/主流框架样例库 & 正交风格同步**：覆盖 IEEE、Nature、Science、Lancet、Origin、Seaborn、Plotly 等 6 大类 21 套科研图型；`cyanplot style-sync` 只同步视觉风格与同名曲线配色，**绝不改变柱状图/热力图等目标图型**。
- **终稿高分导出 + 零依赖纯净 `.py` 脚本**：支持 600–1200 DPI PDF/PNG/SVG/EPS（可选本机 TeX Live `--usetex`）以及**不依赖 Cyanplot 的纯净 Matplotlib `.py` 源码**，完整保留所有拖拽位置与子图坐标。

---

## 界面预览

<p align="center">
  <img src="docs/studio-zh.png" alt="Cyanplot Studio 简体中文工作台" width="94%"/>
</p>

<details>
<summary><strong>查看更多预览：英文工作台界面 &amp; 21 套内置顶刊模板总览</strong></summary>

<br/>

<p align="center">
  <img src="docs/studio-en.png" alt="Cyanplot Studio English UI" width="94%"/>
</p>

<br/>

<p align="center">
  <img src="docs/gallery-showcase.png" alt="Cyanplot 内置出版级样例库" width="94%"/>
</p>

</details>

---

## 全平台安装指南（Windows / macOS / Linux）

Cyanplot 需要 **Python 3.9+**，全面支持 **Windows 10/11**、**macOS（Apple Silicon M 系列与 Intel）** 和 **Linux（Ubuntu / Debian / Fedora / Arch）**。桌面端自动兼容 **PySide6**（跨平台首选）、**PyQt6** 与 **PyQt5**。

### Windows（10 / 11 · PowerShell / Anaconda / venv）

```powershell
# 推荐：完整安装（桌面端 PySide6 + MCP 服务 + 文件热监听）
pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# 如果您已使用自带 PyQt5 的 Anaconda 环境，可跳过 PySide6：
pip install "cyanplot[mcp,watch] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# 验证并打开内置 IEEE 样例
cyanplot --version
cyanplot open --sample ieee_line_inset
```

> **可选真 LaTeX 编译（`--usetex`）**：日常交互默认使用极速 STIX 数学引擎，无需安装 LaTeX；仅当终稿导出需勾选真 LaTeX 编译时再安装 TeX Live / MiKTeX。

---

### macOS（Apple Silicon M1–M4 与 Intel 均原生支持）

```bash
# 建议使用 venv / conda / uv 虚拟环境
python3 -m venv .venv && source .venv/bin/activate

# 安装完整版（PySide6 原生支持 macOS arm64 / x86_64）
pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# 验证并拉起桌面工作室
cyanplot --version
cyanplot open --sample ieee_line_inset
```

> **macOS 字体支持**：切换中文图时自动匹配 macOS 原生 `Songti SC` / `PingFang SC` / `STSong` 与 `Times New Roman`，无需额外装字体。如需真 LaTeX 终稿导出可执行 `brew install --cask mactex-no-gui`。

---

### Linux（Ubuntu / Debian / Fedora / Arch）

#### 1. 安装 Qt 运行库与中文字体（桌面端需要）

```bash
# Ubuntu / Debian
sudo apt-get update
sudo apt-get install -y \
  libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
  libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libdbus-1-3 \
  fonts-liberation fonts-noto-cjk

# Fedora / RHEL
sudo dnf install -y libxkbcommon-x11 xcb-util-cursor mesa-libGL liberation-serif-fonts google-noto-serif-cjk-sc-fonts

# Arch Linux
sudo pacman -S libxkbcommon-x11 xcb-util-cursor ttf-liberation noto-fonts-cjk
```

#### 2. 安装 Cyanplot

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# 验证并打开工作室
cyanplot --version
cyanplot open --sample ieee_line_inset
```

> **无桌面 Linux 服务器 / SSH**：所有 CLI、MCP、数据体检、风格同步和 600 DPI 导出命令均支持完全无头（Headless）运行；自动化测试只需设置 `QT_QPA_PLATFORM=offscreen`。

---

## 快速上手

```bash
# 1. 打开 21 套内置模板中的 IEEE 折线 + 局部放大图
cyanplot open --sample ieee_line_inset

# 2. 透明探针查看实验数据列名、NaN、SHA-256 指纹及推荐/可行图型
cyanplot inspect results/exp_depth.csv

# 3. 初始化锁定数据指纹的工程文件（默认 IEEE Times 风格）
cyanplot init results/exp_depth.csv --theme ieee_times -o fig_depth.plot.json

# 4. AI 体检（数据完整性 + 防静默裁切 + 生成视觉巡检图）
cyanplot audit fig_depth.plot.json --preview preview.png

# 5. 非阻塞拉起桌面端进行类 draw.io 精修
cyanplot open fig_depth.plot.json

# 6. 一键同步多张论文图的风格（不改目标图型）
cyanplot style-sync --from fig1_line.plot.json --to fig2_bar.plot.json fig3_heatmap.plot.json

# 7. 导出 600 DPI 终稿 PDF / PNG 与零依赖纯净 .py 脚本
cyanplot export fig_depth.plot.json --formats pdf,png,py --dpi 600
```

---

## AI Agent 与 MCP 深度联动

### 1. 一键安装混合模式 `/cyanplot` Skill

```bash
# 支持首轮用 /cyanplot 显式激活，后续多轮追问无需重复输入前缀
cyanplot setup-agent --install claude,codex,antigravity
```

### 2. 注册 MCP Server（Claude Code / Codex / Cursor / Antigravity）

```bash
# Claude Code 一行注册
claude mcp add cyanplot -- cyanplot-mcp
```

或将以下片段加入客户端 MCP 配置：

```json
{
  "mcpServers": {
    "cyanplot": {
      "command": "cyanplot-mcp",
      "args": []
    }
  }
}
```

### 3. 日常论文对话示例

- **第 1 轮**：`/cyanplot 用刚才的 results/exp_depth.csv 画张 IEEE 单栏图，放 Section IV-A，突出 Proposed 比 MMSE 的优势`
- **第 2 轮**（免前缀）：`把局部放大图挪到右下角，然后把配色同步给 fig2.plot.json`
- **桌面端微调**：在画布上拖一下坐标轴标题或子图位置、按方向键微调，或在底部命令栏直接输入 `所有的字体都放大1号` / `切换为中文图`
- **第 3 轮**：`定稿了，导出 600 DPI PDF 和纯净 .py 脚本`

---

## 类 draw.io 画布交互与快捷键

| 操作 | 交互方式 |
|---|---|
| **选中元素** | 单击任意标题、X/Y 轴标签、总标题、`(a)(b)` 标号、标注、图例、局部放大框、子图边框/空白区，或在左侧图层树单击 |
| **无网格自由拖动** | 拖动选中元素即可全画布自由移动（脱离 GridSpec 束缚，`1000+ FPS` 流畅无拖尾） |
| **8 向缩放** | 拖动选中子图或局部放大框上的 **8 个蓝色控制点**（四角 + 四边）自由缩放 |
| **动态磁吸参考线** | 拖动/缩放靠近画布中线（青色虚线）或兄弟元素边线/等宽等高（品红虚线）自动吸附；**按住 `Shift`** 或点击顶栏 **「参考线」** 可临时关闭磁吸 |
| **方向键像素微调** | `↑ ↓ ← →` 每次 **`2 px`** · `Ctrl + 方向键`（或 `Alt + 方向键`）每次 **`1 px`** 精调 · `Shift + 方向键` 每次 **`10 px`** 快移 |
| **原地改字** | **双击** 画布上任意文字直接弹出编辑框（支持 `$LaTeX$` 公式） |
| **删除与撤销** | 选中后按 **`Delete` / `Backspace`** 或在左侧图层树右键删除，全部支持 **`Ctrl + Z` / `Ctrl + Y`** 撤销重做 |
| **自由缩放画布** | **`Ctrl + 滚轮`** 以鼠标为锚点在 **25% – 400%** 无级平滑缩放，或使用 `−` / 下拉 / `+` / `Ctrl + 0` |
| **改前/改后对比** | 点击 **`⇄ 对比`** 瞬切左右对照，确认后点 **采纳覆盖** 或 **放弃还原** |

---

## CLI 命令速查

`cyanplot` 为主命令，同时保留 `pubfig` 兼容别名：

| 命令 | 说明 |
|---|---|
| `cyanplot open [文件...] [--sample ID] [--wait]` | 拉起 Cyanplot Studio 桌面端（默认单实例非阻塞） |
| `cyanplot inspect <数据文件> [--json]` | 探针检查列名、NaN、数值范围、SHA-256 及推荐图型 |
| `cyanplot recommend <数据文件>` | 给出「推荐图型」与「可行图型」清单 |
| `cyanplot init <数据文件> [-o fig.plot.json]` | 从数据文件初始化带 SHA-256 指纹锁的工程 |
| `cyanplot patch [fig.plot.json] [--set k=v] [--theme ...]` | 原地结构化改图（桌面端自动热更新对比） |
| `cyanplot audit [fig.plot.json] [--preview out.png] [--relock]` | 执行数据指纹锁与防静默裁切体检 |
| `cyanplot style-sync --from <源图> --to <目标图...>` | 跨图正交风格同步（绝不改变目标图型） |
| `cyanplot export [fig.plot.json] [--formats pdf,png,py] [--dpi 600] [--usetex]` | 导出出版级矢量/位图与纯净 `.py` 脚本 |
| `cyanplot gallery list \| spawn <id>` | 浏览或实例化 21 套内置及个人样例模板 |
| `cyanplot themes` | 查看 13 套内置顶刊/框架主题、色板与期刊尺寸预设 |
| `cyanplot setup-agent [--install claude,codex,antigravity,dsh]` | 安装 `/cyanplot` Skill 并打印 MCP 配置 |
| `cyanplot mcp` / `cyanplot-mcp` | 启动 stdio MCP Server |

---

## 开发与测试

```bash
git clone https://github.com/Yuer-1218/Cyanplot.git
cd Cyanplot
pip install -e ".[all]" pytest

# 运行全部 34 项跨平台自动化测试（含 21 模板独立脚本执行校验）
QT_QPA_PLATFORM=offscreen pytest -v
```

GitHub Actions 每次推送都会在 **Ubuntu (Linux)**、**macOS** 和 **Windows** 三大平台自动运行全量测试与 CLI 冒烟测试。

---

<div align="center">
  <sub>Cyanplot 为独立开源项目，采用 <a href="LICENSE">MIT License（不含 Anthropic, PBC）</a> 协议发布。</sub>
</div>
