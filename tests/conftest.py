"""
Shared fixtures. The app module (WeatherPiTFT.py) initialises pygame, fonts and the
theme at import time, so it is imported once per test session with:

  --config tests/fixtures/test.config.json   (no API keys, night mode off)
  --headless                                 (dummy video driver, works in CI)

Weather data is synthetic and relative to "now" (no network access in tests).
"""
import datetime
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, ROOT)


def make_weather(now=None, wind_cdir="E", wind_spd=13):
    """Synthetic weather JSON in the app's internal format, aligned to the current hour."""
    now = now or time.time()
    hour0 = int(now // 3600 * 3600)
    today = datetime.date.fromtimestamp(now)
    daily = []
    for i in range(7):
        d = today + datetime.timedelta(days=i)
        base = datetime.datetime.combine(d, datetime.time()).timestamp()
        daily.append({
            'datetime': d.isoformat(), 'low_temp': 15 + i, 'high_temp': 22 + i,
            'sunrise_ts': int(base + 6.5 * 3600), 'sunset_ts': int(base + 17 * 3600),
            'pop': 10 * i, 'precip': 0.0, 'snow': 0.0, 'weather': {'icon': 'r01d'}, 'uv_max': 5,
        })
    hourly = [{'ts': hour0 + h * 3600, 'temp': 18 + (h % 6), 'pop': (h * 7) % 60} for h in range(36)]
    return {
        'current': {'data': [{
            'city_name': 'Test City', 'temp': 19.4, 'rh': 88, 'app_temp': 19.0,
            'wind_spd': wind_spd, 'wind_cdir': wind_cdir, 'precip': 0,
            'weather': {'icon': 'c03n', 'description': 'Broken clouds'},
        }]},
        'daily': {'data': daily},
        'hourly': {'data': hourly},
        'air': {'aqi': 42, 'pm2_5': 9.6},
        'stats': {'calls_remaining': 'Unlimited'},
    }


@pytest.fixture(scope="session")
def app():
    argv = sys.argv
    sys.argv = [os.path.join(ROOT, "WeatherPiTFT.py"), "--headless",
                "--config", os.path.join(FIXTURES, "test.config.json")]
    try:
        import WeatherPiTFT as module
    finally:
        sys.argv = argv
    module.images = module.LazyIcons(module.ICON_PATH)
    module.config['DYNAMIC_THEME'] = False
    return module


@pytest.fixture
def fresh(app):
    """Resets mutable app state before each test that uses it."""
    S = app.State
    S.JSON_DATA = make_weather()
    S.CURRENT_PANEL = S.PANEL_WEATHER
    S.NIGHT_ACTIVE = False
    S.NIGHT_WAKE_UNTIL = 0
    S.STARTUP_ON_CALENDAR = False
    S.SWITCHING_INPUT = False
    S.HOVERED_BUTTON = None
    S.PANELS[S.PANEL_CALENDAR].offset = 0
    S.OVERLAY = None
    S.REDRAW_REQUESTED = False
    S.SWITCH_REQUESTED = None
    S.USER_INTERACTED = False
    S.HDMI_CONNECTED = None          # unknown -> LCD panel shown (as on a desktop)
    S.LAST_VISIBLE = None
    app.config['NIGHT_MODE'] = {"ENABLED": False}
    app.load_theme("example.theme", force=True)
    app.Update.icon_path()
    return app
