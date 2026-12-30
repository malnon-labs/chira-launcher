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
  <b>🇯🇵 日本語</b> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

ディスク上にフォルダのまま置いてあるインディーゲームや同人ゲームのための、軽いランチャーです。フォルダをカバー付きのライブラリにして、各ゲームを Proton か Wine で起動し、動かないときは原因探しを手伝います。

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira は「中に `.exe` があるだけのフォルダ」のゲームのために作られています。フォルダを指定すれば、カバー、正しいタイトル、フィルター、並べ替えの付いたライブラリになります。フォルダはそのまま：Chira がゲームを移動したりコピーしたりすることはありません。

- **フォルダがそのままライブラリに。** カバーとタイトルは自動取得。タグ、フィルター、名前・日付・評価・プレイ時間での並べ替え。
- **うろ覚えでも見つかる検索。** 日本語名、ローマ字、英語名を知っていて、タイプミスしても見つかります。AI で「農業」「ダンジョン」などの語を足すこともできます（任意）。
- **ゲームごとのページ。** 説明、スクリーンショット、評価、状態、プレイ時間、メモ。
- **カバー、タイトル、セーブ。** Steam、GOG、itch.io、VNDB などからカバーとタイトルを選び、共有サイトから 100% セーブを探せます。
- **Proton か Wine で起動。** 設定はゲームごと。Proton がなければ GE-Proton か UMU-Proton をダウンロードできます。
- **動かないときの助けに。** 診断機能がログを読み、最初の本当のエラーと既知の直し方を表示します。AI に聞くのは任意です。
- **攻略・修正・コピー。** 「攻略と修正」で Steam ガイドと PCGamingWiki を Chira の中で読めます。直し方をメモしておくと、同じエラーのときに診断が表示します。同じゲームが複数あれば、1 枚のカードにコピーとしてまとまります。
- **好きなツールを追加。** Translator++、MTool、Textractor、その他どんなプログラムもボタンにできます。
- **あなたの言語で。** 13 言語に対応。翻訳は AI 製でネイティブの校正はまだです。[修正歓迎](../../translations/README.md)。

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **残り続ける履歴。** 遊んだゲームのプレイ時間、回数、評価は、ライブラリから削除しても残ります。
- **軽量。** ダウンロードは約 75 MB。アカウント不要、テレメトリなし。

Linux と Windows 10 / 11（64 ビット）に対応しています。

## ダウンロード

### Windows

[リリースページ](https://github.com/malnon-labs/chira-launcher/releases/latest)から `Chira_Launcher-<バージョン>-x86_64-setup.exe`（バージョン 0.4 以降）を入手して実行します。管理者権限なしで、自分のユーザーだけにインストールされます。インストーラーは署名されていないため、「Windows によって PC が保護されました」と表示されることがあります。その場合は **詳細情報 → 実行** を選んでください。

Windows では Proton もプレフィックスも使わず、ゲームを直接起動します。日本語版 Windows が必要なゲームは [Locale Emulator](https://github.com/xupefei/Locale-Emulator) で起動できます（希望すれば Chira がダウンロードします）。アンインストールしてもライブラリと設定は残ります。

### Linux

[リリースページ](https://github.com/malnon-labs/chira-launcher/releases/latest)から `Chira_Launcher-<バージョン>-x86_64.AppImage` を入手して：

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python と Qt は同梱です。glibc 2.35 以降の 64 ビット Linux（Ubuntu 22.04+、Debian 12+、Fedora 36+、Arch）で動きます。Fedora (KDE) と Linux Mint 22.3 で動作確認済み。FUSE のエラーが出る場合は `--appimage-extract-and-run` を付けて実行してください。ダウンロードの確認には同じリリースの `.sha256` ファイルを使えます。

初回は短いセットアップがあります：言語（システムの言語が選ばれています）、見た目、ゲームフォルダ、Proton、18+ サイト、AI。

**最初の1本**
1. セットアップか、ライブラリの **フォルダーを追加** でゲームフォルダーを追加します。
2. ゲームの起動設定で Proton を選びます。既定は手元で最新の GE-Proton です。
3. ゲームをクリックしてページを開き、**起動** を押します。起動しなければ **診断** を押します。

<details>
<summary>ソースから実行する</summary>

Python 3.12 以降と PySide6 が必要です。

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## カバーもタイトルもおまかせ

- 本物の exe を見つけ、エンジンを判別します：Unity、Unreal、RPG ツクール、吉里吉里、WOLF RPG、Godot、Ren'Py など。
- Steam、GOG、Epic、itch.io、Lutris、VNDB、Bing からカバー、タイトル、タグを取得。日本語タイトルはあなたの言語に翻訳できます。
- 違う結果なら、別の候補を選ぶ、画像を貼る、ファイルを選ぶ。
- 星で評価し、メモを残し、ライブラリを CSV、HTML、Markdown、テキスト、JSON、XML で書き出せます。

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## ゲームが起動しないとき

- ゲームと Proton のログを読み、何千行もの無害な行を捨てて、**最初の致命的エラー** とそこまでの流れを表示します。
- 既知の問題の一覧と照合して、直し方を表示します。
- エラーをワンクリックでウェブ検索、または Proton の詳細ログ付きで再起動。
- **AI に聞く** は任意です。無料のオンラインモデルか、自分の PC で動くモデル（Chira がダウンロードできる Gemma（今は Linux のみ）、または Ollama にある自分のモデル）を使えます。送信内容は[プライバシー](../PRIVACY.md)をご覧ください。

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## 画面

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>ゲームページ：説明とスクリーンショット</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>ゲームごとの Proton・プレフィックス・オプション</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>完全なセーブを探してインストール</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>セーブ、ファイル、Unity 翻訳ツール</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>遊んだ記録は削除後も残ります</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>背景・色・スタイル</td>
  </tr>
</table>

全機能は[機能一覧](../FEATURES.md)（英語）にあります。

## 知っておくと良いこと

- **18 禁ゲーム。** 18 禁サイトは **初期状態ではオフ** で、オフの間は接続しません。詳細は[プライバシー](../PRIVACY.md)。
- **キーボードとコントローラー。** 矢印キーでもゲームパッドでも操作できます。
- **オンラインゲームやアンチチート付きのゲーム** は Proton では動かないことがあります。ランチャーでは解決できません。
- **更新とバグ報告。** 設定 → ヘルプ から更新の確認と、匿名（アカウント不要）または GitHub Issue でのバグ報告ができます。

## 問題の報告

設定 → ヘルプ → **バグを報告**、または [Issue を作成](https://github.com/malnon-labs/chira-launcher/issues/new/choose)。詳しくは [CONTRIBUTING](../../CONTRIBUTING.md)、セキュリティの問題は [SECURITY](../../SECURITY.md) へ。

## その他

[機能一覧](../FEATURES.md) · [プライバシー](../PRIVACY.md) · [サードパーティ](../THIRD-PARTY.md)（英語）

## ライセンス

[GPL-3.0-or-later](../../LICENSE)

<sub>AI による翻訳です。正本は英語版 README です。スクリーンショット内のゲーム名とカバーは各権利者に帰属します。</sub>
