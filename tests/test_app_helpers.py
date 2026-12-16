"""Helpers, layout constants and startup pieces of WeatherPiTFT.py."""
import datetime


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
    assert app.FORECAST_Y + app.FORECAST_BLOCK_H <= app.FORECAST_END_MAX < app.STATUS_AXIS_Y
    assert app.HOURLY_H >= 40
    assert app.HOURLY_Y > app.STATS_Y + app.STATS_ROW_H


def test_lazy_icons_load_on_demand(app):
    icons = app.LazyIcons(app.ICON_PATH)
    assert "humidity" in icons and len(dict.keys(icons)) == 0
    assert icons["humidity"].mode == "RGBA"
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
