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
import requests
from PIL import Image, ImageDraw, ImageFont

from calendar_panel import CalendarPanel, shift_month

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
# --- 3. Configuration & Theme Loading ---
try:
    config_data = open(PATH + 'config.json').read()
    config = json.loads(config_data)
except FileNotFoundError:
    # Fallback to my.config if config.json is missing
    logger.warning("config.json not found, trying my.config")
    config_data = open(PATH + 'my.config').read()
    config = json.loads(config_data)

# Global theme references
theme = None
last_theme = None
ICON_CACHE = {}
BBOX_CACHE = {}
BLACK = DARK_GRAY = WHITE = RED = GREEN = BLUE = YELLOW = ORANGE = VIOLET = None
BACKGROUND = MAIN_FONT_COLOR = COLOR_LIST = None
FONT_SMALL = FONT_SMALL_BOLD = FONT_STD = FONT_STD_BOLD = FONT_BIG = FONT_BIG_BOLD = FONT_HUGE_BOLD = DATE_FONT = CLOCK_FONT = None
DATE_SIZE = CLOCK_SIZE = SMALL_SIZE = STD_SIZE = BIG_SIZE = HUGE_SIZE = None

def load_theme(theme_file):
    global theme, last_theme, BLACK, DARK_GRAY, WHITE, RED, GREEN, BLUE, YELLOW, ORANGE, VIOLET
    global BACKGROUND, MAIN_FONT_COLOR, COLOR_LIST
    global FONT_SMALL, FONT_SMALL_BOLD, FONT_STD, FONT_STD_BOLD, FONT_BIG, FONT_BIG_BOLD, FONT_HUGE_BOLD, DATE_FONT, CLOCK_FONT, TEMP_FONT
    global DATE_SIZE, CLOCK_SIZE, SMALL_SIZE, STD_SIZE, BIG_SIZE, HUGE_SIZE, ICON_CACHE

    if theme_file == last_theme:
        return

    # Clear icon cache on theme change to handle color-filled icons correctly
    ICON_CACHE.clear()

    theme_settings = open(PATH + theme_file).read()
    theme = json.loads(theme_settings)
    last_theme = theme_file

    # --- Colors ---
    BLACK = tuple(theme["COLOR"]["BLACK"])
    DARK_GRAY = tuple(theme["COLOR"]["DARK_GRAY"])
    WHITE = tuple(theme["COLOR"]["WHITE"])
    RED = tuple(theme["COLOR"]["RED"])
    GREEN = tuple(theme["COLOR"]["GREEN"])
    BLUE = tuple(theme["COLOR"]["BLUE"])
    YELLOW = tuple(theme["COLOR"]["YELLOW"])
    ORANGE = tuple(theme["COLOR"]["ORANGE"])
    VIOLET = tuple(theme["COLOR"]["VIOLET"])
    BACKGROUND = tuple(theme["COLOR"]["BACKGROUND"])
    MAIN_FONT_COLOR = tuple(theme["COLOR"]["MAIN_FONT"])
    COLOR_LIST = [BLUE, (BLUE[0], 210, BLUE[2]), (BLUE[0], 100, 255)]

    # --- Fonts ---
    DATE_SIZE = int(theme["FONT"]["DATE_SIZE"] * ZOOM)
    CLOCK_SIZE = int(theme["FONT"]["CLOCK_SIZE"] * ZOOM)
    CLOCK_SIZE += 8 if not PORTRAIT_MODE else 0
    SMALL_SIZE = int(theme["FONT"]["SMALL_SIZE"] * ZOOM)
    STD_SIZE = int(theme["FONT"]["STD_SIZE"] * ZOOM)
    BIG_SIZE = int(theme["FONT"]["BIG_SIZE"] * ZOOM)
    HUGE_SIZE = int(BIG_SIZE * 2.2) # Reverted to 2.2 for Roboto proportionality

    def get_font(name_key, font_size, bold=False):
        font_name = theme["FONT"]["BOLD" if bold else "MEDIUM"]
        if name_key == "MONO": font_name = theme["FONT"]["MONO"]
        return ImageFont.truetype(FONT_PATH + font_name, font_size)

    FONT_SMALL = get_font("MEDIUM", SMALL_SIZE)
    FONT_SMALL_BOLD = get_font("BOLD", SMALL_SIZE, True)
    FONT_STD = get_font("MEDIUM", STD_SIZE)
    FONT_STD_BOLD = get_font("BOLD", STD_SIZE, True)
    FONT_BIG = get_font("MEDIUM", BIG_SIZE)
    FONT_BIG_BOLD = get_font("BOLD", BIG_SIZE, True)
    FONT_HUGE_BOLD = get_font("BOLD", HUGE_SIZE, True)
    DATE_FONT = get_font("BOLD", DATE_SIZE, True)
    CLOCK_FONT = get_font("MONO", CLOCK_SIZE)
    TEMP_FONT = ImageFont.truetype(FONT_PATH + theme["FONT"]["TEMP"], HUGE_SIZE)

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
    LAST_STATUS_STATE = (None, None, None)
    FINAL_IMG = None
    COMPOSITION_SURF = None
    WEATHER_SURF = None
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
load_theme(config["THEME"])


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


# --- 8. Layout Constants (Modern Dashboard) ---
MARGIN = 8
TITLE_Y = 5
HEADER_Y = 25
SUBHEADER_Y = 95
HERO_Y = 115 # Moved up from 130
STATS_Y = 220 # Moved up from 235
MOON_Y = 285 # Moved up from 295
FORECAST_Y = 350 # Moved up from 360
STATUS_AXIS_Y = 460

# Component Sizes
HERO_ICON_SIZE = 95
STATS_ICON_SIZE = 18
FORECAST_ICON_SIZE = 55
MOONICON_SIZE = 45

# Forecast Configuration - Perfectly center 3 blocks
if PORTRAIT_MODE:
    FORECAST_SLICES = 3
else:
    FORECAST_SLICES = 6

FORECAST_INDEX1 = 0
FORECAST_INDEX2 = 1
FORECAST_INDEX3 = 2


FORECAST_INDEX1 = FORECAST_SLICES - 3
FORECAST_INDEX2 = FORECAST_SLICES - 2
FORECAST_INDEX3 = FORECAST_SLICES - 1

def align_right(size):
    return SURFACE_WIDTH - size - 10

def align_left(size):
    return 10

def centered(size):
    return (SURFACE_WIDTH / 2) - (size / 2)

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
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max,precipitation_sum,snowfall_sum",
            "timezone": "auto", "models": config.get('OPEN_METEO_MODELS', 'best_match'),
            "wind_speed_unit": "kmh" if METRIC else "mph", "precipitation_unit": "mm",
            "temperature_unit": "celsius" if METRIC else "fahrenheit"
        }

        logger.info(f'fetching forecast from Open-Meteo: {om_url}')
        om_res = requests.get(om_url, params=om_params, headers=HEADERS, timeout=10)
        om_data = om_res.json()

        if "error" in om_data:
            raise ValueError(f"Open-Meteo Error: {om_data.get('reason')}")

        return Update.transform_hybrid_data(om_data, owm_data)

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
            'stats': {'calls_remaining': 'Unlimited'}
        }

        for i in range(len(daily['time'])):
            d_icon, _ = WMO_MAPPING.get(daily['weather_code'][i], ("unknown", "Unknown"))
            transformed['daily']['data'].append({
                'datetime': daily['time'][i],
                'low_temp': daily['temperature_2m_min'][i], 'high_temp': daily['temperature_2m_max'][i],
                'sunrise_ts': iso_to_timestamp(daily['sunrise'][i]), 'sunset_ts': iso_to_timestamp(daily['sunset'][i]),
                'pop': daily['precipitation_probability_max'][i], 'precip': daily['precipitation_sum'][i],
                'snow': daily['snowfall_sum'][i], 'weather': {'icon': f"{d_icon}d"}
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
    def read_json() -> None:
        """Timer-based background JSON reload."""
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
                is_rain = daily_rain > daily_snow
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
    def _draw_hero_area(draw: ImageDraw.Draw, img: Image.Image, curr: dict, temp_unit: str) -> tuple:
        """
        Draws the main weather icon, temperature, and description.

        Returns:
            tuple: The (x, y) starting position of the text block for vertical alignment.
        """
        temp_val = str(int(curr['temp']))
        unit_str = temp_unit

        # Get actual dimensions for both parts
        temp_bbox = TEMP_FONT.getbbox(temp_val)
        temp_w, temp_h = temp_bbox[2] - temp_bbox[0], temp_bbox[3] - temp_bbox[1]

        unit_bbox = FONT_BIG_BOLD.getbbox(unit_str)
        unit_w = unit_bbox[2] - unit_bbox[0]

        desc_str = curr['weather']['description']
        desc_bbox = FONT_SMALL.getbbox(desc_str)
        desc_w, desc_h = desc_bbox[2] - desc_bbox[0], desc_bbox[3] - desc_bbox[1]

        hero_gap = 15
        total_text_w = temp_w + 5 + unit_w
        total_hero_w = HERO_ICON_SIZE + hero_gap + max(total_text_w, desc_w)
        start_x = (SURFACE_WIDTH - total_hero_w) // 2

        DrawImage(img, images[State.WEATHER_ICON], HERO_Y, size=HERO_ICON_SIZE).left(start_x)
        text_block_x = start_x + HERO_ICON_SIZE + hero_gap

        text_gap = 8
        total_text_h = temp_h + text_gap + desc_h
        text_start_y = HERO_Y + (HERO_ICON_SIZE - total_text_h) // 2

        # Draw temp value and unit
        temp_x = text_block_x - temp_bbox[0]
        DrawString(draw, temp_val, TEMP_FONT, ORANGE, text_start_y - 15).left(temp_x)
        DrawString(draw, unit_str, FONT_BIG_BOLD, ORANGE, text_start_y - 5).left(temp_x + temp_w + 5)

        # Draw description
        DrawString(draw, desc_str, FONT_SMALL, GREEN, text_start_y + temp_h + 10).left(temp_x)

        return (temp_x, temp_h, text_start_y)

    @staticmethod
    def _draw_stats_grid(draw: ImageDraw.Draw, img: Image.Image, curr: dict, daily: list, temp_unit: str) -> None:
        """Draws the 3x2 grid of weather statistics."""
        grid_y = STATS_Y
        row_h = 30
        col_w = SURFACE_WIDTH // 3
        c1, c2, c3 = 10, col_w + 10, (col_w * 2) + 10

        df_sun = theme["DATE_FORMAT"]["SUNRISE_SUNSET"]
        sunrise = convert_timestamp(daily[0]['sunrise_ts'], df_sun)
        sunset = convert_timestamp(daily[0]['sunset_ts'], df_sun)

        # Row 1: Humidity | Rain | Sunrise
        DrawImage(img, images['humidity'], grid_y, size=14).left(c1)
        DrawString(draw, f"{int(curr['rh'])}%", FONT_STD_BOLD, BLUE, grid_y).left(c1 + 18)

        rain_str = f"R:{daily[0]['pop']}%"
        rain_size = DrawString(draw, rain_str, FONT_STD_BOLD, State.PRECIP_COLOR, grid_y).left(c2)

        # Update dynamic animation position (offset slightly from rain text)
        # c2 already accounts for standard margin, left() adds 10*ZOOM more.
        State.ANIME_X = int(10 + c2 + (rain_size[0] / ZOOM) + 5)
        State.ANIME_Y = grid_y + 2

        DrawImage(img, images['sunrise'], grid_y, size=14).left(c3)
        DrawString(draw, sunrise, FONT_STD_BOLD, MAIN_FONT_COLOR, grid_y).left(c3 + 18)

        # Row 2: Wind | Feels Like | Sunset
        grid_y += row_h
        wind_val = f"{curr['wind_cdir']} {int(curr['wind_spd'])}"
        DrawString(draw, f"W:{wind_val}", FONT_STD_BOLD, VIOLET, grid_y).left(c1)
        DrawString(draw, f"FL:{int(curr['app_temp'])}{temp_unit}", FONT_STD_BOLD, YELLOW, grid_y).left(c2)
        DrawImage(img, images['sunset'], grid_y, size=14).left(c3)
        DrawString(draw, sunset, FONT_STD_BOLD, MAIN_FONT_COLOR, grid_y).left(c3 + 18)

    @staticmethod
    def _draw_forecast(draw: ImageDraw.Draw, img: Image.Image, daily: list) -> None:
        """Draws the 3-day weather forecast."""
        df_forecast = theme["DATE_FORMAT"]["FORECAST_DAY"]
        for i in range(3):
            d = daily[i+1]
            ts = convert_timestamp(time.mktime(time.strptime(d['datetime'], '%Y-%m-%d')), df_forecast)
            min_max = f"{int(d['low_temp'])}|{int(d['high_temp'])}"
            idx = [FORECAST_INDEX1, FORECAST_INDEX2, FORECAST_INDEX3][i]

            DrawString(draw, ts, FONT_STD_BOLD, MAIN_FONT_COLOR, FORECAST_Y).center(FORECAST_SLICES, idx)
            DrawImage(img, images.get(d['weather']['icon'], images['unknown']), FORECAST_Y + 18, size=FORECAST_ICON_SIZE).center(FORECAST_SLICES, idx)
            DrawString(draw, min_max, FONT_STD_BOLD, ORANGE, FORECAST_Y + 18 + FORECAST_ICON_SIZE).center(FORECAST_SLICES, idx)

    @staticmethod
    def _draw_lcd_control_panel(draw: ImageDraw.Draw) -> None:
        """Draws the LCD input selection interface."""
        DrawString(draw, "LCD Input Control", FONT_BIG_BOLD, MAIN_FONT_COLOR, HEADER_Y).center(1, 0)
        if State.SWITCHING_INPUT:
            DrawString(draw, "Switching Input...", FONT_BIG_BOLD, YELLOW, 170).center(1, 0)
        else:
            btns = ["HDMI", "DP", "USB-C"]
            header_space, footer_space = 80, 80
            btn_h = (SURFACE_HEIGHT - header_space - footer_space) // len(btns)
            for i, txt in enumerate(btns):
                y_t = header_space + (i * btn_h)
                if State.HOVERED_BUTTON == i:
                    draw.rectangle([20, y_t + 5, SURFACE_WIDTH - 20, y_t + btn_h - 5], fill=WHITE)
                elif State.LAST_INPUT_INDEX == i:
                    draw.rectangle([20, y_t + 5, SURFACE_WIDTH - 20, y_t + btn_h - 5], outline=ORANGE, width=3)

                text_color = BLACK if State.HOVERED_BUTTON == i else WHITE
                draw.text((SURFACE_WIDTH // 2, y_t + btn_h // 2), txt, font=FONT_HUGE_BOLD, fill=text_color, anchor="mm")

    @staticmethod
    def _draw_calendar_panel(img: Image.Image) -> None:
        """Draws the monthly calendar (see calendar_panel.py)."""
        today = datetime.date.today()
        year, month = shift_month(today.year, today.month, State.CAL_OFFSET)
        try:
            State.CALENDAR.render(img, year, month, today=today,
                                  theme_bg=BACKGROUND, theme_text=MAIN_FONT_COLOR)
        except Exception as e:
            logger.warning(f"Calendar rendering failed: {e}")
            DrawString(ImageDraw.Draw(img), "Calendar Unavailable", FONT_BIG_BOLD, RED, 100).center(1, 0)
        State.CAL_LAST_DATE = today

    @staticmethod
    def _draw_footer(draw: ImageDraw.Draw) -> None:
        """Draws the footer status bar with page indicators and IP address."""
        dot_y, dot_spacing, start_x = STATUS_AXIS_Y + 5, 15, 20
        for i in range(State.MAX_PANELS):
            color = WHITE if i == State.CURRENT_PANEL else DARK_GRAY
            draw.ellipse([start_x + i * dot_spacing - 3, dot_y - 3, start_x + i * dot_spacing + 3, dot_y + 3], fill=color)

        DrawString(draw, extract_ip(), FONT_SMALL_BOLD, MAIN_FONT_COLOR, STATUS_AXIS_Y - 5).center(1, 0)

        if config["DISPLAY"]["SHOW_API_STATS"]:
            calls = State.JSON_DATA.get('stats', {}).get('calls_remaining', 'N/A')
            DrawString(draw, str(calls), FONT_SMALL_BOLD, BLUE, STATUS_AXIS_Y).left(10)

    @staticmethod
    def create_surface() -> Image.Image:
        """Main rendering method for the weather and control panels."""
        if not State.JSON_DATA and State.CURRENT_PANEL != State.PANEL_CALENDAR: return

        # Handle Dynamic Theme Switching
        if config.get('DYNAMIC_THEME'):
            try:
                daily = State.JSON_DATA['daily']['data'][0]
                now = time.time()
                is_day = daily['sunrise_ts'] <= now <= daily['sunset_ts']
                new_theme = config['DAY_THEME'] if is_day else config['NIGHT_THEME']
                load_theme(new_theme)
            except (KeyError, IndexError, TypeError):
                pass

        new_img = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
        draw = ImageDraw.Draw(new_img)

        if GRID_SIZE: draw_grid(new_img)

        # 1. Status Indicators
        Update._draw_status_indicators(new_img)

        if State.CURRENT_PANEL == 0:
            # --- Panel 0: Modern Dashboard Layout ---
            try:
                curr, daily = State.JSON_DATA['current']['data'][0], State.JSON_DATA['daily']['data']
                temp_unit = '°C' if METRIC else '°F'

                # Header: City Only
                DrawString(draw, curr['city_name'], FONT_STD_BOLD, GREEN, TITLE_Y).center(1, 0)

                # Hero Area
                Update._draw_hero_area(draw, new_img, curr, temp_unit)

                # Stats Grid
                Update._draw_stats_grid(draw, new_img, curr, daily, temp_unit)

                # Moon Phase
                draw_moon_layer(new_img, MOON_Y, MOONICON_SIZE)

                # Forecast
                Update._draw_forecast(draw, new_img, daily)

            except Exception as e:
                logger.warning(f"Weather rendering failed: {e}")
                DrawString(draw, "Weather Data Unavailable", FONT_BIG_BOLD, RED, 100).center(1, 0)

        elif State.CURRENT_PANEL == 1:
            # --- Panel 1: LCD Input Control ---
            Update._draw_lcd_control_panel(draw)

        elif State.CURRENT_PANEL == State.PANEL_CALENDAR:
            # --- Panel 2: Monthly Calendar ---
            Update._draw_calendar_panel(new_img)

        # 2. Footer
        Update._draw_footer(draw)

        State.WEATHER_SURF, State.WEATHER_DIRTY = new_img, True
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
        # First-time fetch synchronously to ensure we have data immediately
        Update.initialize_hardware()
        try:
            # 1. OWM Current
            owm_key = config.get('OPENWEATHERMAP_API_KEY')
            owm_data = None
            if owm_key and owm_key != "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx":
                owm_url = "https://api.openweathermap.org/data/2.5/weather"
                owm_params = {
                    "lat": config['LATITUDE'],
                    "lon": config['LONGITUDE'],
                    "appid": owm_key,
                    "units": "metric" if METRIC else "imperial"
                }
                logger.info('Initial synchronous fetch from OWM')
                owm_res = requests.get(owm_url, params=owm_params, timeout=10)
                if owm_res.status_code == 200:
                    owm_data = owm_res.json()

            # 2. Open-Meteo Forecast
            om_url = "https://api.open-meteo.com/v1/forecast"
            om_params = {
                "latitude": config['LATITUDE'],
                "longitude": config['LONGITUDE'],
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,wind_direction_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max,precipitation_sum,snowfall_sum",
                "timezone": "auto",
                "models": config.get('OPEN_METEO_MODELS', 'best_match'),
                "wind_speed_unit": "kmh" if METRIC else "mph",
                "precipitation_unit": "mm",
                "temperature_unit": "celsius" if METRIC else "fahrenheit"
            }

            logger.info(f'Initial synchronous fetch from: {om_url}')
            om_res = requests.get(om_url, params=om_params, headers=HEADERS, timeout=10)
            om_data = om_res.json()

            if "error" not in om_data:
                transformed = Update.transform_hybrid_data(om_data, owm_data)
                with open(LOG_PATH + 'latest_weather.json', 'w+') as outputfile:
                    json.dump(transformed, outputfile, indent=2, sort_keys=True)
                logger.info('Initial hybrid json file saved')
        except Exception as e:
            logger.warning(f"Initial hybrid fetch failed: {e}")

        Update.update_json()
        Update.read_json()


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

def draw_time_layer() -> bool:
    timestamp = time.time()

    date_day_string = convert_timestamp(timestamp, theme["DATE_FORMAT"]["DATE"])
    date_time_string = convert_timestamp(timestamp, theme["DATE_FORMAT"]["TIME"])

    if date_day_string == State.LAST_DATE_STR and date_time_string == State.LAST_TIME_STR:
        return False

    State.LAST_DATE_STR = date_day_string
    State.LAST_TIME_STR = date_time_string

    logger.debug(f'Day: {date_day_string}')
    logger.debug(f'Time: {date_time_string}')

    State.TIME_SURF.paste((0, 0, 0, 0), [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])
    draw = ImageDraw.Draw(State.TIME_SURF)


    if PORTRAIT_MODE:
        CLOCK_STR_AXIS_Y = HEADER_Y
        DrawString(draw, date_time_string, CLOCK_FONT, MAIN_FONT_COLOR, CLOCK_STR_AXIS_Y).center(1, 0)
        DATE_STR_AXIS_Y = SUBHEADER_Y
        DrawString(draw, date_day_string, DATE_FONT, MAIN_FONT_COLOR, DATE_STR_AXIS_Y).center(1, 0)
    else:
        CLOCK_STR_AXIS_Y = HEADER_Y
        DrawString(draw, date_time_string, CLOCK_FONT, MAIN_FONT_COLOR, CLOCK_STR_AXIS_Y).center(1, 0)
        DATE_STR_AXIS_Y = TITLE_Y
        DrawString(draw, date_day_string, FONT_STD, MAIN_FONT_COLOR, DATE_STR_AXIS_Y).center(1, 0)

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


def draw_moon_layer(img, y, size):
    global LAST_MOON_AGE, LAST_MOON_IMG, LAST_MOON_THEME
    _size = 1000
    # Porting from @gavin-ridgway 's change
    timestamp = time.time()

    # Calculate moon 'age' from: https://minkukel.com/en/various/calculating-moon-phase/
    total_secs = timestamp - NEW_2000
    current_secs = total_secs % LUNARSECS
    current_frac = current_secs / LUNARSECS
    moon_age = current_frac * LUNARDAYS

    # Use lookup - New/Full/First-Last Quarter are allowed 1 day of the lunar cycle each
    moon_string = ""
    for p in range(len(MOON_PHASE)):
        if (moon_age >= MOON_PHASE[p][1]) and (moon_age <= MOON_PHASE[p][2]):
            moon_string = MOON_PHASE[p][0]

    if abs(moon_age - LAST_MOON_AGE) < 0.02 and LAST_MOON_THEME == last_theme and LAST_MOON_IMG:
        image = LAST_MOON_IMG
    else:
        image = Image.new("RGBA", (_size + 2, _size + 2))
        draw_moon = ImageDraw.Draw(image)

        radius = int(_size / 2)

        # draw full moon
        draw_moon.ellipse([(1, 1), (_size, _size)], fill=WHITE)

        # draw dark side of the moon
        theta = moon_age / (LUNARDAYS / 2) * math.pi
        sum_x = sum_length = 0

        for _y in range(-radius, radius, 1):
            alpha = math.acos(_y / radius)
            x = radius * math.sin(alpha)
            length = radius * math.cos(theta) * math.sin(alpha)

            if moon_age < (LUNARDAYS / 2):
                start = (radius - x, radius + _y)
                end = (radius + length, radius + _y)
            else:
                start = (radius - length, radius + _y)
                end = (radius + x, radius + _y)

            draw_moon.line((start, end), fill=DARK_GRAY)

            sum_x += 2 * x
            sum_length += end[0] - start[0]

        logger.debug(f'moon phase age: {moon_age} percentage: {round(100 - (sum_length / sum_x) * 100, 1)}')
        image = image.resize((size, size), Image.LANCZOS if AA else Image.BILINEAR)
        LAST_MOON_AGE = moon_age
        LAST_MOON_IMG = image
        LAST_MOON_THEME = last_theme

    draw = ImageDraw.Draw(img)
    MoonString = DrawString(draw, moon_string, FONT_SMALL, MAIN_FONT_COLOR, y + size)
    if PORTRAIT_MODE:
        x = centered(size)
        MoonString.center(3,1)
    else:
        x = align_right(size)
        MoonString.right()

    img.paste(image, (int(x), int(y)), image)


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
    DrawString(draw, str(int(clock.get_fps())), FONT_SMALL_BOLD, RED, STATUS_AXIS_Y).left(40)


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
        if State.CURRENT_PANEL != 0:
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

        if ANIMATION and State.PARTICLES and State.CURRENT_PANEL != State.PANEL_CALENDAR:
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
            if State.CURRENT_PANEL == 0:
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

        if ANIMATION:
            State.PARTICLES = Particles()
            State.PARTICLE_LIST = State.PARTICLES.create_particle_list()

        images = image_factory(ICON_PATH)

        loop()

    except KeyboardInterrupt:

        quit_all()
