<p align="center">
  <img src="../../packaging/chira.png" alt="Chira Launcher" width="112">
</p>

<h1 align="center">Chira Launcher</h1>

<p align="center">
  <a href="../../README.md">🇬🇧 English</a> ·
  <a href="README.es.md">🇪🇸 Español</a> ·
  <a href="README.pt_BR.md">🇧🇷 Português (Brasil)</a> ·
  <a href="README.fr.md">🇫🇷 Français</a> ·
  <b>🇩🇪 Deutsch</b> ·
  <a href="README.it.md">🇮🇹 Italiano</a> ·
  <a href="README.pl.md">🇵🇱 Polski</a> ·
  <a href="README.ru.md">🇷🇺 Русский</a> ·
  <a href="README.tr.md">🇹🇷 Türkçe</a> ·
  <a href="README.ja.md">🇯🇵 日本語</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

Ein leichter Launcher für Indie- und Doujin-Spiele, die als einfache Ordner auf deiner Platte liegen. Er macht aus deinen Ordnern eine Bibliothek mit Covern, startet jedes Spiel mit Proton oder Wine und hilft, wenn eines nicht startet.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira ist für Spiele gemacht, die nur ein Ordner mit einer `.exe` darin sind. Zeig ihm deine Ordner und du bekommst eine Bibliothek mit Covern, richtigen Titeln, Filtern und Sortierung. Deine Ordner bleiben, wo sie sind: Chira verschiebt oder kopiert deine Spiele nicht.

- **Eine Bibliothek aus deinen Ordnern.** Cover und Titel automatisch, Tags, Filter und Sortierung nach Name, Datum, Bewertung oder Spielzeit.
- **Eine Suche, die verzeiht.** Sie kennt die anderen Namen eines Spiels (Japanisch, Romaji, Englisch) und findet es auch mit Tippfehler. Optional ergänzt KI Wörter wie „Farm“ oder „Dungeon“.
- **Eine Seite pro Spiel,** mit Beschreibung, Screenshots, Bewertung, Status, Spielzeit und Notizen.
- **Cover, Titel und Spielstände.** Wähle Cover und Titel von Steam, GOG, itch.io, VNDB und mehr, und finde 100-%-Spielstände auf Tauschseiten.
- **Startet mit Proton oder Wine,** jedes Spiel mit eigenen Einstellungen. Ohne Proton lädt Chira GE-Proton oder UMU-Proton für dich.
- **Hilft, wenn ein Spiel nicht läuft.** Diagnose liest die Logs, zeigt den ersten echten Fehler und die bekannte Lösung. KI fragen ist optional.
- **Anleitungen, Lösungen und Kopien.** „Anleitungen und Fehlerbehebungen“ zeigt Steam-Guides und PCGamingWiki direkt in Chira. Was geholfen hat, merkt sich Diagnose. Doppelte Spiele erscheinen als Kopien auf einer Karte.
- **Deine eigenen Werkzeuge.** Füge Translator++, MTool, Textractor oder jedes andere Programm als Knopf hinzu.
- **In deiner Sprache.** 13 Sprachen. Die Übersetzungen sind von einer KI und noch nicht von Muttersprachlern geprüft; [Korrekturen sind willkommen](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Ein Verlauf, der bleibt.** Jedes gespielte Spiel, mit Spielzeit, Sitzungen und Bewertung, auch nachdem du es aus der Bibliothek entfernt hast.
- **Leicht.** Der Download hat etwa 75 MB. Kein Konto, keine Telemetrie.

Für Linux und Windows 10 und 11 (64 Bit).

## Download

### Windows

Hol dir `Chira_Launcher-<Version>-x86_64-setup.exe` von der [Release-Seite](https://github.com/malnon-labs/chira-launcher/releases/latest) (ab Version 0.4) und starte sie. Chira wird nur für deinen Benutzer installiert, ohne Administratorrechte. Das Installationsprogramm ist nicht signiert, deshalb zeigt Windows vielleicht „Der Computer wurde durch Windows geschützt“: **Weitere Informationen → Trotzdem ausführen**.

Unter Windows starten Spiele direkt, ohne Proton und Präfix. Japanische Spiele, die ein japanisches Windows brauchen, kann Chira über [Locale Emulator](https://github.com/xupefei/Locale-Emulator) starten (Chira lädt es auf Wunsch herunter). Beim Deinstallieren bleiben Bibliothek und Einstellungen erhalten.

### Linux

Hol dir `Chira_Launcher-<Version>-x86_64.AppImage` von der [Release-Seite](https://github.com/malnon-labs/chira-launcher/releases/latest), dann:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python und Qt sind enthalten. Läuft auf 64-Bit-Linux mit glibc 2.35 oder neuer (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Getestet auf Fedora (KDE) und Linux Mint 22.3. Falls sich die AppImage über FUSE beschwert, starte sie mit `--appimage-extract-and-run`. Zum Prüfen des Downloads dient die `.sha256`-Datei aus demselben Release.

Beim ersten Start läuft eine kurze Einrichtung: Sprache (die deines Systems ist vorgewählt), Aussehen, Spieleordner, Proton, 18+-Seiten und KI.

**Dein erstes Spiel**
1. Füge deinen Spieleordner in der Einrichtung oder mit **Ordner hinzufügen** in der Bibliothek hinzu.
2. Wähle ein Proton in den Starteinstellungen des Spiels. Standard ist das neueste GE-Proton, das du hast.
3. Klick das Spiel an, um seine Seite zu öffnen, und drück **Starten**. Startet es nicht, drück **Diagnose**.

<details>
<summary>Aus dem Quellcode starten</summary>

Braucht Python 3.12+ und PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Cover und Titel ohne Arbeit

- Findet die richtige Exe jedes Spiels und erkennt die Engine: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py und mehr.
- Holt Cover, Titel und Tags von Steam, GOG, Epic, itch.io, Lutris, VNDB und Bing. Japanische Titel können in deine Sprache übersetzt werden.
- Falscher Treffer? Wähle einen anderen, füge ein Bild ein oder nimm eine Datei.
- Vergib Sterne, mach Notizen und exportiere deine Bibliothek als CSV, HTML, Markdown, Text, JSON oder XML.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Wenn ein Spiel nicht startet

- Liest die Logs von Spiel und Proton, wirft die tausenden harmlosen Zeilen weg und zeigt den **ersten fatalen Fehler** mit dem, was dazu geführt hat.
- Gleicht ihn mit einer Tabelle bekannter Probleme ab und zeigt die Lösung.
- Sucht den Fehler mit einem Klick im Web, oder startet das Spiel erneut mit vollem Proton-Log.
- **KI fragen** ist optional: mit einem kostenlosen Online-Modell oder mit einem Modell auf deinem PC (Gemma, das Chira vorerst nur unter Linux herunterladen kann, oder dein eigenes in Ollama). Was gesendet wird, steht unter [Datenschutz](../PRIVACY.md).

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Ein Blick hinein

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>Die Seite eines Spiels: Beschreibung und Screenshots</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Proton, Präfix und Optionen pro Spiel</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Kompletten Spielstand finden und installieren</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Spielstände, Dateien und der Unity-Übersetzer</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Alles, was du gespielt hast, auch nach dem Entfernen</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Hintergrund, Farben und Stil</td>
  </tr>
</table>

Die ganze Liste steht unter [Funktionen](../FEATURES.md) (auf Englisch).

## Gut zu wissen

- **18+-Spiele.** Seiten für 18+-Spiele sind **standardmäßig aus** und werden so lange nicht kontaktiert. Details unter [Datenschutz](../PRIVACY.md).
- **Tastatur und Controller.** Chira lässt sich mit Pfeiltasten oder einem Gamepad bedienen.
- **Online-Spiele und Spiele mit Anti-Cheat** laufen unter Proton womöglich gar nicht. Das kann kein Launcher beheben.
- **Updates und Fehlerberichte.** Unter Einstellungen → Hilfe suchst du nach Updates und meldest Fehler, anonym (ohne Konto) oder als GitHub-Issue.

## Probleme melden

Nutze Einstellungen → Hilfe → **Fehler melden**, oder [eröffne ein Issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Mehr in [CONTRIBUTING](../../CONTRIBUTING.md); Sicherheitsprobleme in [SECURITY](../../SECURITY.md).

## Mehr

[Funktionen](../FEATURES.md) · [Datenschutz](../PRIVACY.md) · [Software von Dritten](../THIRD-PARTY.md) (auf Englisch)

## Lizenz

[GPL-3.0-or-later](../../LICENSE).

<sub>Von einer KI übersetzt; maßgeblich ist das englische README. Spielnamen und Cover in den Screenshots gehören ihren Inhabern.</sub>
