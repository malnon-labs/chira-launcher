# Privacy, 18+ sites and your data

Chira has no account, no telemetry and no automatic update check.

It goes online only to:
- fetch covers, names and tags from the sites named in [FEATURES.md](FEATURES.md) (only the game's name or ID is sent);
  for a game none of them knows, its name goes to Bing's image search and the first fitting image becomes the cover
  (strict filter while 18+ sites are off; off switch: Settings → Library & web → Sites searched → Web (Bing));
- read a game's description and screenshots from the page its cover or title was found on, or from a page
  whose link you paste into Choose page… (Chira reads only that page);
- translate titles, and descriptions when you ask, with Google Translate;
- read a game's thread on F95zone or ULMF when you choose one of them in **Guides and fixes…**: the search words, the posts you click and
  the files you choose (only while 18+ sites are on);
- ask Steam's community guides and PCGamingWiki for a game's name, a topic and the page you click, in **Guides and fixes…**;
- search for save games and download the one you pick, and once a month get the Ludusavi list of save
  folders (about 18 MB, from GitHub);
- download what you ask for: Proton builds, RPG Maker RTPs, BepInEx / XUnity, Locale Emulator, opencode, and for the
  local AI model Gemma (Linux only for now) from Hugging Face and llama.cpp, which runs it, from GitHub (checked against
  pinned checksums or the release's own SHA-256/SHA-512);
- ask GitHub for the newest version of Chira, only when you press **Check for updates**;
- ask GitHub whether the Ask AI helper has a new version, when you open Diagnose (only if Chira downloaded that
  helper for you; it asks before installing anything);
- send a bug report to the developer, only when you press **Send anonymously**: the text shown in the window, the
  contact if you typed one, and Chira's version. It goes through a Cloudflare Worker (source in `bugreport-worker/`)
  into a private GitHub repository. Cloudflare sees your IP address, as any server does; Chira's Worker uses it only
  to limit spam and does not store or forward it;
- run Ask AI and the AI name pass, **only if you turned Ask AI on**;
- search the web through Exa when you press Ask AI with a local model selected (details below).

**Ask AI** runs [opencode](https://opencode.ai) with its free models, and web search is the only thing it is
allowed to do. It gets the game's name and engine and the diagnosis report: error lines from the logs, with
folder paths shortened. The settings and environment of the last launch and facts about the game's files (on Linux
also its prefix) are added unless you untick those boxes; system info (graphics card, processor, memory) only when you
tick it. The window shows all of it before you press Ask AI. The AI pass for names sends only the game titles, and so does **AI search words** (off by default:
each game's titles, original and romaji ones included, again after a rename or a failed try). AI answers are advice and can be wrong.

**Ask AI with a local model** (Gemma, which Chira can download, or an `ollama/…` model, in the same window): the model runs on your computer. Before it
answers, Chira searches the web through [Exa](https://exa.ai) with the words in the search box (the error line,
paths removed, and the engine; you can edit them first). The report itself is not sent anywhere.

**Play history** (games, play time, ratings, notes) stays on your computer, in `history.json` and
`library.json` under `~/.config/chira`. It keeps games you removed until you clear them in the History tab.

**This fixed it…** in Diagnose keeps your notes, and the error lines they belong to, in `fixes.json` in the settings folder.
They are sent nowhere.

**Forum logins** (optional, Settings → Library & web): you can add a cookies file exported from your browser, so Chira
can use F95zone or ULMF as you. Such a file works like a password. Chira keeps only that forum's cookies from it, in
`logins/` inside its settings folder (on Linux readable only by your user), sends them only to that forum and only
over https, and never puts them in a bug report or an export. In the portable version they are on the stick, too. With
an F95zone login the cover search for new games and the description of a game found there use it as well; everything else happens when you press a button.
Chira never posts, and never follows F95zone's signed links to other sites: those open in your browser. Whether a
forum allows such use is up to its rules. **Remove** deletes Chira's copy; logging out in the browser ends the login.

## 18+ games

Many doujin games carry an 18+ rating, and Chira can find them on the sites that list them. This is **off by
default**. The setup asks once, and Settings → Library & web has the switch.

- **While it is off:** those sites are never contacted (unless you paste a link to one yourself), and the other searches use safe search.
- **While it is on:** Chira sends the game's name or ID to those sites to find a cover, a title and tags, and
  the library can then show 18+ covers and tags. Nothing else about you or your computer is sent.

## Your data

- `~/.config/chira/`: settings, library, per-game profiles
- `~/.local/share/chira/`: covers, prefixes (unless you chose other folders), themes
- `~/.cache/chira/`: logs
- On Windows: `%APPDATA%\chira` (settings, library, profiles) and `%LOCALAPPDATA%\chira` (covers, save backups;
  logs in `cache\logs`). Uninstalling Chira leaves both.

Everything can be changed in **Settings**, and the setup can be run again from there. To report a problem,
attach the game's log from `~/.cache/chira/logs/`.
