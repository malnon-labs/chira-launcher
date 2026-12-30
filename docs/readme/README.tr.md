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
  <b>🇹🇷 Türkçe</b> ·
  <a href="README.ja.md">🇯🇵 日本語</a> ·
  <a href="README.ko.md">🇰🇷 한국어</a> ·
  <a href="README.zh_CN.md">🇨🇳 简体中文</a> ·
  <a href="README.zh_TW.md">🇹🇼 繁體中文</a>
</p>

Diskinde düz klasörler olarak duran indie ve doujin oyunları için hafif bir başlatıcı. Klasörlerini görsel bir kütüphaneye çevirir, her oyunu Proton veya Wine ile çalıştırır ve biri açılmadığında yardım eder.

<p align="center"><img src="../../screenshots/library.png" alt="" width="780"></p>

Chira, içinde bir `.exe` olan bir klasörden ibaret oyunlar için yapıldı. Klasörlerini göster; kapaklı, düzgün başlıklı, filtreli ve sıralanabilir bir kütüphanen olsun. Klasörlerin olduğu yerde kalır: Chira oyunlarını taşımaz ya da kopyalamaz.

- **Klasörlerinden görsel bir kütüphane.** Otomatik kapaklar ve başlıklar, etiketler, filtreler; ada, tarihe, puana veya oynama süresine göre sıralama.
- **Affeden bir arama.** Oyunun diğer adlarını (Japonca, romaji, İngilizce) bilir ve yazım hatasıyla bile bulur. İstersen yapay zekâ "çiftlik" veya "zindan" gibi kelimeler ekler.
- **Her oyuna bir sayfa:** açıklama, ekran görüntüleri, puanın, durum, oynama süresi ve notlar.
- **Kapaklar, başlıklar ve kayıtlar.** Steam, GOG, itch.io, VNDB ve daha fazlasından kapak ve başlık seç, kayıt paylaşım sitelerinde %100 kayıtlar bul.
- **Proton veya Wine ile çalıştırır,** her oyun kendi ayarlarıyla. Proton'un yoksa Chira GE-Proton veya UMU-Proton indirebilir.
- **Oyun çalışmadığında yardım eder.** Tanılama logları okur, ilk gerçek hatayı ve bilinen çözümü gösterir. Yapay zekâya sormak isteğe bağlı.
- **Rehberler, düzeltmeler ve kopyalar.** “Rehberler ve düzeltmeler” Steam rehberlerini ve PCGamingWiki'yi Chira içinde gösterir. Tanılama, not ettiğin çözümü hatırlar. İki kez bulunan oyunlar tek kartta kopya olarak görünür.
- **Kendi araçların.** Translator++, MTool, Textractor veya herhangi bir programı düğme olarak ekle.
- **Kendi dilinde.** 13 dil. Çeviriler yapay zekâyla yapıldı ve henüz anadili konuşanlarca kontrol edilmedi; [düzeltmelere açığız](../../translations/README.md).

<p align="center"><img src="../../screenshots/languages.png" alt="" width="620"></p>

- **Kalıcı bir geçmiş.** Oynadığın her oyun; süre, oturumlar ve puanla, kütüphaneden kaldırsan bile.
- **Hafif.** İndirme yaklaşık 75 MB. Hesap yok, telemetri yok.

Linux ve Windows 10 ile 11 (64 bit) için.

## İndir

### Windows

[Sürümler sayfasından](https://github.com/malnon-labs/chira-launcher/releases/latest) `Chira_Launcher-<sürüm>-x86_64-setup.exe` dosyasını al (sürüm 0.4 veya daha yeni) ve çalıştır. Yalnızca senin kullanıcın için, yönetici izni olmadan kurulur. Kurulum dosyası imzalı değil, bu yüzden Windows “Windows kişisel bilgisayarınızı korudu” diyebilir: **Ek bilgi → Yine de çalıştır**.

Windows'ta oyunlar Proton ve önek olmadan doğrudan başlar. Japonca Windows isteyen Japonca oyunları Chira [Locale Emulator](https://github.com/xupefei/Locale-Emulator) ile başlatabilir (istersen Chira indirir). Kaldırınca kütüphanen ve ayarların kalır.

### Linux

[Sürümler sayfasından](https://github.com/malnon-labs/chira-launcher/releases/latest) `Chira_Launcher-<sürüm>-x86_64.AppImage` dosyasını al, sonra:

```sh
chmod +x Chira_Launcher-*-x86_64.AppImage
./Chira_Launcher-*-x86_64.AppImage
```

Python ve Qt içinde gelir. glibc 2.35 veya daha yeni 64 bit Linux'ta çalışır (Ubuntu 22.04+, Debian 12+, Fedora 36+, Arch). Fedora (KDE) ve Linux Mint 22.3 üzerinde denendi. AppImage FUSE'tan şikâyet ederse `--appimage-extract-and-run` ile çalıştır. İndirmeyi aynı sürümdeki `.sha256` dosyasıyla doğrulayabilirsin.

İlk açılışta kısa bir kurulum çıkar: dil (sisteminki seçili gelir), görünüm, oyun klasörleri, Proton, 18+ siteler ve yapay zekâ.

**İlk oyunun**
1. Oyun klasörünü kurulumda ya da Kütüphane'deki **Klasör ekle** ile ekle.
2. Oyunun başlatma ayarlarından bir Proton seç. Varsayılan, sende olan en yeni GE-Proton.
3. Oyuna tıklayıp sayfasını aç ve **Başlat**'a bas. Açılmazsa **Tanılama**'ya bas.

<details>
<summary>Kaynak koddan çalıştır</summary>

Python 3.12+ ve PySide6 gerekir.

```sh
git clone https://github.com/malnon-labs/chira-launcher.git
cd chira-launcher
pip install --user -r requirements.txt
python3 launcher.py
```
</details>

## Uğraşmadan kapaklar ve başlıklar

- Her oyunun asıl exe dosyasını bulur ve motoru tanır: Unity, Unreal, RPG Maker, KiriKiri, Wolf RPG, Godot, Ren'Py ve daha fazlası.
- Kapak, başlık ve etiketleri Steam, GOG, Epic, itch.io, Lutris, VNDB ve Bing'den alır. Japonca başlıklar diline çevrilebilir.
- Yanlış mı eşleşti? Başka bir sonuç seç, resim yapıştır ya da dosya kullan.
- Yıldız ver, not tut ve kütüphaneni CSV, HTML, Markdown, metin, JSON veya XML olarak dışa aktar.

<p align="center"><img src="../../screenshots/covers.png" alt="" width="520"></p>

## Bir oyun açılmadığında

- Oyunun ve Proton'un loglarını okur, binlerce zararsız satırı atar ve **ilk ölümcül hatayı** ona yol açanlarla birlikte gösterir.
- Bilinen sorunlar tablosuyla karşılaştırır ve çözümü gösterir.
- Hatayı tek tıkla webde arar ya da oyunu tam Proton loguyla yeniden başlatır.
- **Yapay zekâya sor** isteğe bağlıdır: ücretsiz bir çevrimiçi modelle ya da bilgisayarındaki bir modelle (Chira'nın indirebildiği Gemma, şimdilik yalnızca Linux'ta, ya da Ollama'daki kendi modelin). Nelerin gönderildiği [Gizlilik](../PRIVACY.md) sayfasında.

<p align="center"><img src="../../screenshots/diagnose.png" alt="" width="600"></p>

## Bir bakış

<table>
  <tr>
    <td align="center"><img src="../../screenshots/overview.png" alt="" width="380"><br>Oyun sayfası: açıklama ve ekran görüntüleri</td>
    <td align="center"><img src="../../screenshots/launch.png" alt="" width="380"><br>Oyun başına Proton, prefix ve seçenekler</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/saves.png" alt="" width="380"><br>Tam bir kayıt bul ve kur</td>
    <td align="center"><img src="../../screenshots/tools.png" alt="" width="380"><br>Kayıtlar, dosyalar ve Unity çevirmeni</td>
  </tr>
  <tr>
    <td align="center"><img src="../../screenshots/history.png" alt="" width="380"><br>Oynadığın her şey, kaldırsan bile</td>
    <td align="center"><img src="../../screenshots/theme.png" alt="" width="380"><br>Arka plan, renkler ve stil</td>
  </tr>
</table>

Tam liste [Özellikler](../FEATURES.md) sayfasında (İngilizce).

## Bilmekte fayda var

- **18+ oyunlar.** 18+ oyun siteleri **varsayılan olarak kapalıdır** ve kapalıyken onlara bağlanılmaz. Ayrıntılar [Gizlilik](../PRIVACY.md) sayfasında.
- **Klavye ve oyun kolu.** Chira ok tuşlarıyla ya da oyun koluyla kullanılabilir.
- **Çevrimiçi ve anti-cheat'li oyunlar** Proton'da hiç çalışmayabilir. Bunu bir başlatıcı çözemez.
- **Güncellemeler ve hatalar.** Ayarlar → Yardım'dan güncelleme kontrol edebilir ve hata bildirebilirsin: anonim (hesapsız) ya da GitHub issue olarak.

## Sorun bildirme

Ayarlar → Yardım → **Hata bildir**'i kullan ya da [bir issue aç](https://github.com/malnon-labs/chira-launcher/issues/new/choose). Daha fazlası [CONTRIBUTING](../../CONTRIBUTING.md); güvenlik sorunları için [SECURITY](../../SECURITY.md).

## Daha fazlası

[Özellikler](../FEATURES.md) · [Gizlilik](../PRIVACY.md) · [Üçüncü taraf yazılımlar](../THIRD-PARTY.md) (İngilizce)

## Lisans

[GPL-3.0-or-later](../../LICENSE).

<sub>Yapay zekâ ile çevrildi; esas olan İngilizce README'dir. Ekran görüntülerindeki oyun adları ve kapaklar sahiplerine aittir.</sub>
