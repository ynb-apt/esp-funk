<p align="center"><img src="esp_funk/icon.svg" width="88" alt=""></p>

<h1 align="center">ESP-Funk</h1>

<p align="center">
  <b>Sieh, höre und nimm auf, was um dich herum funkt, mit einem ESP32-Board für rund 3 €.</b><br>
  Eine Desktop-App für Windows, macOS und Linux. Für Einsteiger gemacht, frei und quelloffen.
</p>

<p align="center">
  <a href="https://github.com/ynb-apt/esp-funk/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/ynb-apt/esp-funk?color=ffb000&labelColor=111"></a>
  <a href="https://github.com/ynb-apt/esp-funk/actions/workflows/ci.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/ynb-apt/esp-funk/ci.yml?branch=main&label=Tests&labelColor=111"></a>
  <img alt="Windows, macOS, Linux" src="https://img.shields.io/badge/l%C3%A4uft%20auf-Windows%20%7C%20macOS%20%7C%20Linux-ffb000?labelColor=111">
  <a href="LICENSE"><img alt="Lizenz: GPL-3.0" src="https://img.shields.io/badge/Lizenz-GPL--3.0-ffb000?labelColor=111"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>Deutsch</b></p>

<p align="center">
  <img src="docs/demo.gif" width="100%" alt="Rundgang: Das Panorama findet ein schnurloses Telefon, ein Klick zeigt es von Nahem, die Pulsansicht vermisst es und liest seine Kennung, danach wird eine Melodie empfangen und aufgenommen">
</p>

Dein WLAN, das schnurlose Telefon im Flur, Funkkopfhörer, der Handymast an der Straße: Ihre Signale sind gerade jetzt in
der Luft um dich herum. ESP-Funk macht sie sichtbar. Es verwandelt ein kleines ESP32-Board in einen Spektrumanalysator und
Funkempfänger für **1,85 bis 2,8 GHz**, sagt dir, was es gefunden hat, und erklärt es in einfachen Worten.

**Noch kein Board?** Der Übungsmodus bringt künstliche Sender mit, du kannst also alles sofort ausprobieren. Auch der
Rundgang oben ist darin entstanden.

## Herunterladen

| System | Datei |
| --- | --- |
| **Windows** 10, 11 | [**Installer**](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Windows-Setup.exe) · [ZIP ohne Installation](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Windows-Portable.zip) |
| **macOS** ab 14 | [**Apple-Chip**](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-macOS-Apple-Silicon.dmg) · [Intel](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-macOS-Intel.dmg) |
| **Linux** x86-64 | [**AppImage**](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Linux-x86_64.AppImage) · [.deb](https://github.com/ynb-apt/esp-funk/releases/latest/download/esp-funk-amd64.deb) für Debian ab 12, Ubuntu ab 22.04, Mint |
| **Linux** ARM64, z. B. Raspberry Pi | [AppImage](https://github.com/ynb-apt/esp-funk/releases/latest/download/ESP-Funk-Linux-aarch64.AppImage) · [.deb](https://github.com/ynb-apt/esp-funk/releases/latest/download/esp-funk-arm64.deb) für Debian ab 13, Ubuntu ab 24.04 |
| **Python** ab 3.11 | `pipx install git+https://github.com/ynb-apt/esp-funk` |

<details>
<summary><b>Der erste Start:</b> Windows oder macOS warnt vor einem unbekannten Entwickler?</summary><br>

Zertifikate für Entwickler kosten jedes Jahr Geld, deshalb sind die Pakete nicht signiert. Davor warnt dein System einmal:

- **Windows:** *Weitere Informationen*, dann *Trotzdem ausführen*.
- **macOS:** Die App einmal öffnen und die Meldung schließen. Dann *Systemeinstellungen → Datenschutz & Sicherheit*, nach
  unten scrollen und *Dennoch öffnen* wählen.
- **Linux:** Das AppImage braucht die Erlaubnis zum Starten: `chmod +x ESP-Funk-Linux-*.AppImage`. Darf die App nicht auf
  das Board zugreifen, nimm dich mit `sudo usermod -aG dialout $USER` in die Gruppe `dialout` auf (Arch: `uucp`) und melde
  dich neu an. Das .deb-Paket erledigt das selbst.

Alle Pakete entstehen öffentlich mit [GitHub Actions](.github/workflows/release.yml). Woher eine Datei stammt, prüft
`gh attestation verify DATEI --repo ynb-apt/esp-funk`.

</details>

## Erste Schritte

1. **ESP32-Board einstecken**, mit einem USB-Datenkabel. Es geht jedes mit WLAN aus der [Liste unten](#welches-board), ein
   Entwicklungsboard kostet wenige Euro.
2. **Firmware aufspielen:** Die App merkt, wenn sie fehlt, und bietet es an. Das dauert nicht einmal eine Minute und
   [überschreibt das Programm](#firmware-und-sicherung), das jetzt auf dem Board ist.
3. **Umsehen:** Das Panorama startet von selbst und listet auf, was es findet. Ein Klick zeigt das Signal von Nahem.

## Die vier Ansichten

| | |
| --- | --- |
| <img src="docs/screenshots/panorama.png" alt="Panorama mit Handymasten, einem schnurlosen Telefon, WLAN und Bluetooth"> | <img src="docs/screenshots/spectrum.png" alt="Das 2,4-GHz-Band mit drei WLANs und Bluetooth"> |
| **Panorama** sucht den ganzen Bereich ab und nennt jedes Signal beim Namen. | **Überblick** zeigt 16 bis 80 MHz live, mit Wasserfall und Zoom. |
| <img src="docs/screenshots/listen.png" alt="Empfang einer Melodie in Schmalband-FM"> | <img src="docs/screenshots/pulses.png" alt="Pulse eines schnurlosen Telefons: alle 10 ms, 363 µs lang, Kennung gelesen"> |
| **Hören** macht Signale hörbar: AM, FM, SSB und CW, dazu liest die App Morsezeichen mit. | **Pulse** vermisst kurze Sendungen und liest offen gesendete Kennungen. |

Dazu alles, was eine SDR-App können sollte: Aufnahmen als Ton oder als rohes I/Q-Signal, Wiedergabe, Lesezeichen, Filter,
Rauschsperre, automatische Verstärkung, Rauschminderung, Spitzen halten, Frequenzkorrektur, Bilder und Tabellen der
Messung, Tastenkürzel. Auf Deutsch und Englisch, mit Bandplänen für Europa und Nordamerika.

<details>
<summary><b>Das war der Übungsmodus. Wie sieht es mit einem echten Board für 3 € aus?</b></summary><br>

![Panorama mit einem echten ESP32-C3: DECT-Telefon, Handymast, WLAN und Bluetooth](docs/screenshots/real-esp32-c3.png)

Ein ESP32-C3 auf dem Schreibtisch, ohne zusätzliche Antenne. Gefunden hat er ein schnurloses Telefon, einen Handymast, WLAN
und Bluetooth. Die vielen dünnen Linien erzeugt das Board selbst (Vielfache seiner Takte), in der Liste der Signale fehlen
sie deshalb.

</details>

## Was gibt es zu entdecken?

| Signal | Wo | Was du siehst |
| --- | --- | --- |
| Schnurlose Telefone (DECT) | 1880–1900 MHz, in Nordamerika 1920–1930 MHz | alle 10 ms ein Puls, auch wenn niemand telefoniert |
| Handymasten | 1805–1880, 2110–2170, 2620–2690 MHz | breite Blöcke, die nie aufhören |
| WLAN | 2400–2483 MHz | 20 MHz breite Blöcke, die mit dem Datenverkehr flackern |
| Bluetooth, Zigbee | 2400–2483 MHz | kleine Punkte, die hin und her springen |
| Mikrowellenherde | um 2450 MHz | ein wandernder Träger, der im Takt des Stromnetzes brummt |
| Amateurfunk | 2300–2450 MHz | mit Glück eine Stimme oder Morsezeichen |

Die App erklärt jedes davon unter *Entdecken* und bringt dich mit einem Klick hin.

## Welches Board?

| Board | Empfängt ab | Panorama, Überblick, Pulse | Hören | Getestet mit |
| --- | --- | --- | --- | --- |
| **ESP32-S3** am nativen USB-Port | 1,85 GHz | ✅ | ✅ alles, auch Sprache, bis 250 kHz breit | einem simulierten Board |
| **ESP32-C3** | 1,85 GHz | ✅ | 🔸 Brummen, Ticken, Knattern, langsame Morsezeichen | ✅ einem echten Board |
| **ESP32**, S2, C2 | 1,85 GHz | ✅ | 🔸 ebenso | noch nichts |
| **ESP32-C6** | 1,9 GHz | ✅ | 🔸 ebenso | noch nichts |
| **ESP32-C5**, C61 | 2,2 GHz | ✅ | 🔸 ebenso | noch nichts |
| **ESP32-H2** | 2,3 GHz | ✅ | 🔸 ebenso | noch nichts |

Nur der S3 liefert ein lückenloses Signal. Alle anderen sehen viele hundert Mal pro Sekunde kurz hin. Das reicht dem Auge
bequem, aber nicht für Sprache. Wenn du eins kaufen willst, **nimm einen ESP32-S3**.

Echte Signale hat mit dieser App bisher nur ein ESP32-C3 unter Linux empfangen, und die Pakete für Windows und macOS hat
noch niemand mit einem Board benutzt. Wenn du es ausprobierst,
[schreib mir bitte, wie es lief](https://github.com/ynb-apt/esp-funk/issues/new?template=board_report.yml). Zwei Sätze
genügen.

## Was nicht geht

- **UKW-Radio, Flugfunk, Walkie-Talkies, 433 MHz:** liegen weit unter dem, was der Funkteil eines ESP32 empfangen kann.
  Dafür ist ein RTL-SDR-Stick das Richtige.
- **Gespräche, Nachrichten, WLAN-Daten:** sind verschlüsselt. Du siehst, *dass* etwas sendet, aber nicht, was.
- **Genaue Pegel:** Der ESP32 ist nicht kalibriert. Die App zeigt Dezibel über dem Rauschen.

ESP-Funk empfängt nur und sendet nie. Es läuft ohne Internet und ohne Konto und schickt nichts irgendwohin.

## Tipps und Hilfe

<details>
<summary><b>Tasten</b></summary><br>

| Taste | Wirkung | Taste | Wirkung |
| --- | --- | --- | --- |
| 1 bis 4 | Ansicht wechseln | R | Ton aufnehmen |
| F | Frequenz eintippen | M | Frequenz merken |
| ← → | einen Schritt weiter, mit Umschalt zehn | S | Bild speichern |
| , und . | voriges oder nächstes Signal | T | Ton aus und an |
| + − 0 | zoomen, ganzes Bild | Leertaste | Bild anhalten |
| H | Spitzen halten | F11 | Vollbild |

Jede Ziffer der Frequenz lässt sich mit Mausrad oder Klick verstellen.

</details>

<details>
<summary><b>Aufnahmen</b></summary><br>

*Aufnehmen* speichert, was du hörst. *I/Q aufnehmen* (nur ESP32-S3) speichert das rohe Funksignal, das du später öffnen und
anders demodulieren kannst. Beides sind WAV-Dateien im Ordner `ESP-Funk` in deinem Musikordner. Mit *Stille auslassen*
landet nur in der Datei, was über der Schwelle liegt.

</details>

<a name="firmware-und-sicherung"></a>
<details>
<summary><b>Firmware und Sicherung</b></summary><br>

Die App spielt [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) von ESPARGOS auf und ersetzt damit das Programm auf dem
Board. Brauchst du das noch, sichere es vorher (`pipx install esptool`, und den Port anpassen, unter Windows etwa `COM5`):

```
esptool --port /dev/ttyACM0 read-flash 0 ALL sicherung.bin
```

Und so kommt es zurück:

```
esptool --port /dev/ttyACM0 write-flash 0 sicherung.bin
```

Im Terminal spielt `esp-funk flash` die Firmware auf.

</details>

<details>
<summary><b>Etwas funktioniert nicht</b></summary><br>

- **Das Board taucht nicht auf:** Viele USB-Kabel können nur laden. Probier ein anderes.
- **Das Board antwortet nicht:** RESET drücken. Klappt das Aufspielen nicht, BOOT halten und dabei einstecken.
- **Das Board startet unter Linux ständig neu:** ModemManager hält es für ein Modem. Test:
  `sudo systemctl stop ModemManager`. Das .deb-Paket verhindert das von selbst.
- **Alles ist übersteuert:** Verstärkung auf *Auto* lassen oder weiter weg vom Router gehen.
- **Frequenzen liegen leicht daneben:** *Einstellungen → Frequenz berichtigen*. Die App merkt sich den Wert je Board.
- **Sonst etwas:** `esp-funk --self-test ORDNER` ausführen und den Bericht an
  [ein Issue](https://github.com/ynb-apt/esp-funk/issues/new/choose) hängen.

</details>

## Wie es funktioniert

Der Funkteil eines ESP32 ist für WLAN und Bluetooth gemacht und behält seine rohen Messwerte normalerweise für sich. Die
Firmware [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) kommt über einen undokumentierten Weg an sie heran und schickt sie
über USB. Den Rest erledigt ESP-Funk auf deinem Computer: Spektren, Demodulation, Takt der Pulse, Dekodieren, Benennen. Es
ist in Python geschrieben, mit Qt, NumPy und SciPy.

```
git clone https://github.com/ynb-apt/esp-funk && cd esp-funk
uv run esp-funk --practice
```

Im [Leitfaden zum Mitmachen](CONTRIBUTING.md) (Englisch) steht, was in welcher Datei steckt. Neue Sprachen und Bandpläne
gehen ohne Programmieren, und jeder Bericht über ein Board hilft.

## Ist das erlaubt?

Das Spektrum ansehen ist fast überall erlaubt. Beim Abhören gilt in Deutschland: nur was für dich oder die Allgemeinheit
bestimmt ist, zum Beispiel Amateurfunk (§ 5 TDDDG). Fremde Nachrichten darfst du weder gezielt abhören noch weitergeben. Das
Brummen digitaler Dienste hören und offen gerufene Kennungen lesen verrät keine Nachrichten. In anderen Ländern gelten
andere Regeln, sieh bitte vorher nach.

## Danke

An das Projekt [ESPARGOS](https://espargos.net) für [ESP-SDR](https://github.com/ESPARGOS/esp-sdr), ohne das es all das
nicht gäbe. Dort gibt es auch eine [Ansicht für den Browser](https://espargos.net/espsdr/app/).

ESP-Funk steht unter der [GPL-3.0-or-later](LICENSE), siehe auch die [Bestandteile von anderen](THIRD_PARTY.md). Es ist ein
unabhängiges Projekt und gehört nicht zu Espressif oder ESPARGOS.
