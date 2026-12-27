import asyncio
import atexit
import base64
import copy
import functools
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import inspect
import io
import hmac
import json
import logging
import math
import os
import queue
import random
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse
import urllib.request

from PIL import Image, ImageDraw, ImageFont

try:
    from bleak import BleakClient, BleakScanner
    import pypixelcolor
    from pypixelcolor import Client
    HW_AVAILABLE = True
except ImportError:
    HW_AVAILABLE = False
    BleakClient = BleakScanner = Client = pypixelcolor = None

try:
    from pypixelcolor.commands.send_image import ResizeMethod
except Exception:
    ResizeMethod = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("LED_DATA_DIR", BASE_DIR)
SETTINGS_FILE = os.path.join(DATA_DIR, "led_settings.json")
WEB_DIR = os.path.join(BASE_DIR, "web")
LOG_FILE = os.path.join(DATA_DIR, "led_studio.log")
VERSION = "2.4"
LANGUAGES = ["de", "en", "fr", "es", "pl", "tr"]

ANIM_MODES = {
    "Laufschrift": "hw_scroll",
    "Laufschrift Regenbogen": "hw_rainbow",
    "Blinken": "hw_blink",
    "Atmen": "hw_fade",
    "Schneeflocken": "hw_snow",
    "Laufschrift mit Icon (GIF)": "gif_scroll",
    "Rahmen mit Puls (GIF)": "gif_border",
    "Scanner (GIF)": "gif_scanner",
    "Regenbogen-Welle (GIF)": "gif_rainbow",
    "Musik-Visualizer": "audio_beat",
    "Uhr": "hw_clock",
}
HW_TEXT_ANIM = {"hw_scroll": None, "hw_rainbow": None, "hw_blink": 5, "hw_fade": 6, "hw_snow": 7}
GIF_GAP = 3.0

FONTS_MAP = {
    "DejaVu Sans Mono Fett (Linux)": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "consolab.ttf",
    ],
    "DejaVu Sans Fett": [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "seguisb.ttf",
    ],
    "Liberation Mono Fett": [
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        "arialbd.ttf",
    ],
}

PIXEL_ICONS = {
    "Keine": [],
    "Schloss": [
        "......XXXX......",
        ".....X....X.....",
        "....X......X....",
        "....X......X....",
        "....X......X....",
        "..XXXXXXXXXXXX..",
        ".XXXXXXXXXXXXXX.",
        ".XXXXXX..XXXXXX.",
        ".XXXXX....XXXXX.",
        ".XXXXXX..XXXXXX.",
        ".XXXXXX..XXXXXX.",
        ".XXXXXX..XXXXXX.",
        ".XXXXXXXXXXXXXX.",
        "..XXXXXXXXXXXX..",
        "................",
        "................",
    ],
    "Kopfhoerer": [
        "....XXXXXXXX....",
        "...X........X...",
        "..X..........X..",
        ".X............X.",
        ".X............X.",
        "X..............X",
        "X..............X",
        "XXX..........XXX",
        "XXXX........XXXX",
        "XXXX........XXXX",
        "XXXX........XXXX",
        "XXXX........XXXX",
        ".XXX........XXX.",
        "................",
        "................",
        "................",
    ],
    "Controller": [
        "................",
        "................",
        "................",
        "...XXXXXXXXXX...",
        "..XXXXXXXXXXXX..",
        ".XXXX.XXXX.XXXX.",
        ".XXX...XX...XXX.",
        ".XXXX.XXXX..XXX.",
        ".XXXXXXXXXX.XXX.",
        ".XXXXXXXXXXXXXX.",
        ".XXXX......XXXX.",
        "..XX........XX..",
        "................",
        "................",
        "................",
        "................",
    ],
    "Kamera": [
        "................",
        "................",
        "................",
        ".XXXXXXXXXX.....",
        ".XXXXXXXXXX..XX.",
        ".XXXXXXXXXX.XXX.",
        ".XXX....XXXXXXX.",
        ".XXX....XXXXXXX.",
        ".XXX....XXXXXXX.",
        ".XXXXXXXXXX.XXX.",
        ".XXXXXXXXXX..XX.",
        ".XXXXXXXXXX.....",
        "................",
        "................",
        "................",
        "................",
    ],
    "Warnung": [
        ".......XX.......",
        "......XXXX......",
        ".....XXXXXX.....",
        ".....XX..XX.....",
        "....XXX..XXX....",
        "....XXX..XXX....",
        "...XXXX..XXXX...",
        "...XXXX..XXXX...",
        "..XXXXX..XXXXX..",
        "..XXXXXXXXXXXX..",
        ".XXXXXX..XXXXXX.",
        ".XXXXXX..XXXXXX.",
        "XXXXXXXXXXXXXXXX",
        "................",
        "................",
        "................",
    ],
    "Mond": [
        "......XXXXX.....",
        "....XXXXXXX.....",
        "...XXXXXX.......",
        "..XXXXX.........",
        ".XXXXX..........",
        ".XXXXX..........",
        ".XXXXX..........",
        ".XXXXX..........",
        ".XXXXX..........",
        ".XXXXX..........",
        "..XXXXX.........",
        "...XXXXXX.......",
        "....XXXXXXX.....",
        "......XXXXX.....",
        "................",
        "................",
    ],
    "Herz": [
        "................",
        "..XXXX....XXXX..",
        ".XXXXXX..XXXXXX.",
        "XXXXXXXXXXXXXXXX",
        "XXXXXXXXXXXXXXXX",
        "XXXXXXXXXXXXXXXX",
        ".XXXXXXXXXXXXXX.",
        "..XXXXXXXXXXXX..",
        "...XXXXXXXXXX...",
        "....XXXXXXXX....",
        ".....XXXXXX.....",
        "......XXXX......",
        ".......XX.......",
        "................",
        "................",
        "................",
    ],
    "Krone": [
        "................",
        "................",
        ".XX....XX....XX.",
        ".XXX..XXXX..XXX.",
        ".XXXXXXXXXXXXXX.",
        ".XXXXXXXXXXXXXX.",
        ".XXXXXXXXXXXXXX.",
        ".XXXXXXXXXXXXXX.",
        ".XXXXXXXXXXXXXX.",
        "..XXXXXXXXXXXX..",
        "................",
        "................",
        "................",
        "................",
        "................",
        "................",
    ],
}

DEFAULT_DOOR_PRESETS = [
    {"cat": "Tuer & Ruhe", "label": "Nicht stoeren", "text": "BITTE NICHT STOEREN", "color": "#ff3b3b", "mode": "gif_border", "icon": "Schloss"},
    {"cat": "Tuer & Ruhe", "label": "Bitte anklopfen", "text": "BITTE ANKLOPFEN", "color": "#ff8a3d", "mode": "hw_scroll", "icon": "Warnung"},
    {"cat": "Tuer & Ruhe", "label": "Komm rein", "text": "TUER OFFEN | KOMM REIN", "color": "#3ddc84", "mode": "hw_scroll", "icon": "Herz"},
    {"cat": "Tuer & Ruhe", "label": "Aufnahme", "text": "AUFNAHME LAEUFT | BITTE LEISE", "color": "#ff3b3b", "mode": "gif_scanner", "icon": "Kamera"},
    {"cat": "Tuer & Ruhe", "label": "Schlafen", "text": "SCHLAFE | BITTE RUHE", "color": "#3d7bff", "mode": "gif_scroll", "icon": "Mond"},
    {"cat": "Arbeit & Fokus", "label": "Konzentriert", "text": "KONZENTRIERT ARBEITEN", "color": "#3dd6ff", "mode": "hw_scroll", "icon": "Schloss"},
    {"cat": "Arbeit & Fokus", "label": "Im Call", "text": "IM CALL | BITTE LEISE", "color": "#9b5cff", "mode": "gif_scroll", "icon": "Kopfhoerer"},
    {"cat": "Arbeit & Fokus", "label": "Lernen", "text": "LERNEN | RUHE", "color": "#ffd23d", "mode": "gif_border", "icon": "Warnung"},
    {"cat": "Freizeit", "label": "Zocken", "text": "ZOCKEN | NICHT STOEREN", "color": "#ff8a3d", "mode": "gif_scroll", "icon": "Controller"},
    {"cat": "Freizeit", "label": "Musik", "text": "MUSIK", "color": "#ff5cc8", "mode": "audio_beat", "icon": "Kopfhoerer"},
    {"cat": "Abwesend", "label": "Gleich zurueck", "text": "BIN GLEICH ZURUECK", "color": "#ff8a3d", "mode": "hw_scroll", "icon": "Keine"},
    {"cat": "Abwesend", "label": "Nicht da", "text": "NICHT DA | {time}", "color": "#ffffff", "mode": "hw_scroll", "icon": "Keine"},
    {"cat": "Abwesend", "label": "Essen", "text": "ESSEN | BIN IN DER KUECHE", "color": "#ff8a3d", "mode": "hw_scroll", "icon": "Keine"},
]

DEFAULT_SETTINGS = {
    "display": {
        "mac": "",
        "name": "",
        "width": 96,
        "height": 16,
        "brightness": 65,
        "auto_connect": True,
        "ascii_umlauts": True,
    },
    "wall_light": {
        "enabled": False,
        "type": "ble",
        "ble_mac": "",
        "ble_name": "",
        "ip_address": "",
        "brightness": 50,
        "hardware_fade": True,
    },
    "appearance": {
        "anim_mode": "hw_scroll",
        "color": "#ff8a3d",
        "speed": 75,
        "font_name": "DejaVu Sans Mono Fett (Linux)",
        "custom_font_path": "",
        "font_size": 12,
        "manual_text": "BITTE ANKLOPFEN",
        "icon": "Keine",
    },
    "behavior": {
        "startup": "last",
        "uppercase": True,
        "scroll_dir": "left",
        "remote_timeout": 15,
    },
    "timer": {
        "prefix": "ZURUECK IN",
        "default_minutes": 15,
        "color": "#ff8a3d",
        "finish_text": "WIEDER DA",
        "finish_color": "#3ddc84",
        "after": "live",
    },
    "alert": {
        "text": "BITTE ANKLOPFEN",
        "flashes": 6,
        "interval": 0.75,
        "color_a": "#ff3b3b",
        "color_b": "#ffffff",
    },
    "smart_features": {
        "mc_enabled": False,
        "mc_server_host": "",
        "mc_interval": 30,
        "afk_timeout_min": 10,
        "night_mode_enabled": True,
        "night_start_hour": 23,
        "night_end_hour": 7,
        "night_brightness": 15,
        "night_wall_off": False,
        "api_port": 8765,
    },
    "weather": {"enabled": False, "lat": 52.52, "lon": 13.41, "interval": 30},
    "ui": {"title": "LED Studio", "theme": "auto", "language": "auto", "accent": "#2f6fed", "own_accent": False},
    "security": {"api_token": ""},
    "schedules": [],
    "playlist": {"enabled": False, "interval": 20, "labels": []},
    "door_presets": copy.deepcopy(DEFAULT_DOOR_PRESETS),
    "live_activity": {
        "enabled": True,
        "combine_active": True,
        "join_separator": " UND ",
        "fallback_text": "{time}",
        "fallback_color": "#3dd6ff",
        "rules": [],
    },
}

SETTING_SPECS = {
    "display.width": ("int", 8, 256),
    "display.height": ("int", 8, 128),
    "display.auto_connect": ("bool",),
    "display.ascii_umlauts": ("bool",),
    "appearance.speed": ("int", 10, 100),
    "appearance.font_size": ("int", 7, 24),
    "appearance.font_name": ("choice", list(FONTS_MAP)),
    "behavior.startup": ("choice", ["last", "live"]),
    "behavior.uppercase": ("bool",),
    "behavior.scroll_dir": ("choice", ["left", "right"]),
    "behavior.remote_timeout": ("int", 3, 120),
    "timer.prefix": ("text", 60),
    "timer.default_minutes": ("int", 1, 1440),
    "timer.color": ("hex",),
    "timer.finish_text": ("text", 60),
    "timer.finish_color": ("hex",),
    "timer.after": ("choice", ["live", "keep"]),
    "alert.text": ("text", 60),
    "alert.flashes": ("int", 1, 30),
    "alert.interval": ("float", 0.2, 5.0),
    "alert.color_a": ("hex",),
    "alert.color_b": ("hex",),
    "smart_features.mc_enabled": ("bool",),
    "smart_features.mc_server_host": ("text", 100),
    "smart_features.mc_interval": ("int", 10, 600),
    "smart_features.night_mode_enabled": ("bool",),
    "smart_features.night_start_hour": ("int", 0, 23),
    "smart_features.night_end_hour": ("int", 0, 23),
    "smart_features.night_brightness": ("int", 5, 50),
    "smart_features.night_wall_off": ("bool",),
    "smart_features.api_port": ("int", 1024, 65535),
    "wall_light.enabled": ("bool",),
    "wall_light.type": ("choice", ["ble", "govee", "wled"]),
    "wall_light.ble_mac": ("text", 60),
    "wall_light.ip_address": ("text", 60),
    "wall_light.brightness": ("int", 5, 100),
    "wall_light.hardware_fade": ("bool",),
    "weather.enabled": ("bool",),
    "weather.lat": ("float", -90.0, 90.0),
    "weather.lon": ("float", -180.0, 180.0),
    "weather.interval": ("int", 10, 180),
    "ui.title": ("text", 40),
    "ui.theme": ("choice", ["auto", "light", "dark", "dunkel", "hell", "keks", "mocha", "latte", "rose", "tokyo", "nord", "wald", "gruvbox", "minze", "himbeere"]),
    "ui.language": ("choice", ["auto", *LANGUAGES]),
    "ui.accent": ("hex",),
    "ui.own_accent": ("bool",),
}


def coerce_setting(spec, raw, current):
    kind = spec[0]
    if kind == "bool":
        return raw if isinstance(raw, bool) else str(raw).lower() in ("1", "true", "on")
    if kind == "int":
        return clamp_int(raw, spec[1], spec[2], current)
    if kind == "float":
        try:
            return max(spec[1], min(spec[2], float(raw)))
        except (TypeError, ValueError):
            return current
    if kind == "choice":
        return raw if raw in spec[1] else current
    if kind == "hex":
        return clean_hex(raw, current)
    return clean_text(raw, current, spec[1]) if str(raw).strip() else ""


HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MAX_TEXT = 200


@functools.lru_cache(maxsize=1)
def page_texts():
    try:
        with open(os.path.join(WEB_DIR, "index.html"), encoding="utf-8") as f:
            table = re.search(r'id="sprachen">(.*?)</script>', f.read(), re.S)
    except OSError:
        table = None
    rows = [line.split("|") for line in table[1].strip().splitlines()] if table else []
    return {row[0]: row for row in rows if len(row) == len(LANGUAGES)}


def sign_word(word, language):
    row = page_texts().get(word)
    return row[LANGUAGES.index(language)] if row and language in LANGUAGES else word


def clean_hex(value, default="#ff8a3d"):
    value = str(value or "").strip()
    return value.lower() if HEX_RE.match(value) else default


def clean_text(value, default="", limit=MAX_TEXT):
    text = " ".join(str(value if value is not None else default).split())
    return text[:limit] or default


def clamp_int(value, lo, hi, default):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def minutes_of(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def schedule_active(sched, now=None):
    now = now or time.localtime()
    if not sched.get("enabled", True):
        return False
    start, end = sched.get("start", ""), sched.get("end", "")
    if not (TIME_RE.match(start) and TIME_RE.match(end)):
        return False
    cur = now.tm_hour * 60 + now.tm_min
    s_min, e_min = minutes_of(start), minutes_of(end)
    days = sched.get("days") or list(range(7))
    if s_min == e_min:
        return False
    if s_min < e_min:
        return now.tm_wday in days and s_min <= cur < e_min
    if cur >= s_min:
        return now.tm_wday in days
    return ((now.tm_wday - 1) % 7) in days and cur < e_min


def tail_log(path, max_lines=300):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.readlines()[-max_lines:]
    except OSError:
        return []


class ConfigStore:
    def __init__(self, path=SETTINGS_FILE):
        self.path = path
        self.lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULT_SETTINGS)
        self.load()

    def _merge(self, base, custom):
        for k, v in custom.items():
            if k in base and isinstance(base[k], dict) and isinstance(v, dict):
                self._merge(base[k], v)
            else:
                base[k] = v

    def _read(self, path):
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        data = copy.deepcopy(DEFAULT_SETTINGS)
        self._merge(data, loaded)
        if data["appearance"].get("font_name") not in FONTS_MAP:
            data["appearance"]["font_name"] = "DejaVu Sans Mono Fett (Linux)"
        return data

    def load(self):
        with self.lock:
            if not os.path.exists(self.path):
                self.save()
                return
            for candidate in (self.path, self.path + ".bak"):
                try:
                    self.data = self._read(candidate)
                    return
                except (OSError, ValueError):
                    continue
            self.data = copy.deepcopy(DEFAULT_SETTINGS)

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            try:
                if os.path.exists(self.path):
                    shutil.copy2(self.path, self.path + ".bak")
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, indent=4, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except OSError:
                pass


class MinecraftPinger:
    @staticmethod
    def _pack_varint(val):
        out = bytearray()
        while True:
            b = val & 0x7F
            val >>= 7
            out.append(b | (0x80 if val > 0 else 0))
            if val == 0:
                break
        return bytes(out)

    @staticmethod
    def _read_varint(sock):
        num = 0
        for i in range(5):
            raw = sock.recv(1)
            if not raw:
                return 0
            b = raw[0]
            num |= (b & 0x7F) << (7 * i)
            if not (b & 0x80):
                break
        return num

    @classmethod
    def query(cls, host, port=25565, timeout=2.0):
        host = (host or "").strip()
        if not host:
            return "Kein Server"
        if ":" in host:
            parts = host.split(":", 1)
            host = parts[0]
            try:
                port = int(parts[1])
            except ValueError:
                port = 25565

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            sock.connect((host, port))
            host_bytes = host.encode("utf-8")
            handshake_data = (
                b"\x00"
                + cls._pack_varint(767)
                + cls._pack_varint(len(host_bytes))
                + host_bytes
                + struct.pack(">H", port)
                + cls._pack_varint(1)
            )
            sock.sendall(cls._pack_varint(len(handshake_data)) + handshake_data)
            sock.sendall(b"\x01\x00")

            _pkt_len = cls._read_varint(sock)
            pkt_id = cls._read_varint(sock)
            if pkt_id != 0:
                return "Offline"
            str_len = cls._read_varint(sock)
            chunks = bytearray()
            while len(chunks) < str_len:
                part = sock.recv(min(4096, str_len - len(chunks)))
                if not part:
                    break
                chunks.extend(part)
            payload = json.loads(chunks.decode("utf-8", errors="ignore"))
            players = payload.get("players", {})
            online = players.get("online", 0)
            return f"{online} Online"
        except Exception:
            return "Offline"
        finally:
            sock.close()


WEATHER_WORDS = [
    (0, "KLAR"), (3, "BEWOELKT"), (48, "NEBEL"), (57, "NIESELN"), (67, "REGEN"),
    (77, "SCHNEE"), (82, "SCHAUER"), (86, "SCHNEESCHAUER"), (99, "GEWITTER"),
]


def weather_word(code):
    for limit, word in WEATHER_WORDS:
        if code <= limit:
            return word
    return ""


def fetch_weather(lat, lon):
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={float(lat):.3f}&longitude={float(lon):.3f}&current=temperature_2m,weather_code"
    )
    with urllib.request.urlopen(url, timeout=6) as r:
        cur = json.load(r)["current"]
    return f"{round(cur['temperature_2m'])}C", weather_word(int(cur["weather_code"]))


class ServerTelemetry:
    @staticmethod
    def get_cpu_percent():
        try:
            load1, _, _ = os.getloadavg()
            cores = os.cpu_count() or 1
            return min(100, int((load1 / cores) * 100))
        except Exception:
            return 0

    @staticmethod
    def get_all_processes():
        procs = set()
        try:
            for entry in os.listdir("/proc"):
                if entry.isdigit():
                    comm_path = os.path.join("/proc", entry, "comm")
                    if os.path.exists(comm_path):
                        with open(comm_path, "r", encoding="utf-8", errors="ignore") as f:
                            name = f.read().strip().lower()
                            if name:
                                procs.add(name)
        except Exception:
            pass
        return procs

    @classmethod
    def check_local_rules(cls, rules, combine=True, separator=" UND "):
        running = cls.get_all_processes()
        matched_parts = []
        matched_names = []
        primary_color = "#3dd6ff"

        for r in rules:
            rtype = r.get("type", "process")
            pat = r.get("pattern", "").strip().lower()
            if not pat or rtype != "process":
                continue
            if any(pat in p for p in running):
                txt = " ".join(r.get("text", "AKTIV").split())
                if not matched_parts:
                    primary_color = r.get("color", "#ff8a3d")
                    matched_parts.append(txt)
                    matched_names.append(r.get("name", pat))
                    if not combine:
                        break
                elif r.get("append", True) and txt not in matched_parts:
                    matched_parts.append(txt)
                    matched_names.append(r.get("name", pat))

        if not matched_parts:
            return False, "", "", "#3dd6ff"
        sep = separator if separator else " UND "
        return True, " + ".join(matched_names), sep.join(matched_parts), primary_color


class CompactRenderer:
    @staticmethod
    def hex_to_rgb(hex_col):
        c = hex_col.lstrip("#")
        if len(c) != 6:
            return (255, 138, 61)
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))

    @staticmethod
    def to_hw_safe_text(text, replace_umlauts=True):
        if not replace_umlauts:
            return text
        mapping = {
            "Ä": "AE",
            "Ö": "OE",
            "Ü": "UE",
            "ä": "ae",
            "ö": "oe",
            "ü": "ue",
            "ß": "ss",
        }
        out = text
        for k, v in mapping.items():
            out = out.replace(k, v)
        return out

    @staticmethod
    def get_font(font_name, custom_path, size):
        size = max(7, int(size))
        if font_name == "Eigene TTF Datei" and custom_path and os.path.exists(custom_path):
            try:
                return ImageFont.truetype(custom_path, size=size)
            except Exception:
                pass
        for candidate in FONTS_MAP.get(font_name, []):
            if os.path.exists(candidate):
                try:
                    return ImageFont.truetype(candidate, size=size)
                except Exception:
                    pass
        fallback_paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        for fp in fallback_paths:
            if os.path.exists(fp):
                try:
                    return ImageFont.truetype(fp, size=size)
                except Exception:
                    pass
        return ImageFont.load_default()

    @classmethod
    def build_audio_frame(cls, w, h, color_hex, peak):
        w, h = max(8, int(w)), max(8, int(h))
        rgb = cls.hex_to_rgb(color_hex)
        frame = Image.new("RGB", (w, h), (0, 0, 0))
        draw = ImageDraw.Draw(frame)

        bars = max(8, w // 4)
        bar_w = max(2, (w // bars) - 1)
        for bi in range(bars):
            dist_center = abs(bi - (bars / 2.0)) / max(1.0, (bars / 2.0))
            envelope = max(0.25, 1.0 - 0.65 * dist_center)
            jitter = random.uniform(0.65, 1.15)
            level = min(1.0, peak * envelope * jitter * 1.45)
            bar_h = max(1, int(level * (h - 1)))

            x0 = bi * (bar_w + 1)
            for dx in range(bar_w):
                xx = x0 + dx
                if xx >= w:
                    break
                y_top = max(0, h - bar_h)
                draw.line([(xx, h - 1), (xx, y_top)], fill=rgb)
                if bar_h > 2:
                    draw.point((xx, y_top), fill=(255, 255, 255))

        out_png = os.path.join(tempfile.gettempdir(), "led_audio_frame.png")
        frame.save(out_png)
        return out_png, frame

    @classmethod
    def build_audio_gif(cls, w, h, color_hex):
        frames = [cls.build_audio_frame(w, h, color_hex, 0.35 + 0.6 * abs(math.sin(i * 0.9)))[1] for i in range(10)]
        buf = io.BytesIO()
        frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=120, loop=0)
        return buf.getvalue()

    @classmethod
    def _draw_icon(cls, img, icon_name, rgb, pulse=1.0):
        grid = PIXEL_ICONS.get(icon_name, [])
        if not grid:
            return 0
        col = (int(rgb[0] * pulse), int(rgb[1] * pulse), int(rgb[2] * pulse))
        w, h = img.size
        for iy, row in enumerate(grid):
            if iy >= h:
                break
            for ix, ch in enumerate(row):
                if ix + 1 >= w:
                    break
                if ch == "X":
                    img.putpixel((ix + 1, iy), col)
        return 18

    @classmethod
    def build_preview_and_gif(cls, text, w, h, color_hex, style, font_name, custom_path, font_size, speed, icon_name="Keine", direction="left", out_name="led_compact_anim.gif"):
        w, h = max(8, int(w)), max(8, int(h))
        rgb = cls.hex_to_rgb(color_hex)
        font = cls.get_font(font_name, custom_path, font_size)

        has_icon = bool(PIXEL_ICONS.get(icon_name))
        text_x_start = 19 if has_icon else 1
        avail_w = max(8, w - text_x_start - 1)

        dummy = Image.new("L", (10, 10), 0)
        dd = ImageDraw.Draw(dummy)
        bbox = dd.textbbox((0, 0), text, font=font)
        tw = max(1, bbox[2] - bbox[0])
        th = max(1, bbox[3] - bbox[1])
        y_pos = (h - th) // 2 - bbox[1]

        needs_scroll = tw > avail_w or style == "gif_scroll"
        scroll_span = tw + avail_w + 12
        total_frames = 24 if needs_scroll else 12

        frames = []

        for fi in range(total_frames):
            frame = Image.new("RGB", (w, h), (0, 0, 0))
            pulse = 0.65 + 0.35 * ((math.sin((fi / total_frames) * 2 * math.pi) + 1.0) / 2.0)

            if has_icon:
                icon_pulse = pulse if style == "gif_border" else 1.0
                cls._draw_icon(frame, icon_name, rgb, icon_pulse)

            if needs_scroll:
                offset = int((fi / total_frames) * scroll_span)
                if direction == "right":
                    draw_x = text_x_start - tw + offset - bbox[0]
                else:
                    draw_x = text_x_start + avail_w - offset - bbox[0]
            else:
                draw_x = text_x_start + max(0, (avail_w - tw) // 2) - bbox[0]

            mask = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(mask)
            d.text((draw_x, y_pos), text, fill=255, font=font)

            if style in ("gif_rainbow", "hw_rainbow"):
                for yy in range(h):
                    for xx in range(text_x_start, w):
                        mv = mask.getpixel((xx, yy))
                        if isinstance(mv, int) and mv >= 115:
                            hue = ((xx / w) + (fi / total_frames)) % 1.0
                            frame.putpixel((xx, yy), cls._hsv(hue, 0.9, 1.0))
                for xx in range(w):
                    hue_b = ((xx / w) - (fi / total_frames)) % 1.0
                    frame.putpixel((xx, h - 1), cls._hsv(hue_b, 0.9, 0.9))

            elif style == "gif_scanner":
                for yy in range(h):
                    for xx in range(text_x_start, w):
                        mv = mask.getpixel((xx, yy))
                        if isinstance(mv, int) and mv >= 115:
                            frame.putpixel((xx, yy), rgb)
                t = fi / total_frames
                pos = int((1.0 - abs(2.0 * t - 1.0)) * max(1, w - 10))
                for dx in range(10):
                    if 0 <= pos + dx < w:
                        frame.putpixel((pos + dx, h - 1), (255, 255, 255) if 3 <= dx <= 6 else rgb)

            elif style == "gif_border":
                c_txt = (int(rgb[0] * pulse), int(rgb[1] * pulse), int(rgb[2] * pulse))
                for yy in range(h):
                    for xx in range(text_x_start, w):
                        mv = mask.getpixel((xx, yy))
                        if isinstance(mv, int) and mv >= 115:
                            frame.putpixel((xx, yy), c_txt)
                shift = int((fi / total_frames) * w)
                for xx in range(w):
                    if ((xx + shift) % 12) < 5:
                        frame.putpixel((xx, 0), rgb)
                    if ((w - xx + shift) % 12) < 5:
                        frame.putpixel((xx, h - 1), rgb)

            else:
                c_txt = rgb
                if style == "hw_blink" and fi % 6 >= 3:
                    c_txt = (0, 0, 0)
                elif style == "hw_fade":
                    c_txt = tuple(int(v * (pulse - 0.3) / 0.7) for v in rgb)
                for yy in range(h):
                    for xx in range(text_x_start, w):
                        mv = mask.getpixel((xx, yy))
                        if isinstance(mv, int) and mv >= 115:
                            frame.putpixel((xx, yy), c_txt)

            frames.append(frame)

        out_gif = os.path.join(tempfile.gettempdir(), out_name)
        dur_ms = max(45, int(155 - speed))
        frames[0].save(
            out_gif,
            save_all=True,
            append_images=frames[1:],
            duration=dur_ms,
            loop=0,
            disposal=2,
        )
        return out_gif, frames[0]

    @staticmethod
    def _hsv(h, s, v):
        i = int(h * 6.0)
        f = (h * 6.0) - i
        p = v * (1.0 - s)
        q = v * (1.0 - s * f)
        t = v * (1.0 - s * (1.0 - f))
        i %= 6
        vals = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i]
        return (int(vals[0] * 255), int(vals[1] * 255), int(vals[2] * 255))


MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


def release_stale_ble(mac):
    tool = shutil.which("bluetoothctl")
    if not tool or not MAC_RE.match(mac or ""):
        return False
    try:
        info = subprocess.run([tool, "info", mac], capture_output=True, text=True, timeout=5).stdout
        if "Connected: yes" not in info:
            return False
        subprocess.run([tool, "disconnect", mac], capture_output=True, text=True, timeout=8)
        time.sleep(1.5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def close_client(client):
    try:
        client.disconnect()
    except Exception:
        pass
    cleanup = getattr(client, "_cleanup_on_exit", None)
    if cleanup:
        atexit.unregister(cleanup)
    loop, thread = getattr(client, "_loop", None), getattr(client, "_loop_thread", None)
    if loop is None or thread is None:
        return
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    if not thread.is_alive():
        loop.close()


class DisplayWorker(threading.Thread):
    def __init__(self, log, on_status):
        super().__init__(daemon=True)
        self.log = log
        self.on_status = on_status
        self.client = None
        self.connected_mac = ""
        self.connected_name = ""
        self.lock = threading.Lock()
        self.pending = {}
        self.event = threading.Event()
        self.busy = False
        self.last_error = ""
        self.device_size = None

    def queue_latest(self, fn, *args, **kwargs):
        kind = {"set_power": "power", "set_brightness": "brightness"}.get(args[0], "content") if fn == self.send_cmd else "link"
        with self.lock:
            self.pending[kind] = (fn, args, kwargs)
            if args == ("set_power", False):
                self.pending.pop("content", None)
            self.event.set()

    def next_task(self):
        with self.lock:
            kind = next((k for k in ("link", "power", "brightness", "content") if k in self.pending), None)
            task = self.pending.pop(kind, None)
            if not self.pending:
                self.event.clear()
            return task

    def run(self):
        while True:
            self.event.wait()
            task = self.next_task()
            if task:
                fn, args, kwargs = task
                self.busy = True
                try:
                    fn(*args, **kwargs)
                    self.last_error = ""
                except Exception as e:
                    if str(e) != self.last_error:
                        self.log(f"Display Hinweis: {e}", "err")
                    self.last_error = str(e)
                    if self.client is not None:
                        close_client(self.client)
                        self.client = None
                        self.on_status(False, "", "")
                finally:
                    self.busy = False

    def connect(self, mac, name="", brightness=65):
        if self.client is not None and self.connected_mac == mac:
            return
        self.disconnect(silent=True)
        if not HW_AVAILABLE:
            raise RuntimeError("Bluetooth Bibliotheken fehlen (Demo Modus)")
        if not self.last_error:
            self.log(f"Verbinde mit Display {name or mac} ...")
        self.client = self._make_client(mac)
        try:
            self.client.connect()
        except Exception:
            if not release_stale_ble(mac):
                raise
            self.log("Haengende Bluetooth Verbindung geloest", "ok")
            close_client(self.client)
            self.client = self._make_client(mac)
            self.client.connect()
        self.connected_mac = mac
        self.connected_name = name or mac
        try:
            info = self.client.get_device_info()
            self.device_size = (int(info.width), int(info.height))
        except Exception:
            self.device_size = None
        if hasattr(self.client, "set_brightness"):
            try:
                self.client.set_brightness(int(brightness))
            except Exception:
                pass
        self.log("LED Display verbunden", "ok")
        self.on_status(True, mac, self.connected_name)

    @staticmethod
    def _make_client(mac):
        if "write_with_response" in inspect.signature(Client.__init__).parameters:
            return Client(mac, write_with_response=False)
        return Client(mac)

    def disconnect(self, silent=False):
        if self.client:
            close_client(self.client)
            self.client = None
            self.on_status(False, "", "")
            if not silent:
                self.log("LED Display getrennt")

    def send_cmd(self, method, *args, **kwargs):
        if not self.client:
            return
        fn = getattr(self.client, method, None)
        if fn:
            fn(*args, **kwargs)
            if method == "send_image_hex":
                time.sleep(GIF_GAP)


class WallLightWorker(threading.Thread):
    def __init__(self, log, get_cfg):
        super().__init__(daemon=True)
        self.log = log
        self.get_cfg = get_cfg
        self.jobs = queue.Queue()
        self.last_rgb = None
        self.last_bri = None
        self.ble_uuid = None

    def set_color(self, hex_col, brightness=None, force=False):
        rgb = CompactRenderer.hex_to_rgb(hex_col)
        cfg_bri = int(self.get_cfg().get("wall_light", {}).get("brightness", 50))
        bri = int(brightness) if brightness is not None else cfg_bri
        if not force and rgb == self.last_rgb and bri == self.last_bri:
            return
        self.last_rgb = rgb
        self.last_bri = bri
        self.jobs.put(("color", (rgb, bri)))

    def set_power(self, state):
        self.jobs.put(("power", bool(state)))

    def run(self):
        while True:
            action, val = self.jobs.get()
            cfg = self.get_cfg().get("wall_light", {})
            if not cfg.get("enabled", True):
                continue
            try:
                if action == "color":
                    self._apply_color(cfg, val[0], val[1])
                elif action == "power":
                    self._apply_power(cfg, val)
            except Exception as e:
                self.log(f"Wandlicht Hinweis: {e}", "err")

    def _apply_power(self, cfg, state):
        ltype = cfg.get("type", "ble")
        if ltype == "govee" and cfg.get("ip_address"):
            self._udp(cfg["ip_address"], {"msg": {"cmd": "turn", "data": {"value": 1 if state else 0}}})
        elif ltype == "wled" and cfg.get("ip_address"):
            self._http(cfg["ip_address"], {"on": state})
        elif ltype == "ble" and cfg.get("ble_mac"):
            pkt = bytes([0x7E, 0x00, 0x04, 0x01 if state else 0x00, 0x00, 0x00, 0x00, 0x00, 0xEF])
            asyncio.run(self._ble_send(cfg["ble_mac"], [pkt]))

    def _apply_color(self, cfg, rgb, bri):
        r, g, b = rgb
        bri = max(5, min(100, int(bri)))
        ltype = cfg.get("type", "ble")

        if ltype == "govee" and cfg.get("ip_address"):
            ip = cfg["ip_address"].strip()
            self._udp(ip, {"msg": {"cmd": "turn", "data": {"value": 1}}})
            self._udp(ip, {"msg": {"cmd": "brightness", "data": {"value": bri}}})
            self._udp(ip, {"msg": {"cmd": "colorwc", "data": {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0}}})

        elif ltype == "wled" and cfg.get("ip_address"):
            ip = cfg["ip_address"].strip()
            fx = 2 if cfg.get("hardware_fade", True) else 0
            self._http(ip, {"on": True, "bri": int(bri * 2.55), "seg": [{"col": [[r, g, b]], "fx": fx, "sx": 80}]})

        elif ltype == "ble" and cfg.get("ble_mac"):
            mac = cfg["ble_mac"].strip()
            scale = bri / 100.0
            packets = [
                bytes([0x7E, 0x00, 0x04, 0x01, 0x00, 0x00, 0x00, 0x00, 0xEF]),
                bytes([0x7E, 0x00, 0x01, bri, 0x00, 0x00, 0x00, 0x00, 0xEF]),
                bytes([0x7E, 0x00, 0x05, 0x03, r, g, b, 0x00, 0xEF]),
                bytes([0x56, int(r * scale), int(g * scale), int(b * scale), 0x00, 0xF0, 0xAA]),
            ]
            asyncio.run(self._ble_send(mac, packets))

    @staticmethod
    def _udp(ip, payload):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1.0)
        try:
            s.sendto(json.dumps(payload).encode("utf-8"), (ip, 4003))
        finally:
            s.close()

    @staticmethod
    def _http(ip, payload):
        req = urllib.request.Request(
            f"http://{ip}/json/state",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.5):
            pass

    async def _ble_send(self, mac, packets):
        if not HW_AVAILABLE:
            raise RuntimeError("Bluetooth Bibliotheken fehlen (Demo Modus)")
        prefs = (
            "0000fff3-0000-1000-8000-00805f9b34fb",
            "0000ffe1-0000-1000-8000-00805f9b34fb",
            "0000ae01-0000-1000-8000-00805f9b34fb",
        )
        async with BleakClient(mac, timeout=5.0) as client:
            uuid = self.ble_uuid
            if not uuid:
                writable = []
                for srv in client.services:
                    for ch in srv.characteristics:
                        if "write-without-response" in ch.properties or "write" in ch.properties:
                            writable.append(ch.uuid.lower())
                for p in prefs:
                    if p in writable:
                        uuid = p
                        break
                if not uuid and writable:
                    uuid = writable[0]
                self.ble_uuid = uuid

            if uuid:
                for pkt in packets:
                    try:
                        await client.write_gatt_char(uuid, pkt, response=False)
                    except Exception:
                        await client.write_gatt_char(uuid, pkt, response=True)
                    await asyncio.sleep(0.03)



LOGGER = logging.getLogger("led-studio")


def setup_logging():
    from logging.handlers import RotatingFileHandler

    LOGGER.setLevel(logging.INFO)
    if LOGGER.handlers:
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    for handler in (RotatingFileHandler(LOG_FILE, maxBytes=512 * 1024, backupCount=2, encoding="utf-8"), logging.StreamHandler(sys.stdout)):
        handler.setFormatter(fmt)
        LOGGER.addHandler(handler)
        logging.getLogger("pypixelcolor").addHandler(handler)
    logging.getLogger("pypixelcolor").setLevel(logging.DEBUG if os.environ.get("LED_DEBUG") else logging.INFO)


class LedWebServerApp:
    def __init__(self, settings_path=SETTINGS_FILE, start_threads=True):
        self.store = ConfigStore(settings_path)
        self.lock = threading.RLock()
        self.render_lock = threading.Lock()
        self.connected = False
        self.connected_name = ""
        self.last_sig = None
        self.running = True
        self.started_at = time.time()
        self.mc_status_cache = "-"
        self.weather_cache = ("-", "")
        self.cpu_cache = 0
        self.night_dimmed = False
        self.powered = True
        self.manual_disconnect = False
        self.alert_running = False
        self.active_display_text = "Bereit"
        self.preview_bytes = b""
        self.preview_mime = "image/gif"
        self.preview_version = 0
        self.logs = []

        self.countdown_end = 0.0
        self.countdown_label_prefix = self.store.data["timer"]["prefix"]
        self.last_output = None

        self.reconnect_fails = 0
        self.next_reconnect = 0.0

        self.active_schedule = None
        self.schedule_shown = False
        self.playlist_idx = 0
        self.playlist_next = 0.0

        self.remote_pc_until = 0.0
        self.remote_pc_text = ""
        self.remote_pc_color = "#ff8a3d"
        self.remote_pc_source = ""
        self.remote_pc_peak = 0.35

        self.display_worker = DisplayWorker(self.log, self.on_display_state)
        self.wall_light = WallLightWorker(self.log, lambda: self.store.data)

        if not start_threads:
            return

        if not HW_AVAILABLE:
            self.log("Demo Modus: Bluetooth Bibliotheken fehlen", "err")
        self.display_worker.start()
        self.wall_light.start()
        for loop in (
            self.telemetry_and_mc_loop,
            self.live_loop,
            self.audio_visualizer_loop,
            self.schedule_loop,
            self.playlist_loop,
            self.reconnect_loop,
        ):
            threading.Thread(target=loop, daemon=True).start()
        if self.store.data["display"].get("auto_connect", True):
            self.queue_display_connect()
        if self.store.data["behavior"].get("startup") == "live":
            self.store.data["live_activity"]["enabled"] = True
        acfg = self.store.data["appearance"]
        try:
            self.send_unified_output(acfg.get("manual_text", "ONLINE"), acfg.get("color", "#ff8a3d"))
        except Exception as e:
            self.log(f"Start Vorschau Fehler: {e}", "err")


    def log(self, msg, tag=""):
        ts = time.strftime("%H:%M:%S")
        with self.lock:
            self.logs.append({"msg": f"[{ts}] {msg}", "tag": tag})
            if len(self.logs) > 120:
                self.logs.pop(0)
        LOGGER.log(logging.ERROR if tag == "err" else logging.INFO, msg)

    def current_brightness(self):
        sm = self.store.data["smart_features"]
        if self.night_dimmed:
            return int(sm.get("night_brightness", 15))
        return int(self.store.data["display"].get("brightness", 65))

    def queue_display_connect(self):
        d = self.store.data["display"]
        mac = (d.get("mac") or "").strip()
        if not mac:
            return False
        self.display_worker.queue_latest(self.display_worker.connect, mac, d.get("name", ""), self.current_brightness())
        return True

    def on_display_state(self, state, mac, name):
        if state:
            self.reconnect_fails = 0
        self.connected = state
        self.connected_name = name or mac
        if state and mac:
            d = self.store.data["display"]
            d["mac"] = mac
            d["name"] = name
            size = self.display_worker.device_size
            if size and size != (d.get("width"), d.get("height")):
                d["width"], d["height"] = size
                self.log(f"Displaygröße erkannt: {size[0]} x {size[1]}", "ok")
            self.store.save()
            self.last_sig = None
            if not self.powered:
                self.display_worker.queue_latest(self.display_worker.send_cmd, "set_power", False)
            if self.last_output and self.countdown_end <= 0 and not self.store.data["live_activity"].get("enabled"):
                self.send_unified_output(*self.last_output)

    def update_remote_pc_status(self, payload):
        try:
            self.remote_pc_peak = max(0.0, min(1.0, float(payload.get("peak", 0.35))))
        except (TypeError, ValueError):
            self.remote_pc_peak = 0.35
        if payload.get("active") and payload.get("text"):
            self.remote_pc_until = time.time() + self.store.data["behavior"]["remote_timeout"]
            self.remote_pc_text = clean_text(payload.get("text"))
            self.remote_pc_color = clean_hex(payload.get("color"))
            self.remote_pc_source = clean_text(payload.get("source"), "PC", 40)
        else:
            self.remote_pc_until = 0.0

    def resolve_placeholders(self, raw_text):
        now = time.localtime()
        txt = raw_text
        txt = txt.replace("{time}", time.strftime("%H:%M", now))
        txt = txt.replace("{date}", time.strftime("%d.%m.", now))
        language = self.store.data["ui"].get("language")
        txt = txt.replace("{weekday}", sign_word(WEEKDAYS[now.tm_wday], language))
        txt = txt.replace("{cpu}", f"{self.cpu_cache}%")
        txt = txt.replace("{mc_online}", self.mc_status_cache)
        txt = txt.replace("{temp}", self.weather_cache[0])
        txt = txt.replace("{weather}", sign_word(self.weather_cache[1], language))
        if "{uptime}" in txt:
            hours = int((time.time() - self.started_at) // 3600)
            txt = txt.replace("{uptime}", f"{hours}h")
        if "{countdown}" in txt:
            txt = txt.replace("{countdown}", self.countdown_str(max(0, int(self.countdown_end - time.time()))))
        return txt

    def countdown_str(self, rem):
        if self.store.data["appearance"].get("anim_mode", "").startswith("gif_"):
            return f"{-(-rem // 60)} MIN"
        mm, ss = divmod(rem, 60)
        return f"{mm:02d}:{ss:02d}"

    def set_preview(self, data, mime):
        self.preview_bytes = data
        self.preview_mime = mime
        self.preview_version += 1

    def update_preview_image(self, pil_img):
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        self.set_preview(buf.getvalue(), "image/png")

    def find_preset(self, query):
        q = (query or "").strip().lower()
        if not q:
            return None
        presets = self.store.data.get("door_presets", [])
        for idx, p in enumerate(presets):
            if p.get("label", "").lower() == q:
                return idx
        for idx, p in enumerate(presets):
            if q in p.get("label", "").lower() or q in p.get("text", "").lower():
                return idx
        return None


    def display_text(self, raw_text):
        text = self.resolve_placeholders(raw_text)
        return text.upper() if self.store.data["behavior"].get("uppercase", True) else text

    def render_draft(self, raw_text, color_hex, mode, icon_name):
        acfg = self.store.data["appearance"]
        dcfg = self.store.data["display"]
        text = self.display_text(raw_text)
        w, h = dcfg.get("width", 96), dcfg.get("height", 16)
        if mode == "audio_beat":
            _path, frame = CompactRenderer.build_audio_frame(w, h, color_hex, 0.6)
            buf = io.BytesIO()
            frame.save(buf, format="PNG")
            return text, buf.getvalue(), "image/png"
        if mode == "hw_clock":
            text = time.strftime("%H:%M")
        with self.render_lock:
            path, _frame = CompactRenderer.build_preview_and_gif(
                text=text or " ",
                w=w,
                h=h,
                color_hex=color_hex,
                style=mode,
                font_name=acfg.get("font_name", "DejaVu Sans Mono Fett (Linux)"),
                custom_path=acfg.get("custom_font_path", ""),
                font_size=acfg.get("font_size", 12),
                speed=acfg.get("speed", 75),
                icon_name=icon_name,
                direction=self.store.data["behavior"].get("scroll_dir", "left"),
                out_name="led_draft_preview.gif",
            )
            with open(path, "rb") as f:
                return text, f.read(), "image/gif"

    def show_wall_color(self, color_hex, force=False):
        night_off = self.night_dimmed and self.store.data["smart_features"].get("night_wall_off")
        if self.powered and not night_off:
            self.wall_light.set_color(color_hex, force=force)

    def send_unified_output(self, raw_text, color_hex):
        acfg = self.store.data["appearance"]
        dcfg = self.store.data["display"]
        mode = acfg.get("anim_mode", "hw_scroll")
        icon_name = acfg.get("icon", "Keine")
        w, h = dcfg.get("width", 96), dcfg.get("height", 16)

        self.last_output = (raw_text, color_hex)
        resolved_text = self.display_text(raw_text)
        self.active_display_text = f"{resolved_text} ({color_hex})"
        self.show_wall_color(color_hex)
        reachable = self.connected and self.powered

        gif_kw = {"resize_method": ResizeMethod.FIT} if ResizeMethod else {}
        if mode == "audio_beat":
            if reachable:
                data = CompactRenderer.build_audio_gif(w, h, color_hex).hex()
                self.display_worker.queue_latest(self.display_worker.send_cmd, "send_image_hex", data, ".gif", **gif_kw)
            return

        with self.render_lock:
            gif_path, _frame = CompactRenderer.build_preview_and_gif(
                text=resolved_text,
                w=w,
                h=h,
                color_hex=color_hex,
                style=mode,
                font_name=acfg.get("font_name", "DejaVu Sans Mono Fett (Linux)"),
                custom_path=acfg.get("custom_font_path", ""),
                font_size=acfg.get("font_size", 12),
                speed=acfg.get("speed", 75),
                icon_name=icon_name,
                direction=self.store.data["behavior"].get("scroll_dir", "left"),
            )
            with open(gif_path, "rb") as f:
                gif_bytes = f.read()
            self.set_preview(gif_bytes, "image/gif")

        if not reachable:
            return

        if mode == "hw_clock":
            self.display_worker.queue_latest(self.display_worker.send_cmd, "set_clock_mode", style=1, format_24=True)
        elif mode in HW_TEXT_ANIM:
            hw_text = CompactRenderer.to_hw_safe_text(resolved_text, dcfg.get("ascii_umlauts", True))
            anim = HW_TEXT_ANIM[mode]
            if anim is None:
                anim = 2 if self.store.data["behavior"].get("scroll_dir") == "right" else 1
            kw = {"speed": int(acfg.get("speed", 75)), "animation": anim}
            if mode == "hw_rainbow":
                kw["rainbow_mode"] = 1
                formatted = hw_text
            else:
                formatted = f"[{color_hex}]{hw_text}[/]"
            self.display_worker.queue_latest(self.display_worker.send_cmd, "send_text", formatted, **kw)
        else:
            self.display_worker.queue_latest(self.display_worker.send_cmd, "send_image_hex", gif_bytes.hex(), ".gif", **gif_kw)


    def telemetry_and_mc_loop(self):
        last_mc_check = 0
        last_weather = 0
        while self.running:
            try:
                self.cpu_cache = ServerTelemetry.get_cpu_percent()
                now = time.time()
                sm = self.store.data["smart_features"]
                if not sm.get("mc_enabled") or not sm.get("mc_server_host"):
                    self.mc_status_cache = "-"
                elif now - last_mc_check >= sm.get("mc_interval", 30):
                    last_mc_check = now
                    self.mc_status_cache = MinecraftPinger.query(sm["mc_server_host"])
                wcfg = self.store.data["weather"]
                if wcfg.get("enabled") and now - last_weather >= wcfg.get("interval", 30) * 60:
                    last_weather = now
                    try:
                        self.weather_cache = fetch_weather(wcfg["lat"], wcfg["lon"])
                    except Exception as e:
                        self.log(f"Wetter nicht abrufbar: {e}", "err")
                        last_weather = now - wcfg.get("interval", 30) * 60 + 300
                self.apply_night_mode()
            except Exception as e:
                self.log(f"Telemetrie Fehler: {e}", "err")
            time.sleep(2.5)

    def apply_night_mode(self, hour=None):
        sm = self.store.data["smart_features"]
        if not sm.get("night_mode_enabled", True):
            if self.night_dimmed:
                self.night_dimmed = False
                self.display_worker.queue_latest(self.display_worker.send_cmd, "set_brightness", self.current_brightness())
            return
        hr = int(time.strftime("%H")) if hour is None else hour
        start_h = int(sm.get("night_start_hour", 23))
        end_h = int(sm.get("night_end_hour", 7))
        is_night = (hr >= start_h or hr < end_h) if start_h > end_h else (start_h <= hr < end_h)
        if is_night != self.night_dimmed:
            self.night_dimmed = is_night
            self.display_worker.queue_latest(self.display_worker.send_cmd, "set_brightness", self.current_brightness())
            if sm.get("night_wall_off"):
                self.wall_light.set_power(self.powered and not is_night)
                if not is_night:
                    self.last_sig = None
                    if self.last_output:
                        self.show_wall_color(self.last_output[1])

    def live_loop(self):
        while self.running:
            try:
                self.live_tick()
            except Exception as e:
                self.log(f"Live Fehler: {e}", "err")
            time.sleep(1.0 if self.countdown_end > 0 else 2.0)

    def live_tick(self):
        if self.countdown_end > 0:
            rem = int(self.countdown_end - time.time())
            if rem <= 0:
                self.countdown_end = 0.0
                self.last_sig = None
                tcfg = self.store.data["timer"]
                self.send_unified_output(tcfg["finish_text"], tcfg["finish_color"])
                if tcfg.get("after") == "live":
                    self.store.data["live_activity"]["enabled"] = True
                    self.store.save()
            else:
                cd_txt = f"{self.countdown_label_prefix} {self.countdown_str(rem)}"
                sig = ("countdown", cd_txt)
                if sig != self.last_sig:
                    self.last_sig = sig
                    self.send_unified_output(cd_txt, self.store.data["timer"]["color"])
            return

        lcfg = self.store.data["live_activity"]
        if not lcfg.get("enabled", True):
            return
        if time.time() < self.remote_pc_until and self.remote_pc_text:
            hit = True
            rname = self.remote_pc_source
            text = self.remote_pc_text
            col = self.remote_pc_color
        else:
            hit, rname, text, col = ServerTelemetry.check_local_rules(
                lcfg.get("rules", []),
                combine=lcfg.get("combine_active", True),
                separator=lcfg.get("join_separator", " UND "),
            )
            if not hit:
                text = lcfg.get("fallback_text", "{time} | {mc_online}")
                col = lcfg.get("fallback_color", "#3dd6ff")

        resolved = self.resolve_placeholders(text)
        acfg = self.store.data["appearance"]
        sig = (resolved, col, acfg.get("anim_mode", "hw_scroll"), acfg.get("icon", "Keine"))
        if sig != self.last_sig:
            self.last_sig = sig
            if hit:
                self.log(f"Aktiv: {rname} -> {resolved}", "ok")
            self.send_unified_output(text, col)

    def audio_visualizer_loop(self):
        while self.running:
            try:
                mode = self.store.data["appearance"].get("anim_mode", "hw_scroll")
                if mode != "audio_beat":
                    time.sleep(0.6)
                    continue
                t = time.time() * 4.5
                peak = self.remote_pc_peak if time.time() < self.remote_pc_until else (0.25 + 0.55 * abs(math.sin(t) * math.cos(t * 0.6)))
                col = self.store.data["appearance"].get("color", "#ff8a3d")
                w = self.store.data["display"].get("width", 96)
                h = self.store.data["display"].get("height", 16)
                _path, frame = CompactRenderer.build_audio_frame(w, h, col, peak)
                self.update_preview_image(frame)
            except Exception as e:
                self.log(f"Visualizer Fehler: {e}", "err")
            time.sleep(0.35)

    def schedule_loop(self):
        while self.running:
            try:
                self.check_schedules()
            except Exception as e:
                self.log(f"Zeitplan Fehler: {e}", "err")
            time.sleep(15)

    def check_schedules(self, now=None):
        now = now or time.localtime()
        active = next((s for s in self.store.data.get("schedules", []) if schedule_active(s, now)), None)
        sid = active.get("id") if active else None
        with self.lock:
            if sid == self.active_schedule:
                return
            previous = self.active_schedule
            self.active_schedule = sid
            self.schedule_shown = False
            if active:
                idx = self.find_preset(active.get("preset"))
                if idx is None:
                    self.log(f"Zeitplan '{active.get('name')}': Preset '{active.get('preset')}' fehlt", "err")
                    return
                self.log(f"Zeitplan '{active.get('name')}' startet", "ok")
                self.schedule_shown = True
                self.apply_preset_obj(self.store.data["door_presets"][idx])
            elif previous:
                self.log("Zeitplan beendet, Live Erkennung wieder an", "ok")
                self.store.data["live_activity"]["enabled"] = True
                self.store.save()
                self.last_sig = None

    def playlist_loop(self):
        while self.running:
            try:
                self.playlist_tick()
            except Exception as e:
                self.log(f"Playlist Fehler: {e}", "err")
            time.sleep(1.0)

    def playlist_tick(self, now=None):
        pl = self.store.data.get("playlist", {})
        now = time.time() if now is None else now
        if not pl.get("enabled") or not pl.get("labels") or self.schedule_shown or self.countdown_end > 0 or now < self.playlist_next:
            return
        labels = pl["labels"]
        self.playlist_next = now + clamp_int(pl.get("interval"), 5, 3600, 20)
        for _ in range(len(labels)):
            idx = self.find_preset(labels[self.playlist_idx % len(labels)])
            self.playlist_idx += 1
            if idx is not None:
                with self.lock:
                    self.apply_preset_obj(self.store.data["door_presets"][idx])
                return

    def reconnect_loop(self):
        while self.running:
            time.sleep(5)
            try:
                self.reconnect_tick()
            except Exception as e:
                self.log(f"Reconnect Fehler: {e}", "err")

    def reconnect_tick(self, now=None):
        now = time.time() if now is None else now
        d = self.store.data["display"]
        wanted = HW_AVAILABLE and d.get("auto_connect", True) and d.get("mac") and not self.manual_disconnect
        if not wanted or self.connected or self.display_worker.busy or now < self.next_reconnect:
            return False
        if self.reconnect_fails == 0:
            self.log("Display nicht verbunden, verbinde neu")
        self.reconnect_fails += 1
        self.next_reconnect = now + min(300, 15 * 2 ** min(self.reconnect_fails, 5))
        self.queue_display_connect()
        return True

    def shutdown(self):
        self.running = False
        mac = self.display_worker.connected_mac if self.display_worker.client else ""
        worker = threading.Thread(target=self.display_worker.disconnect, kwargs={"silent": True}, daemon=True)
        worker.start()
        worker.join(4)
        if mac:
            release_stale_ble(mac)

    def all_on(self):
        self.powered = True
        self.display_worker.queue_latest(self.display_worker.send_cmd, "set_power", True)
        self.wall_light.set_power(True)
        if self.last_output:
            self.send_unified_output(*self.last_output)

    def all_off(self):
        self.powered = False
        self.display_worker.queue_latest(self.display_worker.send_cmd, "set_power", False)
        self.wall_light.set_power(False)

    def send_manual_text(self):
        acfg = self.store.data["appearance"]
        self.send_unified_output(acfg.get("manual_text", "ONLINE"), acfg.get("color", "#ff8a3d"))
        self.last_sig = None

    def trigger_alert_flash(self, alert_text=None):
        acfg = self.store.data["alert"]
        alert_text = alert_text or acfg["text"]
        if self.alert_running:
            return

        def _flash():
            self.alert_running = True
            try:
                self.log(f"Alarm Blinken: {alert_text}", "ok")
                for i in range(acfg["flashes"]):
                    self.send_unified_output(alert_text, acfg["color_a"] if i % 2 == 0 else acfg["color_b"])
                    time.sleep(acfg["interval"])
                self.send_manual_text()
            finally:
                self.alert_running = False

        threading.Thread(target=_flash, daemon=True).start()

    def apply_preset_obj(self, preset):
        self.store.data["live_activity"]["enabled"] = False
        txt = preset.get("text", "ONLINE")
        col = clean_hex(preset.get("color"))
        acfg = self.store.data["appearance"]
        acfg["manual_text"] = txt
        acfg["color"] = col
        acfg["anim_mode"] = preset.get("mode", "hw_scroll") if preset.get("mode") in ANIM_MODES.values() else "hw_scroll"
        acfg["icon"] = preset.get("icon", "Keine") if preset.get("icon") in PIXEL_ICONS else "Keine"
        self.store.save()
        self.last_sig = None
        self.send_unified_output(txt, col)

    def restart_soon(self):
        def _go():
            time.sleep(0.8)
            self.log("Server startet neu")
            self.shutdown()
            os.execv(sys.executable, [sys.executable, os.path.abspath(sys.argv[0])] + sys.argv[1:])

        threading.Thread(target=_go, daemon=True).start()

    def snapshot(self):
        with self.lock:
            settings = copy.deepcopy(self.store.data)
            logs = list(self.logs)
        settings["security"] = {"token_set": bool(self.store.data["security"].get("api_token"))}
        return {
            "version": VERSION,
            "hw": HW_AVAILABLE,
            "uptime": int(time.time() - self.started_at),
            "connected": self.connected,
            "connected_name": self.connected_name,
            "connecting": bool(self.display_worker.busy and not self.connected),
            "cpu": self.cpu_cache,
            "mc_status": self.mc_status_cache,
            "weather": list(self.weather_cache),
            "night": self.night_dimmed,
            "powered": self.powered,
            "active_display_text": self.active_display_text,
            "preview_version": self.preview_version,
            "countdown": max(0, int(self.countdown_end - time.time())) if self.countdown_end else 0,
            "active_schedule": self.active_schedule,
            "logs": logs,
            "settings": settings,
            "anim_modes": ANIM_MODES,
            "icons": list(PIXEL_ICONS.keys()),
            "fonts": list(FONTS_MAP.keys()),
            "weekdays": WEEKDAYS,
        }

    def export_config(self):
        d = self.store.data
        return {
            "door_presets": d["door_presets"],
            "schedules": d["schedules"],
            "playlist": d["playlist"],
            "rules": d["live_activity"]["rules"],
        }

    def handle_action(self, data):
        try:
            with self.lock:
                return self._dispatch(data if isinstance(data, dict) else {})
        except Exception as e:
            self.log(f"Aktion fehlgeschlagen: {e}", "err")
            return {"ok": False, "error": str(e)}

    def _manual_override(self):
        self.store.data["playlist"]["enabled"] = False

    def _dispatch(self, data):
        act = data.get("action", "")
        d = self.store.data

        if act == "toggle_live":
            d["live_activity"]["enabled"] = not d["live_activity"].get("enabled", True)
            if d["live_activity"]["enabled"]:
                self._manual_override()
            self.store.save()
            self.last_sig = None
            return {"ok": True}

        if act == "set_live":
            d["live_activity"]["enabled"] = bool(data.get("state"))
            if d["live_activity"]["enabled"]:
                self._manual_override()
            self.store.save()
            self.last_sig = None
            return {"ok": True}

        if act == "set_brightness":
            val = clamp_int(data.get("value"), 5, 100, 65)
            d["display"]["brightness"] = val
            self.store.save()
            self.display_worker.queue_latest(self.display_worker.send_cmd, "set_brightness", val)
            return {"ok": True}

        if act == "power":
            self.all_on() if data.get("state") else self.all_off()
            return {"ok": True}

        if act == "set_color":
            hex_col = clean_hex(data.get("color"))
            d["appearance"]["color"] = hex_col
            self.store.save()
            self.show_wall_color(hex_col, force=True)
            self.send_manual_text()
            return {"ok": True}

        if act == "set_text":
            self.countdown_end = 0.0
            self._manual_override()
            d["live_activity"]["enabled"] = False
            txt = clean_text(data.get("text"), "ONLINE")
            if data.get("color"):
                d["appearance"]["color"] = clean_hex(data.get("color"))
            col = d["appearance"].get("color", "#ff8a3d")
            d["appearance"]["manual_text"] = txt
            self.store.save()
            self.send_unified_output(txt, col)
            return {"ok": True}

        if act == "set_appearance":
            mode = data.get("anim_mode", "hw_scroll")
            icon = data.get("icon", "Keine")
            d["appearance"]["anim_mode"] = mode if mode in ANIM_MODES.values() else "hw_scroll"
            d["appearance"]["icon"] = icon if icon in PIXEL_ICONS else "Keine"
            self.store.save()
            self.send_manual_text()
            return {"ok": True}

        if act == "start_timer":
            tcfg = d["timer"]
            mins = clamp_int(data.get("minutes"), 1, 1440, tcfg["default_minutes"])
            self.countdown_label_prefix = clean_text(data.get("prefix"), tcfg["prefix"], 60)
            self.countdown_end = time.time() + mins * 60
            d["live_activity"]["enabled"] = False
            self._manual_override()
            self.store.save()
            self.last_sig = None
            self.log(f"Tuer Timer gestartet: {mins} Minuten", "ok")
            return {"ok": True}

        if act == "stop_timer":
            running = self.countdown_end > 0
            self.countdown_end = 0.0
            self.last_sig = None
            self.log("Tuer Timer gestoppt.")
            if running and d["timer"].get("after") == "live":
                d["live_activity"]["enabled"] = True
                self.store.save()
            elif running:
                self.send_manual_text()
            return {"ok": True}

        if act == "alert":
            self.trigger_alert_flash(clean_text(data.get("text"), "", 60) or None)
            return {"ok": True}

        if act == "apply_preset":
            idx = clamp_int(data.get("index"), -1, 10_000, -1)
            presets = d.get("door_presets", [])
            if 0 <= idx < len(presets):
                self.countdown_end = 0.0
                self._manual_override()
                self.apply_preset_obj(presets[idx])
                return {"ok": True}
            return {"ok": False, "error": "Preset nicht gefunden"}

        if act in ("save_preset", "edit_preset"):
            presets = d.setdefault("door_presets", [])
            idx = clamp_int(data.get("index"), -1, 10_000, -1)
            editing = act == "edit_preset"
            if editing and not 0 <= idx < len(presets):
                return {"ok": False, "error": "Preset nicht gefunden"}
            acfg = d["appearance"]
            base = presets[idx] if editing else {}
            label = clean_text(data.get("label"), base.get("label", "Eigenes Preset"), 40)
            mode = data.get("mode", base.get("mode", acfg.get("anim_mode", "hw_scroll")))
            icon = data.get("icon", base.get("icon", acfg.get("icon", "Keine")))
            entry = {
                "cat": clean_text(data.get("cat"), base.get("cat", "Eigene"), 30),
                "label": label,
                "text": clean_text(data.get("text"), base.get("text", label)),
                "color": clean_hex(data.get("color", base.get("color", acfg.get("color")))),
                "mode": mode if mode in ANIM_MODES.values() else "hw_scroll",
                "icon": icon if icon in PIXEL_ICONS else "Keine",
            }
            if editing:
                presets[idx] = entry
            else:
                presets.append(entry)
            self.store.save()
            self.log(f"Preset '{label}' gespeichert.", "ok")
            return {"ok": True}

        if act == "render_preview":
            acfg = d["appearance"]
            mode = data.get("mode") if data.get("mode") in ANIM_MODES.values() else acfg.get("anim_mode", "hw_scroll")
            icon = data.get("icon") if data.get("icon") in PIXEL_ICONS else acfg.get("icon", "Keine")
            color = clean_hex(data.get("color"), acfg.get("color", "#ff8a3d"))
            text, raw, mime = self.render_draft(clean_text(data.get("text"), ""), color, mode, icon)
            return {"ok": True, "text": text, "mime": mime, "image": base64.b64encode(raw).decode("ascii")}

        if act == "move_preset":
            idx = clamp_int(data.get("index"), -1, 10_000, -1)
            presets = d.get("door_presets", [])
            target = idx + (1 if clamp_int(data.get("delta"), -1, 1, 0) > 0 else -1)
            if 0 <= idx < len(presets) and 0 <= target < len(presets):
                presets[idx], presets[target] = presets[target], presets[idx]
                self.store.save()
            return {"ok": True}

        if act == "delete_preset":
            idx = clamp_int(data.get("index"), -1, 10_000, -1)
            presets = d.get("door_presets", [])
            if 0 <= idx < len(presets):
                presets.pop(idx)
                self.store.save()
            return {"ok": True}

        if act == "reset_presets":
            d["door_presets"] = copy.deepcopy(DEFAULT_DOOR_PRESETS)
            self.store.save()
            self.log("Presets auf Standard zurueckgesetzt", "ok")
            return {"ok": True}

        if act == "import_config":
            cfg = data.get("config")
            if not isinstance(cfg, dict):
                return {"ok": False, "error": "Ungueltige Datei"}
            count = 0
            for entry in cfg.get("door_presets", []) if isinstance(cfg.get("door_presets"), list) else []:
                if isinstance(entry, dict) and entry.get("label"):
                    mode = entry.get("mode")
                    icon = entry.get("icon")
                    d["door_presets"].append({
                        "cat": clean_text(entry.get("cat"), "Eigene", 30),
                        "label": clean_text(entry.get("label"), "Preset", 40),
                        "text": clean_text(entry.get("text"), entry["label"]),
                        "color": clean_hex(entry.get("color")),
                        "mode": mode if mode in ANIM_MODES.values() else "hw_scroll",
                        "icon": icon if icon in PIXEL_ICONS else "Keine",
                    })
                    count += 1
            self.store.save()
            self.log(f"{count} Presets importiert", "ok")
            return {"ok": True, "imported": count}

        if act == "save_schedule":
            start, end = str(data.get("start", "")), str(data.get("end", ""))
            if not (TIME_RE.match(start) and TIME_RE.match(end)):
                return {"ok": False, "error": "Zeit im Format HH:MM angeben"}
            days = sorted({clamp_int(x, 0, 6, 0) for x in data.get("days", [])}) or list(range(7))
            entry = {
                "id": str(data.get("id") or secrets.token_hex(4)),
                "name": clean_text(data.get("name"), "Zeitplan", 40),
                "enabled": bool(data.get("enabled", True)),
                "days": days,
                "start": start,
                "end": end,
                "preset": clean_text(data.get("preset"), "", 40),
            }
            scheds = d.setdefault("schedules", [])
            for i, existing in enumerate(scheds):
                if existing.get("id") == entry["id"]:
                    scheds[i] = entry
                    break
            else:
                scheds.append(entry)
            self.store.save()
            if self.active_schedule == entry["id"] and schedule_active(entry):
                self.active_schedule = None
            self.check_schedules()
            return {"ok": True}

        if act == "delete_schedule":
            d["schedules"] = [s for s in d.get("schedules", []) if s.get("id") != data.get("id")]
            self.store.save()
            self.check_schedules()
            return {"ok": True}

        if act == "save_playlist":
            pl = d["playlist"]
            labels = data.get("labels", pl.get("labels", []))
            pl["labels"] = [clean_text(x, "", 40) for x in labels if isinstance(x, str)][:30]
            pl["interval"] = clamp_int(data.get("interval"), 5, 3600, pl.get("interval", 20))
            pl["enabled"] = bool(data.get("enabled", False)) and bool(pl["labels"])
            if pl["enabled"]:
                d["live_activity"]["enabled"] = False
                self.schedule_shown = False
            self.playlist_idx = 0
            self.playlist_next = 0.0
            self.store.save()
            return {"ok": True}

        if act == "save_live_config":
            lcfg = d["live_activity"]
            lcfg["combine_active"] = bool(data.get("combine_active", True))
            lcfg["join_separator"] = clean_text(data.get("join_separator"), " UND ", 20) if str(data.get("join_separator", "")).strip() else " UND "
            lcfg["fallback_text"] = clean_text(data.get("fallback_text"), "{time} | {mc_online}")
            lcfg["fallback_color"] = clean_hex(data.get("fallback_color"), "#3dd6ff")
            self.store.save()
            self.last_sig = None
            return {"ok": True}

        if act == "list_processes":
            return {"processes": sorted(ServerTelemetry.get_all_processes())}

        if act == "add_rule":
            pat = clean_text(data.get("pattern"), "", 80)
            if not pat:
                return {"ok": False, "error": "Prozess fehlt"}
            clean = pat.upper()
            d["live_activity"]["rules"].insert(0, {
                "name": clean,
                "type": "process",
                "pattern": pat,
                "text": clean_text(data.get("text"), f"AKTIV {clean}"),
                "color": clean_hex(data.get("color")),
                "append": True,
            })
            self.store.save()
            self.last_sig = None
            return {"ok": True}

        if act == "edit_rule":
            idx = clamp_int(data.get("index"), -1, 10_000, -1)
            rules = d["live_activity"]["rules"]
            if not 0 <= idx < len(rules):
                return {"ok": False, "error": "Regel nicht gefunden"}
            if "text" in data:
                rules[idx]["text"] = clean_text(data["text"], "AKTIV")
            if "color" in data:
                rules[idx]["color"] = clean_hex(data["color"], rules[idx].get("color", "#ff8a3d"))
            if "append" in data:
                rules[idx]["append"] = bool(data["append"])
            self.store.save()
            self.last_sig = None
            return {"ok": True}

        if act == "delete_rule":
            idx = clamp_int(data.get("index"), -1, 10_000, -1)
            rules = d["live_activity"]["rules"]
            if 0 <= idx < len(rules):
                rules.pop(idx)
                self.store.save()
                self.last_sig = None
            return {"ok": True}

        if act == "scan_ble":
            if not HW_AVAILABLE:
                return {"devices": [], "error": "Bluetooth nicht verfuegbar"}
            self.log("Suche 6 Sekunden nach Bluetooth Geraeten ...")
            try:
                found = asyncio.run(BleakScanner.discover(timeout=6))
                devs = [{"name": x.name or "Unbekannt", "mac": x.address} for x in found]
                devs.sort(key=lambda x: (x["name"] == "Unbekannt", x["name"]))
                self.log(f"{len(devs)} Bluetooth Geraete gefunden.", "ok")
                return {"devices": devs}
            except Exception as e:
                self.log(f"Scan Fehler: {e}", "err")
                return {"devices": []}

        if act == "connect_display":
            mac = clean_text(data.get("mac") or d["display"].get("mac"), "", 40)
            name = clean_text(data.get("name") or d["display"].get("name"), "", 60)
            if not mac:
                self.log("Keine MAC Adresse ausgewaehlt.", "err")
                return {"ok": False, "error": "Keine MAC Adresse"}
            self.manual_disconnect = False
            self.reconnect_fails = 0
            self.display_worker.last_error = ""
            self.display_worker.queue_latest(self.display_worker.connect, mac, name, self.current_brightness())
            return {"ok": True}

        if act == "disconnect_display":
            self.manual_disconnect = True
            self.display_worker.queue_latest(self.display_worker.disconnect)
            return {"ok": True}

        if act == "test_wall_light":
            self.wall_light.set_color("#ff8a3d", force=True)
            return {"ok": True}

        if act == "set_token":
            if data.get("clear"):
                d["security"]["api_token"] = ""
                self.log("API Token entfernt", "ok")
                self.store.save()
                return {"ok": True, "token": ""}
            token = secrets.token_urlsafe(18)
            d["security"]["api_token"] = token
            self.store.save()
            self.log("Neuer API Token erzeugt", "ok")
            return {"ok": True, "token": token}

        if act == "restart":
            self.restart_soon()
            return {"ok": True}

        if act == "set_settings":
            values = data.get("values")
            if not isinstance(values, dict):
                return {"ok": False, "error": "Keine Werte"}
            for key, raw in values.items():
                spec = SETTING_SPECS.get(key)
                if not spec:
                    continue
                group, name = key.split(".")
                d[group][name] = coerce_setting(spec, raw, d[group].get(name))
            if not d["smart_features"]["mc_server_host"]:
                d["smart_features"]["mc_enabled"] = False
            self.countdown_label_prefix = d["timer"]["prefix"]
            self.store.save()
            self.last_sig = None
            self.log("Einstellungen gespeichert.", "ok")
            return {"ok": True}

        return {"ok": False, "error": f"Unbekannte Aktion: {act}"}


MAX_BODY = 1024 * 1024


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "LedStudio/" + VERSION

        def _send(self, raw, ctype, code=200, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _send_json(self, obj, code=200, extra=None):
            self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", code, extra)

        def _authorized(self, query):
            token = app.store.data["security"].get("api_token", "")
            if not token:
                return True
            auth = self.headers.get("Authorization", "")
            given = auth[7:] if auth.lower().startswith("bearer ") else (self.headers.get("X-Token") or (query.get("token") or [""])[0])
            if hmac.compare_digest(str(given).encode("utf-8"), token.encode("utf-8")):
                return True
            time.sleep(0.5)
            return False

        def _foreign(self):
            source = self.headers.get("Origin") or self.headers.get("Referer")
            return bool(source) and urlparse(source).netloc.lower() != self.headers.get("Host", "").lower()

        def do_GET(self):
            try:
                self._get()
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                app.log(f"HTTP Fehler: {e}", "err")
                self._send_json({"error": "internal"}, 500)

        def do_POST(self):
            try:
                self._post()
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                app.log(f"HTTP Fehler: {e}", "err")
                self._send_json({"error": "internal"}, 500)

        def _get(self):
            parsed = urlparse(self.path)
            path = unquote(parsed.path).strip("/")
            query = parse_qs(parsed.query)

            if path in ("", "index.html"):
                try:
                    with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                        self._send(f.read(), "text/html; charset=utf-8")
                except OSError:
                    self._send(b"web/index.html fehlt", "text/plain; charset=utf-8", 500)
                return

            if path == "api/health":
                self._send_json({"status": "ok", "version": VERSION, "auth": bool(app.store.data["security"].get("api_token"))})
                return

            if self._foreign():
                self._send_json({"error": "forbidden"}, 403)
                return

            if not self._authorized(query):
                self._send_json({"error": "unauthorized"}, 401)
                return

            if path == "api/state":
                self._send_json(app.snapshot())
                return

            if path == "api/preview":
                self._send(app.preview_bytes, app.preview_mime) if app.preview_bytes else self._send(b"", "image/gif", 204)
                return

            if path == "api/export":
                self._send(json.dumps(app.export_config(), ensure_ascii=False, indent=2).encode("utf-8"), "application/json; charset=utf-8", 200, {"Content-Disposition": 'attachment; filename="led-studio-export.json"'})
                return

            if path == "api/log":
                self._send("".join(tail_log(LOG_FILE)).encode("utf-8"), "text/plain; charset=utf-8")
                return

            cmd, _, arg = path.partition("/")
            cmd = cmd.lower()
            result = None
            if cmd == "color" and arg:
                result = app.handle_action({"action": "set_color", "color": arg if arg.startswith("#") else f"#{arg}"})
            elif cmd == "text" and arg:
                result = app.handle_action({"action": "set_text", "text": arg})
            elif cmd == "preset" and arg:
                idx = app.find_preset(arg)
                result = app.handle_action({"action": "apply_preset", "index": idx}) if idx is not None else {"ok": False, "error": "Preset nicht gefunden"}
            elif cmd == "timer" and arg:
                result = app.handle_action({"action": "start_timer", "minutes": arg})
            elif cmd == "stop":
                result = app.handle_action({"action": "stop_timer"})
            elif cmd == "alert":
                result = app.handle_action({"action": "alert", "text": arg})
            elif cmd == "power" and arg in ("on", "off"):
                result = app.handle_action({"action": "power", "state": arg == "on"})
            elif cmd == "brightness" and arg:
                result = app.handle_action({"action": "set_brightness", "value": arg})
            elif cmd == "live" and arg in ("on", "off", "toggle"):
                result = app.handle_action({"action": "toggle_live"} if arg == "toggle" else {"action": "set_live", "state": arg == "on"})

            if result is None:
                self._send_json({"ok": False, "error": "unknown command"}, 404)
            else:
                self._send_json({"status": "ok" if result.get("ok") else "error", **result})

        def _post(self):
            parsed = urlparse(self.path)
            if self._foreign():
                self._send_json({"error": "forbidden"}, 403)
                return
            if not self._authorized(parse_qs(parsed.query)):
                self._send_json({"error": "unauthorized"}, 401)
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._send_json({"error": "too large"}, 413)
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
            except ValueError:
                payload = {}

            if parsed.path == "/api/action":
                self._send_json(app.handle_action(payload))
            elif parsed.path == "/api/pc_status":
                app.update_remote_pc_status(payload if isinstance(payload, dict) else {})
                self._send_json({"ok": True})
            else:
                self._send_json({"error": "not found"}, 404)

        def log_message(self, _fmt, *_args):
            pass

    return Handler


def run_server():
    os.makedirs(DATA_DIR, exist_ok=True)
    setup_logging()
    app = LedWebServerApp()
    port = int(os.environ.get("LED_PORT") or app.store.data["smart_features"].get("api_port", 8765))
    def stop(_signum, _frame):
        app.log("Server wird beendet")
        app.shutdown()
        os._exit(0)

    signal.signal(signal.SIGTERM, stop)
    srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(app))
    app.log(f"Webserver v{VERSION} aktiv unter http://0.0.0.0:{port}", "ok")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        app.shutdown()


if __name__ == "__main__":
    run_server()
