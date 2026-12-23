"""Helpers, layout constants and startup pieces of WeatherPiTFT.py."""
import datetime
import os


def test_detect_env_is_sim_off_pi(app):
    assert app.detect_env() in ("Sim", "Pi")
    assert app.config['ENV'] == "Sim"  # forced by the test config


def test_cli_option(app, monkeypatch):
    monkeypatch.setattr(app.sys, "argv", ["x", "--config", "a.json", "--headless"])
    assert app.cli_option("--config") == "a.json"
    assert app.cli_option("--missing", "d") == "d"


def test_wind_arrow_points_downwind(app):
    assert app.wind_arrow_angle("N") == -180    # from north -> arrow points south
    assert app.wind_arrow_angle("E") == -270
    assert app.wind_arrow_angle("S") is None    # heading 0: no rotation
    assert app.wind_arrow_angle("??") is None


def test_level_colors(app):
    assert app.aqi_color(0) == app.aqi_color(50) != app.aqi_color(51)
    assert app.aqi_color(301) == (126, 0, 35)
    assert app.uv_color(2) != app.uv_color(3)
    assert app.uv_color(11) == (142, 36, 170)


def test_layout_fits_above_footer(app):
    assert app.FORECAST_STYLE == "tomorrow"
    assert app.HOURLY_Y + app.HOURLY_H < app.TOMORROW_Y - 12      # chart (incl. hour labels) above the row
    assert app.TOMORROW_Y + 12 <= app.FORECAST_END_MAX < app.STATUS_AXIS_Y
    assert app.HOURLY_H >= 40
    assert app.HOURLY_Y > app.STATS_Y + app.STATS_ROW_H


def test_lazy_icons_load_on_demand(app):
    icons = app.LazyIcons(app.ICON_PATH)
    assert "sunrise" in icons and len(dict.keys(icons)) == 0
    assert icons["sunrise"].mode == "RGBA"
    assert icons.get("does-not-exist") is None
    assert len(dict.keys(icons)) == 1


def test_holiday_hint(app, monkeypatch):
    cal = app.State.CALENDAR
    monkeypatch.setattr(cal, "next_holiday", lambda today, days: (
        datetime.date(2026, 12, 25), datetime.date(2026, 12, 25), "Constitution Day"))
    assert app.holiday_hint(datetime.date(2026, 12, 16)) == "12/25 Constitution Day · in 9 days"
    assert app.holiday_hint(datetime.date(2026, 12, 24)).endswith("tomorrow")
    assert app.holiday_hint(datetime.date(2026, 12, 25)) == "Today · Constitution Day"


def test_fit_text_truncates(app):
    from PIL import Image, ImageDraw
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    long = "A very long holiday name that does not fit"
    out = app.fit_text(draw, long, app.FONT_TINY, 100)
    assert out.endswith("…") and draw.textlength(out, font=app.FONT_TINY) <= 100
    assert app.fit_text(draw, "short", app.FONT_TINY, 100) == "short"


# --- data freshness ----------------------------------------------------------
def test_stale_age_text(fresh):
    now = 1_800_000_000
    fresh.State.JSON_DATA['fetched_ts'] = now - 10 * 60
    assert fresh.stale_age_text(now) is None                      # < 30 min: fresh
    for age_min, text in ((45, "45m ago"), (150, "2h ago"), (47 * 60, "47h ago"), (3 * 24 * 60, "3d ago")):
        fresh.State.JSON_DATA['fetched_ts'] = now - age_min * 60
        assert fresh.stale_age_text(now) == text


def test_data_age_falls_back_to_file_mtime(fresh, monkeypatch):
    fresh.State.JSON_DATA.pop('fetched_ts', None)
    monkeypatch.setattr(fresh.State, "DATA_FILE_MTIME", 1000)
    assert fresh.data_age_seconds(4600) == 3600
    monkeypatch.setattr(fresh.State, "DATA_FILE_MTIME", None)
    assert fresh.data_age_seconds(4600) is None and fresh.stale_age_text(4600) is None


# --- backlight ---------------------------------------------------------------
def test_backlight_follows_sunrise_and_sunset(fresh):
    today = fresh.State.JSON_DATA['daily']['data'][0]
    rise, sset = today['sunrise_ts'], today['sunset_ts']
    day, dim = fresh.PWM_DEFAULT_DUTY, fresh.PWM_DIMMED_DUTY
    assert fresh.get_brightness(rise - 60) == dim
    assert fresh.get_brightness(rise + 60) == day
    assert fresh.get_brightness(sset + 29 * 60) == day          # 30 min grace after sunset
    assert fresh.get_brightness(sset + 31 * 60) == dim
    fresh.State.NIGHT_ACTIVE = True
    assert fresh.get_brightness(rise + 60) == 5                  # night mode wins


def test_backlight_fallback_without_data(fresh):
    import datetime as dt
    fresh.State.JSON_DATA = {}
    noon = dt.datetime(2026, 1, 1, 12).timestamp()
    late = dt.datetime(2026, 1, 1, 21).timestamp()
    assert fresh.get_brightness(noon) == fresh.PWM_DEFAULT_DUTY
    assert fresh.get_brightness(late) == fresh.PWM_DIMMED_DUTY


def test_apply_backlight_only_on_change(fresh, monkeypatch):
    calls = []
    monkeypatch.setattr(fresh, "set_backlight", calls.append)
    monkeypatch.setattr(fresh.State, "LAST_DUTY", None)
    fresh.apply_backlight(); fresh.apply_backlight()
    assert len(calls) == 1
    fresh.State.NIGHT_ACTIVE = True
    fresh.apply_backlight()
    assert calls[-1] == 5 and len(calls) == 2


def _opaque_colors(img):
    px = img.load()  # (getdata() is deprecated in newer Pillow)
    return {px[x, y][:3] for x in range(img.width) for y in range(img.height) if px[x, y][3] > 200}


def test_moon_icon_visible_on_light_theme(fresh):
    fresh.load_theme("example.theme", force=True)
    img, _ = fresh.get_moon_image(40)
    # warm yellow lit side, clearly different from the off-white background
    assert any(r > 200 and b < 150 for r, g, b in _opaque_colors(img))
    fresh.load_theme("darcula.theme", force=True)
    img, _ = fresh.get_moon_image(40)
    assert any(r > 200 and b < 150 for r, g, b in _opaque_colors(img))     # yellow at night too


def test_missing_theme_font_falls_back_to_roboto(fresh):
    import json
    theme = json.load(open(fresh.PATH + "example.theme"))
    theme["FONT"].update(MEDIUM="Gone.ttf", BOLD="Gone-Bold.ttf", TEMP="Gone.ttf")
    name = "_test_missing_font.theme"
    with open(fresh.PATH + name, "w") as f:
        json.dump(theme, f)
    try:
        fresh.load_theme(name, force=True)          # must not raise
        assert fresh.FONT_STD_BOLD.getname()[0] == "Roboto"
    finally:
        os.remove(fresh.PATH + name)
        fresh.load_theme("example.theme", force=True)


def test_lazy_icons_are_downscaled(app):
    icons = app.LazyIcons(app.ICON_PATH)
    assert max(icons["c01d"].size) <= app.LazyIcons.MAX_SIZE


def test_lazy_icons_pick_resolution(app):
    small = app.LazyIcons(app.ICON_PATH)                       # 320x480: 86px hero
    assert not small.use_hires and max(small["c01d"].size) <= 256
    big = app.LazyIcons(app.ICON_PATH, needed_px=400)          # e.g. a 4x larger display
    assert big.use_hires
    assert 256 < max(big["c01d"].size) <= 400
    assert "hires" not in small and "hires" not in big         # directory is not an icon


# --- current conditions: Open-Meteo + OpenWeatherMap fusion ----------------------------
def _om(code=3, precip=0.0, is_day=1):
    return {
        'current': {'temperature_2m': 18.6, 'relative_humidity_2m': 90, 'apparent_temperature': 18.0,
                    'is_day': is_day, 'weather_code': code, 'wind_speed_10m': 10, 'wind_direction_10m': 90,
                    'precipitation': precip},
        'daily': {'time': ['2026-12-19'], 'weather_code': [61], 'temperature_2m_max': [20],
                  'temperature_2m_min': [15], 'sunrise': ['2026-12-19T06:30'], 'sunset': ['2026-12-19T17:08'],
                  'precipitation_probability_max': [100], 'precipitation_sum': [20], 'snowfall_sum': [0],
                  'uv_index_max': [1]},
        'hourly': {'time': [], 'temperature_2m': [], 'precipitation_probability': []},
    }


def _owm(main="Clouds", desc="broken clouds", rain=None):
    d = {'name': 'New Taipei City', 'main': {'temp': 18.65, 'humidity': 91, 'feels_like': 18.4},
         'wind': {'speed': 4.7, 'deg': 110}, 'weather': [{'main': main, 'description': desc}]}
    if rain:
        d['rain'] = {'1h': rain}
    return d


def _current(app, om, owm):
    return app.Update.transform_hybrid_data(om, owm)['current']['data'][0]


def test_open_meteo_rain_overrides_dry_owm(app):
    c = _current(app, _om(code=80, precip=0.5), _owm())          # the 2026-12-19 case
    assert c['weather']['icon'] == 'r04d' and c['precip'] == 0.5
    assert c['temp'] == 18.65                                      # other values still from OWM


def test_owm_kept_when_both_dry_or_owm_wet(app):
    assert _current(app, _om(code=3), _owm())['weather']['description'] == 'Broken clouds'
    c = _current(app, _om(code=80, precip=0.5), _owm("Rain", "light rain", rain=0.3))
    assert c['weather']['description'] == 'Light rain' and c['precip'] == 0.3


def test_open_meteo_only_without_owm(app):
    assert _current(app, _om(code=61, precip=1.0), None)['weather']['icon'] == 'r01d'


def _touch(app, monkeypatch, rotation=180, overrides=None):
    monkeypatch.setattr(app, "display_rotation", lambda paths=None: rotation)
    monkeypatch.setitem(app.config, 'TOUCH', overrides or {})
    monkeypatch.setattr(app, "_TOUCH_SETTINGS", None)


def test_touch_scaling(app, monkeypatch):
    W, H = app.SURFACE_WIDTH, app.SURFACE_HEIGHT
    _touch(app, monkeypatch, 180)                     # verified PiTFT setup: both axes inverted
    assert app.scale_touch(0, 0) == (W, H)
    assert app.scale_touch(4095, 4095) == (0, 0)
    _touch(app, monkeypatch, None)                    # unknown rotation -> same as 180
    assert app.scale_touch(0, 0) == (W, H)
    _touch(app, monkeypatch, 0)
    assert app.scale_touch(0, 0) == (0, 0)
    _touch(app, monkeypatch, 90)
    assert app.touch_settings()['SWAP_XY'] is True
    _touch(app, monkeypatch, 0, {'INVERT_X': False, 'INVERT_Y': False,
                                 'X_MIN': 200, 'X_MAX': 3900, 'Y_MIN': 300, 'Y_MAX': 3800})
    assert app.scale_touch(200, 300) == (0, 0)
    assert app.scale_touch(3900, 3800) == (W, H)
    assert app.scale_touch(0, 4095) == (0, H)          # clamped
    _touch(app, monkeypatch, 180, {'SWAP_XY': True, 'INVERT_X': False, 'INVERT_Y': False})
    assert app.scale_touch(0, 4095) == (W, 0)          # config overrides the rotation defaults


def test_display_rotation_parsing(app, tmp_path):
    cfg = tmp_path / "config.txt"
    cfg.write_text("dtparam=spi=off\n# dtoverlay=pitft35-resistive,rotate=90\n"
                   "dtoverlay=vc4-kms-v3d\ndtoverlay=pitft35-resistive,rotate=180,speed=20000000,fps=20\n")
    assert app.display_rotation([str(tmp_path / "missing.txt"), str(cfg)]) == 180
    cfg.write_text("dtoverlay=vc4-kms-v3d\n")
    assert app.display_rotation([str(cfg)]) is None


def test_air_quality_failure_keeps_previous_reading(fresh, monkeypatch):
    import sys
    import time
    import types

    class Resp:
        status_code = 200

        def json(self):
            return {}

    def get(url, **kwargs):
        if "air-quality" in url:
            raise TimeoutError("read timed out")
        return Resp()
    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(get=get))
    monkeypatch.setattr(fresh.Update, "transform_hybrid_data", staticmethod(lambda om, owm=None: {}))
    fresh.config.pop('OPENWEATHERMAP_API_KEY', None)

    fresh.State.JSON_DATA['air'] = {'aqi': 42, 'pm2_5': 9, 'ts': int(time.time()) - 600}
    assert fresh.Update.fetch_hybrid_data()['air']['aqi'] == 42          # recent: kept
    fresh.State.JSON_DATA['air']['ts'] = int(time.time()) - fresh.AIR_KEEP_SECONDS - 1
    assert 'air' not in fresh.Update.fetch_hybrid_data()                 # too old: dropped


def test_classify_gesture(app):
    c = app.classify_gesture
    assert c(0, 0, 200) == "tap"
    assert c(22, -12, 200) == "tap"                 # resistive taps drift
    assert c(-45, 10, 200) == "swipe_h" and c(5, -40, 300) == "swipe_v"
    assert c(-33, 32, 1600) == "ignore"             # slow drift during a long press
    assert c(5, 5, 1600) == "ignore"                # long press
    assert c(-90, 10, 1600) == "swipe_h"            # a slow but long swipe still counts
