<p align="center">
  <img src="../../packaging/chira.png" alt="Chira Launcher" width="112">
</p>

<h1 align="center">Chira Launcher</h1>

<p align="center">
  <a href="../../README.md">🇬🇧 English</a> ·
  <b>🇪🇸 Español</b> ·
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
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

Un lanzador ligero para juegos indie y doujin que viven como simples carpetas en tu disco. Convierte tus carpetas en una biblioteca visual, ejecuta cada juego con Proton o Wine y te ayuda cuando uno no arranca.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira está hecho para juegos que son solo una carpeta con un `.exe` dentro. Apúntalo a tus carpetas y tendrás una biblioteca por portadas, con títulos correctos, filtros y orden. Tus carpetas se quedan donde están: Chira no mueve ni copia tus juegos.

- **Una biblioteca visual de tus carpetas.** Portadas y títulos automáticos, etiquetas, filtros y orden por nombre, fecha, valoración o tiempo de juego.
- **Una búsqueda que perdona.** Conoce los otros nombres de un juego (japonés, romaji, inglés) y lo encuentra aunque escribas mal. Opcionalmente, la IA añade palabras como «granja» o «mazmorras».
- **Una página por juego,** con descripción, capturas, tu valoración, estado, tiempo de juego y notas.
- **Portadas, títulos y partidas guardadas.** Elige portada y título de Steam, GOG, itch.io, VNDB y más, y encuentra partidas al 100 % en sitios que las comparten.
- **Juega con Proton o Wine,** cada juego con sus ajustes. Si no tienes Proton, Chira puede descargar GE-Proton o UMU-Proton.
- **Ayuda cuando un juego no funciona.** Diagnóstico lee los registros, muestra el primer error real y la solución conocida. Preguntar a la IA es opcional.
- **Guías, arreglos y copias.** «Guías y arreglos» muestra guías de Steam y PCGamingWiki dentro de Chira. Diagnóstico recuerda lo que anotaste como solución. Los juegos repetidos aparecen como copias en una sola tarjeta.
- **Trae tus herramientas.** Añade Translator++, MTool, Textractor o cualquier programa como botón.
- **En tu idioma.** 13 idiomas. Las traducciones están hechas con IA y aún no las ha revisado un hablante nativo; [las correcciones son bienvenidas](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Un historial que perdura.** Cada juego que jugaste, con tiempo, sesiones y valoración, incluso después de quitarlo de la biblioteca.
- **Ligero.** La descarga ocupa unos 75 MB. Sin cuenta, sin telemetría.

Para Linux y Windows 10 y 11 (64 bits).

## Descarga

### Windows

Baja `Chira_Launcher-<versión>-x86_64-setup.exe` de la [página de versiones](https://github.com/malnon-labs/chira-launcher/releases/latest) (versión 0.4 o más nueva) y ejecútalo. Se instala solo para tu usuario, sin permisos de administrador. El instalador no está firmado, así que Windows puede decir «Windows protegió su PC»: **Más información → Ejecutar de todas formas**.

En Windows los juegos se inician directamente, sin Proton ni prefijo. Los juegos japoneses que necesitan un Windows japonés pueden iniciarse con [Locale Emulator](https://github.com/xupefei/Locale-Emulator) (Chira lo descarga si quieres). Al desinstalar se conservan tu biblioteca y tus ajustes.

### Linux

Baja `Chira_Launcher-<versión>-x86_64.AppImage` de la [página de versiones](https://github.com/malnon-labs/chira-launcher/releases/latest) y luego:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python y Qt van incluidos. Funciona en Linux de 64 bits con glibc 2.35 o más nuevo (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Probado en Fedora (KDE) y Linux Mint 22.3. Si se queja de FUSE, ejecútalo con `--appimage-extract-and-run`. Para comprobar la descarga, usa el archivo `.sha256` de la misma versión.

La primera vez se abre una configuración corta: idioma (viene marcado el de tu sistema), aspecto, carpetas de juegos, Proton, sitios +18 e IA.

**Tu primer juego**
1. Añade tu carpeta de juegos en la configuración o con **Añadir carpeta** en la Biblioteca.
2. Elige un Proton para el juego en sus ajustes de lanzamiento. Por defecto se usa el GE-Proton más nuevo que tengas.
3. Haz clic en el juego para abrir su página y pulsa **Iniciar**. Si no arranca, pulsa **Diagnóstico**.

<details>
<summary>Ejecutar desde el código fuente</summary>

Necesita Python 3.12+ y PySide6.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Portadas y títulos sin trabajo

- Encuentra el exe real de cada juego y detecta el motor: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py y más.
- Busca portada, título y etiquetas en Steam, GOG, Epic, itch.io, Lutris, VNDB y Bing. Puede traducir los títulos japoneses a tu idioma.
- ¿Resultado equivocado? Elige otro, pega una imagen o usa un archivo.
- Puntúa con estrellas, guarda notas y exporta tu biblioteca como CSV, HTML, Markdown, texto, JSON o XML.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Cuando un juego no arranca

- Lee los registros del juego y de Proton, descarta las miles de líneas inofensivas y muestra el **primer error fatal** con lo que llevó a él.
- Lo compara con una tabla de problemas conocidos y muestra la solución.
- Busca el error en la web con un clic, o relanza el juego con un registro completo de Proton.
- **Preguntar a la IA** es opcional: con un modelo gratuito en línea o con un modelo en tu PC (Gemma, que Chira puede descargar, por ahora solo en Linux, o uno tuyo en Ollama). En [Privacidad](../PRIVACY.md) se explica qué se envía.

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Un vistazo

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>La página de cada juego: descripción y capturas</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Proton, prefijo y opciones por juego</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Encuentra una partida completa e instálala</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Partidas, archivos y el traductor de Unity</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Todo lo que has jugado, aunque lo quites</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Fondo, colores y estilo</td>
  </tr>
</table>

La lista completa está en [Funciones](../FEATURES.md) (en inglés).

## Conviene saber

- **Juegos +18.** Los sitios para juegos +18 están **desactivados por defecto** y no se contactan mientras lo estén. Detalles en [Privacidad](../PRIVACY.md).
- **Teclado y mando.** Puedes manejar Chira con las flechas o con un mando.
- **Los juegos en línea o con antitrampas** pueden no funcionar en Proton. Un lanzador no puede arreglarlo.
- **Actualizaciones y errores.** Ajustes → Ayuda permite buscar actualizaciones e informar de un error, de forma anónima (sin cuenta) o como issue en GitHub.

## Informar de problemas

Usa Ajustes → Ayuda → **Informar de un error**, o [abre un issue](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Más en [CONTRIBUTING](../../CONTRIBUTING.md); los problemas de seguridad, en [SECURITY](../../SECURITY.md).

## Más

[Funciones](../FEATURES.md) · [Privacidad](../PRIVACY.md) · [Software de terceros](../THIRD-PARTY.md) (en inglés)

## Licencia

[GPL-3.0-or-later](../../LICENSE).

<sub>Traducción hecha con IA; la referencia es el README en inglés. Los nombres y portadas de juegos en las capturas pertenecen a sus dueños.</sub>
