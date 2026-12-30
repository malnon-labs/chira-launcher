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
  <b>🇮🇹 Italiano</b> ·
  <a href="README.pl.md">🇵🇱 Polski</a> ·
  <a href="README.ru.md">🇷🇺 Русский</a> ·
  <a href="README.tr.md">🇹🇷 Türkçe</a> ·
  <a href="README.ja.md">🇯🇵 日本語</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

Un launcher leggero per giochi indie e doujin che vivono come semplici cartelle sul tuo disco. Trasforma le tue cartelle in una libreria visuale, avvia ogni gioco con Proton o Wine e ti aiuta quando uno non parte.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira è fatto per i giochi che sono solo una cartella con un `.exe` dentro. Indicagli le tue cartelle e avrai una libreria a copertine, con titoli giusti, filtri e ordinamento. Le tue cartelle restano dove sono: Chira non sposta né copia i tuoi giochi.

- **Una libreria visuale delle tue cartelle.** Copertine e titoli automatici, tag, filtri e ordinamento per nome, data, voto o tempo di gioco.
- **Una ricerca che perdona.** Conosce gli altri nomi di un gioco (giapponese, romaji, inglese) e lo trova anche con un refuso. Facoltativamente l'IA aggiunge parole come «fattoria» o «dungeon».
- **Una pagina per ogni gioco,** con descrizione, schermate, voto, stato, tempo di gioco e note.
- **Copertine, titoli e salvataggi.** Scegli copertina e titolo da Steam, GOG, itch.io, VNDB e altri, e trova salvataggi al 100 % sui siti di condivisione.
- **Avvia con Proton o Wine,** ogni gioco con le sue impostazioni. Se non hai Proton, Chira può scaricare GE-Proton o UMU-Proton.
- **Aiuta quando un gioco non va.** Diagnosi legge i log, mostra il primo errore vero e la soluzione nota. Chiedere all'IA è facoltativo.
- **Guide, correzioni e copie.** «Guide e correzioni» mostra le guide di Steam e PCGamingWiki dentro Chira. Diagnosi ricorda la soluzione che hai annotato. I giochi doppi compaiono come copie su una sola scheda.
- **Porta i tuoi strumenti.** Aggiungi Translator++, MTool, Textractor o qualsiasi programma come pulsante.
- **Nella tua lingua.** 13 lingue. Le traduzioni sono fatte con l'IA e non ancora riviste da madrelingua; [le correzioni sono benvenute](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Una cronologia che resta.** Ogni gioco che hai giocato, con tempo, sessioni e voto, anche dopo averlo rimosso dalla libreria.
- **Leggero.** Il download è di circa 75 MB. Nessun account, nessuna telemetria.

Per Linux e Windows 10 e 11 (64 bit).

## Download

### Windows

Scarica `Chira_Launcher-<versione>-x86_64-setup.exe` dalla [pagina delle release](https://github.com/malnon-labs/chira-launcher/releases/latest) (versione 0.4 o più recente) e avvialo. Si installa solo per il tuo utente, senza diritti di amministratore. Il programma di installazione non è firmato, quindi Windows può dire «PC protetto da Windows»: **Ulteriori informazioni → Esegui comunque**.

Su Windows i giochi si avviano direttamente, senza Proton né prefisso. I giochi giapponesi che richiedono un Windows giapponese possono partire con [Locale Emulator](https://github.com/xupefei/Locale-Emulator) (Chira lo scarica se vuoi). Disinstallando, libreria e impostazioni restano.

### Linux

Scarica `Chira_Launcher-<versione>-x86_64.AppImage` dalla [pagina delle release](https://github.com/malnon-labs/chira-launcher/releases/latest), poi:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python e Qt sono inclusi. Funziona su Linux a 64 bit con glibc 2.35 o più recente (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Provato su Fedora (KDE) e Linux Mint 22.3. Se l'AppImage si lamenta di FUSE, avviala con `--appimage-extract-and-run`. Per verificare il download usa il file `.sha256` della stessa release.

Al primo avvio c'è una breve configurazione: lingua (quella di sistema è già selezionata), aspetto, cartelle dei giochi, Proton, siti 18+ e IA.

**Il tuo primo gioco**
1. Aggiungi la cartella dei giochi nella configurazione o con **Aggiungi cartella** nella Libreria.
2. Scegli un Proton nelle impostazioni di avvio del gioco. Il predefinito è il GE-Proton più recente che hai.
3. Clicca sul gioco per aprirne la pagina e premi **Avvia**. Se non parte, premi **Diagnosi**.

<details>
<summary>Avviare dal codice sorgente</summary>

Servono Python 3.12+ e PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Copertine e titoli, senza fatica

- Trova il vero exe di ogni gioco e riconosce il motore: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py e altri.
- Recupera copertina, titolo e tag da Steam, GOG, Epic, itch.io, Lutris, VNDB e Bing. I titoli giapponesi si possono tradurre nella tua lingua.
- Risultato sbagliato? Scegline un altro, incolla un'immagine o usa un file.
- Dai le stelle, tieni note ed esporta la libreria in CSV, HTML, Markdown, testo, JSON o XML.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Quando un gioco non parte

- Legge i log del gioco e di Proton, scarta le migliaia di righe innocue e mostra il **primo errore fatale** con ciò che l'ha preceduto.
- Lo confronta con una tabella di problemi noti e mostra la soluzione.
- Cerca l'errore sul web con un clic, o riavvia il gioco con un log completo di Proton.
- **Chiedi all'IA** è facoltativo: con un modello online gratuito o con un modello sul tuo PC (Gemma, che Chira può scaricare, per ora solo su Linux, o uno tuo in Ollama). In [Privacy](../PRIVACY.md) trovi cosa viene inviato.

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Uno sguardo

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>La pagina di ogni gioco: descrizione e schermate</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Proton, prefisso e opzioni per gioco</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Trova un salvataggio completo e installalo</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Salvataggi, file e il traduttore per Unity</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Tutto ciò che hai giocato, anche dopo averlo rimosso</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Sfondo, colori e stile</td>
  </tr>
</table>

L'elenco completo è in [Funzioni](../FEATURES.md) (in inglese).

## Da sapere

- **Giochi 18+.** I siti per giochi 18+ sono **disattivati per impostazione predefinita** e non vengono contattati finché lo sono. Dettagli in [Privacy](../PRIVACY.md).
- **Tastiera e controller.** Chira si usa con le frecce o con un gamepad.
- **I giochi online o con anti-cheat** potrebbero non girare su Proton. Un launcher non può farci niente.
- **Aggiornamenti e bug.** In Impostazioni → Aiuto cerchi aggiornamenti e segnali un bug, in modo anonimo (senza account) o come issue su GitHub.

## Segnalare problemi

Usa Impostazioni → Aiuto → **Segnala un bug**, oppure [apri una issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Altro in [CONTRIBUTING](../../CONTRIBUTING.md); i problemi di sicurezza in [SECURITY](../../SECURITY.md).

## Altro

[Funzioni](../FEATURES.md) · [Privacy](../PRIVACY.md) · [Software di terze parti](../THIRD-PARTY.md) (in inglese)

## Licenza

[GPL-3.0-or-later](../../LICENSE).

<sub>Traduzione fatta con l'IA; fa fede il README inglese. Nomi e copertine dei giochi nelle schermate appartengono ai rispettivi proprietari.</sub>
