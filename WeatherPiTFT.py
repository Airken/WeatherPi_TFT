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
import json
import locale
import logging
import math
import os
import random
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

from calendar_panel import CalendarPanel, blend, is_dark, season_colors, shift_month

try:
    from luma.core.device import linux_framebuffer
except ImportError:
    linux_framebuffer = None

try:
    from rpi_hardware_pwm import HardwarePWM
except ImportError:
    HardwarePWM = None

# --- 1. Constants & Path Setup ---
PATH = sys.path[0] + '/'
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
BACKGROUND = MAIN_FONT_COLOR = MUTED_COLOR = INACTIVE_COLOR = COLOR_LIST = None
ACCENT = ACCENT_TEXT = ACCENT_TINT = None
ACCENT_MONTH = None
FONT_TINY = FONT_SMALL = FONT_SMALL_BOLD = FONT_STD = FONT_STD_BOLD = FONT_BIG = FONT_BIG_BOLD = FONT_HUGE_BOLD = DATE_FONT = CLOCK_FONT = None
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
    global BACKGROUND, MAIN_FONT_COLOR, MUTED_COLOR, INACTIVE_COLOR, COLOR_LIST
    global FONT_TINY, FONT_SMALL, FONT_SMALL_BOLD, FONT_STD, FONT_STD_BOLD, FONT_BIG, FONT_BIG_BOLD, FONT_HUGE_BOLD, DATE_FONT, CLOCK_FONT, TEMP_FONT
    global DATE_SIZE, CLOCK_SIZE, TINY_SIZE, SMALL_SIZE, STD_SIZE, BIG_SIZE, HUGE_SIZE, ICON_CACHE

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
    COLOR_LIST = [BLUE, (BLUE[0], 210, BLUE[2]), (BLUE[0], 100, 255)]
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

    def get_font(name_key, font_size, bold=False):
        font_name = fnt["BOLD" if bold else "MEDIUM"]
        if name_key == "MONO": font_name = fnt.get("MONO", fnt["MEDIUM"])
        return ImageFont.truetype(FONT_PATH + font_name, font_size)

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
    TEMP_FONT = ImageFont.truetype(FONT_PATH + fnt.get("TEMP", fnt["BOLD"]), temp_size)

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

locale.setlocale(locale.LC_ALL, (config['LOCALE']['ISO'], 'UTF-8'))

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
    CURRENT_PANEL = 0
    MAX_PANELS = 3
    PANEL_WEATHER, PANEL_LCD, PANEL_CALENDAR = 0, 1, 2
    SWIPE_THRESHOLD = 50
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
    WEATHER_SURF_PANEL = None  # panel the current WEATHER_SURF was rendered for
    RENDER_LOCK = threading.RLock()
    DYNAMIC_SURF = None
    TIME_SURF = None
    MOUSE_SURF = None

    # Status Flags
    CONNECTION_ERROR = True
    REFRESH_ERROR = True
    PATH_ERROR = True
    PRECIP_TYPE = 'NULL'
    PRECIP_COLOR = (255, 255, 255) # Default WHITE

    # Timing / Expiries
    CONNECTION_EXPIRY = None
    READING_EXPIRY = None
    UPDATING_EXPIRY = None

    # Weather State
    WEATHER_ICON = 'unknown'
    PARTICLES = None
    PARTICLE_LIST = []
    ANIME_X = 0
    ANIME_Y = 0

    # Calendar State
    CALENDAR = None          # CalendarPanel instance
    CAL_OFFSET = 0           # months relative to the current month
    CAL_LAST_DATE = None     # last rendered date (redraw after midnight)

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

                        if self.is_down:
                            pos = self.scale_coords(self.abs_x, self.abs_y)
                            pygame.event.post(pygame.event.Event(pygame.MOUSEMOTION, {'pos': pos, 'buttons': (1, 0, 0)}))

                    # EV_KEY (1)
                    if ev_type == 1:
                        # BTN_LEFT (272) or BTN_TOUCH (330)
                        if code in [272, 330]:
                            self.is_down = (value == 1)
                            pos = self.scale_coords(self.abs_x, self.abs_y)
                            if value == 1: # Pressed
                                pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {'pos': pos, 'button': 1}))
                            elif value == 0: # Released
                                pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, {'pos': pos, 'button': 1}))
        except Exception as e:
            logger.error(f"Raw input listener crashed: {e}")

    def scale_coords(self, x, y):
        """Scales raw 0-4095 coordinates to surface pixels. Adjusts for Y inversion observed in logs."""
        # Raw range 0-4095 is standard for most stmpe610/ads7846 digitizers on Pi
        scaled_x = int(x / 4095 * SURFACE_WIDTH)
        # Based on your logs, Y=2948 is near the top (HDMI), so we invert it
        scaled_y = int((4095 - y) / 4095 * SURFACE_HEIGHT)
        return (scaled_x + FIT_SCREEN[0], scaled_y + FIT_SCREEN[1])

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
COLOR_LIST = [BLUE,
              (BLUE[0], 210, BLUE[2]),
              (BLUE[0], 100, 255)]

# Buffers
State.DISPLAY_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
State.COMPOSITION_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
State.DYNAMIC_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
State.TIME_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
State.MOUSE_SURF = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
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
    Loading all ~73 icons up front took ~7s on a Pi Zero 2 W; a screen needs ~15.
    """

    def __init__(self, image_path):
        super().__init__()
        self._path = image_path
        self._files = {f.split('.')[0]: f for f in os.listdir(image_path) if f.split('.')[0]}
        self._lock = threading.Lock()

    def __missing__(self, key):
        filename = self._files.get(key)
        if filename is None:
            raise KeyError(key)
        with self._lock:
            if not dict.__contains__(self, key):
                dict.__setitem__(self, key, Image.open(self._path + filename).convert("RGBA"))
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


class Particles(object):
    def __init__(self):
        self.size = int(25 * ZOOM)
        self.count = 25
        self.image = Image.new("RGBA", (self.size, self.size), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)

    def create_particle_list(self):

        particle_list = []

        for i in range(self.count):
            x = random.randrange(0, self.size)
            y = random.randrange(0, self.size)
            w = int(1 * ZOOM)
            h = random.randint(int(2 * ZOOM), int(3 * ZOOM))
            speed = random.choice([1, 2, 3])
            color = random.choice(COLOR_LIST)
            direct = random.choice([0, 0, 1])
            particle_list.append([x, y, w, h, speed, color, direct])
        return particle_list

    def move(self, img: Image.Image, particle_list: list) -> None:
        # Clear the particle surface efficiently instead of re-allocating
        self.image.paste((0,0,0,0), [0, 0, self.size, self.size])

        if not State.PRECIP_TYPE == config['LOCALE']['PRECIP_STR']:
            for i in range(len(particle_list)):
                particle = particle_list[i]
                x, y, w, h, speed, color, direct = particle

                # Draw the snow flake
                if State.PRECIP_TYPE == config['LOCALE']['RAIN_STR']:
                    self.draw.rectangle([x, y, x + w, y + h], fill=color)
                else:
                    self.draw.rectangle([x, y, x + 2, y + 2], fill=State.PRECIP_COLOR)

                # Move the snow flake down one pixel
                particle_list[i][1] += speed if State.PRECIP_TYPE == config['LOCALE']['RAIN_STR'] else 1
                if random.choice([True, False]):
                    if State.PRECIP_TYPE == config['LOCALE']['SNOW_STR']:
                        particle_list[i][0] += 1 if direct else 0

                # If the snow flake has moved off the bottom of the screen
                if particle_list[i][1] > self.size:
                    # Reset it just above the top
                    y -= self.size
                    particle_list[i][1] = y
                    # Give it a new x position
                    x = random.randrange(0, self.size)
                    particle_list[i][0] = x

            img.paste(self.image, (int(State.ANIME_X * ZOOM), int(State.ANIME_Y * ZOOM)), self.image)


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
HOLIDAY_Y = 131       # upcoming holiday hint (center line)
HERO_Y = 146          # top of the hero icon
STATS_Y = 256         # first stats row (center line)
STATS_ROW_H = 30
HOURLY_Y = 300        # top of the 12h chart
HOURLY_H = 72
HOURLY_HOURS = 12
FORECAST_Y = 372      # top of the forecast day labels
FORECAST_DAYS = 4
STATUS_AXIS_Y = 460
SUBHEADER_Y = 95      # landscape fallback
HEADER_Y = 25         # LCD panel title

# Component Sizes
HERO_ICON_SIZE = 86
STATS_ICON_SIZE = 16
FORECAST_ICON_SIZE = 40
MOONICON_SIZE = 14

def align_right(size):
    return SURFACE_WIDTH - size - 10

def align_left(size):
    return 10

def centered(size):
    return (SURFACE_WIDTH / 2) - (size / 2)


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
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,wind_direction_10m",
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
            transformed['air'] = {'aqi': aq.get('us_aqi'), 'pm2_5': aq.get('pm2_5')}
        except Exception as e:
            logger.warning(f"Air quality fetch failed: {e}")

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
        if State.PWM:
            State.PWM.change_duty_cycle(get_brightness())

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
            with open(LOG_PATH + 'latest_weather.json', 'r') as f:
                State.JSON_DATA = json.load(f)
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
        Update.get_precip_type()

    @staticmethod
    def get_precip_type() -> None:
        """Determines active or forecasted precipitation type for UI status display."""
        if not State.JSON_DATA: return

        try:
            curr = State.JSON_DATA['current']['data'][0]
            daily = State.JSON_DATA['daily']['data'][0]
            current_precip = float(curr.get('precip', 0))
            pop, daily_rain, daily_snow = int(daily['pop']), float(daily['precip']), float(daily['snow'])

            if current_precip > 0:
                is_rain = daily_rain >= daily_snow
                State.PRECIP_TYPE = config['LOCALE']['RAIN_STR' if is_rain else 'SNOW_STR']
                State.PRECIP_COLOR = BLUE if is_rain else WHITE
                logger.info(f'Nowcasting active precip: {current_precip}mm')
                Update.create_surface()
                return

            if pop == 0:
                State.PRECIP_TYPE, State.PRECIP_COLOR = config['LOCALE']['PRECIP_STR'], GREEN
            else:
                is_rain = daily_rain >= daily_snow
                State.PRECIP_TYPE = config['LOCALE']['RAIN_STR' if is_rain else 'SNOW_STR']
                State.PRECIP_COLOR = BLUE if is_rain else WHITE
        except (KeyError, IndexError, TypeError):
            State.PRECIP_TYPE, State.PRECIP_COLOR = config['LOCALE']['PRECIP_STR'], GREEN

        logger.info(f'update PRECIP_TYPE to: {State.PRECIP_TYPE}')
        Update.create_surface()

    @staticmethod
    def _draw_status_indicators(img: Image.Image) -> None:
        """Draws the status icons (WiFi, Refresh, Path) in the top-right corner."""
        draw_status(img, 'wifi', RED if State.CONNECTION_ERROR else GREEN, 2)
        draw_status(img, 'refresh', RED if State.REFRESH_ERROR else GREEN, 1)
        draw_status(img, 'path', RED if State.PATH_ERROR else GREEN, 0)

    @staticmethod
    def _draw_hero_area(draw: ImageDraw.Draw, img: Image.Image, curr: dict, temp_unit: str) -> None:
        """Draws the main weather icon, temperature and description as a centered block."""
        temp_val = str(int(round(curr['temp'])))
        desc_str = curr['weather']['description']

        temp_w = draw.textlength(temp_val, font=TEMP_FONT)
        unit_w = draw.textlength(temp_unit, font=FONT_BIG_BOLD)
        desc_w = draw.textlength(desc_str, font=FONT_SMALL)
        icon_px, gap = z(HERO_ICON_SIZE), z(14)
        text_w = max(temp_w + z(4) + unit_w, desc_w)
        start_x = max(z(MARGIN), (SURFACE_WIDTH - (icon_px + gap + text_w)) / 2)

        paste_icon(img, State.WEATHER_ICON, start_x, z(HERO_Y), HERO_ICON_SIZE, shadow=True)
        tx = start_x + icon_px + gap
        draw.text((tx, z(HERO_Y + 58)), temp_val, font=TEMP_FONT, fill=ORANGE, anchor="ls")
        draw.text((tx + temp_w + z(4), z(HERO_Y + 8)), temp_unit, font=FONT_BIG_BOLD, fill=ORANGE, anchor="lt")
        draw.text((tx, z(HERO_Y + 76)), desc_str, font=FONT_SMALL, fill=ACCENT_TEXT, anchor="lm")

    @staticmethod
    def _draw_stat(draw, img, x, y, icon, value, color=None, unit=None, icon_fill=None, angle=None) -> float:
        """Draws one 'icon + value [unit]' cell centered on line y. Returns the value's right edge."""
        paste_icon(img, icon, z(x), z(y) - z(STATS_ICON_SIZE) / 2, STATS_ICON_SIZE, fill=icon_fill, angle=angle)
        vx = z(x + STATS_ICON_SIZE + 6)
        draw.text((vx, z(y)), value, font=FONT_STD_BOLD, fill=color or MAIN_FONT_COLOR, anchor="lm")
        right = vx + draw.textlength(value, font=FONT_STD_BOLD)
        if unit:
            draw.text((right + z(2), z(y + 2)), unit, font=FONT_TINY, fill=MUTED_COLOR, anchor="lm")
        return right

    @staticmethod
    def _draw_stats_grid(draw: ImageDraw.Draw, img: Image.Image, curr: dict, daily: list, temp_unit: str) -> None:
        """Draws the 3x2 grid of weather statistics."""
        c1, c2, c3 = 12, 118, 222
        y1, y2 = STATS_Y, STATS_Y + STATS_ROW_H

        # Row 1: Humidity | Rain probability | Air quality
        Update._draw_stat(draw, img, c1, y1, 'humidity', f"{int(curr['rh'])}%", BLUE)
        pop_icon = 'precipsnow' if State.PRECIP_TYPE == config['LOCALE']['SNOW_STR'] else 'preciprain'
        rain_right = Update._draw_stat(draw, img, c2, y1, pop_icon, f"{daily[0]['pop']}%", BLUE, icon_fill=BLUE)
        air = State.JSON_DATA.get('air', {})
        Update._draw_level(draw, c3, y1, "AQI", air.get('aqi'), aqi_color)

        # Optional precipitation particles next to the rain value
        State.ANIME_X = int(rain_right / ZOOM + 6)
        State.ANIME_Y = y1 - 12

        # Row 2: Wind | Feels like | UV index (today's max)
        speed_unit = 'km/h' if METRIC else 'mph'
        Update._draw_stat(draw, img, c1, y2, 'arrow', f"{curr['wind_cdir']} {int(round(curr['wind_spd']))}",
                          unit=speed_unit, icon_fill=MUTED_COLOR, angle=wind_arrow_angle(curr['wind_cdir']))
        draw.text((z(c2), z(y2)), "Feels", font=FONT_TINY, fill=MUTED_COLOR, anchor="lm")
        draw.text((z(c2) + draw.textlength("Feels ", font=FONT_TINY), z(y2)),
                  f"{int(round(curr['app_temp']))}°", font=FONT_STD_BOLD, fill=ORANGE, anchor="lm")
        Update._draw_level(draw, c3, y2, "UV", daily[0].get('uv_max'), uv_color)

    @staticmethod
    def _draw_level(draw, x, y, label, value, color_fn) -> None:
        """'LABEL value' cell where the value is coloured by its severity level."""
        draw.text((z(x), z(y)), label, font=FONT_TINY, fill=MUTED_COLOR, anchor="lm")
        vx = z(x) + draw.textlength(label + " ", font=FONT_TINY)
        if value is None:
            draw.text((vx, z(y)), "--", font=FONT_STD_BOLD, fill=MUTED_COLOR, anchor="lm")
            return
        v = int(round(value))
        draw.text((vx, z(y)), str(v), font=FONT_STD_BOLD, fill=color_fn(v), anchor="lm")

    @staticmethod
    def _draw_hourly(draw: ImageDraw.Draw, img: Image.Image, hourly: list, sun_times: tuple = None) -> None:
        """Draws the next-12h chart: temperature line over precipitation-probability bars."""
        now = time.time()
        points = [h for h in hourly if h.get('ts', 0) >= now - 3600][:HOURLY_HOURS + 1]
        if len(points) < 2:
            return

        x0, x1 = z(22), SURFACE_WIDTH - z(14)
        y0 = z(HOURLY_Y)
        top, bot = z(HOURLY_Y + 26), z(HOURLY_Y + HOURLY_H - 16)
        step = (x1 - x0) / (len(points) - 1)
        bar_color = blend(BLUE, BACKGROUND, 0.45)

        # Legend
        draw.text((z(12), y0), "Next 12h", font=FONT_TINY, fill=MUTED_COLOR, anchor="lt")
        lx = z(82)
        draw.rectangle([lx, y0 + z(2), lx + z(8), y0 + z(10)], fill=bar_color)
        draw.text((lx + z(12), y0), "rain %", font=FONT_TINY, fill=BLUE, anchor="lt")
        lx += z(70)
        draw.line([lx, y0 + z(6), lx + z(10), y0 + z(6)], fill=ORANGE, width=max(1, z(2)))
        draw.text((lx + z(14), y0), "temp", font=FONT_TINY, fill=ORANGE, anchor="lt")

        # Sunrise / sunset (moved here from the stats grid)
        if sun_times:
            sunrise, sunset = sun_times
            rx = SURFACE_WIDTH - z(12)
            draw.text((rx, y0), sunset, font=FONT_TINY, fill=MAIN_FONT_COLOR, anchor="rt")
            rx -= draw.textlength(sunset, font=FONT_TINY) + z(15)
            paste_icon(img, 'sunset', rx, y0 - z(1), 13)
            rx -= z(6)
            draw.text((rx, y0), sunrise, font=FONT_TINY, fill=MAIN_FONT_COLOR, anchor="rt")
            rx -= draw.textlength(sunrise, font=FONT_TINY) + z(15)
            paste_icon(img, 'sunrise', rx, y0 - z(1), 13)

        # Precipitation bars
        for i, h in enumerate(points):
            x = x0 + i * step
            bh = (bot - top) * (h.get('pop') or 0) / 100
            if bh > 0:
                draw.rectangle([x - z(4), bot - bh, x + z(4), bot], fill=bar_color)

        # Temperature line
        temps = [h['temp'] for h in points]
        tmin, tmax = min(temps) - 1, max(temps) + 1
        pts = [(x0 + i * step, bot - (t - tmin) / (tmax - tmin) * (bot - top)) for i, t in enumerate(temps)]
        draw.line(pts, fill=ORANGE, width=max(1, z(2)))
        last = len(temps) - 1
        for i in sorted({0, temps.index(min(temps)), temps.index(max(temps)), last}):
            x, y = pts[i]
            draw.ellipse([x - z(2), y - z(2), x + z(2), y + z(2)], fill=ORANGE)
            draw.text((x, y - z(4)), f"{int(round(temps[i]))}°", font=FONT_TINY, fill=ORANGE, anchor="mb")

        # Hour labels
        for i in range(0, len(points), 3):
            label = time.strftime('%H', time.localtime(points[i]['ts']))
            draw.text((x0 + i * step, bot + z(3)), label, font=FONT_TINY, fill=MUTED_COLOR, anchor="mt")

    @staticmethod
    def _draw_forecast(draw: ImageDraw.Draw, img: Image.Image, daily: list) -> None:
        """Draws the multi-day weather forecast (tomorrow onwards)."""
        df_forecast = theme["DATE_FORMAT"]["FORECAST_DAY"]
        days = daily[1:FORECAST_DAYS + 1]
        if not days:
            return
        col_w = SURFACE_WIDTH / len(days)
        icon_px = z(FORECAST_ICON_SIZE)
        for i, d in enumerate(days):
            cx = col_w * i + col_w / 2
            ts = convert_timestamp(time.mktime(time.strptime(d['datetime'], '%Y-%m-%d')), df_forecast)
            min_max = f"{int(round(d['low_temp']))}|{int(round(d['high_temp']))}"
            draw.text((cx, z(FORECAST_Y)), ts, font=FONT_STD_BOLD, fill=MAIN_FONT_COLOR, anchor="mt")
            paste_icon(img, d['weather']['icon'], cx - icon_px / 2, z(FORECAST_Y + 21), FORECAST_ICON_SIZE, shadow=True)
            draw.text((cx, z(FORECAST_Y + 22) + icon_px), min_max, font=FONT_STD_BOLD, fill=ORANGE, anchor="mt")

    @staticmethod
    def _draw_lcd_control_panel(draw: ImageDraw.Draw) -> None:
        """Draws the LCD input selection interface."""
        DrawString(draw, "LCD Input Control", FONT_BIG_BOLD, MAIN_FONT_COLOR, HEADER_Y).center(1, 0)
        if State.SWITCHING_INPUT:
            DrawString(draw, "Switching Input...", FONT_BIG_BOLD, ORANGE, 170).center(1, 0)
        else:
            btns = ["HDMI", "DP", "USB-C"]
            header_space, footer_space = 80, 80
            btn_h = (SURFACE_HEIGHT - header_space - footer_space) // len(btns)
            for i, txt in enumerate(btns):
                y_t = header_space + (i * btn_h)
                box = [20, y_t + 5, SURFACE_WIDTH - 20, y_t + btn_h - 5]
                if State.HOVERED_BUTTON == i:
                    draw.rounded_rectangle(box, radius=z(12), fill=ACCENT)
                elif State.LAST_INPUT_INDEX == i:
                    draw.rounded_rectangle(box, radius=z(12), outline=ACCENT_TEXT, width=3)

                text_color = WHITE if State.HOVERED_BUTTON == i else MAIN_FONT_COLOR
                draw.text((SURFACE_WIDTH // 2, y_t + btn_h // 2), txt, font=FONT_HUGE_BOLD, fill=text_color, anchor="mm")


    @staticmethod
    def _draw_calendar_panel(img: Image.Image) -> None:
        """Draws the monthly calendar (see calendar_panel.py)."""
        today = datetime.date.today()
        year, month = shift_month(today.year, today.month, State.CAL_OFFSET)
        try:
            State.CALENDAR.render(img, year, month, today=today,
                                  theme_bg=BACKGROUND, theme_text=MAIN_FONT_COLOR,
                                  theme_muted=MUTED_COLOR)
        except Exception as e:
            logger.warning(f"Calendar rendering failed: {e}")
            DrawString(ImageDraw.Draw(img), "Calendar Unavailable", FONT_BIG_BOLD, RED, 100).center(1, 0)
        State.CAL_LAST_DATE = today

    @staticmethod
    def _draw_footer(draw: ImageDraw.Draw, panel: int) -> None:
        """Draws the footer: page dots, IP address (small, centered); status icons are drawn separately."""
        dot_y, dot_spacing, start_x = z(STATUS_AXIS_Y + 6), z(14), z(18)
        r = z(3)
        for i in range(State.MAX_PANELS):
            color = MAIN_FONT_COLOR if i == panel else INACTIVE_COLOR
            cx = start_x + i * dot_spacing
            draw.ellipse([cx - r, dot_y - r, cx + r, dot_y + r], fill=color)

        draw.text((SURFACE_WIDTH / 2, dot_y), extract_ip(), font=FONT_TINY, fill=MUTED_COLOR, anchor="mm")

        if config["DISPLAY"]["SHOW_API_STATS"]:
            calls = State.JSON_DATA.get('stats', {}).get('calls_remaining', 'N/A')
            draw.text((SURFACE_WIDTH - z(68), dot_y), str(calls), font=FONT_TINY, fill=MUTED_COLOR, anchor="rm")

    @staticmethod
    def create_surface() -> Image.Image:
        """
        Main rendering method for all panels.

        Called from the main loop and from timer/background threads, so renders are
        serialized, and the result is tagged with the panel it was rendered for
        (State.WEATHER_SURF_PANEL). The compositor uses that tag, not CURRENT_PANEL,
        to decide whether the clock layer belongs on top; otherwise a panel switch
        during a slow render showed the clock over the calendar.
        """
        with State.RENDER_LOCK:
            return Update._create_surface(State.CURRENT_PANEL)

    @staticmethod
    def _create_surface(panel: int) -> Image.Image:
        if not State.JSON_DATA and panel != State.PANEL_CALENDAR: return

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

        # 1. Status Indicators
        Update._draw_status_indicators(new_img)

        if panel == State.PANEL_WEATHER:
            # --- Panel 0: Modern Dashboard Layout ---
            try:
                curr, daily = State.JSON_DATA['current']['data'][0], State.JSON_DATA['daily']['data']
                temp_unit = '°C' if METRIC else '°F'

                # Header: City (clock, date, moon and holiday hint live in the time layer)
                draw.text((SURFACE_WIDTH / 2, z(TITLE_Y)), curr['city_name'], font=FONT_STD_BOLD,
                          fill=ACCENT_TEXT, anchor="mm")

                Update._draw_hero_area(draw, new_img, curr, temp_unit)
                Update._draw_stats_grid(draw, new_img, curr, daily, temp_unit)
                df_sun = theme["DATE_FORMAT"]["SUNRISE_SUNSET"]
                sun_times = (convert_timestamp(daily[0]['sunrise_ts'], df_sun),
                             convert_timestamp(daily[0]['sunset_ts'], df_sun))
                Update._draw_hourly(draw, new_img, State.JSON_DATA.get('hourly', {}).get('data', []), sun_times)
                Update._draw_forecast(draw, new_img, daily)

            except Exception as e:
                logger.warning(f"Weather rendering failed: {e}")
                DrawString(draw, "Weather Data Unavailable", FONT_BIG_BOLD, RED, 100).center(1, 0)

        elif panel == State.PANEL_LCD:
            # --- Panel 1: LCD Input Control ---
            Update._draw_lcd_control_panel(draw)

        elif panel == State.PANEL_CALENDAR:
            # --- Panel 2: Monthly Calendar ---
            Update._draw_calendar_panel(new_img)

        # 2. Footer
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
                State.CURRENT_PANEL = State.PANEL_WEATHER
                Update.create_surface()


def get_brightness():
    current_time = time.time()
    current_time = int(convert_timestamp(current_time, '%H'))

    return PWM_DIMMED_DUTY if current_time >= 20 or current_time <= 5 else PWM_DEFAULT_DUTY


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

    # Date with a small moon-phase icon on its right
    draw.text((cx, z(DATE_Y)), date_day_string, font=DATE_FONT, fill=MAIN_FONT_COLOR, anchor="mm")
    moon_img, moon_name = get_moon_image(z(MOONICON_SIZE))
    date_w = draw.textlength(date_day_string, font=DATE_FONT)
    State.TIME_SURF.paste(moon_img, (int(cx + date_w / 2 + z(10)), int(z(DATE_Y) - moon_img.height / 2)), moon_img)

    # Upcoming holiday hint (shared with the calendar panel)
    hint = holiday_hint(datetime.date.today())
    if hint:
        hint = fit_text(draw, hint, FONT_TINY, SURFACE_WIDTH - z(40))
        tw = draw.textlength(hint, font=FONT_TINY)
        x0, r = cx - (tw + z(12)) / 2, z(3)
        y = z(HOLIDAY_Y)
        draw.ellipse([x0, y - r, x0 + 2 * r, y + r], fill=ACCENT_TEXT)
        draw.text((x0 + z(12), y), hint, font=FONT_TINY, fill=ACCENT_TEXT, anchor="lm")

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


def get_moon_image(size):
    """Returns (RGBA image of the current moon phase, phase name). Cached."""
    global LAST_MOON_AGE, LAST_MOON_IMG, LAST_MOON_THEME
    _size = 400
    # Calculate moon 'age' from: https://minkukel.com/en/various/calculating-moon-phase/
    current_secs = (time.time() - NEW_2000) % LUNARSECS
    moon_age = current_secs / LUNARSECS * LUNARDAYS

    # Use lookup - New/Full/First-Last Quarter are allowed 1 day of the lunar cycle each
    moon_string = ""
    for name, lo, hi in MOON_PHASE:
        if lo <= moon_age <= hi:
            moon_string = name

    cache_ok = (abs(moon_age - LAST_MOON_AGE) < 0.02 and LAST_MOON_THEME == (last_theme, size)
                and LAST_MOON_IMG is not None)
    if cache_ok:
        return LAST_MOON_IMG, moon_string

    image = Image.new("RGBA", (_size + 2, _size + 2))
    draw_moon = ImageDraw.Draw(image)
    radius = int(_size / 2)
    lit = MAIN_FONT_COLOR if is_dark(BACKGROUND) else (255, 255, 255)
    dark_side = blend(MAIN_FONT_COLOR, BACKGROUND, 0.75)

    draw_moon.ellipse([(1, 1), (_size, _size)], fill=lit, outline=dark_side, width=12)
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

    image = image.resize((size, size), Image.LANCZOS)
    LAST_MOON_AGE, LAST_MOON_IMG, LAST_MOON_THEME = moon_age, image, (last_theme, size)
    return image, moon_string


def draw_wind_layer(img, angle, y):
    # center the wind direction icon and circle on surface
    DrawImage(img, images['circle'], y, size=30, fillcolor=WHITE).draw_middle_position_icon()
    DrawImage(img, images['arrow'], y, size=30, fillcolor=RED, angle=-angle).draw_middle_position_icon()

    logger.debug(f'wind direction: {angle}')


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
def draw_event(color=RED) -> None:

    pos = pygame.mouse.get_pos()

    size = 20
    radius = int(size / 2)
    new_pos = (int(pos[0] - FIT_SCREEN[0] - (radius * ZOOM)), int(pos[1] - FIT_SCREEN[1] - (radius * ZOOM)))
    DrawImage(State.MOUSE_SURF, images['circle'], size=size, fillcolor=color).draw_absolut_position(new_pos)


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

    # Idle timer for Panel 1
    last_interaction_time = pygame.time.get_ticks()

    while running:
        # Check idle timeout (60 seconds)
        # (not while waiting for the first weather data: the weather panel would be empty)
        if State.CURRENT_PANEL != 0 and State.JSON_DATA and not State.STARTUP_ON_CALENDAR:
            if pygame.time.get_ticks() - last_interaction_time > 60000:
                if State.CURRENT_PANEL == State.PANEL_CALENDAR and not State.CALENDAR.idle_return:
                    # Stay on the calendar, but snap back to the current month
                    if State.CAL_OFFSET != 0:
                        State.CAL_OFFSET = 0
                        Update.create_surface()
                    last_interaction_time = pygame.time.get_ticks()
                else:
                    logger.info("Panel idle timeout reached. Switching back to Weather Panel.")
                    State.CURRENT_PANEL = 0
                    State.CAL_OFFSET = 0
                    Update.create_surface()

        # Redraw the calendar after midnight so "today" stays correct
        if State.CURRENT_PANEL == State.PANEL_CALENDAR and State.CAL_LAST_DATE != datetime.date.today():
            Update.create_surface()

        any_dirty = False


        # 1. Update Weather Layer (if dirty)
        if State.WEATHER_DIRTY:
            State.DISPLAY_SURF.paste(BACKGROUND, [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])
            State.DISPLAY_SURF.paste(State.WEATHER_SURF, (0, 0), State.WEATHER_SURF)
            State.WEATHER_DIRTY = False
            any_dirty = True

        # 2. Update Dynamic Layer (Statusbar, Particles, FPS)
        dynamic_changed = draw_statusbar()

        if SHOW_FPS:
            draw_fps()
            dynamic_changed = True

        if ANIMATION and State.PARTICLES and State.CURRENT_PANEL == State.PANEL_WEATHER:
            State.PARTICLES.move(State.DYNAMIC_SURF, State.PARTICLE_LIST)
            dynamic_changed = True

        if dynamic_changed:
            any_dirty = True

        # 3. Update Time Layer
        time_changed = draw_time_layer()
        if time_changed:
            any_dirty = True

        # 4. Recompose if anything changed
        if any_dirty:
            # Use pre-allocated composition_surf to avoid per-frame allocations
            State.COMPOSITION_SURF.paste(State.DISPLAY_SURF, (0, 0))
            State.COMPOSITION_SURF.paste(State.DYNAMIC_SURF, (0, 0), State.DYNAMIC_SURF)
            if State.WEATHER_SURF_PANEL == State.PANEL_WEATHER:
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
                if State.CURRENT_PANEL == 1:
                    sy = (event.pos[1] - FIT_SCREEN[1])
                    new_hover = None
                    available_height = SURFACE_HEIGHT - 80
                    btn_h = available_height // 3
                    if 40 * ZOOM < sy < (40 + btn_h) * ZOOM:
                        new_hover = 0
                    elif (40 + btn_h) * ZOOM < sy < (40 + 2 * btn_h) * ZOOM:
                        new_hover = 1
                    elif (40 + 2 * btn_h) * ZOOM < sy < (40 + 3 * btn_h) * ZOOM:
                        new_hover = 2

                    if new_hover != State.HOVERED_BUTTON:
                        State.HOVERED_BUTTON = new_hover
                        Update.create_surface()

            elif event.type == pygame.MOUSEBUTTONDOWN:
                last_interaction_time = pygame.time.get_ticks()
                State.USER_INTERACTED = True
                logger.info(f"Pygame received MOUSEBUTTONDOWN: button={event.button}, pos={event.pos}")
                swipe_start_pos = event.pos
                swipe_start_time = pygame.time.get_ticks()
                draw_event()

            elif event.type == pygame.MOUSEBUTTONUP:
                last_interaction_time = pygame.time.get_ticks()
                logger.info(f"Pygame received MOUSEBUTTONUP: button={event.button}, pos={event.pos}")
                if swipe_start_pos:
                    duration = pygame.time.get_ticks() - swipe_start_time
                    dx = event.pos[0] - swipe_start_pos[0]
                    dy = event.pos[1] - swipe_start_pos[1]
                    dist_sq = dx*dx + dy*dy

                    DRAG_THRESHOLD = 20

                    if abs(dx) > State.SWIPE_THRESHOLD and abs(dx) > abs(dy):
                        if dx > 0: # Swipe Right -> Previous Panel
                            State.CURRENT_PANEL = (State.CURRENT_PANEL - 1) % State.MAX_PANELS
                        else: # Swipe Left -> Next Panel
                            State.CURRENT_PANEL = (State.CURRENT_PANEL + 1) % State.MAX_PANELS

                        logger.info(f"Panel changed to {State.CURRENT_PANEL}")

                        # If switching to LCD panel, refresh physical input state
                        if State.CURRENT_PANEL == 1:
                            val = get_physical_monitor_input_value()
                            if val is not None:
                                for i, inp in enumerate(MONITOR_INPUTS):
                                    if inp['value'] == val:
                                        State.LAST_INPUT_INDEX = i
                                        State.HOVERED_BUTTON = i
                                        break

                        Update.create_surface()
                    elif (State.CURRENT_PANEL == State.PANEL_CALENDAR
                          and abs(dy) > State.SWIPE_THRESHOLD and abs(dy) > abs(dx)):
                        # Calendar: swipe up -> next month, swipe down -> previous month
                        State.CAL_OFFSET += 1 if dy < 0 else -1
                        logger.info(f"Calendar month offset: {State.CAL_OFFSET}")
                        Update.create_surface()
                    elif dist_sq < DRAG_THRESHOLD * DRAG_THRESHOLD: # It's a clean tap/click
                        if duration <= 500:
                            if State.CURRENT_PANEL == State.PANEL_CALENDAR:
                                # Tap: jump back to the current month
                                if State.CAL_OFFSET != 0:
                                    State.CAL_OFFSET = 0
                                    Update.create_surface()
                            elif State.CURRENT_PANEL == 1:
                                sy = (event.pos[1] - FIT_SCREEN[1])
                                available_height = SURFACE_HEIGHT - 80
                                btn_h = available_height // 3
                                if 40 * ZOOM < sy < (40 + btn_h) * ZOOM:
                                    switch_monitor_input(0) # HDMI
                                elif (40 + btn_h) * ZOOM < sy < (40 + 2 * btn_h) * ZOOM:
                                    switch_monitor_input(1) # DP
                                elif (40 + 2 * btn_h) * ZOOM < sy < (40 + 3 * btn_h) * ZOOM:
                                    switch_monitor_input(2) # USB-C
                        else:
                            logger.info(f"Click ignored (Long Press). Duration {duration}ms is > 500ms.")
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

if __name__ == '__main__':

    if '--help' in sys.argv:
        print('usage: WeatherPiTFT.py [--help] [--screenshot]')
        print('  --help         show this help message and exit')
        print('  --screenshot   save latest frame to logs/screenshot.png')
        sys.exit()

    try:

        if ANIMATION and config['DISPLAY'].get('PRECIP_ANIMATION', False):
            State.PARTICLES = Particles()
            State.PARTICLE_LIST = State.PARTICLES.create_particle_list()

        images = LazyIcons(ICON_PATH)

        loop()

    except KeyboardInterrupt:

        quit_all()
