<p align="center">
  <img src="../../packaging/chira.png" alt="Chira Launcher" width="112">
</p>

<h1 align="center">Chira Launcher</h1>

<p align="center">
  <a href="../../README.md">🇬🇧 English</a> ·
  <a href="README.es.md">🇪🇸 Español</a> ·
  <a href="README.pt_BR.md">🇧🇷 Português (Brasil)</a> ·
  <a href="README.fr.md">🇫🇷 Français</a> ·
  <a href="README.de.md">🇩🇪 Deutsch</a> ·
  <a href="README.it.md">🇮🇹 Italiano</a> ·
  <a href="README.pl.md">🇵🇱 Polski</a> ·
  <a href="README.ru.md">🇷🇺 Русский</a> ·
  <a href="README.tr.md">🇹🇷 Türkçe</a> ·
  <a href="README.ja.md">🇯🇵 日本語</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <b>🇨🇳 简体中文</b> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

一个轻量的启动器，专为以普通文件夹形式放在硬盘里的独立游戏和同人游戏而做。它把你的文件夹变成带封面的游戏库，用 Proton 或 Wine 运行每个游戏，并在游戏打不开时帮你排查。

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira 是为“一个文件夹里放着一个 `.exe`”的游戏准备的。指定你的文件夹，就能得到一个有封面、有正确标题、可筛选可排序的游戏库。文件夹原地不动：Chira 不会移动或复制你的游戏。

- **文件夹变成可视化游戏库。** 自动获取封面和标题，支持标签、筛选，以及按名称、日期、评分或游玩时间排序。
- **宽容的搜索。** 认得游戏的其他名称（日文、罗马字、英文），打错字也能找到。可选让 AI 补充“种田”“地牢”之类的词。
- **每个游戏一个页面，** 有简介、截图、你的评分、状态、游玩时间和笔记。
- **封面、标题与存档。** 从 Steam、GOG、itch.io、VNDB 等选择封面和标题，并在存档分享站找 100% 存档。
- **用 Proton 或 Wine 运行，** 每个游戏独立设置。没有 Proton 的话，Chira 可以帮你下载 GE-Proton 或 UMU-Proton。
- **游戏跑不起来时能帮忙。** “诊断”会读日志，显示第一个真正的错误和已知解法。问 AI 是可选的。
- **攻略、修复与副本。** “攻略与修复”可在 Chira 里阅读 Steam 指南和 PCGamingWiki。记下解决办法后，再遇到同样的错误，“诊断”会显示出来。重复的游戏会作为副本显示在同一张卡片上。
- **自带你的工具。** 把 Translator++、MTool、Textractor 或任何程序加成按钮。
- **使用你的语言。** 共 13 种语言。译文由 AI 完成，尚未经母语者校对，[欢迎指正](../../translations/README.md)。

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **不会丢的历史记录。** 玩过的每个游戏，连同时长、次数和评分，即使从库中移除也会保留。
- **轻量。** 下载约 75 MB。无需账号，没有遥测。

支持 Linux 以及 Windows 10 和 11（64 位）。

## 下载

### Windows

从[发布页面](https://github.com/malnon-labs/chira-launcher/releases/latest)获取 `Chira_Launcher-<版本>-x86_64-setup.exe`（0.4 或更新版本）并运行。它只为当前用户安装，不需要管理员权限。安装程序没有签名，Windows 可能提示“Windows 已保护你的电脑”：**更多信息 → 仍要运行**。

在 Windows 上游戏直接启动，不需要 Proton 和前缀。需要日文 Windows 的日文游戏可以通过 [Locale Emulator](https://github.com/xupefei/Locale-Emulator) 启动（需要时 Chira 会为你下载）。卸载后游戏库和设置会保留。

### Linux

从[发布页面](https://github.com/malnon-labs/chira-launcher/releases/latest)获取 `Chira_Launcher-<版本>-x86_64.AppImage`，然后：

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python 和 Qt 已内置。可在 glibc 2.35 或更新的 64 位 Linux 上运行（Ubuntu 22.04+、Debian 12+、Fedora 36+、Arch）。已在 Fedora (KDE) 和 Linux Mint 22.3 上测试。如果 AppImage 提示 FUSE 问题，请加 `--appimage-extract-and-run` 运行。可用同一版本里的 `.sha256` 文件校验下载。

首次启动会有一个简短的设置：语言（默认选中系统语言）、外观、游戏文件夹、Proton、18+ 网站和 AI。

**你的第一个游戏**
1. 在设置向导里，或用游戏库里的 **添加文件夹**，加入你的游戏目录。
2. 在游戏的启动设置里选一个 Proton。默认使用你已有的最新 GE-Proton。
3. 点击游戏打开它的页面，按 **启动**。打不开就按 **诊断**。

<details>
<summary>从源码运行</summary>

需要 Python 3.12+ 和 PySide6。

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## 封面和标题，不用你操心

- 找到每个游戏真正的 exe，并识别引擎：Unity、Unreal、RPG Maker、吉里吉里、Wolf RPG、Godot、Ren'Py 等。
- 从 Steam、GOG、Epic、itch.io、Lutris、VNDB 和 Bing 获取封面、标题和标签。日文标题可以翻译成你的语言。
- 匹配错了？换一个结果、粘贴图片或选择文件。
- 打星、记笔记，并把游戏库导出为 CSV、HTML、Markdown、文本、JSON 或 XML。

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## 游戏打不开的时候

- 读取游戏和 Proton 的日志，滤掉成千上万行无害信息，显示**第一个致命错误**以及它之前发生了什么。
- 与已知问题表比对，并给出解法。
- 一键上网搜索错误，或带完整 Proton 日志重新启动游戏。
- **问 AI** 是可选的：可用免费的在线模型，或你电脑上的模型（Chira 可以下载的 Gemma（目前仅限 Linux），或你自己在 Ollama 里的模型）。发送哪些内容见[隐私说明](../PRIVACY.md)。

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## 界面一览

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>游戏页面：简介与截图</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>每个游戏独立的 Proton、前缀和选项</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>找到完整存档并安装</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>存档、文件与 Unity 翻译工具</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>玩过的一切，移除后依然保留</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>背景、颜色与风格</td>
  </tr>
</table>

完整列表见[功能说明](../FEATURES.md)（英文）。

## 须知

- **18+ 游戏。** 18+ 游戏网站**默认关闭**，关闭期间不会访问它们。详见[隐私说明](../PRIVACY.md)。
- **键盘与手柄。** 可以用方向键或手柄操作 Chira。
- **网络游戏和带反作弊的游戏** 在 Proton 下可能完全无法运行，这不是启动器能解决的。
- **更新与反馈。** 在 设置 → 帮助 中检查更新、报告问题，可匿名发送（无需账号）或提交 GitHub issue。

## 报告问题

使用 设置 → 帮助 → **报告问题**，或[提交 issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose)。更多见 [CONTRIBUTING](../../CONTRIBUTING.md)；安全问题见 [SECURITY](../../SECURITY.md)。

## 更多

[功能说明](../FEATURES.md) · [隐私说明](../PRIVACY.md) · [第三方软件](../THIRD-PARTY.md)（英文）

## 许可证

[GPL-3.0-or-later](../../LICENSE)

<sub>由 AI 翻译，以英文 README 为准。截图中的游戏名称和封面归其所有者所有。</sub>
