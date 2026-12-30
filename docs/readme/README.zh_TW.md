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
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <b>🇹🇼 繁體中文</b>
</p>

一款輕量的啟動器，專為以一般資料夾形式放在硬碟裡的獨立遊戲與同人遊戲打造。它把你的資料夾變成有封面的遊戲庫，用 Proton 或 Wine 執行每款遊戲，並在遊戲打不開時幫你排查。

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira 是為「一個資料夾裡放著一個 `.exe`」的遊戲準備的。指定你的資料夾，就能得到一個有封面、有正確標題、可篩選可排序的遊戲庫。資料夾原地不動：Chira 不會移動或複製你的遊戲。

- **資料夾變成視覺化遊戲庫。** 自動取得封面與標題，支援標籤、篩選，以及依名稱、日期、評分或遊玩時間排序。
- **寬容的搜尋。** 認得遊戲的其他名稱（日文、羅馬字、英文），打錯字也找得到。可選擇讓 AI 補上「種田」「地城」之類的詞。
- **每款遊戲一個頁面，** 有簡介、截圖、你的評分、狀態、遊玩時間與筆記。
- **封面、標題與存檔。** 從 Steam、GOG、itch.io、VNDB 等挑選封面與標題，並在存檔分享站尋找 100% 存檔。
- **用 Proton 或 Wine 執行，** 每款遊戲獨立設定。沒有 Proton 的話，Chira 可以幫你下載 GE-Proton 或 UMU-Proton。
- **遊戲跑不動時能幫忙。** 「診斷」會讀記錄檔，顯示第一個真正的錯誤與已知解法。問 AI 是選用的。
- **攻略、修正與副本。** 「攻略與修正」可在 Chira 裡閱讀 Steam 指南和 PCGamingWiki。記下解決辦法後，再遇到同樣的錯誤，「診斷」會顯示出來。重複的遊戲會以副本顯示在同一張卡片上。
- **帶上你的工具。** 把 Translator++、MTool、Textractor 或任何程式加成按鈕。
- **使用你的語言。** 共 13 種語言。譯文由 AI 完成，尚未經母語者校對，[歡迎指正](../../translations/README.md)。

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **不會遺失的歷史紀錄。** 玩過的每款遊戲，連同時數、次數與評分，即使從遊戲庫移除也會保留。
- **輕量。** 下載約 75 MB。不需帳號，沒有遙測。

支援 Linux 以及 Windows 10 和 11（64 位元）。

## 下載

### Windows

從[發行頁面](https://github.com/malnon-labs/chira-launcher/releases/latest)取得 `Chira_Launcher-<版本>-x86_64-setup.exe`（0.4 或更新版本）並執行。它只為目前的使用者安裝，不需要系統管理員權限。安裝程式沒有簽章，Windows 可能顯示「Windows 已保護您的電腦」：**其他資訊 → 仍要執行**。

在 Windows 上遊戲直接啟動，不需要 Proton 和前綴。需要日文 Windows 的日文遊戲可以透過 [Locale Emulator](https://github.com/xupefei/Locale-Emulator) 啟動（需要時 Chira 會為你下載）。解除安裝後遊戲庫和設定會保留。

### Linux

從[發行頁面](https://github.com/malnon-labs/chira-launcher/releases/latest)取得 `Chira_Launcher-<版本>-x86_64.AppImage`，然後：

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python 與 Qt 已內建。可在 glibc 2.35 或更新的 64 位元 Linux 上執行（Ubuntu 22.04+、Debian 12+、Fedora 36+、Arch）。已在 Fedora (KDE) 與 Linux Mint 22.3 上測試。如果 AppImage 出現 FUSE 問題，請加上 `--appimage-extract-and-run` 執行。可用同一版本裡的 `.sha256` 檔驗證下載。

首次啟動會有簡短的設定：語言（預設選取系統語言）、外觀、遊戲資料夾、Proton、18+ 網站與 AI。

**你的第一款遊戲**
1. 在設定精靈中，或用遊戲庫裡的 **新增資料夾**，加入你的遊戲目錄。
2. 在遊戲的啟動設定中選一個 Proton。預設使用你現有最新的 GE-Proton。
3. 點一下遊戲打開它的頁面，按 **啟動**。打不開就按 **診斷**。

<details>
<summary>從原始碼執行</summary>

需要 Python 3.12+ 與 PySide6。

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## 封面與標題，不用你費心

- 找到每款遊戲真正的 exe，並辨識引擎：Unity、Unreal、RPG Maker、吉里吉里、Wolf RPG、Godot、Ren'Py 等。
- 從 Steam、GOG、Epic、itch.io、Lutris、VNDB 與 Bing 取得封面、標題與標籤。日文標題可翻譯成你的語言。
- 配對錯了？換一個結果、貼上圖片或選擇檔案。
- 給星等、記筆記，並把遊戲庫匯出為 CSV、HTML、Markdown、文字、JSON 或 XML。

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## 遊戲打不開的時候

- 讀取遊戲與 Proton 的記錄檔，濾掉成千上萬行無害訊息，顯示**第一個致命錯誤**以及它之前發生了什麼。
- 與已知問題表比對，並提供解法。
- 一鍵上網搜尋錯誤，或帶完整 Proton 記錄重新啟動遊戲。
- **問 AI** 是選用的：可用免費的線上模型，或你電腦上的模型（Chira 可以下載的 Gemma（目前僅限 Linux），或你自己在 Ollama 裡的模型）。會傳送哪些內容請見[隱私說明](../PRIVACY.md)。

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## 介面一覽

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>遊戲頁面：簡介與截圖</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>每款遊戲獨立的 Proton、前綴與選項</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>找到完整存檔並安裝</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>存檔、檔案與 Unity 翻譯工具</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>玩過的一切，移除後依然保留</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>背景、顏色與風格</td>
  </tr>
</table>

完整列表請見[功能說明](../FEATURES.md)（英文）。

## 須知

- **18+ 遊戲。** 18+ 遊戲網站**預設關閉**，關閉期間不會連線。詳見[隱私說明](../PRIVACY.md)。
- **鍵盤與手把。** 可以用方向鍵或手把操作 Chira。
- **線上遊戲與有反作弊的遊戲** 在 Proton 下可能完全無法執行，這不是啟動器能解決的。
- **更新與回報。** 在 設定 → 說明 中檢查更新、回報問題，可匿名傳送（不需帳號）或提交 GitHub issue。

## 回報問題

使用 設定 → 說明 → **報告問題**，或[提交 issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose)。更多請見 [CONTRIBUTING](../../CONTRIBUTING.md)；安全問題請見 [SECURITY](../../SECURITY.md)。

## 更多

[功能說明](../FEATURES.md) · [隱私說明](../PRIVACY.md) · [第三方軟體](../THIRD-PARTY.md)（英文）

## 授權

[GPL-3.0-or-later](../../LICENSE)

<sub>由 AI 翻譯，以英文 README 為準。截圖中的遊戲名稱與封面屬於其各自擁有者。</sub>
