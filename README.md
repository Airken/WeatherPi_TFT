# WeatherPi_TFT

Working on @pimoroni HyperPixel4 Display and a Raspberry Pi 3 B+
![Hardware](https://user-images.githubusercontent.com/753562/85412425-d9e3cd00-b569-11ea-9a87-57c09a9328d0.jpg)

Working on @HWHardsoft AZ-Touch-Pi0-Weather with ili9341 Display and a Raspberry Pi Zero W
![Hardware](https://user-images.githubusercontent.com/753562/85412421-d8b2a000-b569-11ea-84a9-902f4a935fff.jpg)


## so it all began
![Hardware](https://user-images.githubusercontent.com/753562/85412418-d81a0980-b569-11ea-91d5-67841ebd0532.jpg)


a weather display for a raspberry pi and a adafruit (featherwing) TFT ili9341 display 

**UPDATE**

WeatherPiTFT now runs on every display size... from the smallest 128x128, 128x160, 240x320, 320x480, 480x640, 480x720, 
480x800 (pimoroni hyperpixel4 or official Raspberry Pi 7" Touchscreen Display), 720x720 (pimoroni hyperpixel4 square) 
and above. WeatherPiTFT will always be shown in portrait mode but it also works on a landscape configured display 
(but still in 3x4 centred on your display). The images have a size of 1000x1000px so it should work even on HD monitors
without lost of weather image quality.

> written with love in python3.7

![WeatherPi_TFT](https://user-images.githubusercontent.com/753562/85412434-db14fa00-b569-11ea-8078-49ec3ea7b1f9.png)
![WeatherPi_TFT](https://user-images.githubusercontent.com/753562/85412436-dbad9080-b569-11ea-91e9-574c402e3982.png)

**comes with 2 themes (default and darcula styled)**


OLD Pics before AA

![WeatherPi_TFT](https://user-images.githubusercontent.com/753562/85412433-db14fa00-b569-11ea-96c8-77698f12156c.gif)

### all available weather icons in 2 sizes
thx @erikflowers for his [awesome weather-icons](https://github.com/erikflowers/weather-icons)

>I colored them and put a little glitter on it :)

![Weather Icons](https://user-images.githubusercontent.com/753562/85412432-db14fa00-b569-11ea-9fa4-f240a9c1e220.gif)

### icons for moonphases
moon phase rendering: credits to @miyaichi for his [awesome fork](https://github.com/miyaichi/WeatherPi)

## Hardware and wiring

> i wrote this app on a mac with PyCharm and tested it quite a while. since it uses only standard python3 modules and libraries 
it should work on nearly everything that can run python3 and pygame.

![PyCharm IDE by intelliJ jetbrains](https://user-images.githubusercontent.com/753562/85412428-d9e3cd00-b569-11ea-9917-32b360517446.jpg)

> this tutorial is basically for running it on a raspberry pi (zero, 1, 2, 3) and a TFT display which matches up 
with chips like the ones from adafruit. as long as it uses standard spi it should work with the new `dtoverlay`module
in the latest jessie versions of raspbian... i think there is no need for a custom kernel. it's just a little bit 
configuration.

> i tested it with following TFT's:
> * [TFT FeatherWing - 2.4" 320x240 Touchscreen For All Feathers](https://www.adafruit.com/products/3315)
> * [Adafruit 2.4" TFT LCD with Touchscreen Breakout w/MicroSD Socket - ILI9341](https://www.adafruit.com/product/2478)
> * adafruit TFT's with ili9341 driver
> * pimoroni hyperpixel4

> no configuration needed for:
> * official raspberry pi 7" display
> * any HDMI display
> * skip all the TFT setup parts

### wiring

![wiring](https://user-images.githubusercontent.com/753562/85412438-dc462700-b569-11ea-8a18-949523382be6.jpg)

* this should explain how to wire up your display

```
SDO (MISO) TFT Data Out SPI_MISO    = GPIO09
SDI (MOSI) TFT Data In  SPI_MOSI    = GPIO10
SCK TFT Clock           SPI_CLK     = GPIO11

CS TFT Chip Select      SPI_CE0_N   = GPIO08
D/C TFT Data / Command              = GPIO24

RESET Reset                         = GPIO23
 
GND Ground                          = GND
VCC 3V3 supply                      = +3V3 or 5V
```

* optional if you like to use the included PiButtons script
```
BUTTON 1    used for restart app    = GPIO19
BUTTON 2    used for shutdown pi    = GPIO26
```
* give you the option to put some function on a hardware button (like restart the WeatherPiTFT service, 
shutdown/reboot your Pi, change display brightness, etc.)
* feel free to add your own functions in `PiButtons.py`


## buy complete hardware kit

You can also buy a complete set and build it yourself from my friend Hartmut over at his shop
![AZ Touch PI0 Kit](https://hackster.imgix.net/uploads/attachments/1107444/az-touch_pi0_kit_PkTLQvy02c.jpg?auto=compress%2Cformat&w=740&h=555&fit=max)
 
> **[BUY HERE](https://www.hwhardsoft.de/english/projects/az-touch-pi0/)**


## Setup your Pi

### install jessie to a sd card and update

* get the latest [NOOBS](https://www.raspberrypi.org/downloads/noobs/) installer
```
https://www.raspberrypi.org/downloads/noobs/
```
> i used NOOBS v2.1.0 which was the latest version for now

### setup the SD card

follow the instructions from [raspberrypi.org](https://www.raspberrypi.org/documentation/installation/installing-images/README.md) to setup your sd card and operating system


### the first boot

finish your setup by following [this guide](https://projects.raspberrypi.org/en/projects/raspberry-pi-getting-started/4)

### enable SPI

enable SPI in [raspi-config](https://www.raspberrypi.org/documentation/configuration/raspi-config.md) - Interfacing Options

### connect to your WiFi

to connect to a wifi network follow this [guide](https://www.raspberrypi.org/documentation/configuration/wireless/README.md)

### update all tools

* when your connected to your wifi open up a terminal and type:
```bash
sudo apt-get update -y && sudo apt-get upgrade -y
```

### set up the TFT

#### for ili9341 displays from adafruit

for other displays like this you may have to build your own kernel module or find it from your seller.

* in /boot/config.txt, add in the following at the bottom 
```
# TFT display and touch panel
dtoverlay=rpi-display
dtparam=rotate=0
```

* change /boot/cmdline.txt to add the following to the end of the existing line
```
fbcon=map:10 fbcon=font:VGA8x8 logo.nologo
```


#### for Pimoroni Hyperpixel4

just change `"FRAMEBUFFER": "/dev/fb1"` to `"FRAMEBUFFER": "/dev/fb0"` later in your [config file](#edit-the-configjson-file)

you can also change `"AA"` to `true` for smoother image scaling (slower on a Pi Zero).

## install and configure WeatherPi_TFT

```bash
git clone https://github.com/LoveBootCaptain/WeatherPi_TFT.git
cd WeatherPi_TFT
```

### install the dependencies in python3

since the script has to be run by a root user you have to install the dependencies with `sudo`

```
sudo pip3 install -r requirements.txt
```

### create a ram disk to protect your sd card

**NEW PLEASE UPDATE**

WeatherPiTFT will write a json file to your Pi after updating the weather data from the api provider.

this process will reduce writing to your sd card, cause we're writing it only to RAM.

ramdisk will only be used in production mode (`Pi`). The mode is detected automatically:
on Raspberry Pi hardware (`/proc/device-tree/model`) it runs as `Pi`, elsewhere as `Sim` (desktop window).
You can still force a mode with an optional `"ENV": "Pi" | "Sim" | "DEV"` in `config.json`.

you may also consider using great tooling for writing all logs to ram from @azlux: [log2ram](https://github.com/azlux/log2ram)

```
sudo mkdir /mnt/ramdisk
sudo nano /etc/fstab
```
add the following line right at the end of the opened file

`size=5M` specifies the size of the reserved ram (5M is more than enough)

```
tmpfs /mnt/ramdisk tmpfs nodev,nosuid,size=5M 0 0
```

`CTRL-O` to save and `CTRL-X` to quit nano

finally mount the ram disk and reboot your Pi

```
sudo mount -a
sudo reboot
```

while your Pi reboots grep your API key ...

### Weather Data Source
WeatherPiTFT uses the free [Open-Meteo API](https://open-meteo.com/). No registration or API key is required.

### add API key and other options to the config file

when your Pi has rebooted

#### create a new config-file
```bash
cd
cd WeatherPi_TFT
cp example.config.json config.json
```
#### edit the config.json file
```
nano config.json
```
#### configure your display options    
```
  "DISPLAY": {
    "WIDTH": 240,
    "HEIGHT": 320,
    "FPS": 30,
    "AA": false,
    "ANIMATION": false,
    "FRAMEBUFFER": "/dev/fb1",
    "PWM": false,
    "SHOW_FPS": true,
    "SHOW_API_STATS": true,
    "MOUSE": true
  },
``` 
* as long as you configure a 3:4 ratio the dashboard will be scaled
* `FPS` is the main loop rate when `ANIMATION` is `true`; with `"ANIMATION": false` the loop runs at 5 fps, which is enough for the clock and touch input and saves CPU
* `AA` turns high-quality (LANCZOS) icon scaling on and off (leave it off on a Pi Zero)
* set `FRAMEBUFFER` according to your display, some use fb0 (e.g. @pimoroni HyperPixel4) some fb1 (most ili9341 from @adafruit), 
for local development or HDMI displays set it to `false`
* set `PWM` to your GPIO pin if your display support pwm brightness (HyperPixel supports GPIO 19 for pwm brightness) - 
may need some code adjustments on your side depending on your display (some are bright enough with pwm 25, some ore not) 
otherwise set it to `false`
* `SHOW_FPS` show the current fps on the display
* `SHOW_API_STATS` show how many API calls are left over (resets every midnight UTC)
* `MOUSE` enable/disable mouse pointer - needed for local development, better leave it disabled

#### configure Open-Meteo settings

WeatherPiTFT now uses [Open-Meteo](https://open-meteo.com/), which is free for non-commercial use and does not require an API key.

* set your `"LATITUDE"`, `"LONGITUDE"` and `"CITY_NAME"` in `config.json`
* example for Berlin:
```json
  "LATITUDE": 52.52,
  "LONGITUDE": 13.41,
  "CITY_NAME": "Berlin",
```
* `SHOW_API_STATS` will show "Unlimited" since Open-Meteo has no key-based limits.

#### localise hardcoded strings and ISO settings
```
  "LOCALE": {
    "ISO": "en_GB",
    "METRIC": true
  },
```
* change `"ISO"` and `"METRIC"` according to your needs
* `"METRIC": true` will get all weather data units as metric system, change to `false` if you prefer imperial styled units
    * `°C` will be `°F` and `km/h` will be `mph`

#### timer options
```
  "TIMER": {
    "UPDATE": 420,
    "RELOAD": 30
  },
```
* the `UPDATE` timer defines how often the API will be called in seconds.
* `RELOAD` defines who often the information on the display will be updated 

#### layout
```
  "LAYOUT": {
    "CITY": "hero_below"
  },
```
* where the city is shown on the weather page:
  * `"hero_below"` (default): replaces the weather description, below the temperature (the icon shows the condition)
  * `"hero_above"`: replaces the description, above the temperature
  * `"hero"`: small extra line under the description
  * `"date"`: appended to a short date line (`DATE_FORMAT.DATE_SHORT`, default `"%a, %b %d"`)
  * `"small"`: own tiny line at the top, `"normal"`: own full-size line, `"hide"`: not shown
* the 12h chart has no legend: min/max temperatures are labelled, sunrise/sunset are marked on the time axis when they fall within the next 12 hours
* `"FORECAST": "tomorrow"` (default): the bottom of the weather page shows a large 12h chart plus one "Tomorrow" row; `"days"` shows the 4-day forecast under a smaller chart, `"none"` only the chart
* tap (below the date) or swipe up on the weather page to open the **7-day detail page** (7 days with a shared temperature scale + 24h chart); a tap (or `"DETAIL_IDLE_SECONDS": 30` without interaction) returns; swipes are ignored there
* `"MOON": "date_pct"` (default): moon phase icon + illumination (e.g. 78%) next to the date; `"date"`: small icon only
* `"STALE_MINUTES": 30`: if the weather data is older than this (e.g. no network), the location line turns into a red "Updated 2h ago" warning (`"STALE_STYLE": "replace"`, default) or the age is appended to it (`"append"`); the night clock shows the age too

#### backlight
with PWM configured, the backlight uses `PWM_DEFAULT_DUTY` from sunrise until `DISPLAY.DIM_AFTER_SUNSET_MIN` (default 30) minutes after sunset, `PWM_DIMMED_DUTY` otherwise (06:00-20:00 fallback without weather data), and `NIGHT_MODE.BRIGHTNESS` during night mode. Changes are applied immediately, not only at the next weather update.

#### monitor input panel
```
  "MONITOR": {
    "SHOW_PANEL": "auto"
  },
```
* the LCD input switcher (HDMI / DP / USB-C via `ddcutil`) needs the Pi's HDMI cable to the monitor. With `"auto"` (default) the panel and its page dot only appear while HDMI is connected; the kernel's hot-plug status (`/sys/class/drm/card*-HDMI-A-*/status`) is checked every 2 seconds, which is instant compared to `ddcutil detect`
* unplugging while the panel is shown returns to the weather panel; `"always"` / `"never"` override the detection

#### night mode
```
  "NIGHT_MODE": {
    "ENABLED": true,
    "START": "23:00",
    "END": "07:00",
    "BRIGHTNESS": 5,
    "WAKE_SECONDS": 30
  },
```
* between `START` and `END` (may wrap midnight) the screen shows a dim big clock without status bar, and the PWM backlight (if configured) is set to `BRIGHTNESS`
* any touch shows the normal UI for `WAKE_SECONDS`, then it returns to the night clock
* optional `"COLOR": [r, g, b]` for the night clock text
* `"MOON": true` (default) shows a dimmed moon phase with its name and illumination above the night clock

#### air quality and UV
the weather page shows the current US AQI (Open-Meteo air-quality API, no key needed) and today's max UV index, coloured by level (AQI: good / moderate / unhealthy for sensitive groups / unhealthy / very unhealthy / hazardous; UV: WHO low ... extreme)

#### panels (for developers)
every screen is a class in `panels/` (`weather.py`, `lcd.py`, `calendar.py`, `night.py`, sub-pages `detail.py`, `day.py`, `sky.py`) derived from `panels.Panel`.
The main program handles display, compositing and gestures and calls the panel's `render()`, `on_tap()`, `on_vertical_swipe()`, `on_hover()`, `on_enter()/on_leave()`, `needs_redraw()`.
To add a screen, create a new module with a `Panel` subclass and add it to `State.PANELS` at the end of `WeatherPiTFT.py` (list order = swipe order). See the docstring in `panels/__init__.py`.

#### calendar panel
Swipe left from the LCD input panel (or right from the weather panel) to show a monthly calendar.
Swipe **up/down** to change the month, **tap** to jump back to the current month.
```
  "CALENDAR": {
    "COUNTRY": "TW",
    "LANGUAGE": null,
    "FIRST_WEEKDAY": 6,
    "FOLLOW_THEME": true,
    "IDLE_RETURN": true,
    "UPCOMING_DAYS": 30,
    "HOLIDAYS": {
      "2026-12-24": "Christmas Eve"
    }
  },
```
* `COUNTRY` / `SUBDIV` / `LANGUAGE`: passed to the optional [`holidays`](https://pypi.org/project/holidays/) package (`pip3 install holidays`). Set `COUNTRY` to `null` to disable it. `LANGUAGE` defaults to `en_US` (independent of the system `LANG`); non-Latin languages such as `zh_TW` also need a matching font (`FONT_BOLD` / `FONT_MEDIUM`).
* `HOLIDAYS`: extra holidays (`"YYYY-MM-DD": "Name"`); an empty name removes a holiday coming from the package.
* `FIRST_WEEKDAY`: `0` = Monday … `6` = Sunday.
* `FOLLOW_THEME`: `true` (default) uses the theme background/font colours (day/night), `false` always uses the paper-style colours.
* `UPCOMING_DAYS`: show the next holiday under the date on the weather page if it is within this many days (`0` disables).
* `IDLE_RETURN`: return to the weather panel after 60s idle (`false` keeps the calendar and only resets the month).
* Optional: `PALETTES` (12 × `[[accent RGB], [tint RGB]]`, the accent is shared by all panels), `FONT_BOLD`, `FONT_MEDIUM` (e.g. a CJK font for `"LANGUAGE": "zh_TW"`).
* **tap a date** (or the month header for today) to open its full-page details: lunar date and year, holiday / solar term, the weather forecast (if within the next 7 days) and the farmer's almanac (宜 / 忌, 沖煞). Swipe left/right for the next/previous day; tap to return (the calendar then shows that month)
* `LUNAR` (default `true`): shows the lunar date under each day (Taiwan style: 初一 shows the month, e.g. 正月 / 十一月 / 閏六月) and the 24 solar terms (立春, 冬至, ...) in the accent colour. Needs `pip3 install lunar_python`; without it the calendar falls back to the plain layout
* `"LANGUAGE": "zh_TW"` gives Chinese holiday names (行憲紀念日 ...) in the calendar and the weather page hint
* Chinese text uses `fonts/DroidSansFallback-TW-subset.ttf` (Droid Sans Fallback, Apache 2.0, subset to the lunar, solar-term, almanac and Taiwan-holiday characters, ~60 KB). For custom `HOLIDAYS` names with other characters set `FONT_CJK` to a full CJK font, e.g. `/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf`
* Preview without a display: `python3 calendar_panel.py 2026-02 preview.png`
* Extend the bottom area by adding a decorator to `State.CALENDAR.decorators` — see `calendar_panel.py`.

#### sun & moon page
Tap the clock / date / moon at the top of the weather page to open the sun & moon sub-page (`panels/sky.py`, `astro.py`; a tap returns):
* daylight arc with the sun's current position, day length and the change since yesterday, sunrise / noon / dusk / sunset
* moon phase, illumination, moonrise / moonset
* the next four moon phases (new, first quarter, full, last quarter; Meeus algorithm, accurate to minutes)
* the next solar term and a day-length chart over the year (today in the middle)

Sun and moon times need the `astral` package (`requirements.txt`); without it those parts show `--:--`.

### icons
`icons/` contains 256px weather/status icons, which is plenty for the 320x480 layout and keeps memory low on a Pi Zero (~0.25 MB per decoded icon instead of 4 MB). The original 1000x1000 icons are in `icons/hires/`; they are picked automatically when the display is so large that the biggest icon needs more than 256px.

### theme file and theme options
set your theme file [darcula.theme, light.theme or example.theme] in `config.json`
```
"THEME": "darcula.theme",
```

* inside your THEME you can specify with json file with theming information -> an example for the default theme is in the file `example.theme.json`
* you must also try the new `darcula.theme.json` which is an homage to **[jetBrains great darcula theme](https://plugins.jetbrains.com/plugin/12275-dracula-theme)** for their IDE's -> [see screenshots below](#darcula-styled-theme-with-another-font) 
    * you can change some basic theme information
    * change colors of status bar icons and the wind direction icon with the theme colors
        ```
        "RED" is used for errors in status bar icons and wind direction
        "BLUE" is used for sync and update in status bar icons, humidity, rain and the chart bars
        "GREEN" is used for everything fine in status bar icons
        ```
    * change every color of an image by adding a color `(r, g, b)` to the optional `fillcolor` parameter in the `DrawImage` class
    * change the time and date format according to your preferences
        * a good reference for strftime options can be found here [Python strftime()](https://www.programiz.com/python-programming/datetime/strftime)
        * for 12h clock with am and pm support you can use `"%I:%M:%S %p"` instead of `"%H:%M:%S"` for a 24h clock in `yourTheme.DATE_FORMAT.TIME`
        * for imperial like date format just change `"%A - %d. %b %Y"` to `"%A - %b %d %Y"` in `yourTheme.DATE_FORMAT.DATE`
    * or create your own theme with your fonts and add it to your config/theme`
* all panels share a **seasonal accent colour** (Q1 blue, Q2 red, Q3 orange, Q4 green) for the city name, holiday hint and calendar; it is lightened automatically on dark themes
* optional theme keys: `COLOR.MUTED` (secondary text), `COLOR.INACTIVE` (inactive page dots), `FONT.TINY_SIZE`, `FONT.TEMP_SIZE`

### setup the services

the display runs as a **systemd** service (pygame uses the dummy video driver and the
frame is pushed to the framebuffer via luma, so systemd works fine). Adjust the paths in
`weatherpi.service` (venv python + repo) first:

```bash
cd ~/WeatherPi_TFT
sudo cp weatherpi.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now weatherpi     # start now and on every boot
journalctl -u weatherpi -f                # logs
sudo systemctl restart weatherpi          # after updating the code
```

the service restarts the app automatically if it crashes (`Restart=always`).
(`PiButtons.py` / `PiButtons.sh` for the optional PiTFT hardware buttons are still init.d based.)

### touchscreen calibration
the touch orientation follows the display rotation automatically: the `rotate=` value of the display overlay in `/boot/firmware/config.txt` (e.g. `dtoverlay=pitft35-resistive,rotate=180`) selects whether the axes are swapped/inverted (180 is verified on the PiTFT 3.5"; 0/90/270 follow the overlay convention). Keys in an optional `TOUCH` block in `config.json` override it. If taps land in the wrong place, run `sudo ~/env/bin/python scripts/touch_calibrate.py`, tap the four corners and copy the printed block:
```
  "TOUCH": {"X_MIN": 0, "X_MAX": 4095, "Y_MIN": 0, "Y_MAX": 4095, "INVERT_X": true, "INVERT_Y": true, "SWAP_XY": false},
```

### run the tests

the tests run headless (dummy video driver), use synthetic weather data and a test config
(`tests/fixtures/test.config.json`), so they need no display, network or API key:

```bash
pip install -r requirements-dev.txt
python -m pytest
```

they cover the calendar rendering and holidays, layout constants, panels, night mode and the
main loop driven by scripted touch gestures. GitHub Actions runs them on every push
(`.github/workflows/tests.yml`).

you can also start the app with another config or without a window:
`./WeatherPiTFT.py --config my.config --headless`

### deploy from a development machine

push the code straight to the Pi with git (no patches, no GitHub round trip):

```bash
# one-time setup
git remote add pi <user>@<pi-ip>:WeatherPi_TFT
ssh <user>@<pi-ip> 'git -C WeatherPi_TFT config receive.denyCurrentBranch updateInstead'

# every deploy: pushes the current branch and restarts the service
scripts/deploy_pi.sh
```

### run python with root privileges

* this is useful if you like to run your python scripts on boot and with sudo support in python 
```bash
sudo chown -v root:root /usr/bin/python3
sudo chmod -v u+s /usr/bin/python3
```

### setting up python3 as default interpreter

* this should start your wanted python version just by typing `python` in the terminal
* helps if you have projects in python2 and python3 and don't want to hassle with the python version in your service scripts

```bash
update-alternatives --install /usr/bin/python python /usr/bin/python2.7 1
update-alternatives --install /usr/bin/python python /usr/bin/python3.4 2
```

> you can always swap back to python2 with:
> ```
> update-alternatives --config python
> ```
> and choose your preferred version of python

* check if python3.x is now default with:
```bash
python --version
```

* it should say something like: 
```
Python 3.7.x
```

* if everything is set up and updated correctly:
```bash
sudo reboot
```

### test the services

* for the WeatherPiTFT service
```bash
sudo systemctl start weatherpi
sudo systemctl stop weatherpi
sudo systemctl restart weatherpi
systemctl status weatherpi
```
* for the PiButtons service
```bash
sudo service PiButtons start
sudo service PiButtons stop
sudo service PiButtons restart
sudo service PiButtons status
```

* if this is doing what it should you can run the service every time you boot your pi
```bash
sudo systemctl enable weatherpi
sudo update-rc.d PiButtons defaults
```

## Troubleshooting

* if you have any issues with setting up your `locale` please read the [issue #1](https://github.com/LoveBootCaptain/WeatherPi_TFT/issues/1)
* if some special characters of your language is not supported (e.g. like chinese characters) please read the [issue #1](https://github.com/LoveBootCaptain/WeatherPi_TFT/issues/1#issuecomment-269432142)

### WeatherPi_TFT in Chinese

* a good way to setup for chinese was given from @yifanshu02 **[here](https://github.com/LoveBootCaptain/WeatherPi_TFT/issues/1#issuecomment-269472167)**

![WeatherPi_TFT in Chinese](https://cloud.githubusercontent.com/assets/12606871/21522086/9733c0ea-cd3d-11e6-9bd7-cd39a605b356.png)

### credits

* [squix78](https://github.com/squix78) for his [esp8266 weather station color](https://github.com/squix78/esp8266-weather-station-color) which inspired me to make it in python for a raspberry and another weather api
* [adafruit](https://github.com/adafruit) for [hardware](https://www.adafruit.com/) and [tutorials](https://learn.adafruit.com/)
* [Open-Meteo](https://open-meteo.com/) for weather api and [documentation](https://open-meteo.com/en/docs)
* weather icons: [@erikflowers](https://github.com/erikflowers) [weather-icons](https://github.com/erikflowers/weather-icons), making them colorful was my work
* statusbar icons: [google](https://github.com/google) [material-design-icons](https://github.com/google/material-design-icons)
* default font: [google - roboto](https://fonts.google.com/)
* darcula font: [jetbrains - mono](https://www.jetbrains.com/lp/mono/)
* moon phase rendering: [@miyaichi for his awesome fork](https://github.com/miyaichi/WeatherPi) and great ideas

### screenshots

#### darcula styled theme with another font

![Darcula styled Theme for WeatherPi_TFT](https://user-images.githubusercontent.com/753562/85412408-d4868280-b569-11ea-8544-a8d445f13f3e.png)

![WeatherPi_TFT](https://user-images.githubusercontent.com/753562/85412410-d5b7af80-b569-11ea-8b2f-d8ce94099785.jpg)
