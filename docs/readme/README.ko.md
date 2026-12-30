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
  <b>🇰🇷 한국어</b> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

디스크에 폴더 그대로 있는 인디·동인 게임을 위한 가벼운 런처입니다. 폴더를 커버가 있는 라이브러리로 만들고, 각 게임을 Proton 또는 Wine으로 실행하며, 게임이 안 켜질 때 도와줍니다.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira는 `.exe`가 든 폴더뿐인 게임을 위해 만들어졌습니다. 폴더를 지정하면 커버, 제대로 된 제목, 필터, 정렬을 갖춘 라이브러리가 생깁니다. 폴더는 그 자리에 그대로 있습니다. Chira는 게임을 옮기거나 복사하지 않습니다.

- **폴더로 만드는 시각적 라이브러리.** 커버와 제목 자동 검색, 태그, 필터, 이름·날짜·별점·플레이 시간순 정렬.
- **너그러운 검색.** 게임의 다른 이름(일본어, 로마자, 영어)을 알고, 오타가 있어도 찾습니다. 원하면 AI가 "농사", "던전" 같은 단어를 추가합니다.
- **게임별 페이지.** 설명, 스크린샷, 별점, 상태, 플레이 시간, 메모.
- **커버, 제목, 세이브.** Steam, GOG, itch.io, VNDB 등에서 커버와 제목을 고르고, 공유 사이트에서 100% 세이브를 찾으세요.
- **Proton 또는 Wine으로 실행.** 게임마다 설정이 따로 있습니다. Proton이 없으면 GE-Proton이나 UMU-Proton을 받아 줍니다.
- **게임이 안 될 때 도움.** 진단이 로그를 읽고 첫 번째 진짜 오류와 알려진 해결법을 보여 줍니다. AI에게 묻기는 선택 사항입니다.
- **공략, 수정, 사본.** ‘공략 및 수정’에서 Steam 가이드와 PCGamingWiki를 Chira 안에서 볼 수 있습니다. 해결법을 적어 두면 같은 오류가 날 때 진단이 보여 줍니다. 같은 게임이 여러 개면 카드 하나에 사본으로 표시됩니다.
- **나만의 도구.** Translator++, MTool, Textractor 또는 아무 프로그램이나 버튼으로 추가하세요.
- **내 언어로.** 13개 언어. 번역은 AI가 했고 아직 원어민 검수 전입니다. [교정 환영합니다](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **사라지지 않는 기록.** 플레이한 모든 게임의 시간, 세션, 별점. 라이브러리에서 지워도 남습니다.
- **가벼움.** 다운로드 약 75MB. 계정 없음, 원격 측정 없음.

Linux와 Windows 10 및 11(64비트)용입니다.

## 다운로드

### Windows

[릴리스 페이지](https://github.com/malnon-labs/chira-launcher/releases/latest)에서 `Chira_Launcher-<버전>-x86_64-setup.exe`(버전 0.4 이상)를 받아 실행하세요. 관리자 권한 없이 내 사용자 계정에만 설치됩니다. 설치 프로그램에 서명이 없어서 “Windows의 PC 보호” 화면이 나올 수 있습니다: **추가 정보 → 실행**.

Windows에서는 Proton이나 프리픽스 없이 게임을 바로 실행합니다. 일본어 Windows가 필요한 게임은 [Locale Emulator](https://github.com/xupefei/Locale-Emulator)로 실행할 수 있습니다(원하면 Chira가 내려받아 줍니다). 제거해도 라이브러리와 설정은 남습니다.

### Linux

[릴리스 페이지](https://github.com/malnon-labs/chira-launcher/releases/latest)에서 `Chira_Launcher-<버전>-x86_64.AppImage`를 받은 다음:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python과 Qt가 포함되어 있습니다. glibc 2.35 이상의 64비트 Linux(Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch)에서 동작합니다. Fedora (KDE)와 Linux Mint 22.3에서 테스트했습니다. AppImage가 FUSE 오류를 내면 `--appimage-extract-and-run`으로 실행하세요. 다운로드 확인은 같은 릴리스의 `.sha256` 파일로 할 수 있습니다.

처음 실행하면 짧은 설정이 나옵니다: 언어(시스템 언어가 미리 선택됨), 모양, 게임 폴더, Proton, 18+ 사이트, AI.

**첫 게임**
1. 설정에서, 또는 라이브러리의 **폴더 추가**로 게임 폴더를 추가하세요.
2. 게임의 실행 설정에서 Proton을 고르세요. 기본값은 가진 것 중 최신 GE-Proton입니다.
3. 게임을 클릭해 페이지를 열고 **실행**을 누르세요. 안 켜지면 **진단**을 누르세요.

<details>
<summary>소스에서 실행</summary>

Python 3.12 이상과 PySide6가 필요합니다.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## 손 안 가는 커버와 제목

- 각 게임의 진짜 exe를 찾고 엔진을 알아냅니다: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py 등.
- Steam, GOG, Epic, itch.io, Lutris, VNDB, Bing에서 커버, 제목, 태그를 가져옵니다. 일본어 제목은 내 언어로 번역할 수 있습니다.
- 잘못 찾았나요? 다른 결과를 고르거나, 이미지를 붙여 넣거나, 파일을 선택하세요.
- 별점을 주고, 메모하고, 라이브러리를 CSV, HTML, Markdown, 텍스트, JSON, XML로 내보내세요.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## 게임이 안 켜질 때

- 게임과 Proton 로그를 읽고, 무해한 수천 줄을 걸러 **첫 번째 치명적 오류**와 그 직전 상황을 보여 줍니다.
- 알려진 문제 목록과 대조해 해결법을 보여 줍니다.
- 클릭 한 번으로 오류를 웹에서 검색하거나, 전체 Proton 로그와 함께 다시 실행합니다.
- **AI에게 묻기**는 선택 사항입니다. 무료 온라인 모델 또는 내 PC의 모델(Chira가 다운로드할 수 있는 Gemma(현재 Linux 전용) 또는 Ollama의 내 모델)을 씁니다. 무엇이 전송되는지는 [개인정보](../PRIVACY.md)에 있습니다.

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## 둘러보기

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>게임 페이지: 설명과 스크린샷</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>게임별 Proton, 프리픽스, 옵션</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>완전한 세이브를 찾아 설치</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>세이브, 파일, Unity 번역 도구</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>삭제해도 남는 플레이 기록</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>배경, 색상, 스타일</td>
  </tr>
</table>

전체 목록은 [기능](../FEATURES.md)(영어)에 있습니다.

## 알아 두면 좋은 것

- **18+ 게임.** 18+ 게임 사이트는 **기본적으로 꺼져 있고**, 꺼진 동안에는 접속하지 않습니다. 자세한 내용은 [개인정보](../PRIVACY.md).
- **키보드와 컨트롤러.** Chira는 방향키나 게임패드로 조작할 수 있습니다.
- **온라인 게임과 안티치트 게임**은 Proton에서 아예 안 될 수 있습니다. 런처가 고칠 수 없는 부분입니다.
- **업데이트와 버그.** 설정 → 도움말에서 업데이트를 확인하고, 버그를 익명(계정 불필요) 또는 GitHub 이슈로 신고할 수 있습니다.

## 문제 신고

설정 → 도움말 → **버그 신고**를 쓰거나 [이슈를 여세요](https://github.com/malnon-labs/chira-launcher/issues/new/choose). 자세한 내용은 [CONTRIBUTING](../../CONTRIBUTING.md), 보안 문제는 [SECURITY](../../SECURITY.md).

## 더 보기

[기능](../FEATURES.md) · [개인정보](../PRIVACY.md) · [서드파티 소프트웨어](../THIRD-PARTY.md) (영어)

## 라이선스

[GPL-3.0-or-later](../../LICENSE)

<sub>AI 번역입니다. 기준 문서는 영어 README입니다. 스크린샷 속 게임 이름과 커버는 각 소유자의 것입니다.</sub>
