<p align="center">
  <img src="../../packaging/chira.png" alt="Chira Launcher" width="112">
</p>

<h1 align="center">Chira Launcher</h1>

<p align="center">
  <a href="../../README.md">🇬🇧 English</a> ·
  <a href="README.es.md">🇪🇸 Español</a> ·
  <b>🇧🇷 Português (Brasil)</b> ·
  <a href="README.fr.md">🇫🇷 Français</a> ·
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

Um launcher leve para jogos indie e doujin que vivem como pastas comuns no seu disco. Ele transforma suas pastas em uma biblioteca visual, roda cada jogo com Proton ou Wine e ajuda quando um não abre.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

O Chira é feito para jogos que são só uma pasta com um `.exe` dentro. Aponte para as suas pastas e você ganha uma biblioteca por capas, com títulos certos, filtros e ordenação. Suas pastas ficam onde estão: o Chira não move nem copia seus jogos.

- **Uma biblioteca visual das suas pastas.** Capas e títulos automáticos, tags, filtros e ordenação por nome, data, nota ou tempo de jogo.
- **Uma busca que perdoa.** Conhece os outros nomes do jogo (japonês, romaji, inglês) e acha mesmo com erro de digitação. Opcionalmente, a IA adiciona palavras como "fazenda" ou "dungeon".
- **Uma página por jogo,** com descrição, capturas, sua nota, status, tempo de jogo e anotações.
- **Capas, títulos e saves.** Escolha capa e título da Steam, GOG, itch.io, VNDB e outros, e ache saves 100% em sites de compartilhamento.
- **Roda com Proton ou Wine,** cada jogo com as suas configurações. Se você não tem Proton, o Chira baixa o GE-Proton ou o UMU-Proton.
- **Ajuda quando um jogo não roda.** O Diagnóstico lê os logs, mostra o primeiro erro de verdade e a solução conhecida. Perguntar à IA é opcional.
- **Guias, correções e cópias.** “Guias e correções” mostra guias da Steam e o PCGamingWiki dentro do Chira. O Diagnóstico lembra a solução que você anotou. Jogos repetidos aparecem como cópias em um só cartão.
- **Traga suas ferramentas.** Adicione Translator++, MTool, Textractor ou qualquer programa como botão.
- **No seu idioma.** 13 idiomas. As traduções foram feitas por IA e ainda não foram revisadas por falantes nativos; [correções são bem-vindas](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Um histórico que dura.** Todo jogo que você jogou, com tempo, sessões e nota, mesmo depois de remover da biblioteca.
- **Leve.** O download tem cerca de 75 MB. Sem conta, sem telemetria.

Para Linux e Windows 10 e 11 (64 bits).

## Download

### Windows

Baixe `Chira_Launcher-<versão>-x86_64-setup.exe` na [página de releases](https://github.com/malnon-labs/chira-launcher/releases/latest) (versão 0.4 ou mais nova) e execute. Ele instala só para o seu usuário, sem direitos de administrador. O instalador não é assinado, então o Windows pode dizer “O Windows protegeu o computador”: **Mais informações → Executar assim mesmo**.

No Windows os jogos abrem direto, sem Proton nem prefixo. Jogos japoneses que precisam de um Windows japonês podem abrir pelo [Locale Emulator](https://github.com/xupefei/Locale-Emulator) (o Chira baixa para você, se quiser). Ao desinstalar, sua biblioteca e suas configurações ficam.

### Linux

Baixe `Chira_Launcher-<versão>-x86_64.AppImage` na [página de releases](https://github.com/malnon-labs/chira-launcher/releases/latest) e depois:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python e Qt já vêm incluídos. Roda em Linux 64 bits com glibc 2.35 ou mais novo (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Testado no Fedora (KDE) e no Linux Mint 22.3. Se reclamar de FUSE, rode com `--appimage-extract-and-run`. Para conferir o download, use o arquivo `.sha256` do mesmo release.

Na primeira vez abre uma configuração curta: idioma (o do sistema já vem marcado), visual, pastas de jogos, Proton, sites +18 e IA.

**Seu primeiro jogo**
1. Adicione sua pasta de jogos na configuração ou com **Adicionar pasta** na Biblioteca.
2. Escolha um Proton para o jogo nas configurações de inicialização dele. O padrão é o GE-Proton mais novo que você tiver.
3. Clique no jogo para abrir a página e aperte **Iniciar**. Se não abrir, aperte **Diagnóstico**.

<details>
<summary>Rodar pelo código-fonte</summary>

Precisa de Python 3.12+ e PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Capas e títulos sem trabalho

- Acha o exe de verdade de cada jogo e detecta a engine: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py e outras.
- Busca capa, título e tags na Steam, GOG, Epic, itch.io, Lutris, VNDB e Bing. Títulos em japonês podem ser traduzidos para o seu idioma.
- Veio errado? Escolha outro resultado, cole uma imagem ou use um arquivo.
- Dê estrelas, faça anotações e exporte sua biblioteca em CSV, HTML, Markdown, texto, JSON ou XML.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Quando um jogo não abre

- Lê os logs do jogo e do Proton, descarta as milhares de linhas inofensivas e mostra o **primeiro erro fatal** com o que levou a ele.
- Compara com uma tabela de problemas conhecidos e mostra a solução.
- Pesquisa o erro na web com um clique, ou reabre o jogo com um log completo do Proton.
- **Perguntar à IA** é opcional: com um modelo online gratuito ou com um modelo no seu PC (o Gemma, que o Chira pode baixar, por enquanto só no Linux, ou um seu no Ollama). Veja em [Privacidade](../PRIVACY.md) o que é enviado.

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Uma olhada

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>A página de cada jogo: descrição e capturas</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Proton, prefixo e opções por jogo</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Ache um save completo e instale</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Saves, arquivos e o tradutor de Unity</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Tudo o que você jogou, mesmo depois de remover</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Fundo, cores e estilo</td>
  </tr>
</table>

A lista completa está em [Recursos](../FEATURES.md) (em inglês).

## Bom saber

- **Jogos +18.** Os sites de jogos +18 vêm **desligados por padrão** e não são acessados enquanto estiverem assim. Detalhes em [Privacidade](../PRIVACY.md).
- **Teclado e controle.** Dá para usar o Chira com as setas ou com um controle.
- **Jogos online ou com anti-cheat** podem não rodar no Proton. Um launcher não resolve isso.
- **Atualizações e bugs.** Em Configurações → Ajuda você procura atualizações e reporta um bug, de forma anônima (sem conta) ou como issue no GitHub.

## Reportar problemas

Use Configurações → Ajuda → **Relatar um bug**, ou [abra uma issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Mais em [CONTRIBUTING](../../CONTRIBUTING.md); problemas de segurança em [SECURITY](../../SECURITY.md).

## Mais

[Recursos](../FEATURES.md) · [Privacidade](../PRIVACY.md) · [Software de terceiros](../THIRD-PARTY.md) (em inglês)

## Licença

[GPL-3.0-or-later](../../LICENSE).

<sub>Tradução feita por IA; a referência é o README em inglês. Nomes e capas de jogos nas capturas pertencem aos seus donos.</sub>
