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

try:
    from luma.core.device import linux_framebuffer
except ImportError:
    linux_framebuffer = None

try:
    from rpi_hardware_pwm import HardwarePWM
except ImportError:
    HardwarePWM = None

PATH = sys.path[0] + '/'
ICON_PATH = PATH + '/icons/'
FONT_PATH = PATH + '/fonts/'
LOG_PATH = PATH + '/logs/'

# create logger
logger = logging.getLogger(__package__)
logging.getLogger("PIL").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logger.setLevel(logging.INFO)

# create console handler and set level to debug
ch = logging.StreamHandler()
ch.setLevel(logging.INFO)

# create formatter
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

# add formatter to ch
ch.setFormatter(formatter)

# add ch to logger
logger.addHandler(ch)

config_data = open(PATH + 'config.json').read()
config = json.loads(config_data)

theme_config = config["THEME"]

theme_settings = open(PATH + theme_config).read()
theme = json.loads(theme_settings)

SERVER = config['WEATHERBIT_URL']
HEADERS = {}
WEATHERBIT_COUNTRY = config['WEATHERBIT_COUNTRY']
WEATHERBIT_LANG = config['WEATHERBIT_LANGUAGE']
WEATHERBIT_POSTALCODE = config['WEATHERBIT_POSTALCODE']
WEATHERBIT_CITYID = config['WEATHERBIT_CITYID']
WEATHERBIT_HOURS = config['WEATHERBIT_HOURS']
WEATHERBIT_DAYS = config['WEATHERBIT_DAYS']
METRIC = config['LOCALE']['METRIC']

locale.setlocale(locale.LC_ALL, (config['LOCALE']['ISO'], 'UTF-8'))

THREADS = []

device = None
WEATHERBIT_IO_KEY = config.get('WEATHERBIT_IO_KEY', '')

# Rendering Optimization State
weather_dirty = True
last_time_string = ""
last_date_string = ""
last_status_state = (None, None, None) # (CONNECTION, UPDATING, READING)
final_img = None

try:
    # if you do local development you can add a mock server (e.g. from postman.io our your homebrew solution)
    # simple add this variables to your config.json to save api-requests
    # or to create your own custom test data for your own dashboard views)
    if config['ENV'] == 'DEV':
        SERVER = config['MOCKSERVER_URL']
        WEATHERBIT_IO_KEY = config['WEATHERBIT_DEV_KEY']
        HEADERS = {'X-Api-Key': f'{config["MOCKSERVER_API_KEY"]}'}

    elif config['ENV'] == 'STAGE':
        WEATHERBIT_IO_KEY = config['WEATHERBIT_DEV_KEY']

    elif config['ENV'] == 'Pi':
        LOG_PATH = '/mnt/ramdisk/'
        WEATHERBIT_IO_KEY = config['WEATHERBIT_IO_KEY']

        # Initialize luma.core linux_framebuffer device
        fb_device = config['DISPLAY']['FRAMEBUFFER'] or "/dev/fb1"
        device = linux_framebuffer(fb_device)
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
    logger.warning(f"Configuration failed: {e}")
    # Continue to allow running on macOS even if Pi-specific config fails


def quit_all():
    if device:
        try:
            device.hide()
            device.clear()
        except Exception:
            pass

    if config['ENV'] == 'Pi':
        try:
            os.system('setterm -cursor on > /dev/tty1')
            if os.path.exists('/sys/class/graphics/fbcon/cursor_blink'):
                os.system('echo 1 | sudo tee /sys/class/graphics/fbcon/cursor_blink > /dev/null')
        except Exception:
            pass

    if PWM:
        pwm.stop()
        backlight_path = "/sys/class/backlight/soc:backlight/brightness"
        if os.path.exists(backlight_path):
            os.system(f"echo 1 | sudo tee {backlight_path}")

    pygame.display.quit()
    pygame.quit()

    global THREADS

    for thread in THREADS:
        logger.info(f'Thread killed {thread}')
        thread.cancel()
        thread.join()

    sys.exit()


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
        # Linux input_event struct format for 64-bit (arm64): 2 longs, 2 shorts, 1 int
        self.struct_format = 'llHHI'
        self.event_size = struct.calcsize(self.struct_format)
        self.abs_x = 0
        self.abs_y = 0

    def run(self):
        if not self.device_path or not os.path.exists(self.device_path):
            return

        logger.info(f"Starting raw input listener on {self.device_path}")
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

                    # EV_KEY (1)
                    if ev_type == 1:
                        # BTN_LEFT (272) or BTN_TOUCH (330)
                        if code in [272, 330]:
                            pos = (self.abs_x, self.abs_y)
                            if value == 1: # Pressed
                                logger.info(f"Raw Input: Pressed at {pos}")
                                pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {'pos': pos, 'button': 1}))
                            elif value == 0: # Released
                                logger.info(f"Raw Input: Released at {pos}")
                                pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, {'pos': pos, 'button': 1}))
        except Exception as e:
            logger.error(f"Raw input listener crashed: {e}")


PWM = config['DISPLAY']['PWM']
PWM_CLOCK = config['DISPLAY']['PWM_CLOCK']
PWM_DIMMED_DUTY = config['DISPLAY']['PWM_DIMMED_DUTY']
PWM_DEFAULT_DUTY = config['DISPLAY']['PWM_DEFAULT_DUTY']

def gpio_to_channel(num):
    # reference
    # https://github.com/dotnet/iot/blob/main/Documentation/raspi-pwm.md
    chann = {
        12: 0,
        18: 0,
        13: 1,
        19: 1,
    }
    return chann.get(num, -1)

if PWM and HardwarePWM:
    chann = gpio_to_channel(PWM)
    backlight_path = "/sys/class/backlight/soc:backlight/brightness"

    if chann == -1:
        logger.warning(f'PIN {PWM} does not support PWM feature')
        PWM = False
    elif not os.path.exists(backlight_path):
        logger.info(f'Backlight control file not found at {backlight_path}. Skipping PWM.')
        PWM = False
    else:
        logger.info(f'set PWM for brightness control to PIN {PWM}')
        os.system(f"echo 0 | sudo tee {backlight_path}")
        pwm = HardwarePWM(pwm_channel=chann, hz=int(PWM_CLOCK))
        pwm.start(100)
else:
    if PWM and not HardwarePWM:
        logger.warning('PWM requested but HardwarePWM library not found')
    PWM = False
    logger.info('no PWM for brightness control configured')


# display settings from theme config
DISPLAY_WIDTH = int(config["DISPLAY"]["WIDTH"])
DISPLAY_HEIGHT = int(config["DISPLAY"]["HEIGHT"])

# If luma device is present, override DISPLAY_WIDTH/HEIGHT with actual hardware dimensions
if device:
    DISPLAY_WIDTH = device.width
    DISPLAY_HEIGHT = device.height
    logger.info(f"Overriding DISPLAY_WIDTH/HEIGHT from luma device: {DISPLAY_WIDTH}x{DISPLAY_HEIGHT}")

# the drawing area to place all text and img on
SURFACE_WIDTH = int(config["DISPLAY"]["WIDTH"])
SURFACE_HEIGHT = int(config["DISPLAY"]["HEIGHT"])

USE_NATIVE = device

# --- Pygame Initialization Prep ---
INPUT_DEVICE = None
if config['ENV'] == 'Pi':
    # Auto-discover input device for manual capture
    if os.path.exists('/dev/input'):
        for dev in sorted(os.listdir('/dev/input')):
            if dev.startswith('event'):
                INPUT_DEVICE = f"/dev/input/{dev}"
                logger.info(f"Input device identified for manual listener: {INPUT_DEVICE}")
                break

    # Use dummy driver to avoid 'fbcon not available' errors
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    if config['DISPLAY'].get('FRAMEBUFFER'):
        os.environ["SDL_FBDEV"] = config['DISPLAY']['FRAMEBUFFER']
else:
    if "SDL_VIDEODRIVER" in os.environ:
        del os.environ["SDL_VIDEODRIVER"]

# We need a pygame display for info and events
pygame.display.init()
pygame.mixer.quit()
pygame.font.init()

if USE_NATIVE:
    SURFACE_WIDTH = DISPLAY_WIDTH
    SURFACE_HEIGHT = DISPLAY_HEIGHT
    logger.info(f"Using native pygame resolution: {DISPLAY_WIDTH}x{DISPLAY_HEIGHT}")

SCALE = float(DISPLAY_WIDTH / SURFACE_WIDTH)
ZOOM = 1

FPS = config['DISPLAY']['FPS']
SHOW_FPS = config['DISPLAY']['SHOW_FPS']
AA = config['DISPLAY']['AA']
ANIMATION = config['DISPLAY']['ANIMATION']
GRID_SIZE = config['DISPLAY']['GRID_SIZE']


if not USE_NATIVE:
    # correction for 1:1 displays like hyperpixel4 square
    if DISPLAY_WIDTH / DISPLAY_HEIGHT == 1:
        logger.info(f'square display configuration detected')
        square_width = int(DISPLAY_WIDTH / float(4 / 3))
        SCALE = float(square_width / SURFACE_WIDTH)

        logger.info(f'scale and display correction caused by square display')
        logger.info(f'DISPLAY_WIDTH: {square_width} new SCALE: {SCALE}')

    # check if a landscape display is configured
    if DISPLAY_WIDTH > DISPLAY_HEIGHT:
        logger.info(f'landscape display configuration detected')
        SCALE = float(DISPLAY_HEIGHT / SURFACE_HEIGHT)

        logger.info(f'scale and display correction caused by landscape display')
        logger.info(f'DISPLAY_HEIGHT: {DISPLAY_HEIGHT} new SCALE: {SCALE}')

    # zoom the application surface rendering to display size scale
    if SCALE != 1:
        ZOOM = SCALE

        if DISPLAY_HEIGHT < SURFACE_HEIGHT:
            logger.info('screen smaller as surface area - zooming smaller')
            SURFACE_HEIGHT = DISPLAY_HEIGHT
            SURFACE_WIDTH = int(SURFACE_HEIGHT / (4 / 3))
            logger.info(f'surface correction caused by small display')
            if DISPLAY_WIDTH == DISPLAY_HEIGHT:
                logger.info('small and square')
                ZOOM = round(ZOOM, 2)
            else:
                ZOOM = round(ZOOM, 1)
            logger.info(f'zoom correction caused by small display')
        else:
            logger.info('screen bigger as surface area - zooming bigger')
            SURFACE_WIDTH = int(240 * ZOOM)
            SURFACE_HEIGHT = int(320 * ZOOM)
            logger.info(f'surface correction caused by bigger display')

        logger.info(f'SURFACE_WIDTH: {SURFACE_WIDTH} SURFACE_HEIGHT: {SURFACE_HEIGHT} ZOOM: {ZOOM}')

FIT_SCREEN = (int((DISPLAY_WIDTH - SURFACE_WIDTH) / 2), int((DISPLAY_HEIGHT - SURFACE_HEIGHT) / 2))
PORTRAIT_MODE = (SURFACE_HEIGHT > SURFACE_WIDTH)

pygame.mouse.set_visible(config['DISPLAY']['MOUSE'])
pygame.display.set_caption('WeatherPiTFT')

# Pygame Window (Dummy on Pi, Visible on Mac)
if config['ENV'] == 'Pi':
    # In headless mode, we keep it at 1x1 to not interfere with Luma
    pygame.display.set_mode((1, 1))
else:
    pygame.display.set_mode((DISPLAY_WIDTH, DISPLAY_HEIGHT))
    pygame.display.flip()

    # Force SDL to attempt to grab input focus
    pygame.event.set_grab(True)
    pygame.event.set_grab(False)

BACKGROUND = tuple(theme["COLOR"]["BACKGROUND"])
MAIN_FONT_COLOR = tuple(theme["COLOR"]["MAIN_FONT"])
BLACK = tuple(theme["COLOR"]["BLACK"])
DARK_GRAY = tuple(theme["COLOR"]["DARK_GRAY"])
WHITE = tuple(theme["COLOR"]["WHITE"])
RED = tuple(theme["COLOR"]["RED"])
GREEN = tuple(theme["COLOR"]["GREEN"])
BLUE = tuple(theme["COLOR"]["BLUE"])
LIGHT_BLUE = tuple((BLUE[0], 210, BLUE[2]))
DARK_BLUE = tuple((BLUE[0], 100, 255))
YELLOW = tuple(theme["COLOR"]["YELLOW"])
ORANGE = tuple(theme["COLOR"]["ORANGE"])
VIOLET = tuple(theme["COLOR"]["VIOLET"])
COLOR_LIST = [BLUE, LIGHT_BLUE, DARK_BLUE]

# PIL Images instead of pygame surfaces
display_surf = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
dynamic_surf = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
time_surf = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
mouse_surf = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), (0, 0, 0, 0))
weather_surf = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)

clock = pygame.time.Clock()

logger.info(f'display with {DISPLAY_WIDTH}px width and {DISPLAY_HEIGHT}px height is set to {FPS} FPS with AA {AA}')

FONT_MEDIUM = theme["FONT"]["MEDIUM"]
FONT_BOLD = theme["FONT"]["BOLD"]
FONT_MONO = theme["FONT"]["MONO"]
DATE_SIZE = int(theme["FONT"]["DATE_SIZE"] * ZOOM)
CLOCK_SIZE = int(theme["FONT"]["CLOCK_SIZE"] * ZOOM)
CLOCK_SIZE += 8 if not PORTRAIT_MODE else 0
SMALL_SIZE = int(theme["FONT"]["SMALL_SIZE"] * ZOOM)
STD_SIZE = int(theme["FONT"]["STD_SIZE"] * ZOOM)
BIG_SIZE = int(theme["FONT"]["BIG_SIZE"] * ZOOM)

FONT_SMALL = ImageFont.truetype(FONT_PATH + FONT_MEDIUM, SMALL_SIZE)
FONT_SMALL_BOLD = ImageFont.truetype(FONT_PATH + FONT_BOLD, SMALL_SIZE)
FONT_STD = ImageFont.truetype(FONT_PATH + FONT_MEDIUM, STD_SIZE)
FONT_STD_BOLD = ImageFont.truetype(FONT_PATH + FONT_BOLD, STD_SIZE)
FONT_BIG = ImageFont.truetype(FONT_PATH + FONT_MEDIUM, BIG_SIZE)
FONT_BIG_BOLD = ImageFont.truetype(FONT_PATH + FONT_BOLD, BIG_SIZE)
DATE_FONT = ImageFont.truetype(FONT_PATH + FONT_BOLD, DATE_SIZE)
CLOCK_FONT = ImageFont.truetype(FONT_PATH + FONT_MONO, CLOCK_SIZE)

WEATHERICON = 'unknown'

FORECASTICON_DAY_1 = 'unknown'
FORECASTICON_DAY_2 = 'unknown'
FORECASTICON_DAY_3 = 'unknown'

CONNECTION_ERROR = True
REFRESH_ERROR = True
PATH_ERROR = True
PRECIPTYPE = 'NULL'
PRECIPCOLOR = WHITE

CONNECTION = False
READING = False
UPDATING = False

JSON_DATA = {}


def image_factory(image_path):
    result = {}
    for img in os.listdir(image_path):
        image_id = img.split('.')[0]
        if image_id == "":
            pass
        else:
            result[image_id] = Image.open(image_path + img)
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

    def move(self, img, particle_list):
        # Process each snow flake in the list
        self.image = Image.new("RGBA", (self.size, self.size), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)

        if not PRECIPTYPE == config['LOCALE']['PRECIP_STR']:

            for i in range(len(particle_list)):

                particle = particle_list[i]
                x, y, w, h, speed, color, direct = particle

                # Draw the snow flake
                if PRECIPTYPE == config['LOCALE']['RAIN_STR']:
                    self.draw.rectangle([x, y, x + w, y + h], fill=color)
                else:
                    self.draw.rectangle([x, y, x + 2, y + 2], fill=PRECIPCOLOR)

                # Move the snow flake down one pixel
                particle_list[i][1] += speed if PRECIPTYPE == config['LOCALE']['RAIN_STR'] else 1
                if random.choice([True, False]):
                    if PRECIPTYPE == config['LOCALE']['SNOW_STR']:
                        particle_list[i][0] += 1 if direct else 0

                # If the snow flake has moved off the bottom of the screen
                if particle_list[i][1] > self.size:
                    # Reset it just above the top
                    y -= self.size
                    particle_list[i][1] = y
                    # Give it a new x position
                    x = random.randrange(0, self.size)
                    particle_list[i][0] = x

            img.paste(self.image, (int(ANIME_AXIS_X * ZOOM), int(ANIME_AXIS_Y * ZOOM)), self.image)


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
        bbox = self.font.getbbox(self.string)
        self.size = (bbox[2] - bbox[0], bbox[3] - bbox[1])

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
        self.image = image
        if y:
            self.y = int(y * ZOOM)

        self.img_size = self.image.size
        self.size = int(size * ZOOM)
        self.angle = angle
        self.img = img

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

    @staticmethod
    def fill(image, fillcolor: tuple):
        """converts the color on an mono colored icon using PIL"""
        if image.mode != 'RGBA':
            image = image.convert('RGBA')

        data = image.getdata()
        new_data = []
        r, g, b = fillcolor
        for item in data:
            if item[3] > 5:
                new_data.append((r, g, b, item[3]))
            else:
                new_data.append(item)
        image.putdata(new_data)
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

        if self.fillcolor:
            self.image = self.fill(self.image, self.fillcolor)

        if draw_y is None:
            draw_y = self.y

        # Use PIL's paste with alpha mask for correct blending
        if self.image.mode == 'RGBA':
            self.img.paste(self.image, (int(draw_x), int(draw_y)), self.image)
        else:
            self.img.paste(self.image, (int(draw_x), int(draw_y)))


MARGIN = 10
TITLE_AXIS_Y = 0
TITLE_SIZE = 20
MAIN1_AXIS_Y = TITLE_AXIS_Y + TITLE_SIZE + 10
MAIN1_HEIGHT = 100
MAIN2_AXIS_Y = MAIN1_AXIS_Y + MAIN1_HEIGHT + MARGIN
MAIN2_HEIGHT = 100
MAIN3_AXIS_Y = MAIN2_AXIS_Y + MAIN2_HEIGHT + MARGIN
STATUS_AXIS_Y = SURFACE_HEIGHT - 20

FORECAST_DATE_HEIGHT = 20
FORECAST_ICON_SIZE = 60
FORECAST_TEMP_HEIGHT = 20
FORECAST_HEIGHT = FORECAST_DATE_HEIGHT + FORECAST_ICON_SIZE + FORECAST_TEMP_HEIGHT
FORECAST_AXIS_Y = STATUS_AXIS_Y - FORECAST_HEIGHT - MARGIN
FORECAST_DATE_AXIS_Y = FORECAST_AXIS_Y
FORECAST_ICON_AXIS_Y = FORECAST_AXIS_Y + FORECAST_DATE_HEIGHT
FORECAST_TEMP_AXIS_Y = FORECAST_ICON_AXIS_Y + FORECAST_ICON_SIZE

if PORTRAIT_MODE:
    FORECAST_SLICES = 3
    TEMP_OUT_AXIS_Y = MAIN2_AXIS_Y + 20
    ANIME_AXIS_X = SURFACE_WIDTH - 25 - 10
    ANIME_AXIS_Y = MAIN2_AXIS_Y + 10
    MOONICON_AXIS_Y = MAIN3_AXIS_Y
    WEATHERICON_SIZE = 90
    MOONICON_SIZE = 70
    WEATHERICON_AXIS_Y = MAIN1_AXIS_Y + (MAIN1_HEIGHT - WEATHERICON_SIZE)
else:
    FORECAST_SLICES = 6
    TEMP_OUT_AXIS_Y = FORECAST_AXIS_Y - 20
    ANIME_AXIS_X = 10
    ANIME_AXIS_Y = TEMP_OUT_AXIS_Y + 20 + 40 + MARGIN
    MOONICON_AXIS_Y = MAIN1_AXIS_Y + 10
    WEATHERICON_SIZE = 90
    MOONICON_SIZE = 90
    WEATHERICON_AXIS_Y = MAIN1_AXIS_Y + (MAIN1_HEIGHT - WEATHERICON_SIZE)

FORECAST_INDEX1 = FORECAST_SLICES - 3
FORECAST_INDEX2 = FORECAST_SLICES - 2
FORECAST_INDEX3 = FORECAST_SLICES - 1

def align_right(size):
    return SURFACE_WIDTH - size - 10

def align_left(size):
    return 10

def centered(size):
    return (SURFACE_WIDTH / 2) - (size / 2)

class Update(object):

    @staticmethod
    def update_json():

        if PWM:
            brightness = get_brightness()
            pwm.change_duty_cycle(brightness)
            logger.info(f'set brightness: {brightness}, pwm configured: {PWM}')

        global THREADS, CONNECTION_ERROR, CONNECTION

        thread = threading.Timer(config["TIMER"]["UPDATE"], Update.update_json)

        thread.start()

        THREADS.append(thread)

        CONNECTION = pygame.time.get_ticks() + 1500  # 1.5 seconds

        if config.get('ENV') == 'Sim':
            logger.info("API Updates are DISABLED in Sim mode. Using local JSON data.")
            return

        try:

            current_endpoint = f'{SERVER}/current'
            daily_endpoint = f'{SERVER}/forecast/daily'
            stats_endpoint = f'{SERVER}/subscription/usage'
            units = 'M' if METRIC else 'I'

            logger.info(f'connecting to server: {SERVER}')

            if WEATHERBIT_CITYID:
                options = str(f'&city_id={WEATHERBIT_CITYID}'
                              f'&lang={WEATHERBIT_LANG}'
                              f'&units={units}')
            else:
                options = str(f'&postal_code={WEATHERBIT_POSTALCODE}'
                              f'&country={WEATHERBIT_COUNTRY}'
                              f'&lang={WEATHERBIT_LANG}'
                              f'&units={units}')


            current_request_url = str(f'{current_endpoint}?key={WEATHERBIT_IO_KEY}{options}')
            daily_request_url = str(f'{daily_endpoint}?key={WEATHERBIT_IO_KEY}{options}&days={WEATHERBIT_DAYS}')
            stats_request_url = str(f'{stats_endpoint}?key={WEATHERBIT_IO_KEY}')

            current_data = requests.get(current_request_url, headers=HEADERS).json()
            daily_data = requests.get(daily_request_url, headers=HEADERS).json()
            stats_data = requests.get(stats_request_url, headers=HEADERS).json()

            data = {
                'current': current_data,
                'daily': daily_data,
                'stats': stats_data
            }

            with open(LOG_PATH + 'latest_weather.json', 'w+') as outputfile:
                json.dump(data, outputfile, indent=2, sort_keys=True)

            logger.info('json file saved')

            CONNECTION_ERROR = False

        except (requests.HTTPError, requests.ConnectionError) as update_ex:

            CONNECTION_ERROR = True

            logger.warning(f'Connection ERROR: {update_ex}')

    @staticmethod
    def read_json():

        global THREADS, JSON_DATA, REFRESH_ERROR, READING

        thread = threading.Timer(config["TIMER"]["RELOAD"], Update.read_json)

        thread.start()

        THREADS.append(thread)

        READING = pygame.time.get_ticks() + 1500  # 1.5 seconds

        try:

            data = open(LOG_PATH + 'latest_weather.json').read()

            new_json_data = json.loads(data)

            logger.info('json file read by module')
            logger.info(f'{new_json_data}')

            JSON_DATA = new_json_data

            REFRESH_ERROR = False

        except IOError as read_ex:

            REFRESH_ERROR = True

            logger.warning(f'ERROR - json file read by module: {read_ex}')

        Update.icon_path()

    @staticmethod
    def icon_path():

        global WEATHERICON, FORECASTICON_DAY_1, \
            FORECASTICON_DAY_2, FORECASTICON_DAY_3, PRECIPTYPE, PRECIPCOLOR, UPDATING

        icon_extension = '.png'

        updated_list = []

        icon = JSON_DATA['current']['data'][0]['weather']['icon']

        forecast_icon_1 = JSON_DATA['daily']['data'][1]['weather']['icon']
        forecast_icon_2 = JSON_DATA['daily']['data'][2]['weather']['icon']
        forecast_icon_3 = JSON_DATA['daily']['data'][3]['weather']['icon']

        forecast = (str(icon), str(forecast_icon_1), str(forecast_icon_2), str(forecast_icon_3))

        logger.debug(forecast)

        logger.debug(f'validating path: {forecast}')

        for icon in forecast:

            if os.path.isfile(ICON_PATH + icon + icon_extension):

                logger.debug(f'TRUE : {icon}')

                updated_list.append(icon)

            else:

                logger.warning(f'FALSE : {icon}')

                updated_list.append('unknown')

        WEATHERICON = updated_list[0]
        FORECASTICON_DAY_1 = updated_list[1]
        FORECASTICON_DAY_2 = updated_list[2]
        FORECASTICON_DAY_3 = updated_list[3]

        global PATH_ERROR

        if any("unknown" in s for s in updated_list):

            PATH_ERROR = True

        else:

            PATH_ERROR = False

        logger.info(f'update path for icons: {updated_list}')

        Update.get_precip_type()

    @staticmethod
    def get_precip_type():

        global JSON_DATA, PRECIPCOLOR, PRECIPTYPE

        pop = int(JSON_DATA['daily']['data'][0]['pop'])
        rain = float(JSON_DATA['daily']['data'][0]['precip'])
        snow = float(JSON_DATA['daily']['data'][0]['snow'])

        if pop == 0:

            PRECIPTYPE = config['LOCALE']['PRECIP_STR']
            PRECIPCOLOR = GREEN

        else:

            if pop > 0 and rain > snow:

                PRECIPTYPE = config['LOCALE']['RAIN_STR']
                PRECIPCOLOR = BLUE

            elif pop > 0 and snow > rain:

                PRECIPTYPE = config['LOCALE']['SNOW_STR']
                PRECIPCOLOR = WHITE

        logger.info(f'update PRECIPPOP to: {pop} %')
        logger.info(f'update PRECIPTYPE to: {PRECIPTYPE}')
        logger.info(f'update PRECIPCOLOR to: {PRECIPCOLOR}')

        Update.create_surface()

    @staticmethod
    def create_surface():

        current_forecast = JSON_DATA['current']['data'][0]
        daily_forecast = JSON_DATA['daily']['data']
        stats_data = JSON_DATA['stats']

        city_name = current_forecast['city_name']
        summary_string = current_forecast['weather']['description']
        temp_out = str(int(current_forecast['temp']))
        temp_out_unit = '°C' if METRIC else '°F'
        temp_out_string = str(temp_out + temp_out_unit)
        precip = JSON_DATA['daily']['data'][0]['pop']
        precip_string = str(f'{precip}%')

        humidity = int(current_forecast['rh'])
        humidity_string = str(f'{humidity}')
        app_temp = str(int(round(current_forecast['app_temp'])))
        feels_like = str(app_temp + temp_out_unit)
        feels_string = str(f'Feels: {feels_like}')

        today = daily_forecast[0]
        day_1 = daily_forecast[1]
        day_2 = daily_forecast[2]
        day_3 = daily_forecast[3]

        df_forecast = theme["DATE_FORMAT"]["FORECAST_DAY"]
        df_sun = theme["DATE_FORMAT"]["SUNRISE_SUNSET"]

        day_1_ts = time.mktime(time.strptime(day_1['datetime'], '%Y-%m-%d'))
        day_1_ts = convert_timestamp(day_1_ts, df_forecast)
        day_2_ts = time.mktime(time.strptime(day_2['datetime'], '%Y-%m-%d'))
        day_2_ts = convert_timestamp(day_2_ts, df_forecast)
        day_3_ts = time.mktime(time.strptime(day_3['datetime'], '%Y-%m-%d'))
        day_3_ts = convert_timestamp(day_3_ts, df_forecast)

        today_min_max_temp = f"{int(today['low_temp'])}{temp_out_unit} | {int(today['high_temp'])}{temp_out_unit}"
        day_1_min_max_temp = f"{int(day_1['low_temp'])} | {int(day_1['high_temp'])}"
        day_2_min_max_temp = f"{int(day_2['low_temp'])} | {int(day_2['high_temp'])}"
        day_3_min_max_temp = f"{int(day_3['low_temp'])} | {int(day_3['high_temp'])}"

        sunrise = convert_timestamp(today['sunrise_ts'], df_sun)
        sunset = convert_timestamp(today['sunset_ts'], df_sun)

        wind_direction = str(current_forecast['wind_cdir'])
        wind_speed = float(current_forecast['wind_spd'])
        wind_speed = wind_speed * 3.6 if METRIC else wind_speed
        wind_speed_unit = 'km/h' if METRIC else 'mph'
        wind_speed_string = str(f'{round(wind_speed, 1)} {wind_speed_unit}')
        wind_string = str(f'{wind_speed_string}, {wind_direction}')

        global weather_surf, UPDATING, weather_dirty

        new_img = Image.new("RGBA", (SURFACE_WIDTH, SURFACE_HEIGHT), BACKGROUND)
        draw = ImageDraw.Draw(new_img)

        if GRID_SIZE:
            draw_grid(new_img)

        draw_status(new_img, 'wifi', RED if CONNECTION_ERROR else GREEN, 2)
        draw_status(new_img, 'refresh', RED if REFRESH_ERROR else GREEN, 1)
        draw_status(new_img, 'path', RED if PATH_ERROR else GREEN, 0)

        WeatherImage = DrawImage(new_img, images[WEATHERICON], WEATHERICON_AXIS_Y, size=WEATHERICON_SIZE)
        if PORTRAIT_MODE:
            WeatherImage.left()
        else:
            WeatherImage.center(4, 0)

        if not ANIMATION:
            if PRECIPTYPE == config['LOCALE']['RAIN_STR']:

                DrawImage(new_img, images['preciprain'], size=25).draw_position(pos=(ANIME_AXIS_X, ANIME_AXIS_Y))

            elif PRECIPTYPE == config['LOCALE']['SNOW_STR']:

                DrawImage(new_img, images['precipsnow'], size=25).draw_position(pos=(ANIME_AXIS_X, ANIME_AXIS_Y))

        draw_moon_layer(new_img, MOONICON_AXIS_Y, int(MOONICON_SIZE * ZOOM))

        # draw all the strings
        TITLE_AXIS_Y_ADJ = TITLE_AXIS_Y + (20 - STD_SIZE) / 2
        DrawString(draw, today_min_max_temp, FONT_STD_BOLD, YELLOW, TITLE_AXIS_Y_ADJ).left()
        DrawString(draw, city_name, FONT_STD_BOLD, MAIN_FONT_COLOR, TITLE_AXIS_Y_ADJ).right()

        SUMMARY_AXIS_Y = WEATHERICON_AXIS_Y + WEATHERICON_SIZE
        DrawString(draw, summary_string, FONT_SMALL, GREEN, SUMMARY_AXIS_Y).left()
        width, height = DrawString(draw, temp_out_string, FONT_BIG_BOLD, ORANGE, TEMP_OUT_AXIS_Y).left()
        INFO_AXIS_Y = TEMP_OUT_AXIS_Y
        RH_STR_AXIS_X = width + 10
        width, height = DrawString(draw, humidity_string, FONT_STD_BOLD, BLUE, INFO_AXIS_Y).left(RH_STR_AXIS_X)
        RH_ICON_AXIS_X = RH_STR_AXIS_X + width
        DrawImage(new_img, images['humidity'], INFO_AXIS_Y, size=25).left(RH_ICON_AXIS_X)
        FL_STR_AXIS_X = RH_STR_AXIS_X
        FL_STR_AXIS_Y = INFO_AXIS_Y + 20
        DrawString(draw, feels_string, FONT_SMALL_BOLD, YELLOW, FL_STR_AXIS_Y).left(FL_STR_AXIS_X)
        WIND_STR_AXIS_Y = INFO_AXIS_Y + 40
        DrawString(draw, wind_string, FONT_STD_BOLD, VIOLET, WIND_STR_AXIS_Y).left()
        logger.info(f'INFO_AXIS_Y: {INFO_AXIS_Y}')

        PRECIP_AXIS_Y = ANIME_AXIS_Y - 10

        if PORTRAIT_MODE:
            width, height = DrawString(draw, precip_string, FONT_BIG, PRECIPCOLOR, PRECIP_AXIS_Y).right(30)
            SUNRISE_AXIS_X = 0
            SUNSET_AXIS_X = 0
            SUNRISE_AXIS_Y = PRECIP_AXIS_Y + height
        else:
            width, height = DrawString(draw, precip_string, FONT_BIG, PRECIPCOLOR, PRECIP_AXIS_Y).left(30)
            SUNRISE_AXIS_X = SURFACE_WIDTH / 2
            SUNSET_AXIS_X = SURFACE_WIDTH / 2
            SUNRISE_AXIS_Y = PRECIP_AXIS_Y

        DrawImage(new_img, images['sunrise'], SUNRISE_AXIS_Y, size=25).right(SUNRISE_AXIS_X)
        DrawString(draw, sunrise, FONT_STD, MAIN_FONT_COLOR, SUNRISE_AXIS_Y + (30 - STD_SIZE) / 2).right(30 + SUNRISE_AXIS_X)
        SUNSET_AXIS_Y = SUNRISE_AXIS_Y + 30
        DrawImage(new_img, images['sunset'], SUNSET_AXIS_Y, size=25).right(SUNSET_AXIS_X)
        DrawString(draw, sunset, FONT_STD, MAIN_FONT_COLOR, SUNSET_AXIS_Y + (30 - STD_SIZE) / 2).right(30 + SUNSET_AXIS_X)
        # Forecast region
        DrawString(draw, day_1_ts, FONT_SMALL_BOLD, MAIN_FONT_COLOR, FORECAST_DATE_AXIS_Y).center(FORECAST_SLICES, FORECAST_INDEX1)
        DrawString(draw, day_2_ts, FONT_SMALL_BOLD, MAIN_FONT_COLOR, FORECAST_DATE_AXIS_Y).center(FORECAST_SLICES, FORECAST_INDEX2)
        DrawString(draw, day_3_ts, FONT_SMALL_BOLD, MAIN_FONT_COLOR, FORECAST_DATE_AXIS_Y).center(FORECAST_SLICES, FORECAST_INDEX3)

        DrawImage(new_img, images[FORECASTICON_DAY_1], FORECAST_ICON_AXIS_Y, size=FORECAST_ICON_SIZE).center(FORECAST_SLICES, FORECAST_INDEX1)
        DrawImage(new_img, images[FORECASTICON_DAY_2], FORECAST_ICON_AXIS_Y, size=FORECAST_ICON_SIZE).center(FORECAST_SLICES, FORECAST_INDEX2)
        DrawImage(new_img, images[FORECASTICON_DAY_3], FORECAST_ICON_AXIS_Y, size=FORECAST_ICON_SIZE).center(FORECAST_SLICES, FORECAST_INDEX3)

        DrawString(draw, day_1_min_max_temp, FONT_SMALL_BOLD, ORANGE, FORECAST_TEMP_AXIS_Y).center(FORECAST_SLICES, FORECAST_INDEX1)
        DrawString(draw, day_2_min_max_temp, FONT_SMALL_BOLD, ORANGE, FORECAST_TEMP_AXIS_Y).center(FORECAST_SLICES, FORECAST_INDEX2)
        DrawString(draw, day_3_min_max_temp, FONT_SMALL_BOLD, ORANGE, FORECAST_TEMP_AXIS_Y).center(FORECAST_SLICES, FORECAST_INDEX3)

        # Status region
        local_ip = extract_ip()
        DrawString(draw, local_ip, FONT_SMALL_BOLD, MAIN_FONT_COLOR, STATUS_AXIS_Y).center(1, 0)

        if config["DISPLAY"]["SHOW_API_STATS"]:
            DrawString(draw, str(stats_data['calls_remaining']), FONT_SMALL_BOLD, BLUE, STATUS_AXIS_Y).left()

        #DrawString(draw, wind_direction, FONT_SMALL_BOLD, MAIN_FONT_COLOR, 250).center(3, 2)
        #DrawString(draw, wind_speed_string, FONT_SMALL_BOLD, MAIN_FONT_COLOR, 300).center(3, 2)

        weather_surf = new_img
        weather_dirty = True

        logger.info(f'summary: {summary_string}')
        logger.info(f'temp out: {temp_out_string}')
        logger.info(f'{PRECIPTYPE}: {precip_string}')
        logger.info(f'icon: {WEATHERICON}')
        logger.info(f'forecast: '
                    f'{day_1_ts} {day_1_min_max_temp} {FORECASTICON_DAY_1}; '
                    f'{day_2_ts} {day_2_min_max_temp} {FORECASTICON_DAY_2}; '
                    f'{day_3_ts} {day_3_min_max_temp} {FORECASTICON_DAY_3}')
        logger.info(f'sunrise: {sunrise} ; sunset {sunset}')
        logger.info(f'WindSpeed: {wind_speed_string}')

        # remove the ended timer and threads
        global THREADS
        THREADS = [t for t in THREADS if t.is_alive()]
        logging.info(f'threads cleaned: {len(THREADS)} left in the queue')

        UPDATING = pygame.time.get_ticks() + 1500  # 1.5 seconds

        return weather_surf

    @staticmethod
    def run():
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

def draw_time_layer():
    global last_time_string, last_date_string

    timestamp = time.time()

    date_day_string = convert_timestamp(timestamp, theme["DATE_FORMAT"]["DATE"])
    date_time_string = convert_timestamp(timestamp, theme["DATE_FORMAT"]["TIME"])

    if date_day_string == last_date_string and date_time_string == last_time_string:
        return False

    last_date_string = date_day_string
    last_time_string = date_time_string
    time_surf_dirty = True

    logger.debug(f'Day: {date_day_string}')
    logger.debug(f'Time: {date_time_string}')

    time_surf.paste((0, 0, 0, 0), [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])
    draw = ImageDraw.Draw(time_surf)


    if PORTRAIT_MODE:
        CLOCK_STR_AXIS_Y = MAIN1_AXIS_Y
        DrawString(draw, date_time_string, CLOCK_FONT, MAIN_FONT_COLOR, CLOCK_STR_AXIS_Y).right()
        DATE_STR_AXIS_Y = MAIN1_AXIS_Y + MAIN1_HEIGHT - DATE_SIZE
        DrawString(draw, date_day_string, DATE_FONT, MAIN_FONT_COLOR, DATE_STR_AXIS_Y).right()
    else:
        DrawString(draw, date_time_string, CLOCK_FONT, MAIN_FONT_COLOR, CLOCK_STR_AXIS_Y).center(1, 0)
        DATE_STR_AXIS_Y = TITLE_AXIS_Y + (20 - STD_SIZE) / 2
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
    _size = 1000
    # Porting from @gavin-ridgway 's change
    timestamp = time.time()

    # Calculate moon 'age' from: https://minkukel.com/en/various/calculating-moon-phase/
    total_secs = timestamp - NEW_2000
    current_secs = total_secs % LUNARSECS
    current_frac = current_secs / LUNARSECS
    moon_age = current_frac * LUNARDAYS

    # Use lookup - New/Full/First-Last Quarter are allowed 1 day of the lunar cycle each
    for p in range(len(MOON_PHASE)):
        if (moon_age >= MOON_PHASE[p][1]) and (moon_age <= MOON_PHASE[p][2]):
            moon_string = MOON_PHASE[p][0]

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


def draw_statusbar():
    global CONNECTION, READING, UPDATING, last_status_state

    current_state = (CONNECTION is not None, READING is not None, UPDATING is not None)

    # Only skip redrawing if no animation/FPS and the status states haven't changed
    if not ANIMATION and not SHOW_FPS and current_state == last_status_state:
        return False

    last_status_state = current_state

    # Clear the dynamic surface (called here now to handle status bar and potentially particles)
    dynamic_surf.paste((0, 0, 0, 0), [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])

    if CONNECTION:
        draw_status(dynamic_surf, 'wifi', BLUE, 2)
        if pygame.time.get_ticks() >= CONNECTION:
            CONNECTION = None

    if UPDATING:
        draw_status(dynamic_surf, 'refresh', BLUE, 1)
        if pygame.time.get_ticks() >= UPDATING:
            UPDATING = None

    if READING:
        draw_status(dynamic_surf, 'path', BLUE, 0)
        if pygame.time.get_ticks() >= READING:
            READING = None

    return True



def draw_status(img, ind, color, part):
    parts = int(SURFACE_WIDTH / 20)
    part = parts - part - 1
    DrawImage(img, images[ind], STATUS_AXIS_Y, size=15, fillcolor=color).center(parts, part)


def draw_fps():
    draw = ImageDraw.Draw(dynamic_surf)
    DrawString(draw, str(int(clock.get_fps())), FONT_SMALL_BOLD, RED, STATUS_AXIS_Y).left(40)


# ToDo: make this useful for touch events
def draw_event(color=RED):

    pos = pygame.mouse.get_pos()

    size = 20
    radius = int(size / 2)
    new_pos = (int(pos[0] - FIT_SCREEN[0] - (radius * ZOOM)), int(pos[1] - FIT_SCREEN[1] - (radius * ZOOM)))
    DrawImage(mouse_surf, images['circle'], size=size, fillcolor=color).draw_absolut_position(new_pos)


def loop():
    global weather_dirty, final_img, display_surf

    if INPUT_DEVICE:
        raw_input = RawInputHandler(INPUT_DEVICE)
        raw_input.start()

    Update.run()

    running = True

    # Pre-allocate the final image buffer
    final_img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT), BACKGROUND)

    # Target FPS: use configured FPS if animation is enabled, otherwise use a very low FPS to save CPU
    TARGET_FPS = FPS if ANIMATION else 5
    logger.info(f"Main loop starting. Target FPS: {TARGET_FPS} (Animation: {ANIMATION})")

    while running:
        any_dirty = False

        # 1. Update Weather Layer (if dirty)
        if weather_dirty:
            display_surf.paste(BACKGROUND, [0, 0, SURFACE_WIDTH, SURFACE_HEIGHT])
            display_surf.paste(weather_surf, (0, 0), weather_surf)
            weather_dirty = False
            any_dirty = True

        # 2. Update Dynamic Layer (Statusbar, Particles, FPS)
        dynamic_changed = draw_statusbar()

        if SHOW_FPS:
            draw_fps()
            dynamic_changed = True

        if ANIMATION:
            my_particles.move(dynamic_surf, my_particles_list)
            dynamic_changed = True

        if dynamic_changed:
            any_dirty = True

        # 3. Update Time Layer
        time_changed = draw_time_layer()
        if time_changed:
            any_dirty = True

        # 4. Recompose if anything changed
        if any_dirty:
            # Re-blit sub-layers to display_surf (if needed)
            # Actually, display_surf is currently used as the base for weather_surf
            # Let's create a combined buffer to avoid messing with weather_surf/display_surf every time

            # Since display_surf already has the background and weather_surf (pasted during weather_dirty update)
            # we need to overlay dynamic_surf and time_surf onto it for the final output

            # Optimization: Create a copy or just recompose to final_img
            # Convert display_surf to RGB for the final paste, but only when needed
            temp_display = display_surf.copy()
            temp_display.paste(dynamic_surf, (0, 0), dynamic_surf)
            temp_display.paste(time_surf, (0, 0), time_surf)

            final_img.paste(temp_display.convert("RGB"), FIT_SCREEN)

            if device:
                device.display(final_img)
            else:
                py_image = pygame.image.fromstring(final_img.tobytes(), final_img.size, "RGB")
                screen = pygame.display.get_surface()
                screen.blit(py_image, (0, 0))
                pygame.display.update()

        for event in pygame.event.get():

            if event.type == pygame.QUIT:

                running = False

                quit_all()

            elif event.type == pygame.ACTIVEEVENT:
                # Essential for macOS focus state processing
                pass

            elif event.type == pygame.MOUSEBUTTONDOWN:
                logger.info(f"Pygame received MOUSEBUTTONDOWN: button={event.button}, pos={event.pos}")
                draw_event()

            elif event.type == pygame.KEYDOWN:

                if event.key == pygame.K_ESCAPE:

                    running = False

                    quit_all()

                elif event.key == pygame.K_SPACE:
                    shot_time = convert_timestamp(time.time(), "%Y-%m-%d %H-%M-%S")
                    display_surf.save(f'screenshot-{shot_time}.png')
                    logger.info(f'Screenshot created at {shot_time}')

        # do it as often as TARGET_FPS configured
        clock.tick(TARGET_FPS)

    quit_all()


if __name__ == '__main__':

    try:

        if ANIMATION:
            my_particles = Particles()
            my_particles_list = my_particles.create_particle_list()

        images = image_factory(ICON_PATH)

        loop()

    except KeyboardInterrupt:

        quit_all()
