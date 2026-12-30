<p align="center">
  <img src="../../packaging/chira.png" alt="Chira Launcher" width="112">
</p>

<h1 align="center">Chira Launcher</h1>

<p align="center">
  <a href="../../README.md">🇬🇧 English</a> ·
  <a href="README.es.md">🇪🇸 Español</a> ·
  <a href="README.pt_BR.md">🇧🇷 Português (Brasil)</a> ·
  <b>🇫🇷 Français</b> ·
  <a href="README.de.md">🇩🇪 Deutsch</a> ·
  <a href="README.it.md">🇮🇹 Italiano</a> ·
  <a href="README.pl.md">🇵🇱 Polski</a> ·
  <a href="README.ru.md">🇷🇺 Русский</a> ·
  <a href="README.tr.md">🇹🇷 Türkçe</a> ·
  <a href="README.ja.md">🇯🇵 日本語</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

Un lanceur léger pour les jeux indés et doujin qui vivent comme de simples dossiers sur votre disque. Il transforme vos dossiers en bibliothèque visuelle, lance chaque jeu avec Proton ou Wine et vous aide quand l'un d'eux ne démarre pas.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira est fait pour les jeux qui ne sont qu'un dossier avec un `.exe` dedans. Indiquez-lui vos dossiers et vous obtenez une bibliothèque par jaquettes, avec de vrais titres, des filtres et des tris. Vos dossiers restent où ils sont : Chira ne déplace ni ne copie vos jeux.

- **Une bibliothèque visuelle de vos dossiers.** Jaquettes et titres automatiques, tags, filtres et tri par nom, date, note ou temps de jeu.
- **Une recherche indulgente.** Elle connaît les autres noms d'un jeu (japonais, romaji, anglais) et le trouve malgré une faute de frappe. En option, l'IA ajoute des mots comme « ferme » ou « donjon ».
- **Une page par jeu,** avec description, captures, votre note, statut, temps de jeu et notes.
- **Jaquettes, titres et sauvegardes.** Choisissez jaquette et titre sur Steam, GOG, itch.io, VNDB et d'autres, et trouvez des sauvegardes à 100 % sur les sites de partage.
- **Lancement avec Proton ou Wine,** chaque jeu avec ses réglages. Sans Proton, Chira peut télécharger GE-Proton ou UMU-Proton.
- **De l'aide quand un jeu ne marche pas.** Diagnostic lit les journaux, montre la première vraie erreur et la solution connue. Demander à l'IA est facultatif.
- **Guides, correctifs et copies.** « Guides et correctifs » affiche les guides Steam et PCGamingWiki dans Chira. Diagnostic se souvient de la solution que vous avez notée. Les jeux en double apparaissent comme copies sur une seule carte.
- **Vos propres outils.** Ajoutez Translator++, MTool, Textractor ou n'importe quel programme en bouton.
- **Dans votre langue.** 13 langues. Les traductions sont faites par IA et pas encore relues par des natifs ; [les corrections sont bienvenues](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Un historique qui dure.** Chaque jeu joué, avec temps, sessions et note, même après l'avoir retiré de la bibliothèque.
- **Léger.** Le téléchargement fait environ 75 Mo. Pas de compte, pas de télémétrie.

Pour Linux et Windows 10 et 11 (64 bits).

## Téléchargement

### Windows

Récupérez `Chira_Launcher-<version>-x86_64-setup.exe` sur la [page des versions](https://github.com/malnon-labs/chira-launcher/releases/latest) (version 0.4 ou plus récente) et lancez-le. Il s'installe pour votre utilisateur seulement, sans droits d'administrateur. Le programme d'installation n'est pas signé, Windows peut donc afficher « Windows a protégé votre ordinateur » : **Informations complémentaires → Exécuter quand même**.

Sous Windows, les jeux démarrent directement, sans Proton ni préfixe. Les jeux japonais qui ont besoin d'un Windows japonais peuvent passer par [Locale Emulator](https://github.com/xupefei/Locale-Emulator) (Chira le télécharge si vous le souhaitez). La désinstallation conserve votre bibliothèque et vos réglages.

### Linux

Récupérez `Chira_Launcher-<version>-x86_64.AppImage` sur la [page des versions](https://github.com/malnon-labs/chira-launcher/releases/latest), puis :

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python et Qt sont inclus. Fonctionne sous Linux 64 bits avec glibc 2.35 ou plus récent (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Testé sur Fedora (KDE) et Linux Mint 22.3. Si l'AppImage réclame FUSE, lancez-la avec `--appimage-extract-and-run`. Pour vérifier le téléchargement, utilisez le fichier `.sha256` de la même version.

Au premier démarrage, une courte configuration s'ouvre : langue (celle du système est présélectionnée), apparence, dossiers de jeux, Proton, sites 18+ et IA.

**Votre premier jeu**
1. Ajoutez votre dossier de jeux dans la configuration ou avec **Ajouter un dossier** dans la Bibliothèque.
2. Choisissez un Proton dans les réglages de lancement du jeu. Par défaut, c'est le GE-Proton le plus récent.
3. Cliquez sur le jeu pour ouvrir sa page et appuyez sur **Lancer**. S'il ne démarre pas, appuyez sur **Diagnostic**.

<details>
<summary>Lancer depuis les sources</summary>

Nécessite Python 3.12+ et PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Jaquettes et titres, sans corvée

- Trouve le vrai exe de chaque jeu et détecte le moteur : Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py et d'autres.
- Récupère jaquette, titre et tags sur Steam, GOG, Epic, itch.io, Lutris, VNDB et Bing. Les titres japonais peuvent être traduits dans votre langue.
- Mauvais résultat ? Choisissez-en un autre, collez une image ou prenez un fichier.
- Notez avec des étoiles, gardez des notes et exportez votre bibliothèque en CSV, HTML, Markdown, texte, JSON ou XML.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Quand un jeu ne démarre pas

- Lit les journaux du jeu et de Proton, écarte les milliers de lignes inoffensives et montre la **première erreur fatale** avec ce qui l'a précédée.
- La compare à une table de problèmes connus et montre la solution.
- Cherche l'erreur sur le web en un clic, ou relance le jeu avec un journal Proton complet.
- **Demander à l'IA** est facultatif : avec un modèle en ligne gratuit ou avec un modèle sur votre PC (Gemma, que Chira peut télécharger, pour l'instant seulement sous Linux, ou le vôtre dans Ollama). Voir [Confidentialité](../PRIVACY.md) pour ce qui est envoyé.

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Aperçu

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>La page d'un jeu : description et captures</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Proton, préfixe et options par jeu</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Trouvez une sauvegarde complète et installez-la</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Sauvegardes, fichiers et traducteur Unity</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Tout ce que vous avez joué, même après retrait</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Fond, couleurs et style</td>
  </tr>
</table>

La liste complète est dans [Fonctionnalités](../FEATURES.md) (en anglais).

## Bon à savoir

- **Jeux 18+.** Les sites pour jeux 18+ sont **désactivés par défaut** et ne sont pas contactés tant qu'ils le sont. Détails dans [Confidentialité](../PRIVACY.md).
- **Clavier et manette.** Chira se pilote aux flèches ou à la manette.
- **Les jeux en ligne ou avec anti-triche** peuvent ne pas tourner sous Proton. Un lanceur n'y peut rien.
- **Mises à jour et bugs.** Paramètres → Aide permet de chercher une mise à jour et de signaler un bug, anonymement (sans compte) ou en issue GitHub.

## Signaler un problème

Utilisez Paramètres → Aide → **Signaler un bug**, ou [ouvrez une issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Plus dans [CONTRIBUTING](../../CONTRIBUTING.md) ; les problèmes de sécurité dans [SECURITY](../../SECURITY.md).

## Plus

[Fonctionnalités](../FEATURES.md) · [Confidentialité](../PRIVACY.md) · [Logiciels tiers](../THIRD-PARTY.md) (en anglais)

## Licence

[GPL-3.0-or-later](../../LICENSE).

<sub>Traduction faite par IA ; la référence est le README anglais. Les noms et jaquettes de jeux dans les captures appartiennent à leurs propriétaires.</sub>
