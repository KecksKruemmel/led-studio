<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/brand/banner-still.webp">
  <img src="docs/brand/banner.webp" width="100%" alt="LED Studio">
</picture>

# LED Studio

Webserver für ein Bluetooth-LED-Display als Türschild. Läuft auf einem kleinen Linux-Rechner mit Bluetooth, zum Beispiel einem Raspberry Pi, und wird über den Browser, per HTTP oder aus Home Assistant gesteuert.

![Lizenz: MIT](https://img.shields.io/badge/Lizenz-MIT-ff3b2a?style=flat-square&labelColor=0c0b10&logoColor=white)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-ff3b2a?style=flat-square&labelColor=0c0b10&logoColor=white)
![Plattform: Linux](https://img.shields.io/badge/Plattform-Linux-ff3b2a?style=flat-square&labelColor=0c0b10&logoColor=white)

<p align="center">
  <a href="https://github.com/KecksKruemmel/led-studio/releases/latest"><img src="docs/brand/dl_red.webp" height="46" alt="Herunterladen"></a>
  <a href="https://discord.gg/bPB3p9ranD"><img src="docs/brand/discord.webp" height="46" alt="Discord"></a>
</p>

![Steuerung](docs/steuerung.png)

## Inhalt

- [Funktionen](#funktionen)
- [Hardware](#hardware)
- [Installation](#installation)
- [Platzhalter](#platzhalter)
- [Steuerung per HTTP](#steuerung-per-http)
- [Konfiguration](#konfiguration)
- [Fehlerbehebung](#fehlerbehebung)
- [Entwicklung](#entwicklung)

## Funktionen

**Anzeige**

- Effekte, die das Display selbst abspielt: Laufschrift, Regenbogen, Blinken, Atmen, Schneeflocken
- GIF-Animationen mit Rahmen, Scanner, Regenbogen-Welle und Pixel-Icon
- Musik-Visualizer und Uhr
- Presets mit Text, Farbe, Animation und Icon, sortiert nach Kategorien
- Live-Vorschau im Browser im Look der LED-Matrix, schon beim Tippen und bevor etwas gesendet wird

**Automatik**

- Zeitpläne nach Wochentag und Uhrzeit, auch über Mitternacht
- Playlist, die der Reihe nach durch mehrere Presets wechselt
- Timer mit Restzeit auf dem Display und Alarm-Blinken
- Live-Erkennung: laufende Prozesse auf dem Server oder der Status eines anderen Rechners bestimmen den Text
- Nachtmodus mit eigener Helligkeit, auf Wunsch geht das Wandlicht nachts aus

**Anbindung**

- Wandlicht in der Farbe des Displays: Bluetooth-Streifen, Govee oder WLED
- Wetter über Open-Meteo, ohne Konto und ohne API-Key
- Spielerzahl eines Minecraft-Servers
- HTTP-Befehle für Stream Deck, Home Assistant, Shortcuts und eigene Skripte
- Optionaler Zugriffsschutz per Token

**Betrieb**

- Verbindet sich nach einem Abbruch selbst neu und löst hängende Bluetooth-Verbindungen
- Einstellungen werden mit Sicherungskopie gespeichert
- Oberfläche hell, dunkel oder nach System, Akzentfarbe und Titel einstellbar
- Läuft ohne Bluetooth im Demo-Modus, praktisch zum Ausprobieren

| Zeitpläne | Einstellungen |
| --- | --- |
| ![Zeitpläne](docs/zeitplaene.png) | ![Einstellungen](docs/einstellungen.png) |

## Hardware

- Bluetooth-LED-Matrix, die von [pypixelcolor](https://pypi.org/project/pypixelcolor/) unterstützt wird. Die Größe des Displays wird beim Verbinden erkannt.
- Linux-Rechner mit Bluetooth LE und BlueZ, zum Beispiel ein Raspberry Pi
- Optional ein Wandlicht: Bluetooth-Streifen, Govee (LAN-Steuerung an) oder WLED

## Installation

```bash
git clone https://github.com/KecksKruemmel/led-studio.git
cd led-studio
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python led_web_server.py
```

Danach `http://<adresse-des-rechners>:8765/` im Browser öffnen. Unter **Einstellungen** nach dem Display suchen und **Verbinden** drücken. Die Verbindung wird gespeichert und beim nächsten Start automatisch aufgebaut.

### Dauerbetrieb mit systemd

In `deploy/led-studio.service` liegt eine Vorlage. Benutzer und Pfade anpassen, dann:

```bash
sudo cp deploy/led-studio.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now led-studio
```

Der Benutzer braucht Zugriff auf Bluetooth, unter den meisten Systemen über die Gruppe `bluetooth`.

## Platzhalter

Platzhalter funktionieren überall, wo Text angezeigt wird: im Textfeld, in Presets, Zeitplänen und im Fallback-Text der Live-Erkennung.

| Platzhalter | Ergebnis | Hinweis |
| --- | --- | --- |
| `{time}` | `14:05` | |
| `{date}` | `05.12.` | |
| `{weekday}` | `Samstag` | |
| `{temp}` | `4C` | Wetter in den Einstellungen einschalten |
| `{weather}` | `REGEN` | Wetter in den Einstellungen einschalten |
| `{cpu}` | `12%` | Auslastung des Servers |
| `{mc_online}` | `3 Online` | Minecraft-Server in den Einstellungen eintragen |
| `{countdown}` | `09:41` | Restzeit des Timers |
| `{uptime}` | `26h` | Laufzeit des Servers |

## Steuerung per HTTP

Einfache Befehle gehen per GET, damit sie aus jedem Gerät funktionieren:

| Befehl | Wirkung |
| --- | --- |
| `GET /preset/<name>` | Preset anzeigen, der Name darf abgekürzt sein |
| `GET /text/<text>` | Text anzeigen |
| `GET /color/<hex>` | Farbe setzen, zum Beispiel `ff3b3b` |
| `GET /timer/<minuten>` | Timer starten |
| `GET /stop` | Timer beenden |
| `GET /alert/<text>` | Alarm blinken lassen |
| `GET /brightness/<5-100>` | Helligkeit |
| `GET /power/on` oder `/power/off` | Display und Wandlicht an oder aus |
| `GET /live/on`, `/live/off`, `/live/toggle` | Live-Erkennung |
| `GET /api/state` | Zustand als JSON |
| `GET /api/health` | Erreichbarkeit und Version |
| `POST /api/action` | Alle Funktionen der Oberfläche, Beispiel unten |

```bash
curl http://led-studio.local:8765/preset/schlafen
curl -X POST http://led-studio.local:8765/api/action \
  -H "Content-Type: application/json" \
  -d '{"action": "set_text", "text": "BIN UM {time} WIEDER DA"}'
```

### Stream Deck

Unter [Releases](https://github.com/KecksKruemmel/led-studio/releases) liegt `LED-Studio.streamDeckPlugin`. Doppelklick installiert das Plugin, danach steht in der Stream-Deck-App die Kategorie **LED Studio** bereit. Nötig ist Stream Deck 7.1 oder neuer.

| Aktion | Auf der Taste | Beim Drücken |
| --- | --- | --- |
| Anzeige | Aktueller Text in seiner Farbe | Live-Erkennung an oder aus |
| Preset | Name und Farbe, Rahmen wenn aktiv | Preset anzeigen |
| Text | Eigener Text | Text mit eigener Farbe senden |
| Animation | Aktuelle oder feste Animation | Nächste oder feste Animation |
| Helligkeit | Aktuelle Helligkeit | Heller oder dunkler |
| Timer | Minuten oder Restzeit | Timer starten oder beenden |
| An/Aus | Zustand | Display und Wandlicht schalten |

Beim ersten Einrichten einer Taste die Adresse des Servers eintragen, zum Beispiel `http://raspberrypi.local:8765`. Sie gilt für alle Tasten. Ist der Zugriffsschutz an, gehört der Token in das Feld darunter. Presets stehen als Auswahl bereit, sobald der Server erreichbar ist.

Das Plugin redet nur mit dem eingetragenen Server im eigenen Netz und schickt keine Daten woanders hin. Der Quellcode liegt in `streamdeck/`.

### Status von einem anderen Rechner

Ein Rechner im Netz kann melden, was er gerade tut. Der Text wird angezeigt, solange alle paar Sekunden eine neue Meldung kommt.

```bash
curl -X POST http://led-studio.local:8765/api/pc_status \
  -H "Content-Type: application/json" \
  -d '{"active": true, "text": "IM CALL", "color": "#9b5cff", "source": "Laptop"}'
```

### Home Assistant

```yaml
rest_command:
  led_preset:
    url: "http://led-studio.local:8765/preset/{{ name | urlencode }}"
    method: get
  led_text:
    url: "http://led-studio.local:8765/text/{{ text | urlencode }}"
    method: get
```

### Zugriffsschutz

Ohne Token kann jeder im Netzwerk die Anzeige steuern. Unter **System** lässt sich ein Token erzeugen. Danach erwartet der Server ihn bei jedem Aufruf als Header `X-Token: <token>`, als `Authorization: Bearer <token>` oder als `?token=<token>`. Nur die Seite selbst und `/api/health` bleiben offen. Aufrufe, die eine fremde Webseite im Browser auslöst (`Origin` oder `Referer` passt nicht zum Host), lehnt der Server immer ab.

## Konfiguration

Alle Einstellungen lassen sich in der Oberfläche ändern und liegen in `led_settings.json` neben dem Server. Vor jedem Speichern wird eine Kopie als `led_settings.json.bak` abgelegt. Das Protokoll steht in `led_studio.log`.

| Umgebungsvariable | Bedeutung | Standard |
| --- | --- | --- |
| `LED_PORT` | Port des Webservers | `8765` |
| `LED_DATA_DIR` | Ordner für Einstellungen und Protokoll | Ordner des Servers |

## Fehlerbehebung

**Das Display wird nicht gefunden.** Das Display nimmt nur eine Verbindung an. Die Handy-App oder ein anderer Rechner darf nicht gleichzeitig verbunden sein. Eine hängende Verbindung des eigenen Bluetooth-Dienstes löst der Server selbst. Von Hand geht das mit `bluetoothctl disconnect <adresse>`.

**Oben steht Demo-Modus.** Die Pakete `bleak` und `pypixelcolor` fehlen. In der richtigen Umgebung `pip install -r requirements.txt` ausführen.

**GIF-Animationen erscheinen verzögert.** Ein GIF wird per Bluetooth übertragen und braucht ein paar Sekunden. Für Text, der sich oft ändert, wie der Timer mit Sekunden, sind die Effekte des Displays besser geeignet. In GIF-Modi zeigt der Timer deshalb nur volle Minuten.

**Umlaute fehlen auf dem Display.** Unter **Einstellungen** die Option **Umlaute ersetzen** einschalten, dann wird aus ä ein ae.

**Die Seite fragt nach einem Token.** Der Zugriffsschutz ist an. Den Token eingeben oder in `led_settings.json` den Wert `api_token` leeren und den Server neu starten.

## Entwicklung

```bash
python -m unittest discover -s tests
```

Die Tests brauchen kein Display. Ohne Bluetooth-Pakete startet der Server im Demo-Modus, damit lässt sich die Oberfläche auf jedem Rechner ausprobieren:

```bash
LED_PORT=8799 LED_DATA_DIR=./demo python led_web_server.py
```

## Lizenz

MIT, siehe [LICENSE](LICENSE).
