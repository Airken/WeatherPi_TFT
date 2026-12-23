#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# MIT License
#
# Copyright (c) 2016 LoveBootCaptain (https://github.com/LoveBootCaptain)
# Author: Stephan Ansorge aka LoveBootCaptain
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import time as _time
START_TIME = _time.time()  # for measuring time-to-first-frame

import datetime
import fcntl
import glob
import json
import locale
import logging
import math
import os
import socket
import struct
import subprocess
import sys
import threading
import time

# --- SDL Hints (Must be set before pygame.init) ---
# Allow the click that focuses the window to also be received as an event on macOS
os.environ['SDL_HINT_MOUSE_FOCUS_CLICKTHROUGH'] = '1'
# Video driver logic will be handled later in environment init

import pygame
import pygame.gfxdraw
# 'requests' is imported lazily in the background fetch (saves ~1.5s before the first frame on a Pi Zero)
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from calendar_panel import (CalendarPanel, almanac, blend, draw_mixed, fit_mixed, has_cjk,  # noqa: F401
                            is_dark, lunar_label, mixed_length, season_colors, shift_month)  # noqa: F401 (shift_month: used by panels via app)
from panels.calendar import CalendarView
from panels.day import DayPanel
from panels.detail import DetailPanel
from panels.lcd import LcdPanel
from panels.night import NightPanel
from panels.sky import SkyPanel
from panels.weather import WeatherPanel

try:
    from luma.core.device import linux_framebuffer
except ImportError:
    linux_framebuffer = None

try:
    from rpi_hardware_pwm import HardwarePWM
except ImportError:
    HardwarePWM = None

# --- 1. Constants & Path Setup ---
PATH = os.path.dirname(os.path.abspath(__file__)) + '/'
ICON_PATH = PATH + '/icons/'
FONT_PATH = PATH + '/fonts/'
LOG_PATH = PATH + '/logs/'

# --- 2. Logging Setup ---
logger = logging.getLogger(__package__)
logging.getLogger("PIL").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logger.setLevel(logging.INFO)

if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    ch.setFormatter(formatter)
    logger.addHandler(ch)

# --- 3. Configuration & Theme Loading ---
def cli_option(name, default=None):
    """Value following ``name`` on the command line (e.g. --config FILE), else default."""
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


HEADLESS = '--headless' in sys.argv  # dummy video driver (tests / CI), even when not on a Pi

_config_file = cli_option('--config')
if _config_file:
    config = json.loads(open(_config_file).read())
else:
    try:
        config_data = open(PATH + 'config.json').read()
        config = json.loads(config_data)
    except FileNotFoundError:
        # Fallback to my.config if config.json is missing
        logger.warning("config.json not found, trying my.config")
        config_data = open(PATH + 'my.config').read()
        config = json.loads(config_data)


def detect_env() -> str:
    """'Pi' when running on Raspberry Pi hardware, otherwise 'Sim' (desktop window)."""
    try:
        with open('/proc/device-tree/model') as f:
            if 'Raspberry Pi' in f.read():
                return 'Pi'
    except OSError:
        pass
    return 'Sim'


# ENV is auto-detected; an explicit "ENV" in config is only an override (e.g. "DEV")
if config.get('ENV') in (None, '', 'auto'):
    config['ENV'] = detect_env()

# Global theme references
theme = None
last_theme = None
ICON_CACHE = {}
BBOX_CACHE = {}
BLACK = DARK_GRAY = WHITE = RED = GREEN = BLUE = YELLOW = ORANGE = VIOLET = None
BACKGROUND = MAIN_FONT_COLOR = MUTED_COLOR = INACTIVE_COLOR = None
ACCENT = ACCENT_TEXT = ACCENT_TINT = None
ACCENT_MONTH = None
TEMP_FONT = FONT_TINY = FONT_SMALL = FONT_SMALL_BOLD = FONT_STD = FONT_STD_BOLD = FONT_BIG = FONT_BIG_BOLD = FONT_HUGE_BOLD = DATE_FONT = CLOCK_FONT = None
DATE_SIZE = CLOCK_SIZE = TINY_SIZE = SMALL_SIZE = STD_SIZE = BIG_SIZE = HUGE_SIZE = None


def update_accent(force=False):
    """Recomputes the seasonal accent colours shared by all panels."""
    global ACCENT, ACCENT_TEXT, ACCENT_TINT, ACCENT_MONTH
    month = datetime.date.today().month
    if not force and month == ACCENT_MONTH and ACCENT is not None:
        return
    colors = season_colors(month, BACKGROUND, config.get('CALENDAR', {}).get('PALETTES'))
    ACCENT, ACCENT_TEXT, ACCENT_TINT = colors['accent'], colors['accent_text'], colors['tint']
    ACCENT_MONTH = month


def load_theme(theme_file, force=False):
    global theme, last_theme, BLACK, DARK_GRAY, WHITE, RED, GREEN, BLUE, YELLOW, ORANGE, VIOLET
    global BACKGROUND, MAIN_FONT_COLOR, MUTED_COLOR, INACTIVE_COLOR
    global FONT_TINY, FONT_SMALL, FONT_SMALL_BOLD, FONT_STD, FONT_STD_BOLD, FONT_BIG, FONT_BIG_BOLD, FONT_HUGE_BOLD, DATE_FONT, CLOCK_FONT, TEMP_FONT
    global DATE_SIZE, CLOCK_SIZE, TINY_SIZE, SMALL_SIZE, STD_SIZE, BIG_SIZE, HUGE_SIZE

    if theme_file == last_theme and not force:
        return

    # Clear caches on theme change (colour-filled icons, font-dependent text sizes)
    ICON_CACHE.clear()
    BBOX_CACHE.clear()

    theme_settings = open(PATH + theme_file).read()
    theme = json.loads(theme_settings)
    last_theme = theme_file
    col, fnt = theme["COLOR"], theme["FONT"]

    # --- Colors ---
    BLACK = tuple(col["BLACK"])
    DARK_GRAY = tuple(col["DARK_GRAY"])
    WHITE = tuple(col["WHITE"])
    RED = tuple(col["RED"])
    GREEN = tuple(col["GREEN"])
    BLUE = tuple(col["BLUE"])
    YELLOW = tuple(col["YELLOW"])
    ORANGE = tuple(col["ORANGE"])
    VIOLET = tuple(col["VIOLET"])
    BACKGROUND = tuple(col["BACKGROUND"])
    MAIN_FONT_COLOR = tuple(col["MAIN_FONT"])
    MUTED_COLOR = tuple(col.get("MUTED", blend(MAIN_FONT_COLOR, BACKGROUND, 0.45)))
    INACTIVE_COLOR = tuple(col.get("INACTIVE", DARK_GRAY))
    update_accent(force=True)

    # --- Fonts ---
    DATE_SIZE = int(fnt["DATE_SIZE"] * ZOOM)
    CLOCK_SIZE = int(fnt["CLOCK_SIZE"] * ZOOM)
    CLOCK_SIZE += 8 if not PORTRAIT_MODE else 0
    SMALL_SIZE = int(fnt["SMALL_SIZE"] * ZOOM)
    TINY_SIZE = int(fnt.get("TINY_SIZE", fnt["SMALL_SIZE"] - 3) * ZOOM)
    STD_SIZE = int(fnt["STD_SIZE"] * ZOOM)
    BIG_SIZE = int(fnt["BIG_SIZE"] * ZOOM)
    HUGE_SIZE = int(BIG_SIZE * 2.2) # Reverted to 2.2 for Roboto proportionality
    temp_size = int(fnt["TEMP_SIZE"] * ZOOM) if "TEMP_SIZE" in fnt else HUGE_SIZE

    def font_file(name, fallback):
        """Theme font file, falling back to a bundled Roboto if it doesn't exist."""
        if name and os.path.isfile(FONT_PATH + name):
            return FONT_PATH + name
        logger.warning(f"Font {name} not found, using {fallback}")
        return FONT_PATH + fallback

    def get_font(name_key, font_size, bold=False):
        font_name = fnt["BOLD" if bold else "MEDIUM"]
        if name_key == "MONO": font_name = fnt.get("MONO", fnt["MEDIUM"])
        return ImageFont.truetype(font_file(font_name, "Roboto-Bold.ttf" if bold else "Roboto-Medium.ttf"), font_size)

    FONT_TINY = get_font("MEDIUM", TINY_SIZE)
    FONT_SMALL = get_font("MEDIUM", SMALL_SIZE)
    FONT_SMALL_BOLD = get_font("BOLD", SMALL_SIZE, True)
    FONT_STD = get_font("MEDIUM", STD_SIZE)
    FONT_STD_BOLD = get_font("BOLD", STD_SIZE, True)
    FONT_BIG = get_font("MEDIUM", BIG_SIZE)
    FONT_BIG_BOLD = get_font("BOLD", BIG_SIZE, True)
    FONT_HUGE_BOLD = get_font("BOLD", HUGE_SIZE, True)
    DATE_FONT = get_font("MEDIUM", DATE_SIZE)
    CLOCK_FONT = get_font("MONO", CLOCK_SIZE)
    TEMP_FONT = ImageFont.truetype(font_file(fnt.get("TEMP", fnt["BOLD"]), "Roboto-Bold.ttf"), temp_size)

# Temporary setup for initial sizing (ZOOM, PORTRAIT_MODE depend on config but load_theme needs them)
PORTRAIT_MODE = (int(config["DISPLAY"]["HEIGHT"]) > int(config["DISPLAY"]["WIDTH"]))
ZOOM = 1.0 # Will be refined later, but need a default for initial load
load_theme(config["THEME"])

# --- 4. API & Locale Settings ---
HEADERS = {}
METRIC = config['LOCALE']['METRIC']

# Open-Meteo WMO Code Mapping
# Mapping WMO codes to existing icon codes and descriptions
# https://open-meteo.com/en/docs
WMO_MAPPING = {
    0: ("c01", "Clear sky"),
    1: ("c02", "Mainly clear"),
    2: ("c03", "Partly cloudy"),
    3: ("c04", "Overcast"),
    45: ("a05", "Fog"),
    48: ("a06", "Depositing rime fog"),
    51: ("d01", "Light drizzle"),
    53: ("d02", "Moderate drizzle"),
    55: ("d03", "Dense drizzle"),
    56: ("d01", "Light freezing drizzle"),
    57: ("d03", "Dense freezing drizzle"),
    61: ("r01", "Slight rain"),
    63: ("r02", "Moderate rain"),
    65: ("r03", "Heavy rain"),
    66: ("r04", "Light freezing rain"),
    67: ("r06", "Heavy freezing rain"),
    71: ("s01", "Slight snow fall"),
    73: ("s02", "Moderate snow fall"),
    75: ("s03", "Heavy snow fall"),
    77: ("s06", "Snow grains"),
    80: ("r04", "Slight rain showers"),
    81: ("r05", "Moderate rain showers"),
    82: ("r06", "Violent rain showers"),
    85: ("s04", "Slight snow showers"),
    86: ("s05", "Heavy snow showers"),
    95: ("t01", "Thunderstorm"),
    96: ("t04", "Thunderstorm with slight hail"),
    99: ("t05", "Thunderstorm with heavy hail"),
}

# WMO codes that mean precipitation (drizzle, rain, snow, showers, thunderstorm)
PRECIP_WMO_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}

# OpenWeatherMap Condition Codes Mapping
# https://openweathermap.org/weather-conditions
OWM_MAPPING = {
    "Thunderstorm": ("t01", "Thunderstorm"),
    "Drizzle": ("d01", "Drizzle"),
    "Rain": ("r01", "Rain"),
    "Snow": ("s01", "Snow"),
    "Clear": ("c01", "Clear"),
    "Clouds": ("c03", "Clouds"),
    "Mist": ("a05", "Mist"),
    "Smoke": ("a05", "Smoke"),
    "Haze": ("a05", "Haze"),
    "Dust": ("a05", "Dust"),
    "Fog": ("a05", "Fog"),
    "Sand": ("a05", "Sand"),
    "Ash": ("a05", "Ash"),
    "Squall": ("a05", "Squall"),
    "Tornado": ("a05", "Tornado"),
}

try:
    locale.setlocale(locale.LC_ALL, (config['LOCALE']['ISO'], 'UTF-8'))
except locale.Error:
    logger.warning(f"Locale {config['LOCALE']['ISO']}.UTF-8 not available, using the system default")

def degree_to_cardinal(d):
    dirs = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
    ix = int((d + 11.25) / 22.5)
    return dirs[ix % 16]

def iso_to_timestamp(iso_str):
    # Open-Meteo returns '2023-10-27T07:44'
    try:
        dt = datetime.datetime.fromisoformat(iso_str)
        return int(dt.timestamp())
    except Exception:
        return 0

# --- 5. Global State Trackers ---
class State:
    """Encapsulates the global application state to reduce global scope soup."""
    THREADS = []
    JSON_DATA = {}
    DEVICE = None
    PWM = None
    PANELS = []              # swipe rotation (panels/*.py), set at module end
    NIGHT_PANEL = None
    CURRENT_PANEL = 0        # index into PANELS
    MAX_PANELS = 3
    PANEL_WEATHER, PANEL_LCD, PANEL_CALENDAR = 0, 1, 2

    # Night mode
    NIGHT_ACTIVE = False
    NIGHT_WAKE_UNTIL = 0     # pygame ticks until which a touch keeps the normal UI awake
    SWIPE_THRESHOLD = 30   # px; resistive touch often reports shorter strokes than drawn
    SWITCHING_INPUT = False
    HOVERED_BUTTON = None
    LAST_INPUT_INDEX = None

    # Rendering State
    WEATHER_DIRTY = True
    LAST_TIME_STR = ""
    LAST_DATE_STR = ""
    LAST_TIME_THEME = None
    LAST_STATUS_STATE = (None, None, None)
    FINAL_IMG = None
    COMPOSITION_SURF = None
    WEATHER_SURF = None
    WEATHER_SURF_PANEL = None  # Panel object the current WEATHER_SURF was rendered for
    REDRAW_REQUESTED = False   # set by background threads, handled by the main loop
    SWITCH_REQUESTED = None    # panel index requested by a background thread
    DYNAMIC_SURF = None
    TIME_SURF = None

    # Status Flags
    CONNECTION_ERROR = True
    REFRESH_ERROR = True
    PATH_ERROR = True

    # Timing / Expiries
    CONNECTION_EXPIRY = None
    READING_EXPIRY = None
    UPDATING_EXPIRY = None

    # Weather State
    WEATHER_ICON = 'unknown'

    # Calendar State
    CALENDAR = None          # calendar_panel.CalendarPanel renderer (also used for holiday hints)

    # Sub-page overlay (e.g. 7-day detail on top of the weather panel)
    DETAIL_PANEL = None
    DAY_PANEL = None
    OVERLAY = None
    OVERLAY_OPENED = 0

    # Panel visibility
    HDMI_CONNECTED = None    # last hdmi_connected() result (None = unknown)
    LAST_VISIBLE = None      # tuple of visible panel indices
    LAST_VISIBILITY_POLL = 0

    # Data freshness / backlight
    DATA_FILE_MTIME = None   # mtime of latest_weather.json (fallback if JSON has no fetched_ts)
    LAST_DUTY = None         # last backlight duty applied

    # Startup
    STARTUP_ON_CALENDAR = False  # showing the calendar until the first fetch arrives
    USER_INTERACTED = False
    FIRST_FRAME_LOGGED = False

# Moon Caching
LAST_MOON_AGE = -1.0
LAST_MOON_IMG = None
LAST_MOON_THEME = None

# --- Monitor Control (Ported from ddc_panel) ---
MONITOR_INPUTS = [
    {'name': 'HDMI', 'value': 0x11},
    {'name': 'DP', 'value': 0x0F},
    {'name': 'USB-C', 'value': 0x1B},
]

def get_physical_monitor_input_value():
    """Queries the monitor for its current physical input value."""
    try:
        result = subprocess.run(['ddcutil', 'getvcp', '60', '-t'], capture_output=True, text=True, check=False)
        if result.returncode == 0:
            val_str = result.stdout.split()[-1]
            return int(val_str[1:], 16) if val_str.startswith('x') else int(val_str)
    except Exception as e:
        logger.warning(f"Could not query physical monitor input: {e}")
    return None

def switch_monitor_input(index: int) -> None:
    """Switches the monitor's input using ddcutil."""
    if index < 0 or index >= len(MONITOR_INPUTS):
        return

    input_info = MONITOR_INPUTS[index]

    # 1. Check physical state first to see if we really need to switch
    val = get_physical_monitor_input_value()
    if val == input_info['value']:
        logger.info(f"Monitor is physically already on {input_info['name']}. Updating state and skipping.")
        State.LAST_INPUT_INDEX = index
        return

    # 2. Proceed with switch if needed
    State.SWITCHING_INPUT = True
    Update.create_surface() # Show "Switching..." UI

    logger.info(f"Switching monitor input to {input_info['name']} (Value: {input_info['value']})")

    try:
        # 1. Ensure display is powered on (VCP d6, value 1)
        subprocess.run(['ddcutil', 'setvcp', 'd6', '1'], check=False, capture_output=True)
        # 2. Switch input (VCP 60, value from mapping)
        subprocess.run(['ddcutil', 'setvcp', '60', str(input_info['value'])], check=False, capture_output=True)
        State.LAST_INPUT_INDEX = index
    except Exception as e:
        logger.error(f"Failed to switch monitor input: {e}")
    finally:
        State.SWITCHING_INPUT = False
        # Clear any input events that happened during the blocking subprocess call
        pygame.event.clear()
        Update.create_surface() # Restore normal UI
def extract_ip():
    st = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        st.connect(('10.255.255.255', 1))
        IP = st.getsockname()[0]
    except Exception:
        IP = '127.0.0.1'
    finally:
        st.close()
    return IP

class RawInputHandler(threading.Thread):
    """Manually reads raw input events from /dev/input devices when pygame's drivers fail."""
    def __init__(self, device_path):
        super().__init__(daemon=True)
        self.device_path = device_path
        # Linux input_event struct format: 2 longs (time), 2 shorts (type, code), 1 int (value)
        # On 64-bit Linux, long is 8 bytes. On 32-bit, it is 4 bytes.
        # We detect based on system bitness.
        long_size = struct.calcsize('L')
        self.struct_format = 'LLHHi' if long_size == 4 else 'QQHHi'
        self.event_size = struct.calcsize(self.struct_format)
        self.abs_x = 0
        self.abs_y = 0
        self.is_down = False
        self.pending_down = False   # press seen, waiting for its first coordinates

    def run(self):
        if not self.device_path or not os.path.exists(self.device_path):
            return

        logger.info(f"Starting raw input listener on {self.device_path} (Format: {self.struct_format})")
        try:
            with open(self.device_path, 'rb') as f:
                while True:
                    data = f.read(self.event_size)
                    if not data:
                        break

                    _, _, ev_type, code, value = struct.unpack(self.struct_format, data)

                    # Track Absolute Coordinates (Type 3 = EV_ABS)
                    if ev_type == 3:
                        if code == 0: # ABS_X
                            self.abs_x = value
                        elif code == 1: # ABS_Y
                            self.abs_y = value

                    # EV_KEY (1): BTN_LEFT (272) or BTN_TOUCH (330)
                    elif ev_type == 1 and code in [272, 330]:
                        if value == 1:
                            # The touch controller reports the press *before* the new
                            # coordinates; posting now would use the previous touch's last
                            # position. Wait for the end of this report (EV_SYN).
                            self.is_down, self.pending_down = True, True
                        elif value == 0:
                            self.is_down = False
                            if self.pending_down:   # press + release in one report
                                self.pending_down = False
                                pos = self.scale_coords(self.abs_x, self.abs_y)
                                pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {'pos': pos, 'button': 1}))
                            pos = self.scale_coords(self.abs_x, self.abs_y)
                            pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, {'pos': pos, 'button': 1}))

                    # EV_SYN (0): a complete report - coordinates are now current
                    elif ev_type == 0 and code == 0 and self.is_down:
                        pos = self.scale_coords(self.abs_x, self.abs_y)
                        if self.pending_down:
                            self.pending_down = False
                            pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {'pos': pos, 'button': 1}))
                        else:
                            pygame.event.post(pygame.event.Event(pygame.MOUSEMOTION, {'pos': pos, 'buttons': (1, 0, 0)}))
        except Exception as e:
            logger.error(f"Raw input listener crashed: {e}")

    def scale_coords(self, x, y):
        return scale_touch(x, y)


BOOT_CONFIGS = ('/boot/firmware/config.txt', '/boot/config.txt')

# Touch orientation per display overlay rotation. 180 is verified on the PiTFT 3.5";
# the others follow the overlay's convention - confirm with scripts/touch_calibrate.py.
TOUCH_BY_ROTATION = {
    0:   {'SWAP_XY': False, 'INVERT_X': False, 'INVERT_Y': False},
    90:  {'SWAP_XY': True,  'INVERT_X': False, 'INVERT_Y': True},
    180: {'SWAP_XY': False, 'INVERT_X': True,  'INVERT_Y': True},
    270: {'SWAP_XY': True,  'INVERT_X': True,  'INVERT_Y': False},
}


def display_rotation(paths=BOOT_CONFIGS):
    """
    'rotate=N' of the active display overlay in the boot config (e.g.
    'dtoverlay=pitft35-resistive,rotate=180' -> 180), or None if not found.
    """
    for path in paths:
        try:
            with open(path) as f:
                lines = f.readlines()
        except OSError:
            continue
        rotation = None
        for line in lines:
            line = line.split('#', 1)[0].strip()
            if line.startswith('dtoverlay=') and 'rotate=' in line:
                for part in line.split(',')[1:]:
                    key, _, value = part.partition('=')
                    if key.strip() == 'rotate' and value.strip().isdigit():
                        rotation = int(value) % 360       # the last matching overlay wins
        if rotation is not None:
            return rotation
    return None


def touch_settings():
    """
    Effective touch mapping: defaults from the display rotation in the boot config
    (falls back to 180, the verified PiTFT setup), overridden by config TOUCH keys.
    Cached after the first call.
    """
    global _TOUCH_SETTINGS
    if _TOUCH_SETTINGS is None:
        rotation = display_rotation()
        base = dict(TOUCH_BY_ROTATION.get(rotation, TOUCH_BY_ROTATION[180]))
        base.update(config.get('TOUCH', {}))
        logger.info(f"Touch mapping (display rotate={rotation}): {base}")
        _TOUCH_SETTINGS = base
    return _TOUCH_SETTINGS


_TOUCH_SETTINGS = None


def scale_touch(x, y):
    """
    Maps raw touch coordinates (stmpe610/ads7846: 0-4095) to screen pixels using
    touch_settings(): X_MIN/X_MAX/Y_MIN/Y_MAX raw range (default 0/4095), SWAP_XY,
    INVERT_X, INVERT_Y.
    """
    t = touch_settings()
    if t.get('SWAP_XY', False):
        x, y = y, x
    x_min, x_max = t.get('X_MIN', 0), t.get('X_MAX', 4095)
    y_min, y_max = t.get('Y_MIN', 0), t.get('Y_MAX', 4095)
    fx = min(1.0, max(0.0, (x - x_min) / max(1, x_max - x_min)))
    fy = min(1.0, max(0.0, (y - y_min) / max(1, y_max - y_min)))
    if t.get('INVERT_X', True):
        fx = 1.0 - fx
    if t.get('INVERT_Y', True):
        fy = 1.0 - fy
    return (int(fx * SURFACE_WIDTH) + FIT_SCREEN[0], int(fy * SURFACE_HEIGHT) + FIT_SCREEN[1])

# --- 6. Environment Specific Setup ---
try:
    if config['ENV'] == 'DEV':
        HEADERS = {'X-Api-Key': f'{config["MOCKSERVER_API_KEY"]}'}

    elif config['ENV'] == 'Pi':
        LOG_PATH = '/mnt/ramdisk/'

        # Initialize luma.core linux_framebuffer device
        fb_device = config['DISPLAY']['FRAMEBUFFER'] or "/dev/fb1"
        if linux_framebuffer:
            State.DEVICE = linux_framebuffer(fb_device)
            logger.info(f"Initialized luma.core linux_framebuffer on {fb_device}")

        # Disable cursor blinking on the console
        try:
            os.system('setterm -cursor off > /dev/tty1')
            if os.path.exists('/sys/class/graphics/fbcon/cursor_blink'):
                os.system('echo 0 | sudo tee /sys/class/graphics/fbcon/cursor_blink > /dev/null')
        except Exception as e:
            logger.warning(f"Could not disable cursor: {e}")

    logger.info(f"STARTING IN {config['ENV']} MODE")

except Exception as e:
    logger.warning(f"Environment setup partial failure: {e}")

# --- 7. PWM Brightness Control Setup ---
PWM_PIN = config['DISPLAY']['PWM']
PWM_CLOCK = config['DISPLAY']['PWM_CLOCK']
PWM_DIMMED_DUTY = config['DISPLAY']['PWM_DIMMED_DUTY']
PWM_DEFAULT_DUTY = config['DISPLAY']['PWM_DEFAULT_DUTY']

def gpio_to_channel(num):
    chann = {12: 0, 18: 0, 13: 1, 19: 1}
    return chann.get(num, -1)

if PWM_PIN and HardwarePWM:
    chann = gpio_to_channel(PWM_PIN)
    backlight_path = "/sys/class/backlight/soc:backlight/brightness"

    if chann == -1:
        logger.warning(f'PIN {PWM_PIN} does not support PWM feature')
        PWM_PIN = False
    elif not os.path.exists(backlight_path):
        logger.info(f'Backlight control file not found at {backlight_path}. Skipping PWM.')
        PWM_PIN = False
    else:
        logger.info(f'Setting PWM for brightness control on PIN {PWM_PIN}')
        os.system(f"echo 0 | sudo tee {backlight_path}")
        State.PWM = HardwarePWM(pwm_channel=chann, hz=int(PWM_CLOCK))
        State.PWM.start(100)
else:
    if PWM_PIN and not HardwarePWM:
        logger.warning('PWM requested but HardwarePWM library not found')
    PWM_PIN = False
    logger.info('No PWM for brightness control configured')

# --- 8. Display & Rendering Constants ---
DISPLAY_WIDTH = int(config["DISPLAY"]["WIDTH"])
DISPLAY_HEIGHT = int(config["DISPLAY"]["HEIGHT"])

if State.DEVICE:
    DISPLAY_WIDTH = State.DEVICE.width
    DISPLAY_HEIGHT = State.DEVICE.height
    logger.info(f"Overriding DISPLAY_WIDTH/HEIGHT from luma device: {DISPLAY_WIDTH}x{DISPLAY_HEIGHT}")

SURFACE_WIDTH = int(config["DISPLAY"]["WIDTH"])
SURFACE_HEIGHT = int(config["DISPLAY"]["HEIGHT"])
USE_NATIVE = State.DEVICE is not None

# --- 9. Input Device Discovery ---
INPUT_DEVICE = None
if config['ENV'] == 'Pi':
    if os.path.exists('/dev/input/touchscreen'):
        INPUT_DEVICE = '/dev/input/touchscreen'
        logger.info(f"Input device identified via symlink: {INPUT_DEVICE}")
    else:
        # Check if stmpe_ts module is loaded
        try:
            with open('/proc/modules', 'r') as f:
                if 'stmpe_ts' in f.read():
                    logger.info("stmpe_ts kernel module detected")
                    # If stmpe_ts is loaded but no symlink, try to find it in /dev/input
                    if os.path.exists('/dev/input'):
                        for dev in sorted(os.listdir('/dev/input')):
                            if dev.startswith('event'):
                                INPUT_DEVICE = f"/dev/input/{dev}"
                                logger.info(f"Input device identified (stmpe_ts fallback): {INPUT_DEVICE}")
                                break
        except Exception as e:
            logger.warning(f"Could not check /proc/modules: {e}")

    # Final fallback to first event device if still None and /dev/input exists
    if not INPUT_DEVICE and os.path.exists('/dev/input'):
        for dev in sorted(os.listdir('/dev/input')):
            if dev.startswith('event'):
                INPUT_DEVICE = f"/dev/input/{dev}"
                logger.info(f"Input device identified (fallback): {INPUT_DEVICE}")
                break

# --- 10. Pygame & SDL Initialization ---
if config['ENV'] == 'Pi':
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    if config['DISPLAY'].get('FRAMEBUFFER'):
        os.environ["SDL_FBDEV"] = config['DISPLAY']['FRAMEBUFFER']
elif HEADLESS:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
else:
    if "SDL_VIDEODRIVER" in os.environ:
        del os.environ["SDL_VIDEODRIVER"]

pygame.display.init()
pygame.mixer.quit()
pygame.font.init()

if USE_NATIVE:
    SURFACE_WIDTH, SURFACE_HEIGHT = DISPLAY_WIDTH, DISPLAY_HEIGHT

SCALE = float(DISPLAY_WIDTH / SURFACE_WIDTH)
ZOOM = 1.0
FPS = config['DISPLAY']['FPS']
SHOW_FPS = config['DISPLAY']['SHOW_FPS']
AA = config['DISPLAY']['AA']
ANIMATION = config['DISPLAY']['ANIMATION']
GRID_SIZE = config['DISPLAY']['GRID_SIZE']

# Screen Scaling Logic
if not USE_NATIVE:
    if DISPLAY_WIDTH / DISPLAY_HEIGHT == 1: # Square
        square_width = int(DISPLAY_WIDTH / (4/3))
        SCALE = float(square_width / SURFACE_WIDTH)
    elif DISPLAY_WIDTH > DISPLAY_HEIGHT: # Landscape
        SCALE = float(DISPLAY_HEIGHT / SURFACE_HEIGHT)

    if SCALE != 1:
        ZOOM = SCALE
        if DISPLAY_HEIGHT < SURFACE_HEIGHT:
            SURFACE_HEIGHT = DISPLAY_HEIGHT
            SURFACE_WIDTH = int(SURFACE_HEIGHT / (4/3))
            ZOOM = round(ZOOM, 2) if DISPLAY_WIDTH == DISPLAY_HEIGHT else round(ZOOM, 1)
        else:
            SURFACE_WIDTH, SURFACE_HEIGHT = int(240 * ZOOM), int(320 * ZOOM)

FIT_SCREEN = (int((DISPLAY_WIDTH - SURFACE_WIDTH) / 2), int((DISPLAY_HEIGHT - SURFACE_HEIGHT) / 2))
PORTRAIT_MODE = (SURFACE_HEIGHT > SURFACE_WIDTH)

# --- 11. Final Display & Theme setup ---
pygame.mouse.set_visible(config['DISPLAY']['MOUSE'])
pygame.display.set_caption('WeatherPiTFT')

if config['ENV'] == 'Pi':
    pygame.display.set_mode((1, 1))
else:
    pygame.display.set_mode((DISPLAY_WIDTH, DISPLAY_HEIGHT))
    pygame.display.flip()

BACKGROUND = tuple(theme["COLOR"]["BACKGROUND"])
MAIN_FONT_COLOR = tuple(theme["COLOR"]["MAIN_FONT"])

# Buffers
State.DISPLAY_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
State.COMPOSITION_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
State.DYNAMIC_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
State.TIME_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
State.WEATHER_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)

clock = pygame.time.Clock()

# Refine theme with correct ZOOM
load_theme(config["THEME"], force=True)


def quit_all():
    if State.DEVICE:
        try:
            State.DEVICE.hide()
            State.DEVICE.clear()
        except Exception:
            pass

    if config['ENV'] == 'Pi':
        try:
            os.system('setterm -cursor on > /dev/tty1')
            if os.path.exists('/sys/class/graphics/fbcon/cursor_blink'):
                os.system('echo 1 | sudo tee /sys/class/graphics/fbcon/cursor_blink > /dev/null')
        except Exception:
            pass

    if State.PWM:
        State.PWM.stop()
        backlight_path = "/sys/class/backlight/soc:backlight/brightness"
        if os.path.exists(backlight_path):
            os.system(f"echo 1 | sudo tee {backlight_path}")

    pygame.display.quit()
    pygame.quit()

    for thread in State.THREADS:
        logger.info(f'Thread killed {thread}')
        thread.cancel()
        thread.join()

    sys.exit()


class LazyIcons(dict):
    """
    Icon registry that loads (and RGBA-converts) a PNG only on first use.

    icons/ holds 256px icons (plenty for the 320x480 layout, ~0.25 MB each in memory);
    icons/hires/ holds the 1000x1000 originals. The hires set is only used when the
    largest on-screen icon (HERO_ICON_SIZE * ZOOM) needs more than 256px, i.e. on much
    larger displays; hires images are then scaled down to what is needed.
    """
    MAX_SIZE = 256

    def __init__(self, image_path, needed_px=None):
        super().__init__()
        needed = needed_px or int(max(HERO_ICON_SIZE, FORECAST_ICON_SIZE) * ZOOM)
        hires = os.path.join(image_path, 'hires') + '/'
        self.use_hires = needed > self.MAX_SIZE and os.path.isdir(hires)
        self._path = hires if self.use_hires else image_path
        self._limit = max(self.MAX_SIZE, needed) if self.use_hires else self.MAX_SIZE
        self._files = {f.split('.')[0]: f for f in os.listdir(self._path)
                       if f.lower().endswith('.png') and f.split('.')[0]}
        self._lock = threading.Lock()
        if self.use_hires:
            logger.info(f"Using hires icons (largest icon {needed}px)")

    def __missing__(self, key):
        filename = self._files.get(key)
        if filename is None:
            raise KeyError(key)
        with self._lock:
            if not dict.__contains__(self, key):
                with Image.open(self._path + filename) as src:
                    im = src.convert("RGBA")
                if max(im.size) > self._limit:
                    im.thumbnail((self._limit, self._limit), Image.LANCZOS)
                dict.__setitem__(self, key, im)
        return dict.__getitem__(self, key)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key):
        return key in self._files


def image_factory(image_path):
    result = {}
    for img in os.listdir(image_path):
        image_id = img.split('.')[0]
        if image_id == "":
            pass
        else:
            # Pre-convert to RGBA to avoid runtime conversions
            result[image_id] = Image.open(image_path + img).convert("RGBA")
    return result


class DrawString:
    def __init__(self, draw, string: str, font, color, y: int):
        """
        :param draw: PIL.ImageDraw object
        :param string: the input string
        :param font: the PIL.ImageFont object
        :param color: a rgb color tuple
        :param y: the y position where you want to render the text
        """
        self.string = string
        self.font = font
        self.color = color
        self.y = int(y * ZOOM)
        self.draw = draw

        # In PIL, we use getbbox or getlength to get text size
        cache_key = (id(font), self.string)
        if cache_key in BBOX_CACHE:
            self.size = BBOX_CACHE[cache_key]
        else:
            bbox = self.font.getbbox(self.string)
            self.size = (bbox[2] - bbox[0], bbox[3] - bbox[1])
            BBOX_CACHE[cache_key] = self.size

    def left(self, offset=0):
        """
        :param offset: define some offset pixel to move strings a little bit more left (default=0)
        """

        x = int(10 * ZOOM + (offset * ZOOM))

        return self.draw_string(x)

    def right(self, offset=0):
        """
        :param offset: define some offset pixel to move strings a little bit more right (default=0)
        """

        x = int((SURFACE_WIDTH - self.size[0] - (10 * ZOOM)) - (offset * ZOOM))

        return self.draw_string(x)

    def center(self, parts, part, offset=0):
        """
        :param parts: define in how many parts you want to split your display
        :param part: the part in which you want to render text (first part is 0, second is 1, etc.)
        :param offset: define some offset pixel to move strings a little bit (default=0)
        """

        x = int(((((SURFACE_WIDTH / parts) / 2) + ((SURFACE_WIDTH / parts) * part)) -
                 (self.size[0] / 2)) + (offset * ZOOM))

        return self.draw_string(x)

    def draw_string(self, x):
        """
        takes x and y from the functions above and render the fonts
        """

        self.draw.text((int(x), self.y), self.string, font=self.font, fill=self.color)

        return self.size


class DrawImage:
    def __init__(self, img, image=Image, y=None, size=None, fillcolor=None, angle=None):
        """
        :param image: image from the image_factory()
        :param y: the y-position of the image you want to render
        """
        self.img = img
        if y:
            self.y = int(y * ZOOM)

        # Use caching to avoid expensive resize/fill operations
        cache_key = (id(image), size, fillcolor, angle)
        if cache_key in ICON_CACHE:
            self.image = ICON_CACHE[cache_key]
            self.img_size = self.image.size
            return

        self.image = image.copy() # Copy to avoid modifying the original factory image
        self.img_size = self.image.size
        self.size = int(size * ZOOM) if size else None
        self.angle = angle

        if angle:
            self.image = self.image.rotate(self.angle, resample=Image.BICUBIC)

        if size:
            width, height = self.image.size
            if width >= height:
                width, height = (self.size, int(self.size / width * height))
            else:
                width, height = (int(self.size / width * height), self.size)

            new_image = self.image.resize((width, height), Image.LANCZOS if AA else Image.BILINEAR)
            self.image = new_image
            self.img_size = new_image.size

        self.fillcolor = fillcolor
        if self.fillcolor:
            self.image = self.fill(self.image, self.fillcolor)

        ICON_CACHE[cache_key] = self.image

    @staticmethod
    def fill(image: Image.Image, fillcolor: tuple) -> Image.Image:
        """converts the color on an mono colored icon using PIL"""
        if image.mode != 'RGBA':
            image = image.convert('RGBA')

        # Use image.load() for faster and modern pixel access (avoids getdata deprecation)
        pixels = image.load()
        width, height = image.size
        r, g, b = fillcolor

        for y in range(height):
            for x in range(width):
                item = pixels[x, y]
                if item[3] > 5:
                    pixels[x, y] = (r, g, b, item[3])
        return image

    def left(self, offset=0):
        """
        :param offset: define some offset pixel to move image a little bit more left(default=0)
        """

        x = int(10 * ZOOM + (offset * ZOOM))

        self.draw_image(x)

    def right(self, offset=0):
        """
        :param offset: define some offset pixel to move image a little bit more right (default=0)
        """

        x = int((SURFACE_WIDTH - self.img_size[0] - 10 * ZOOM) - (offset * ZOOM))

        self.draw_image(x)

    def center(self, parts, part, offset=0):
        """
        :param parts: define in how many parts you want to split your display
        :param part: the part in which you want to render text (first part is 0, second is 1, etc.)
        :param offset: define some offset pixel to move strings a little bit (default=0)
        """

        x = int(((((SURFACE_WIDTH / parts) / 2) + ((SURFACE_WIDTH / parts) * part)) -
                 (self.img_size[0] / 2)) + (offset * ZOOM))

        return self.draw_image(x)

    def draw_middle_position_icon(self):
        position_x = int((SURFACE_WIDTH - ((SURFACE_WIDTH / 3) / 2) - (self.img_size[0] / 2)))

        position_y = int((self.y - (self.img_size[1] / 2)))

        self.draw_image(draw_x=position_x, draw_y=position_y)

    def draw_position(self, pos: tuple):
        x, y = pos
        if y == 0:
            y += 1
        self.draw_image(draw_x=int(x * ZOOM), draw_y=int(y * ZOOM))

    def draw_absolut_position(self, pos: tuple):
        x, y = pos
        if y == 0:
            y += 1
        self.draw_image(draw_x=int(x), draw_y=int(y))

    def draw_image(self, draw_x, draw_y=None):
        """
        takes x from the functions above and the y from the class to render the image
        """

        if draw_y is None:
            draw_y = self.y

        # Use PIL's paste with alpha mask for correct blending
        if self.image.mode == 'RGBA':
            self.img.paste(self.image, (int(draw_x), int(draw_y)), self.image)
        else:
            self.img.paste(self.image, (int(draw_x), int(draw_y)))


# --- 8. Layout Constants (Modern Dashboard, 320x480 reference) ---
MARGIN = 8
TITLE_Y = 16          # city name (center line)
CLOCK_Y = 64          # clock (center line)
DATE_Y = 112          # date (center line)
HOLIDAY_Y = 133       # upcoming holiday hint (center line)
HERO_Y = 146          # top of the hero icon
STATS_Y = 256         # first stats row (center line)
STATS_ROW_H = 26
HOURLY_HOURS = 12

# Where to show the city:
#   "normal" own line (full size)        "small" own tiny line (header moves up 10px)
#   "hero"   under the weather description   "date" appended to the date line
#   "hero_above" / "hero_below"  replaces the description, above / below the temperature
#   "hide"   not shown        (all but normal/small move the header up 18px)
CITY_MODE = str(config.get('LAYOUT', {}).get('CITY', 'hero_below')).lower()
_HEADER_SHIFT = {'normal': 0, 'small': -10, 'hide': -18, 'hero': -18, 'date': -18,
                 'hero_above': -18, 'hero_below': -18}.get(CITY_MODE, 0)
if CITY_MODE == 'small':
    TITLE_Y = 9
CLOCK_Y += _HEADER_SHIFT
DATE_Y += _HEADER_SHIFT
HOLIDAY_Y += _HEADER_SHIFT
HERO_Y += _HEADER_SHIFT

# Everything below the hero is stacked with fixed gaps so the blocks stay together
# (reference px): hero -> stats -> 12h chart -> forecast, and the forecast must end
# above the footer. If space runs short (e.g. CITY "normal"), the chart shrinks.
FORECAST_ICON_SIZE = 46
FORECAST_BLOCK_H = 22 + FORECAST_ICON_SIZE + 20   # day label + icon + min|max
FORECAST_END_MAX = 452                            # footer text starts below this
STATS_Y = HERO_Y + 107                            # first stats row (center line), ~14px under the hero text
HOURLY_Y = STATS_Y + STATS_ROW_H + 18             # top of the chart area (temp labels sit at the top)

# The header (clock, date, holiday hint), hero and stats grid move down a little while
# the chart keeps its position: less empty space between the stats grid and the chart.
TOP_SHIFT = 10
CLOCK_Y += TOP_SHIFT // 2
DATE_Y += TOP_SHIFT
HOLIDAY_Y += TOP_SHIFT
HERO_Y += TOP_SHIFT
STATS_Y += TOP_SHIFT
HOURLY_H_MAX = 72                                 # incl. the hour labels at the bottom
FORECAST_Y = min(HOURLY_Y + HOURLY_H_MAX + 10, FORECAST_END_MAX - FORECAST_BLOCK_H)
HOURLY_H = FORECAST_Y - 10 - HOURLY_Y

# Bottom of the weather page: "days" (4-day forecast), "tomorrow" (one compact row) or
# "none" (the 12h chart takes the space; the 7-day detail page has the full forecast)
FORECAST_STYLE = str(config.get('LAYOUT', {}).get('FORECAST', 'tomorrow')).lower()
TOMORROW_Y = FORECAST_END_MAX - 16                # center line of the "tomorrow" row
if FORECAST_STYLE == 'tomorrow':
    HOURLY_H = TOMORROW_Y - 26 - HOURLY_Y
elif FORECAST_STYLE == 'none':
    HOURLY_H = FORECAST_END_MAX - 4 - HOURLY_Y
FORECAST_DAYS = 4
STATUS_AXIS_Y = 460
SUBHEADER_Y = 95      # landscape fallback
HEADER_Y = 25         # LCD panel title

# Component Sizes
HERO_ICON_SIZE = 86
STATS_ICON_SIZE = 16
MOONICON_SIZE = 14

def z(v):
    """Scales a 320x480 reference coordinate to the surface (ZOOM)."""
    return int(round(v * ZOOM))


SHADOW_CACHE = {}


def paste_icon(img, name, x, y, size, fill=None, angle=None, shadow=False):
    """
    Pastes icon ``name`` (scaled to ``size`` reference px) with its top-left at pixel (x, y).
    ``shadow`` adds a soft drop shadow on light themes so white cloud icons stay visible.
    """
    source = images.get(name, images['unknown'])
    icon = DrawImage(img, source, size=size, fillcolor=fill, angle=angle)
    if shadow and not is_dark(BACKGROUND):
        key = (name, size, BACKGROUND)
        if key not in SHADOW_CACHE:
            pad = z(6)
            alpha = icon.image.getchannel("A").point(lambda a: int(a * 0.35))
            sh = Image.new("RGBA", (icon.image.width + 2 * pad, icon.image.height + 2 * pad), (0, 0, 0, 0))
            sh.paste(Image.new("RGBA", icon.image.size, (60, 64, 67, 255)), (pad, pad), alpha)
            SHADOW_CACHE[key] = (sh.filter(ImageFilter.GaussianBlur(z(3))), pad)
        sh, pad = SHADOW_CACHE[key]
        img.paste(sh, (int(x) - pad + z(1), int(y) - pad + z(2)), sh)
    icon.draw_absolut_position((int(x), int(y)))


def aqi_color(aqi):
    """US AQI category colours (good, moderate, USG, unhealthy, very unhealthy, hazardous)."""
    for limit, color in ((50, (52, 168, 83)), (100, (240, 180, 0)), (150, (245, 124, 0)),
                         (200, (217, 48, 37)), (300, (142, 36, 170))):
        if aqi <= limit:
            return color
    return (126, 0, 35)


def uv_color(uv):
    """WHO UV index colours (low, moderate, high, very high, extreme)."""
    for limit, color in ((2, (52, 168, 83)), (5, (240, 180, 0)), (7, (245, 124, 0)), (10, (217, 48, 37))):
        if uv < limit + 1:
            return color
    return (142, 36, 170)


CARDINALS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']


def wind_arrow_angle(cardinal):
    """PIL rotation for the (upward) arrow icon so it points where the wind blows to."""
    try:
        heading_to = (CARDINALS.index(cardinal) * 22.5 + 180) % 360
    except ValueError:
        return None
    return -heading_to or None

# A press longer than this is not a tap. Resistive touch needs a firm press, and the
# ~5 FPS loop rounds durations up to 200ms steps, so 500ms dropped real taps.
TAP_MAX_MS = 1000
# A slow press that drifts is not a swipe: real swipes take < 0.5s on this panel, while a
# long press on the resistive touch can creep 30-40px.
SLOW_DRIFT_PX = 60


def classify_gesture(dx: int, dy: int, duration: int) -> str:
    """
    "swipe_h" / "swipe_v" / "tap" / "ignore" for a touch that moved (dx, dy) in duration ms.
    Anything shorter than a swipe is a tap (resistive taps drift up to ~25px).
    """
    dist = max(abs(dx), abs(dy))
    if duration > TAP_MAX_MS and dist < SLOW_DRIFT_PX:
        return "ignore"                                   # long press / slow drift
    if abs(dx) > State.SWIPE_THRESHOLD and abs(dx) > abs(dy):
        return "swipe_h"
    if abs(dy) > State.SWIPE_THRESHOLD and abs(dy) >= abs(dx):
        return "swipe_v"
    return "tap" if dist <= State.SWIPE_THRESHOLD else "ignore"


# Reuse the last air-quality reading when a fetch fails (instead of "--")
AIR_KEEP_SECONDS = 2 * 3600

# Calendar panel occupies the surface above the footer/status bar
CALENDAR_HEIGHT = STATUS_AXIS_Y - 10
State.CALENDAR = CalendarPanel(SURFACE_WIDTH, CALENDAR_HEIGHT, FONT_PATH,
                               config.get('CALENDAR', {}), zoom=ZOOM)

class Update(object):

    @staticmethod
    def fetch_hybrid_data() -> dict:
        """
        Fetches data from OWM and Open-Meteo and returns fused results.

        Returns:
            dict: The fused weather data in the internal application format.
        """
        import requests  # lazy: only needed in the background fetch thread

        # 1. Fetch Current Weather from OpenWeatherMap (Nowcasting)
        owm_key = config.get('OPENWEATHERMAP_API_KEY')
        owm_data = None
        if owm_key and owm_key != "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx":
            owm_url = "https://api.openweathermap.org/data/2.5/weather"
            owm_params = {
                "lat": config['LATITUDE'], "lon": config['LONGITUDE'],
                "appid": owm_key, "units": "metric" if METRIC else "imperial"
            }
            logger.info(f'fetching current weather from OWM: {owm_url}')
            try:
                owm_res = requests.get(owm_url, params=owm_params, timeout=10)
                if owm_res.status_code == 200:
                    owm_data = owm_res.json()
                else:
                    logger.warning(f"OWM Fetch Failed ({owm_res.status_code}): {owm_res.text}")
            except Exception as e:
                logger.warning(f"OWM Request Error: {e}")

        # 2. Fetch Forecast from Open-Meteo (High-Accuracy Forecast)
        om_url = "https://api.open-meteo.com/v1/forecast"
        om_params = {
            "latitude": config['LATITUDE'], "longitude": config['LONGITUDE'],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,wind_direction_10m,precipitation",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max,precipitation_sum,snowfall_sum,uv_index_max",
            "hourly": "temperature_2m,precipitation_probability",
            "forecast_hours": 36,
            "timezone": "auto", "models": config.get('OPEN_METEO_MODELS', 'best_match'),
            "wind_speed_unit": "kmh" if METRIC else "mph", "precipitation_unit": "mm",
            "temperature_unit": "celsius" if METRIC else "fahrenheit"
        }

        logger.info(f'fetching forecast from Open-Meteo: {om_url}')
        om_res = requests.get(om_url, params=om_params, headers=HEADERS, timeout=10)
        om_data = om_res.json()

        if "error" in om_data:
            raise ValueError(f"Open-Meteo Error: {om_data.get('reason')}")

        transformed = Update.transform_hybrid_data(om_data, owm_data)

        # 3. Air quality (optional; failures never break the weather update)
        try:
            aq_res = requests.get("https://air-quality-api.open-meteo.com/v1/air-quality", params={
                "latitude": config['LATITUDE'], "longitude": config['LONGITUDE'],
                "current": "us_aqi,pm2_5", "timezone": "auto",
            }, timeout=10)
            aq = aq_res.json().get('current', {})
            if aq.get('us_aqi') is None:
                raise ValueError("no us_aqi in response")
            transformed['air'] = {'aqi': aq.get('us_aqi'), 'pm2_5': aq.get('pm2_5'), 'ts': int(time.time())}
        except Exception as e:
            # Keep the previous reading for a while instead of showing "--" until the next update
            prev = (State.JSON_DATA or {}).get('air') or {}
            if prev.get('aqi') is not None and time.time() - prev.get('ts', 0) < AIR_KEEP_SECONDS:
                transformed['air'] = prev
                logger.warning(f"Air quality fetch failed, keeping the previous value: {e}")
            else:
                logger.warning(f"Air quality fetch failed: {e}")

        transformed['fetched_ts'] = int(time.time())  # for the "updated x ago" indicator
        return transformed

    @staticmethod
    def transform_hybrid_data(om_data: dict, owm_data: dict = None) -> dict:
        """
        Fuses raw API responses into the application's internal format.

        Args:
            om_data (dict): Raw JSON response from Open-Meteo.
            owm_data (dict, optional): Raw JSON response from OpenWeatherMap. Defaults to None.

        Returns:
            dict: The transformed weather data structure.
        """
        current = om_data['current']
        daily = om_data['daily']

        # Default current conditions from Open-Meteo
        icon_code, description = WMO_MAPPING.get(current['weather_code'], ("unknown", "Unknown"))
        suffix = "d" if current['is_day'] else "n"

        city_name = config['CITY_NAME']
        temp, rh, app_temp = current['temperature_2m'], current['relative_humidity_2m'], current['apparent_temperature']
        wind_spd, wind_cdir = current['wind_speed_10m'], degree_to_cardinal(current['wind_direction_10m'])
        icon, current_precip = f"{icon_code}{suffix}", 0
        om_icon, om_description = icon, description
        om_precip = current.get('precipitation') or 0
        om_wet = current['weather_code'] in PRECIP_WMO_CODES or om_precip > 0

        # Override with OWM Nowcasting if available
        if owm_data:
            logger.info("Fusing OWM data for current conditions")
            city_name = owm_data.get('name', city_name)
            temp, rh, app_temp = owm_data['main'].get('temp', temp), owm_data['main'].get('humidity', rh), owm_data['main'].get('feels_like', app_temp)
            wind_spd = owm_data['wind'].get('speed', wind_spd) * (3.6 if METRIC else 1.0)
            wind_cdir = degree_to_cardinal(owm_data['wind'].get('deg', 0))
            current_precip = owm_data.get('rain', {}).get('1h', 0) or owm_data.get('snow', {}).get('1h', 0)

            main_weather = owm_data['weather'][0]['main']
            owm_icon_info = OWM_MAPPING.get(main_weather, ("unknown", main_weather))
            icon = f"{owm_icon_info[0]}{suffix}"
            description = owm_data['weather'][0].get('description', owm_icon_info[1]).capitalize()

            # OWM's "current" comes from station observations and can miss local showers;
            # if Open-Meteo reports precipitation right now but OWM doesn't, show the rain.
            owm_wet = main_weather in ("Rain", "Drizzle", "Thunderstorm", "Snow") or current_precip > 0
            if om_wet and not owm_wet:
                logger.info(f"Open-Meteo reports precipitation ({om_precip} mm), OWM says {main_weather}: showing rain")
                icon, description = om_icon, om_description
                current_precip = om_precip

        transformed = {
            'current': {
                'data': [{
                    'city_name': city_name, 'temp': temp, 'rh': rh, 'app_temp': app_temp,
                    'wind_spd': wind_spd, 'wind_cdir': wind_cdir, 'precip': current_precip,
                    'weather': {'icon': icon, 'description': description}
                }]
            },
            'daily': {'data': []},
            'hourly': {'data': []},
            'stats': {'calls_remaining': 'Unlimited'}
        }

        hourly = om_data.get('hourly', {})
        for i, t in enumerate(hourly.get('time', [])):
            transformed['hourly']['data'].append({
                'ts': iso_to_timestamp(t),
                'temp': hourly['temperature_2m'][i],
                'pop': hourly['precipitation_probability'][i],
            })

        for i in range(len(daily['time'])):
            d_icon, _ = WMO_MAPPING.get(daily['weather_code'][i], ("unknown", "Unknown"))
            transformed['daily']['data'].append({
                'datetime': daily['time'][i],
                'low_temp': daily['temperature_2m_min'][i], 'high_temp': daily['temperature_2m_max'][i],
                'sunrise_ts': iso_to_timestamp(daily['sunrise'][i]), 'sunset_ts': iso_to_timestamp(daily['sunset'][i]),
                'pop': daily['precipitation_probability_max'][i], 'precip': daily['precipitation_sum'][i],
                'snow': daily['snowfall_sum'][i], 'weather': {'icon': f"{d_icon}d"},
                'uv_max': (daily.get('uv_index_max') or [None] * (i + 1))[i]
            })
        return transformed

    @staticmethod
    def update_json() -> None:
        """Timer-based background weather update."""

        thread = threading.Timer(config["TIMER"]["UPDATE"], Update.update_json)
        thread.start()
        State.THREADS.append(thread)

        State.CONNECTION_EXPIRY = pygame.time.get_ticks() + 1500

        try:
            transformed = Update.fetch_hybrid_data()
            with open(LOG_PATH + 'latest_weather.json', 'w+') as f:
                json.dump(transformed, f, indent=2, sort_keys=True)
            logger.info('Weather update successful, json saved.')
            State.CONNECTION_ERROR = False
        except Exception as e:
            State.CONNECTION_ERROR = True
            logger.error(f'Update failed: {e}')

    @staticmethod
    def read_json(schedule: bool = True) -> None:
        """Timer-based background JSON reload (``schedule=False`` for a one-off read)."""
        if schedule:
            thread = threading.Timer(config["TIMER"]["RELOAD"], Update.read_json)
            thread.start()
            State.THREADS.append(thread)

        State.READING_EXPIRY = pygame.time.get_ticks() + 1500

        try:
            path = LOG_PATH + 'latest_weather.json'
            with open(path, 'r') as f:
                State.JSON_DATA = json.load(f)
            State.DATA_FILE_MTIME = os.path.getmtime(path)  # fallback age for older JSON files
            State.REFRESH_ERROR = False
        except (IOError, json.JSONDecodeError, ValueError, KeyError) as read_ex:
            State.REFRESH_ERROR = True
            logger.warning(f'Read failed: {read_ex}')

        Update.icon_path()

    @staticmethod
    def icon_path() -> None:
        """Updates the current weather icon based on loaded JSON data."""
        if not State.JSON_DATA: return

        try:
            icon = State.JSON_DATA['current']['data'][0]['weather']['icon']
        except (KeyError, IndexError):
            icon = 'unknown'

        if os.path.isfile(ICON_PATH + icon + '.png'):
            State.WEATHER_ICON = icon
        else:
            State.WEATHER_ICON = 'unknown'

        State.PATH_ERROR = (State.WEATHER_ICON == 'unknown')
        Update.create_surface()

    @staticmethod
    def _draw_status_indicators(img: Image.Image) -> None:
        """Draws the status icons (WiFi, Refresh, Path) in the top-right corner."""
        draw_status(img, 'wifi', RED if State.CONNECTION_ERROR else GREEN, 2)
        draw_status(img, 'refresh', RED if State.REFRESH_ERROR else GREEN, 1)
        draw_status(img, 'path', RED if State.PATH_ERROR else GREEN, 0)

    @staticmethod
    def _draw_footer(draw: ImageDraw.Draw, panel) -> None:
        """Draws the footer: page dots, IP address (small, centered); status icons are drawn separately."""
        dot_y, dot_spacing, start_x = z(STATUS_AXIS_Y + 6), z(14), z(18)
        r = z(3)
        active = panel if panel in State.PANELS else State.PANELS[State.CURRENT_PANEL]  # overlay: parent's dot
        for i, pi in enumerate(visible_panels()):
            color = MAIN_FONT_COLOR if State.PANELS[pi] is active else INACTIVE_COLOR
            cx = start_x + i * dot_spacing
            draw.ellipse([cx - r, dot_y - r, cx + r, dot_y + r], fill=color)

        draw.text((SURFACE_WIDTH / 2, dot_y), extract_ip(), font=FONT_TINY, fill=MUTED_COLOR, anchor="mm")

        if config["DISPLAY"]["SHOW_API_STATS"]:
            calls = State.JSON_DATA.get('stats', {}).get('calls_remaining', 'N/A')
            draw.text((SURFACE_WIDTH - z(68), dot_y), str(calls), font=FONT_TINY, fill=MUTED_COLOR, anchor="rm")

    @staticmethod
    def create_surface() -> Image.Image:
        """
        Main rendering method for all panels - rendering only ever happens on the main
        thread. Timer/background threads (weather reload, startup fetch) only request a
        redraw, which the main loop performs on its next frame. This avoids concurrent
        renders and theme reloads racing with the clock layer.

        The result is tagged with the panel it was rendered for (State.WEATHER_SURF_PANEL);
        the compositor uses that tag to decide whether the clock layer belongs on top.
        """
        if threading.current_thread() is not threading.main_thread():
            State.REDRAW_REQUESTED = True
            return State.WEATHER_SURF
        State.REDRAW_REQUESTED = False
        return Update._create_surface(current_panel())

    @staticmethod
    def _create_surface(panel) -> Image.Image:
        if panel is None or not panel.available(): return

        # Handle Dynamic Theme Switching
        if config.get('DYNAMIC_THEME'):
            try:
                daily = State.JSON_DATA['daily']['data'][0]
                now = time.time()
                is_day = daily['sunrise_ts'] <= now <= daily['sunset_ts']
            except (KeyError, IndexError, TypeError):
                # No weather data yet (first start): approximate day as 06:00-18:00
                is_day = 6 <= datetime.datetime.now().hour < 18
            try:
                load_theme(config['DAY_THEME'] if is_day else config['NIGHT_THEME'])
            except (KeyError, OSError) as e:
                logger.warning(f"Dynamic theme switch failed: {e}")
        update_accent()  # seasonal accent follows the month

        new_img = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
        draw = ImageDraw.Draw(new_img)

        if GRID_SIZE: draw_grid(new_img)

        panel.render(new_img, draw)

        if panel.chrome:
            Update._draw_status_indicators(new_img)
            Update._draw_footer(draw, panel)

        State.WEATHER_SURF, State.WEATHER_SURF_PANEL, State.WEATHER_DIRTY = new_img, panel, True
        State.THREADS = [t for t in State.THREADS if t.is_alive()]
        State.UPDATING_EXPIRY = pygame.time.get_ticks() + 1500
        return State.WEATHER_SURF


    @staticmethod
    def initialize_hardware() -> None:
        """Performs one-time hardware discovery (e.g. monitor input state)."""
        if State.LAST_INPUT_INDEX is None:
            val = get_physical_monitor_input_value()
            if val is not None:
                for i, inp in enumerate(MONITOR_INPUTS):
                    if inp['value'] == val:
                        State.LAST_INPUT_INDEX = i
                        logger.info(f"Initial monitor input detected as {inp['name']}")
                        break

    @staticmethod
    def run() -> None:
        """
        Fast startup: show something immediately, fetch in the background.

        1. Use the last saved weather JSON if it exists (app restart without reboot).
        2. Otherwise start on the calendar panel (needs no network) and switch to
           the weather panel once the first fetch has arrived, unless the user
           already started interacting.
        3. Hardware probing (ddcutil), the first fetch and the update/reload
           timers run in a background thread so the main loop starts right away.
        """
        State.HDMI_CONNECTED = hdmi_connected()   # before the first frame: correct page dots
        State.LAST_VISIBLE = tuple(visible_panels())
        Update.read_json(schedule=False)
        if State.JSON_DATA:
            logger.info('Startup: using cached weather data')
        else:
            logger.info('Startup: no cached weather data, showing calendar while fetching')
            State.CURRENT_PANEL = State.PANEL_CALENDAR
            State.STARTUP_ON_CALENDAR = True
            Update.create_surface()

        threading.Thread(target=Update._startup_background, name='startup', daemon=True).start()

    @staticmethod
    def _startup_background() -> None:
        Update.initialize_hardware()
        Update.update_json()   # fetch now + schedule periodic updates
        Update.read_json()     # load it + schedule periodic reloads (redraws)

        if State.STARTUP_ON_CALENDAR:
            State.STARTUP_ON_CALENDAR = False
            if (State.JSON_DATA and not State.USER_INTERACTED
                    and State.CURRENT_PANEL == State.PANEL_CALENDAR):
                logger.info('Startup: weather data ready, switching to weather panel')
                State.SWITCH_REQUESTED = State.PANEL_WEATHER   # performed by the main loop


def is_daylight(now: float = None) -> bool:
    """
    True between sunrise and sunset (+ DISPLAY.DIM_AFTER_SUNSET_MIN, default 30) from the
    weather data; falls back to 06:00-20:00 when no sunrise/sunset data is available.
    """
    now = now or time.time()
    try:
        today = State.JSON_DATA['daily']['data'][0]
        after = int(config['DISPLAY'].get('DIM_AFTER_SUNSET_MIN', 30)) * 60
        return today['sunrise_ts'] <= now < today['sunset_ts'] + after
    except (KeyError, IndexError, TypeError):
        return 6 <= datetime.datetime.fromtimestamp(now).hour < 20


def get_brightness(now: float = None):
    """Backlight duty: night mode < dimmed (after dark) < default (daylight)."""
    if State.NIGHT_ACTIVE:
        return config.get('NIGHT_MODE', {}).get('BRIGHTNESS', 5)
    return PWM_DEFAULT_DUTY if is_daylight(now) else PWM_DIMMED_DUTY


def apply_backlight() -> None:
    """Sets the backlight when the target duty changes (called every frame, cheap)."""
    duty = get_brightness()
    if duty != State.LAST_DUTY:
        State.LAST_DUTY = duty
        logger.info(f"Backlight duty -> {duty}")
        set_backlight(duty)


def data_age_seconds(now: float = None):
    """Age of the weather data in seconds, or None if unknown."""
    ts = State.JSON_DATA.get('fetched_ts') if State.JSON_DATA else None
    ts = ts or State.DATA_FILE_MTIME
    if not ts:
        return None
    return max(0, (now or time.time()) - ts)


def stale_age_text(now: float = None):
    """'45m ago' / '3h ago' / '2d ago' if the data is older than STALE_MINUTES (default 30), else None."""
    age = data_age_seconds(now)
    limit = int(config.get('LAYOUT', {}).get('STALE_MINUTES', 30)) * 60
    if age is None or age < limit:
        return None
    minutes = int(age // 60)
    if minutes < 60:
        return f"{minutes}m ago"
    if minutes < 48 * 60:
        return f"{minutes // 60}h ago"
    return f"{minutes // (24 * 60)}d ago"


def convert_timestamp(timestamp, param_string):
    """
    :param timestamp: takes a normal integer unix timestamp
    :param param_string: use the default convert timestamp to timestring options
    :return: a converted string from timestamp
    """
    timestring = str(datetime.datetime.fromtimestamp(int(timestamp)).astimezone().strftime(param_string))

    return timestring

def draw_grid(img):
    draw = ImageDraw.Draw(img)
    blockSize = GRID_SIZE
    for x in range(0, SURFACE_WIDTH, blockSize):
        for y in range(0, SURFACE_HEIGHT, blockSize):
            draw.rectangle([x, y, x + blockSize, y + blockSize], outline=WHITE)

def holiday_hint(today: datetime.date) -> str:
    """Short text for the upcoming/ongoing holiday, or '' if none soon."""
    days = int(config.get('CALENDAR', {}).get('UPCOMING_DAYS', 30))
    if days <= 0 or not State.CALENDAR:
        return ""
    try:
        nxt = State.CALENDAR.next_holiday(today, days)
    except Exception as e:
        logger.warning(f"Holiday lookup failed: {e}")
        return ""
    if not nxt:
        return ""
    start, end, label = nxt
    if start <= today <= end:
        return f"Today · {label}"
    delta = (start - today).days
    when = "tomorrow" if delta == 1 else f"in {delta} days"
    return f"{start.month}/{start.day} {label} · {when}"


def city_name() -> str:
    """City of the current weather data (OWM name), falling back to CITY_NAME in config."""
    try:
        return State.JSON_DATA['current']['data'][0]['city_name']
    except (KeyError, IndexError, TypeError):
        return config.get('CITY_NAME', '')


def fit_text(draw, text, font, max_w):
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def draw_time_layer() -> bool:
    timestamp = time.time()

    date_day_string = convert_timestamp(timestamp, theme["DATE_FORMAT"]["DATE"])
    date_time_string = convert_timestamp(timestamp, theme["DATE_FORMAT"]["TIME"])
    if CITY_MODE == 'date':
        # Short date + city, e.g. "Wed, Dec 16 · New Taipei City"
        short_fmt = theme["DATE_FORMAT"].get("DATE_SHORT", "%a, %b %d")
        date_day_string = f"{convert_timestamp(timestamp, short_fmt)} · {city_name()}"

    # Also redraw when the theme (colours/fonts) changes
    key = (date_day_string, date_time_string, last_theme)
    if key == (State.LAST_DATE_STR, State.LAST_TIME_STR, State.LAST_TIME_THEME):
        return False

    State.LAST_DATE_STR = date_day_string
    State.LAST_TIME_STR = date_time_string
    State.LAST_TIME_THEME = last_theme

    State.TIME_SURF.paste((0, 0, 0, 0), [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])
    draw = ImageDraw.Draw(State.TIME_SURF)
    cx = SURFACE_WIDTH / 2

    # Clock
    draw.text((cx, z(CLOCK_Y)), date_time_string, font=CLOCK_FONT, fill=MAIN_FONT_COLOR, anchor="mm")

    # Date with a moon-phase icon on its right (centered as a group).
    # MOON "date_pct" (default): bigger icon + illumination %; "date": small icon only.
    moon_size = 18 if MOON_STYLE == 'date_pct' else MOONICON_SIZE
    moon_img, moon_name = get_moon_image(z(moon_size))
    if MOON_STYLE == 'date_pct':
        pct = f"{moon_illumination()}%"
        tag = Image.new("RGBA", (moon_img.width + z(4) + int(DATE_FONT.getlength(pct)) + 1, max(moon_img.height, z(18))))
        tag.paste(moon_img, (0, (tag.height - moon_img.height) // 2), moon_img)
        ImageDraw.Draw(tag).text((moon_img.width + z(4), tag.height / 2), pct, font=DATE_FONT, fill=MUTED_COLOR, anchor="lm")
        moon_img = tag
    moon_gap = z(8)
    max_text_w = SURFACE_WIDTH - z(16) - moon_gap - moon_img.width
    date_str = fit_text(draw, date_day_string, DATE_FONT, max_text_w)
    date_w = draw.textlength(date_str, font=DATE_FONT)
    x0 = cx - (date_w + moon_gap + moon_img.width) / 2
    draw.text((x0, z(DATE_Y)), date_str, font=DATE_FONT, fill=MAIN_FONT_COLOR, anchor="lm")
    State.TIME_SURF.paste(moon_img, (int(x0 + date_w + moon_gap), int(z(DATE_Y) - moon_img.height / 2)), moon_img)

    # Upcoming holiday hint (shared with the calendar panel)
    hint = holiday_hint(datetime.date.today())
    if hint:
        # Chinese holiday names (CALENDAR.LANGUAGE zh_TW): mix Roboto and the CJK font per run
        cjk = State.CALENDAR.cjk_font(theme["FONT"]["SMALL_SIZE"]) if has_cjk(hint) else FONT_SMALL
        hint = fit_mixed(draw, hint, FONT_SMALL, cjk, SURFACE_WIDTH - z(40))
        tw = mixed_length(draw, hint, FONT_SMALL, cjk)
        x0, r = cx - (tw + z(12)) / 2, z(3)
        y = z(HOLIDAY_Y)
        draw.ellipse([x0, y - r, x0 + 2 * r, y + r], fill=ACCENT_TEXT)
        draw_mixed(draw, (x0 + z(12), y), hint, FONT_SMALL, cjk, ACCENT_TEXT)

    return True


LUNARDAYS = 29.53058770576           # Long Term Average lunar month in days
LUNARSECS = LUNARDAYS * 60 * 60 * 24 # Lunar month in seconds
NEW_2000  = 947182440                # First 'new' moon in 2000 - "2000-01-6 18:14" (timestamp)
MOON_PHASE = [
    ["New",             0,              1             ],
    ["Waxing Crescent", 1,              6.38264692644 ],
    ["First Quarter",   6.38264692644,  8.38264692644 ],
    ["Waxing Gibbous",  8.38264692644,  13.76529385288],
    ["Full",            13.76529385288, 15.76529385288],
    ["Waning Gibbous",  15.76529385288, 21.14794077932],
    ["Last Quarter",    21.14794077932, 23.14794077932],
    ["Waning Crescent", 23.14794077932, 28.53058770576],
    ["",                28.53058770576, 29.53058770576],
]


def moon_illumination(now: float = None) -> int:
    """Illuminated fraction of the moon in percent (0 = new, 100 = full)."""
    age = (((now or time.time()) - NEW_2000) % LUNARSECS) / LUNARSECS * LUNARDAYS
    return int(round((1 - math.cos(2 * math.pi * age / LUNARDAYS)) / 2 * 100))


MOON_STYLE = str(config.get('LAYOUT', {}).get('MOON', 'date_pct')).lower()  # date_pct | date


def moon_age_days(now: float = None) -> float:
    """Days since the last new moon (mean lunation; good to about half a day)."""
    return (((now or time.time()) - NEW_2000) % LUNARSECS) / LUNARSECS * LUNARDAYS


def moon_disc(moon_age: float, size: int) -> Image.Image:
    """RGBA disc of the moon phase for a given age in days."""
    _size = 400
    image = Image.new("RGBA", (_size + 2, _size + 2))
    draw_moon = ImageDraw.Draw(image)
    radius = int(_size / 2)
    # Warm yellow lit side on every theme (a white moon vanished on light backgrounds and
    # looked dull on dark ones); the shadow side is a mid gray so the full disc stays visible.
    lit = (246, 200, 80)
    dark_side = blend(MAIN_FONT_COLOR, BACKGROUND, 0.70 if is_dark(BACKGROUND) else 0.55)
    draw_moon.ellipse([(1, 1), (_size, _size)], fill=lit)
    theta = moon_age / (LUNARDAYS / 2) * math.pi
    for _y in range(-radius, radius, 1):
        alpha = math.acos(_y / radius)
        x = radius * math.sin(alpha)
        length = radius * math.cos(theta) * math.sin(alpha)
        if moon_age < (LUNARDAYS / 2):
            start, end = (radius - x, radius + _y), (radius + length, radius + _y)
        else:
            start, end = (radius - length, radius + _y), (radius + x, radius + _y)
        draw_moon.line((start, end), fill=dark_side)
    return image.resize((size, size), Image.LANCZOS)


def moon_phase_name(moon_age: float) -> str:
    # Lookup - New/Full/First-Last Quarter are allowed 1 day of the lunar cycle each
    for name, lo, hi in MOON_PHASE:
        if lo <= moon_age <= hi:
            return name
    return ""


def get_moon_image(size):
    """Returns (RGBA image of the current moon phase, phase name). Cached."""
    global LAST_MOON_AGE, LAST_MOON_IMG, LAST_MOON_THEME
    # Moon 'age' from: https://minkukel.com/en/various/calculating-moon-phase/
    moon_age = moon_age_days()

    moon_string = moon_phase_name(moon_age)

    cache_ok = (abs(moon_age - LAST_MOON_AGE) < 0.02 and LAST_MOON_THEME == (last_theme, size)
                and LAST_MOON_IMG is not None)
    if cache_ok:
        return LAST_MOON_IMG, moon_string

    image = moon_disc(moon_age, size)
    LAST_MOON_AGE, LAST_MOON_IMG, LAST_MOON_THEME = moon_age, image, (last_theme, size)
    return image, moon_string


def draw_statusbar() -> bool:
    current_state = (State.CONNECTION_EXPIRY is not None, State.READING_EXPIRY is not None, State.UPDATING_EXPIRY is not None)

    # Only skip redrawing if no animation/FPS and the status states haven't changed
    if not ANIMATION and not SHOW_FPS and current_state == State.LAST_STATUS_STATE:
        return False

    State.LAST_STATUS_STATE = current_state

    # Clear the dynamic surface
    State.DYNAMIC_SURF.paste((0, 0, 0, 0), [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])

    if State.CONNECTION_EXPIRY:
        draw_status(State.DYNAMIC_SURF, 'wifi', BLUE, 2)
        if pygame.time.get_ticks() >= State.CONNECTION_EXPIRY:
            State.CONNECTION_EXPIRY = None

    if State.UPDATING_EXPIRY:
        draw_status(State.DYNAMIC_SURF, 'refresh', BLUE, 1)
        if pygame.time.get_ticks() >= State.UPDATING_EXPIRY:
            State.UPDATING_EXPIRY = None

    if State.READING_EXPIRY:
        draw_status(State.DYNAMIC_SURF, 'path', BLUE, 0)
        if pygame.time.get_ticks() >= State.READING_EXPIRY:
            State.READING_EXPIRY = None

    return True



def draw_status(img, ind, color, part):
    parts = int(SURFACE_WIDTH / 20)
    part = parts - part - 1
    DrawImage(img, images[ind], STATUS_AXIS_Y, size=15, fillcolor=color).center(parts, part)


def draw_fps() -> None:
    draw = ImageDraw.Draw(State.DYNAMIC_SURF)
    draw.text((z(70), z(STATUS_AXIS_Y + 6)), f"{int(clock.get_fps())} fps", font=FONT_TINY, fill=MUTED_COLOR, anchor="lm")


# ToDo: make this useful for touch events
# --- Panels & night mode -----------------------------------------------------
def current_panel():
    """
    The panel to render: the night panel while night mode is active, else an open overlay
    (sub-page such as the 7-day detail), else the rotation panel.
    """
    if State.NIGHT_ACTIVE and State.NIGHT_PANEL:
        return State.NIGHT_PANEL
    if State.OVERLAY is not None:
        return State.OVERLAY
    if not State.PANELS:
        return None
    return State.PANELS[State.CURRENT_PANEL % len(State.PANELS)]


# --- Dynamic panel visibility ----------------------------------------------
HDMI_STATUS_GLOB = '/sys/class/drm/card*-HDMI-A-*/status'
VISIBILITY_POLL_MS = 2000


EDID_HEADER = bytes([0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00])
I2C_SLAVE = 0x0703  # ioctl: set the I2C target address


def ddc_edid_present(connector_dir: str) -> bool:
    """
    Reads the first 8 EDID bytes over the connector's DDC bus (I2C address 0x50, ~1 ms).
    Some monitors (e.g. Dell U3223QE) never assert hot-plug detect towards the Pi, so the
    kernel says "disconnected" although DDC/CI - and ddcutil - work fine.
    """
    ddc = os.path.join(connector_dir, 'ddc')
    if not os.path.exists(ddc):
        return False
    dev = '/dev/' + os.path.basename(os.path.realpath(ddc))
    try:
        fd = os.open(dev, os.O_RDWR)
    except OSError:
        return False
    try:
        fcntl.ioctl(fd, I2C_SLAVE, 0x50)
        os.write(fd, b'\x00')            # EDID offset 0
        return os.read(fd, 8) == EDID_HEADER
    except OSError:                       # NACK: nothing on the bus
        return False
    finally:
        os.close(fd)


def hdmi_connected():
    """
    True if a monitor is on the Pi's HDMI: the kernel DRM hot-plug status says "connected",
    or the monitor's EDID answers on the DDC bus. Both checks take ~1 ms (unlike
    `ddcutil detect`). None if unknown (no DRM connector, e.g. on a desktop).
    """
    files = glob.glob(HDMI_STATUS_GLOB)
    if not files:
        return None
    for f in files:
        try:
            with open(f) as fh:
                if fh.read().strip() == 'connected':
                    return True
        except OSError:
            pass
        if not State.SWITCHING_INPUT and ddc_edid_present(os.path.dirname(f)):
            return True
    return False


def visible_panels():
    """Indices of the rotation panels that are currently shown (e.g. LCD only with HDMI)."""
    idx = [i for i, p in enumerate(State.PANELS) if p.visible()]
    return idx or [State.PANEL_WEATHER]


def step_panel(delta: int) -> None:
    """Swipe: move ``delta`` steps through the *visible* panels."""
    idx = visible_panels()
    pos = idx.index(State.CURRENT_PANEL) if State.CURRENT_PANEL in idx else 0
    switch_panel(idx[(pos + delta) % len(idx)])


def refresh_panel_visibility(force: bool = False) -> bool:
    """
    Re-evaluates panel visibility (polled every VISIBILITY_POLL_MS). If it changed, leaves a
    panel that disappeared and redraws (page dots). Returns True if anything changed.
    """
    State.HDMI_CONNECTED = hdmi_connected()
    vis = tuple(visible_panels())
    if vis == State.LAST_VISIBLE and not force:
        return False
    if State.LAST_VISIBLE is not None:
        logger.info(f"Visible panels: {[State.PANELS[i].name for i in vis]} (HDMI: {State.HDMI_CONNECTED})")
    State.LAST_VISIBLE = vis
    if State.CURRENT_PANEL not in vis and not State.NIGHT_ACTIVE:
        switch_panel(State.PANEL_WEATHER)
    else:
        Update.create_surface()
    return True


def open_overlay(panel) -> None:
    """Shows a sub-page on top of the current rotation panel (e.g. weather -> 7-day detail)."""
    if not panel.available():
        return
    State.OVERLAY = panel
    State.OVERLAY_OPENED = pygame.time.get_ticks()
    panel.on_enter()
    logger.info(f"Overlay opened: {panel.name}")
    Update.create_surface()


def close_overlay() -> None:
    if State.OVERLAY is None:
        return
    State.OVERLAY.on_leave()
    logger.info(f"Overlay closed: {State.OVERLAY.name}")
    State.OVERLAY = None
    Update.create_surface()


def switch_panel(index: int) -> None:
    """Makes rotation panel ``index`` visible (calls on_leave/on_enter) and re-renders."""
    index %= len(State.PANELS)
    if State.OVERLAY is not None:
        State.OVERLAY.on_leave()
        State.OVERLAY = None
    if index != State.CURRENT_PANEL:
        State.PANELS[State.CURRENT_PANEL].on_leave()
        State.CURRENT_PANEL = index
        State.PANELS[index].on_enter()
        logger.info(f"Panel changed to {State.PANELS[index].name}")
    Update.create_surface()


def _parse_hhmm(value: str) -> int:
    h, m = str(value).split(':')
    return int(h) * 60 + int(m)


def night_window_active(now: datetime.datetime = None) -> bool:
    """True if NIGHT_MODE is enabled and ``now`` is within START..END (may wrap midnight)."""
    cfg = config.get('NIGHT_MODE', {})
    if not cfg.get('ENABLED', False):
        return False
    now = now or datetime.datetime.now()
    try:
        start, end = _parse_hhmm(cfg.get('START', '23:00')), _parse_hhmm(cfg.get('END', '07:00'))
    except ValueError:
        logger.warning("Invalid NIGHT_MODE START/END, expected HH:MM")
        return False
    t = now.hour * 60 + now.minute
    return start <= t < end if start <= end else (t >= start or t < end)


def set_backlight(duty) -> None:
    if State.PWM:
        try:
            State.PWM.change_duty_cycle(duty)
        except Exception as e:
            logger.warning(f"Backlight change failed: {e}")


def wake_from_night() -> None:
    """Touch during night mode: show the normal UI for WAKE_SECONDS."""
    wake_s = int(config.get('NIGHT_MODE', {}).get('WAKE_SECONDS', 30))
    State.NIGHT_WAKE_UNTIL = pygame.time.get_ticks() + wake_s * 1000


def update_night_mode() -> None:
    """Enters/leaves night mode when the time window or wake period changes."""
    active = night_window_active() and pygame.time.get_ticks() >= State.NIGHT_WAKE_UNTIL
    if active == State.NIGHT_ACTIVE:
        return
    State.NIGHT_ACTIVE = active
    if active:
        logger.info("Night mode on")
        State.OVERLAY = None
        State.PANELS[State.CURRENT_PANEL].on_leave()
        State.CURRENT_PANEL = State.PANEL_WEATHER  # wake up on the home panel
        State.NIGHT_PANEL.on_enter()
    else:
        logger.info("Night mode off")
        State.NIGHT_PANEL.on_leave()
        State.PANELS[State.CURRENT_PANEL].on_enter()
    apply_backlight()
    Update.create_surface()


def loop() -> None:
    if INPUT_DEVICE:
        raw_input = RawInputHandler(INPUT_DEVICE)
        raw_input.start()

    Update.run()

    running = True

    # Pre-allocate the final image buffer
    State.FINAL_IMG = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), BACKGROUND)

    # Target FPS: use configured FPS if animation is enabled, otherwise use a very low FPS to save CPU
    TARGET_FPS = FPS if ANIMATION else 5
    logger.info(f"Main loop starting. Target FPS: {TARGET_FPS} (Animation: {ANIMATION})")

    swipe_start_pos = None
    swipe_start_time = 0
    touch_woke = False       # this touch started in night mode: it only wakes the screen
    IDLE_TIMEOUT_MS = 60000

    last_interaction_time = pygame.time.get_ticks()

    def to_surface(pos):
        return (pos[0] - FIT_SCREEN[0], pos[1] - FIT_SCREEN[1])

    while running:
        # Requests from background threads (they never render or switch panels themselves)
        if State.SWITCH_REQUESTED is not None:
            index, State.SWITCH_REQUESTED = State.SWITCH_REQUESTED, None
            if not State.USER_INTERACTED:
                switch_panel(index)
        if State.REDRAW_REQUESTED:
            Update.create_surface()

        update_night_mode()
        apply_backlight()
        if pygame.time.get_ticks() - State.LAST_VISIBILITY_POLL >= VISIBILITY_POLL_MS:
            State.LAST_VISIBILITY_POLL = pygame.time.get_ticks()
            refresh_panel_visibility()
        panel = current_panel()

        # Sub-pages close after DETAIL_IDLE_SECONDS without interaction
        if State.OVERLAY is not None and pygame.time.get_ticks() - max(last_interaction_time, State.OVERLAY_OPENED) \
                > int(config.get('LAYOUT', {}).get('DETAIL_IDLE_SECONDS', 30)) * 1000:
            close_overlay()

        # Idle timeout: return to the home panel (or let the panel reset itself).
        # Not while waiting for the first weather data: the weather panel would be empty.
        if (not State.NIGHT_ACTIVE and State.OVERLAY is None and State.CURRENT_PANEL != State.PANEL_WEATHER
                and State.JSON_DATA and not State.STARTUP_ON_CALENDAR
                and pygame.time.get_ticks() - last_interaction_time > IDLE_TIMEOUT_MS):
            last_interaction_time = pygame.time.get_ticks()
            if panel.idle_return:
                logger.info("Panel idle timeout reached. Switching back to Weather Panel.")
                switch_panel(State.PANEL_WEATHER)
            elif panel.on_idle():
                Update.create_surface()

        # Panel-driven redraws (date change, night clock minute, ...)
        if panel is not None and panel.needs_redraw():
            Update.create_surface()

        any_dirty = False
        shown = State.WEATHER_SURF_PANEL
        chrome = shown is None or shown.chrome

        # 1. Update Weather Layer (if dirty)
        if State.WEATHER_DIRTY:
            State.DISPLAY_SURF.paste(BACKGROUND, [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])
            State.DISPLAY_SURF.paste(State.WEATHER_SURF, (0, 0), State.WEATHER_SURF)
            State.WEATHER_DIRTY = False
            any_dirty = True

        # 2. Update Dynamic Layer (Statusbar, Particles, FPS) - only on panels with chrome
        if chrome:
            dynamic_changed = draw_statusbar()

            if SHOW_FPS:
                draw_fps()
                dynamic_changed = True

            if dynamic_changed:
                any_dirty = True

        # 3. Update Time Layer
        if draw_time_layer():
            any_dirty = True

        # 4. Recompose if anything changed
        if any_dirty:
            # Use pre-allocated composition_surf to avoid per-frame allocations
            State.COMPOSITION_SURF.paste(State.DISPLAY_SURF, (0, 0))
            if chrome:
                State.COMPOSITION_SURF.paste(State.DYNAMIC_SURF, (0, 0), State.DYNAMIC_SURF)
            if shown is not None and shown.shows_clock:
                State.COMPOSITION_SURF.paste(State.TIME_SURF, (0, 0), State.TIME_SURF)

            # Re-blit to final_img
            State.FINAL_IMG.paste(State.COMPOSITION_SURF.convert("RGB"), FIT_SCREEN)

            if State.DEVICE:
                State.DEVICE.display(State.FINAL_IMG)
            else:
                py_image = pygame.image.frombuffer(State.FINAL_IMG.tobytes(), State.FINAL_IMG.size, "RGB")
                screen = pygame.display.get_surface()
                screen.blit(py_image, (0, 0))
                pygame.display.update()

            if not State.FIRST_FRAME_LOGGED:
                State.FIRST_FRAME_LOGGED = True
                logger.info(f"First frame after {time.time() - START_TIME:.2f}s")

            # Optional screenshot for debugging (enabled via command line or config)
            if '--screenshot' in sys.argv:
                try:
                    State.FINAL_IMG.save(LOG_PATH + 'screenshot.png')
                except Exception:
                    pass

        for event in pygame.event.get():
            if State.SWITCHING_INPUT:
                continue

            if event.type == pygame.QUIT:
                running = False
                quit_all()

            elif event.type == pygame.ACTIVEEVENT:
                # Essential for macOS focus state processing
                pass

            elif event.type == pygame.MOUSEMOTION:
                last_interaction_time = pygame.time.get_ticks()
                if current_panel().on_hover(to_surface(event.pos)):
                    Update.create_surface()

            elif event.type == pygame.MOUSEBUTTONDOWN:
                last_interaction_time = pygame.time.get_ticks()
                State.USER_INTERACTED = True
                logger.info(f"Pygame received MOUSEBUTTONDOWN: button={event.button}, pos={event.pos}")
                swipe_start_pos = event.pos
                swipe_start_time = pygame.time.get_ticks()
                touch_woke = State.NIGHT_ACTIVE
                if State.NIGHT_ACTIVE or night_window_active():
                    wake_from_night()  # any touch wakes / keeps the normal UI awake

            elif event.type == pygame.MOUSEBUTTONUP:
                last_interaction_time = pygame.time.get_ticks()
                logger.info(f"Pygame received MOUSEBUTTONUP: button={event.button}, pos={event.pos}")
                if not swipe_start_pos:
                    continue
                if State.NIGHT_ACTIVE or touch_woke:
                    # The touch only wakes the screen. Night mode already ends while the finger
                    # is down, so without touch_woke a drifting wake tap became a swipe.
                    swipe_start_pos = None
                    touch_woke = False
                    continue

                duration = pygame.time.get_ticks() - swipe_start_time
                dx = event.pos[0] - swipe_start_pos[0]
                dy = event.pos[1] - swipe_start_pos[1]
                panel = current_panel()

                kind = classify_gesture(dx, dy, duration)
                if kind == "swipe_h":
                    if State.OVERLAY is not None:
                        # Sub-pages never switch panels; they may use the swipe (day page: next day)
                        if State.OVERLAY.on_horizontal_swipe(-1 if dx > 0 else 1):
                            Update.create_surface()
                    else:
                        # Swipe right -> previous panel, swipe left -> next panel
                        step_panel(-1 if dx > 0 else 1)
                elif kind == "swipe_v":
                    if panel.on_vertical_swipe(1 if dy < 0 else -1):
                        Update.create_surface()
                elif kind == "tap":
                    if panel.on_tap(to_surface(event.pos)):
                        Update.create_surface()
                else:
                    logger.info(f"Touch ignored (long press / slow drift): {duration}ms, moved ({dx}, {dy})")
                swipe_start_pos = None

            elif event.type == pygame.KEYDOWN:
                last_interaction_time = pygame.time.get_ticks()

                if event.key == pygame.K_ESCAPE:
                    running = False
                    quit_all()

                elif event.key == pygame.K_SPACE:
                    shot_time = convert_timestamp(time.time(), "%Y-%m-%d %H-%M-%S")
                    State.DISPLAY_SURF.save(f'screenshot-{shot_time}.png')
                    logger.info(f'Screenshot created at {shot_time}')

        clock.tick(TARGET_FPS)

    quit_all()


# Panels (see panels/__init__.py). Order = swipe order; index constants in State.
APP = sys.modules[__name__]
State.PANELS = [WeatherPanel(APP), LcdPanel(APP), CalendarView(APP)]
State.MAX_PANELS = len(State.PANELS)
State.NIGHT_PANEL = NightPanel(APP)
State.DETAIL_PANEL = DetailPanel(APP)
State.DAY_PANEL = DayPanel(APP)
State.SKY_PANEL = SkyPanel(APP)


if __name__ == '__main__':

    if '--help' in sys.argv:
        print('usage: WeatherPiTFT.py [--help] [--screenshot] [--config FILE] [--headless]')
        print('  --help         show this help message and exit')
        print('  --screenshot   save latest frame to logs/screenshot.png')
        print('  --config FILE  use FILE instead of config.json')
        print('  --headless     no window (dummy video driver), e.g. for tests')
        sys.exit()

    try:
        images = LazyIcons(ICON_PATH)
        loop()
    except KeyboardInterrupt:
        quit_all()
