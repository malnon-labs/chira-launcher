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
  <b>🇵🇱 Polski</b> ·
  <a href="README.ru.md">🇷🇺 Русский</a> ·
  <a href="README.tr.md">🇹🇷 Türkçe</a> ·
  <a href="README.ja.md">🇯🇵 日本語</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

Lekki launcher do gier indie i doujin, które leżą jako zwykłe foldery na dysku. Zamienia Twoje foldery w bibliotekę z okładkami, uruchamia każdą grę przez Protona lub Wine i pomaga, gdy któraś nie chce ruszyć.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira jest dla gier, które są po prostu folderem z plikiem `.exe` w środku. Wskaż jej foldery, a dostaniesz bibliotekę z okładkami, właściwymi tytułami, filtrami i sortowaniem. Foldery zostają tam, gdzie są: Chira nie przenosi ani nie kopiuje gier.

- **Wizualna biblioteka Twoich folderów.** Okładki i tytuły automatycznie, tagi, filtry i sortowanie po nazwie, dacie, ocenie lub czasie gry.
- **Wyszukiwarka, która wybacza.** Zna inne nazwy gry (japońską, romaji, angielską) i znajdzie ją mimo literówki. Opcjonalnie AI dodaje słowa typu „farma” albo „lochy”.
- **Strona każdej gry** z opisem, zrzutami, oceną, statusem, czasem gry i notatkami.
- **Okładki, tytuły i zapisy.** Wybierz okładkę i tytuł ze Steama, GOG, itch.io, VNDB i innych, znajdź zapisy 100 % na stronach z zapisami.
- **Uruchamia przez Protona lub Wine,** każdą grę z własnymi ustawieniami. Jeśli nie masz Protona, Chira pobierze GE-Proton albo UMU-Proton.
- **Pomaga, gdy gra nie działa.** Diagnoza czyta logi, pokazuje pierwszy prawdziwy błąd i znane rozwiązanie. Pytanie do AI jest opcjonalne.
- **Poradniki, poprawki i kopie.** „Poradniki i poprawki” pokazują poradniki Steam i PCGamingWiki wewnątrz Chiry. Diagnoza pamięta zapisane przez ciebie rozwiązanie. Gry, które masz podwójnie, są kopiami na jednej karcie.
- **Własne narzędzia.** Dodaj Translator++, MTool, Textractor albo dowolny program jako przycisk.
- **W Twoim języku.** 13 języków. Tłumaczenia zrobiło AI i nie sprawdzali ich jeszcze native speakerzy; [poprawki mile widziane](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Historia, która zostaje.** Każda gra, w którą grałeś, z czasem, sesjami i oceną, nawet po usunięciu jej z biblioteki.
- **Lekka.** Pobieranie to około 75 MB. Bez konta, bez telemetrii.

Na Linuksa oraz Windows 10 i 11 (64-bit).

## Pobieranie

### Windows

Pobierz `Chira_Launcher-<wersja>-x86_64-setup.exe` ze [strony wydań](https://github.com/malnon-labs/chira-launcher/releases/latest) (wersja 0.4 lub nowsza) i uruchom. Instaluje się tylko dla twojego użytkownika, bez uprawnień administratora. Instalator nie jest podpisany, więc Windows może pokazać „System Windows ochronił ten komputer”: **Więcej informacji → Uruchom mimo to**.

Na Windows gry startują bezpośrednio, bez Protona i prefiksu. Japońskie gry, które potrzebują japońskiego Windows, Chira może uruchomić przez [Locale Emulator](https://github.com/xupefei/Locale-Emulator) (Chira pobierze go, jeśli chcesz). Po odinstalowaniu biblioteka i ustawienia zostają.

### Linux

Pobierz `Chira_Launcher-<wersja>-x86_64.AppImage` ze [strony wydań](https://github.com/malnon-labs/chira-launcher/releases/latest), a potem:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python i Qt są w paczce. Działa na 64-bitowym Linuksie z glibc 2.35 lub nowszym (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Testowana na Fedorze (KDE) i Linux Mint 22.3. Jeśli AppImage narzeka na FUSE, uruchom ją z `--appimage-extract-and-run`. Pobrany plik sprawdzisz plikiem `.sha256` z tego samego wydania.

Przy pierwszym uruchomieniu pojawia się krótka konfiguracja: język (systemowy jest już zaznaczony), wygląd, foldery z grami, Proton, strony 18+ i AI.

**Twoja pierwsza gra**
1. Dodaj folder z grami w konfiguracji albo przyciskiem **Dodaj folder** w Bibliotece.
2. Wybierz Protona w ustawieniach uruchamiania gry. Domyślnie to najnowszy GE-Proton, jaki masz.
3. Kliknij grę, żeby otworzyć jej stronę, i naciśnij **Uruchom**. Jeśli nie ruszy, naciśnij **Diagnoza**.

<details>
<summary>Uruchomienie ze źródeł</summary>

Wymaga Pythona 3.12+ i PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Okładki i tytuły bez roboty

- Znajduje właściwy exe gry i rozpoznaje silnik: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py i inne.
- Pobiera okładkę, tytuł i tagi ze Steama, GOG, Epic, itch.io, Lutris, VNDB i Binga. Japońskie tytuły można przetłumaczyć na Twój język.
- Złe trafienie? Wybierz inne, wklej obrazek albo wskaż plik.
- Oceniaj gwiazdkami, rób notatki i eksportuj bibliotekę do CSV, HTML, Markdown, tekstu, JSON lub XML.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Gdy gra nie chce ruszyć

- Czyta logi gry i Protona, odrzuca tysiące nieszkodliwych linii i pokazuje **pierwszy błąd krytyczny** wraz z tym, co do niego doprowadziło.
- Porównuje go z tabelą znanych problemów i pokazuje rozwiązanie.
- Szuka błędu w sieci jednym kliknięciem albo uruchamia grę ponownie z pełnym logiem Protona.
- **Zapytaj AI** jest opcjonalne: darmowy model online albo model na Twoim komputerze (Gemma, którą Chira może pobrać, na razie tylko w Linuksie, albo Twój własny w Ollamie). Co jest wysyłane, opisuje [Prywatność](../PRIVACY.md).

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Jak to wygląda

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>Strona gry: opis i zrzuty ekranu</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Proton, prefiks i opcje dla każdej gry</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Znajdź pełny zapis i zainstaluj go</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Zapisy, pliki i tłumacz dla Unity</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Wszystko, w co grałeś, także po usunięciu</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Tło, kolory i styl</td>
  </tr>
</table>

Pełna lista jest w [Funkcjach](../FEATURES.md) (po angielsku).

## Warto wiedzieć

- **Gry 18+.** Strony z grami 18+ są **domyślnie wyłączone** i dopóki tak jest, Chira się z nimi nie łączy. Szczegóły w [Prywatności](../PRIVACY.md).
- **Klawiatura i pad.** Chirę obsłużysz strzałkami albo gamepadem.
- **Gry online i z anti-cheatem** mogą w ogóle nie działać pod Protonem. Launcher tego nie naprawi.
- **Aktualizacje i błędy.** W Ustawienia → Pomoc sprawdzisz aktualizacje i zgłosisz błąd, anonimowo (bez konta) albo jako issue na GitHubie.

## Zgłaszanie problemów

Użyj Ustawienia → Pomoc → **Zgłoś błąd** albo [otwórz issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Więcej w [CONTRIBUTING](../../CONTRIBUTING.md); problemy bezpieczeństwa w [SECURITY](../../SECURITY.md).

## Więcej

[Funkcje](../FEATURES.md) · [Prywatność](../PRIVACY.md) · [Oprogramowanie innych firm](../THIRD-PARTY.md) (po angielsku)

## Licencja

[GPL-3.0-or-later](../../LICENSE).

<sub>Tłumaczenie zrobione przez AI; wiążący jest angielski README. Nazwy i okładki gier na zrzutach należą do ich właścicieli.</sub>
