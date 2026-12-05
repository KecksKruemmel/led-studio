# LED Studio

Webserver für ein Bluetooth-LED-Display, zum Beispiel als Türschild. Läuft auf einem Linux-Rechner mit Bluetooth, etwa einem Raspberry Pi, und wird über den Browser oder per HTTP gesteuert.

Getestet mit LED-Matrix-Displays, die von `pypixelcolor` unterstützt werden (96x16 Pixel).

## Funktionen

- Presets für Text, Farbe, Animation und Icon, mit Kategorien, Suche, Reihenfolge und Import/Export
- Vorschau im Browser im Look der LED-Matrix, auch live beim Tippen, bevor etwas gesendet wird
- Löst hängende Bluetooth-Verbindungen selbst und verbindet bei Abbruch neu
- Lauftext in Hardware, als GIF mit Rahmen, Scanner oder Regenbogen, Musik-Visualizer, Uhr
- Zeitpläne nach Wochentag und Uhrzeit, Playlist über mehrere Presets
- Timer mit Restzeit auf dem Display, Alarm-Blinken
- Live-Erkennung: laufende Prozesse auf dem Server oder Status von einem anderen Rechner (`/api/pc_status`) bestimmen die Anzeige
- Platzhalter: `{time}`, `{date}`, `{weekday}`, `{temp}`, `{weather}`, `{cpu}`, `{countdown}`, `{uptime}`, `{mc_online}`
- Wetter über Open-Meteo, ohne Konto und ohne API-Key
- Nachtmodus mit eigener Helligkeit, optional Wandlicht aus
- Wandlicht passend zur Display-Farbe (Bluetooth-Streifen, Govee, WLED)
- Optionaler Zugriffsschutz per Token
- Oberfläche hell, dunkel oder nach System, Akzentfarbe einstellbar

## Installation

```
git clone <repo-url> led-studio
cd led-studio
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python led_web_server.py
```

Danach im Browser `http://<adresse>:8765/` öffnen, unter Einstellungen nach dem Display suchen und verbinden.

Für den Dauerbetrieb liegt in `deploy/led-studio.service` eine Vorlage für systemd.

## Steuerung per HTTP

```
GET  /preset/<name>
GET  /text/<text>
GET  /color/<hex>
GET  /timer/<minuten>
GET  /alert/<text>
GET  /brightness/<5-100>
GET  /power/on|off
GET  /live/on|off|toggle
GET  /api/state
POST /api/action     {"action": "set_text", "text": "HALLO"}
```

Mit gesetztem Token wird er als Header `X-Token` oder als `?token=` erwartet. Ohne Token kann jeder im Netzwerk die Anzeige steuern.

## Konfiguration

Alle Einstellungen stehen in `led_settings.json` neben dem Server und lassen sich in der Oberfläche ändern. Umgebungsvariablen: `LED_PORT`, `LED_DATA_DIR`.

Ohne Bluetooth-Bibliotheken startet der Server im Demo-Modus, dann funktioniert nur die Vorschau.

## Tests

```
python -m unittest discover -s tests
```

## Lizenz

MIT
