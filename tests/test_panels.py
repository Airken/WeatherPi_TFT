"""Panels (panels/*.py) and night mode, driven through the app's public functions."""
import datetime

import pytest

from conftest import make_weather


# --- rendering -----------------------------------------------------------
@pytest.mark.parametrize("theme", ["example.theme", "darcula.theme"])
@pytest.mark.parametrize("panel", [0, 1, 2])
def test_every_panel_renders(fresh, theme, panel):
    app = fresh
    app.load_theme(theme)
    app.State.CURRENT_PANEL = panel
    img = app.Update.create_surface()
    assert img is not None and img.size == (app.SURFACE_WIDTH, app.SURFACE_HEIGHT)
    assert app.State.WEATHER_SURF_PANEL is app.State.PANELS[panel]


def test_weather_panel_renders_without_errors(fresh, monkeypatch):
    warnings = []
    monkeypatch.setattr(fresh.logger, "warning", lambda msg, *a, **k: warnings.append(msg))
    fresh.Update.create_surface()
    assert not warnings


def test_weather_panel_unavailable_without_data(fresh):
    fresh.State.JSON_DATA = {}
    fresh.State.WEATHER_SURF_PANEL = None
    assert fresh.Update.create_surface() is None
    assert fresh.State.WEATHER_SURF_PANEL is None   # nothing rendered, no clock overlay


def test_rain_chance_uses_next_12h(fresh):
    weather = fresh.State.PANELS[0]
    expected = max(h['pop'] for h in fresh.State.JSON_DATA['hourly']['data'][:13])
    assert weather._rain_chance(fresh.State.JSON_DATA['daily']['data']) == expected
    fresh.State.JSON_DATA['hourly']['data'] = []
    assert weather._rain_chance([{'pop': 7}]) == 7     # fallback: today's max


@pytest.mark.parametrize("cdir, spd, value, unit", [
    ("E", 13, "E 13", "km/h"), ("ESE", 24, "ESE 24", None), ("WNW", 115, "115", None),
])
def test_wind_cell_fits_its_column(fresh, monkeypatch, cdir, spd, value, unit):
    fresh.State.JSON_DATA = make_weather(wind_cdir=cdir, wind_spd=spd)
    weather = fresh.State.PANELS[0]
    calls = []
    real = weather._draw_stat

    def spy(draw, img, x, y, icon, val, *args, **kwargs):
        if icon == 'arrow':
            calls.append((val, kwargs.get('unit')))
        return real(draw, img, x, y, icon, val, *args, **kwargs)

    monkeypatch.setattr(weather, "_draw_stat", spy)
    fresh.Update.create_surface()
    assert calls == [(value, unit)]


# --- calendar panel ----------------------------------------------------------
def test_calendar_swipe_tap_and_reset(fresh):
    cal = fresh.State.PANELS[fresh.State.PANEL_CALENDAR]
    fresh.switch_panel(fresh.State.PANEL_CALENDAR)
    assert cal.on_vertical_swipe(1) and cal.offset == 1
    assert cal.on_vertical_swipe(-1) and cal.on_vertical_swipe(-1) and cal.offset == -1
    assert cal.on_tap((160, 440)) and cal.offset == 0      # tap below the grid: back to this month
    assert not cal.on_tap((160, 440))
    cal.on_vertical_swipe(1)
    fresh.switch_panel(fresh.State.PANEL_WEATHER)
    assert cal.offset == 0      # reset on leave


def test_calendar_redraws_after_midnight(fresh):
    cal = fresh.State.PANELS[fresh.State.PANEL_CALENDAR]
    cal.last_date = datetime.date.today()
    assert not cal.needs_redraw()
    cal.last_date = datetime.date.today() - datetime.timedelta(days=1)
    assert cal.needs_redraw()


# --- LCD panel ---------------------------------------------------------------
def test_lcd_hit_testing_matches_drawn_buttons(fresh):
    lcd = fresh.State.PANELS[fresh.State.PANEL_LCD]
    buttons = lcd._buttons()
    assert [b[1] for b in buttons] == [i['name'] for i in fresh.MONITOR_INPUTS]
    for i, _, y0, y1 in buttons:
        assert lcd._hit((160, (y0 + y1) // 2)) == i
    assert lcd._hit((160, 20)) is None
    assert lcd.on_hover((160, (buttons[1][2] + buttons[1][3]) // 2))
    assert fresh.State.HOVERED_BUTTON == 1
    assert not lcd.on_hover((160, (buttons[1][2] + buttons[1][3]) // 2))  # unchanged


def test_lcd_tap_switches_input(fresh, monkeypatch):
    switched = []
    monkeypatch.setattr(fresh, "switch_monitor_input", switched.append)
    lcd = fresh.State.PANELS[fresh.State.PANEL_LCD]
    _, _, y0, y1 = lcd._buttons()[2]
    lcd.on_tap((160, (y0 + y1) // 2))
    assert switched == [2]


# --- night mode --------------------------------------------------------------
@pytest.mark.parametrize("start, end, t, expected", [
    ("23:00", "07:00", (22, 59), False), ("23:00", "07:00", (23, 0), True),
    ("23:00", "07:00", (3, 0), True), ("23:00", "07:00", (7, 0), False),
    ("13:00", "15:00", (14, 0), True), ("13:00", "15:00", (15, 0), False),
])
def test_night_window(fresh, start, end, t, expected):
    fresh.config['NIGHT_MODE'] = {"ENABLED": True, "START": start, "END": end}
    assert fresh.night_window_active(datetime.datetime(2026, 1, 1, *t)) is expected


def test_night_mode_disabled_or_invalid(fresh):
    assert not fresh.night_window_active(datetime.datetime(2026, 1, 1, 3, 0))
    fresh.config['NIGHT_MODE'] = {"ENABLED": True, "START": "bad", "END": "07:00"}
    assert not fresh.night_window_active(datetime.datetime(2026, 1, 1, 3, 0))


def _night_now(app):
    now = datetime.datetime.now()
    app.config['NIGHT_MODE'] = {"ENABLED": True, "START": f"{now.hour:02d}:00",
                                "END": f"{(now.hour + 1) % 24:02d}:59", "BRIGHTNESS": 5, "WAKE_SECONDS": 30}


def test_night_mode_enter_wake_and_leave(fresh):
    _night_now(fresh)
    fresh.State.CURRENT_PANEL = fresh.State.PANEL_CALENDAR
    fresh.update_night_mode()
    assert fresh.State.NIGHT_ACTIVE and fresh.current_panel() is fresh.State.NIGHT_PANEL
    assert fresh.State.CURRENT_PANEL == fresh.State.PANEL_WEATHER   # wakes up on home
    assert fresh.get_brightness() == 5
    assert fresh.State.WEATHER_SURF_PANEL is fresh.State.NIGHT_PANEL
    assert not fresh.State.NIGHT_PANEL.chrome and not fresh.State.NIGHT_PANEL.shows_clock

    fresh.wake_from_night()
    fresh.update_night_mode()
    assert not fresh.State.NIGHT_ACTIVE and fresh.current_panel() is fresh.State.PANELS[0]

    fresh.State.NIGHT_WAKE_UNTIL = 0          # wake period over
    fresh.update_night_mode()
    assert fresh.State.NIGHT_ACTIVE

    fresh.config['NIGHT_MODE']['ENABLED'] = False
    fresh.update_night_mode()
    assert not fresh.State.NIGHT_ACTIVE


@pytest.mark.parametrize("style, expect", [("replace", "Updated 2h ago"), ("append", " · 2h ago")])
def test_stale_indicator_on_weather_panel(fresh, monkeypatch, style, expect):
    import time
    fresh.State.JSON_DATA['fetched_ts'] = int(time.time() - 2 * 3600 - 60)
    monkeypatch.setitem(fresh.config, 'LAYOUT', {'CITY': 'hero_below', 'STALE_STYLE': style})
    texts = []
    from PIL import ImageDraw
    real_text = ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        texts.append(text)
        return real_text(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", spy)
    fresh.Update.create_surface()
    assert expect in texts
    assert ("Test City" in texts) == (style == "append")


# --- dynamic panel visibility (LCD panel only with HDMI) ---------------------
@pytest.fixture
def hdmi(fresh, tmp_path, monkeypatch):
    """Fake DRM connector: returns a setter for 'connected' / 'disconnected'."""
    status = tmp_path / "card0-HDMI-A-1" / "status"
    status.parent.mkdir()
    monkeypatch.setattr(fresh, "HDMI_STATUS_GLOB", str(tmp_path / "card*-HDMI-A-*" / "status"))
    monkeypatch.setitem(fresh.config, 'MONITOR', {'SHOW_PANEL': 'auto'})
    fresh.State.LAST_VISIBLE = None

    def set_state(value):
        status.write_text(value + "\n")
    return set_state


def test_hdmi_detection(fresh, hdmi, monkeypatch):
    hdmi("connected")
    assert fresh.hdmi_connected() is True
    hdmi("disconnected")
    assert fresh.hdmi_connected() is False
    monkeypatch.setattr(fresh, "HDMI_STATUS_GLOB", "/nonexistent/*/status")
    assert fresh.hdmi_connected() is None


def test_lcd_panel_hidden_without_hdmi(fresh, hdmi):
    S = fresh.State
    hdmi("disconnected")
    fresh.refresh_panel_visibility(force=True)
    assert fresh.visible_panels() == [S.PANEL_WEATHER, S.PANEL_CALENDAR]
    fresh.step_panel(1)
    assert S.CURRENT_PANEL == S.PANEL_CALENDAR          # skips the LCD panel
    fresh.step_panel(1)
    assert S.CURRENT_PANEL == S.PANEL_WEATHER
    fresh.step_panel(-1)
    assert S.CURRENT_PANEL == S.PANEL_CALENDAR


def test_unplugging_while_on_lcd_panel_goes_home(fresh, hdmi):
    S = fresh.State
    hdmi("connected")
    fresh.refresh_panel_visibility(force=True)
    fresh.step_panel(1)
    assert S.CURRENT_PANEL == S.PANEL_LCD
    hdmi("disconnected")
    assert fresh.refresh_panel_visibility()
    assert S.CURRENT_PANEL == S.PANEL_WEATHER
    assert not fresh.refresh_panel_visibility()           # no change -> no redraw


def test_show_panel_overrides(fresh, hdmi, monkeypatch):
    lcd = fresh.State.PANELS[fresh.State.PANEL_LCD]
    hdmi("disconnected")
    fresh.State.HDMI_CONNECTED = fresh.hdmi_connected()
    monkeypatch.setitem(fresh.config, 'MONITOR', {'SHOW_PANEL': 'always'})
    assert lcd.visible()
    monkeypatch.setitem(fresh.config, 'MONITOR', {'SHOW_PANEL': 'never'})
    hdmi("connected")
    fresh.State.HDMI_CONNECTED = fresh.hdmi_connected()
    assert not lcd.visible()
    fresh.State.HDMI_CONNECTED = None                       # unknown (desktop) -> shown in auto
    monkeypatch.setitem(fresh.config, 'MONITOR', {'SHOW_PANEL': 'auto'})
    assert lcd.visible()


def test_page_dots_follow_visible_panels(fresh, hdmi, monkeypatch):
    drawn = []
    from PIL import ImageDraw
    real = ImageDraw.ImageDraw.ellipse
    monkeypatch.setattr(ImageDraw.ImageDraw, "ellipse",
                        lambda self, xy, *a, **k: (drawn.append(xy), real(self, xy, *a, **k)))
    for state, n in (("connected", 3), ("disconnected", 2)):
        hdmi(state)
        fresh.State.HDMI_CONNECTED = fresh.hdmi_connected()
        drawn.clear()
        fresh.Update._draw_footer(ImageDraw.Draw(fresh.State.WEATHER_SURF), fresh.State.PANELS[0])
        assert len(drawn) == n


def test_hdmi_detected_via_ddc_when_hotplug_is_missing(fresh, hdmi, monkeypatch):
    hdmi("disconnected")                                   # monitor without HPD
    monkeypatch.setattr(fresh, "ddc_edid_present", lambda d: True)
    assert fresh.hdmi_connected() is True
    monkeypatch.setattr(fresh, "ddc_edid_present", lambda d: False)
    assert fresh.hdmi_connected() is False


def test_ddc_probe_without_bus_is_false(fresh, tmp_path):
    assert fresh.ddc_edid_present(str(tmp_path)) is False   # no 'ddc' link


# --- 7-day detail sub-page -----------------------------------------------------
def test_detail_opens_from_weather_and_closes(fresh):
    S = fresh.State
    weather = S.PANELS[S.PANEL_WEATHER]
    weather.on_tap((160, 240))
    assert S.OVERLAY is S.DETAIL_PANEL and fresh.current_panel() is S.DETAIL_PANEL
    assert S.WEATHER_SURF_PANEL is S.DETAIL_PANEL and not S.DETAIL_PANEL.shows_clock
    assert not S.DETAIL_PANEL.on_vertical_swipe(-1) and S.OVERLAY is S.DETAIL_PANEL  # swipe: stays
    S.DETAIL_PANEL.on_tap((160, 240))                     # a tap goes back
    assert S.OVERLAY is None and fresh.current_panel() is weather
    weather.on_vertical_swipe(1)                          # swipe up opens too
    assert S.OVERLAY is S.DETAIL_PANEL
    S.DETAIL_PANEL.on_tap((10, 10))
    assert S.OVERLAY is None


def test_detail_closed_by_panel_switch_and_night(fresh):
    S = fresh.State
    fresh.open_overlay(S.DETAIL_PANEL)
    fresh.step_panel(1)
    assert S.OVERLAY is None and S.CURRENT_PANEL != S.PANEL_WEATHER
    fresh.switch_panel(S.PANEL_WEATHER)
    fresh.open_overlay(S.DETAIL_PANEL)
    import datetime
    now = datetime.datetime.now()
    fresh.config['NIGHT_MODE'] = {"ENABLED": True, "START": f"{now.hour:02d}:00",
                                  "END": f"{(now.hour + 1) % 24:02d}:59"}
    fresh.update_night_mode()
    assert S.NIGHT_ACTIVE and S.OVERLAY is None


def test_detail_needs_data(fresh):
    fresh.State.JSON_DATA = {}
    fresh.open_overlay(fresh.State.DETAIL_PANEL)
    assert fresh.State.OVERLAY is None


@pytest.mark.parametrize("theme", ["example.theme", "darcula.theme"])
def test_detail_renders(fresh, theme, monkeypatch):
    warnings = []
    monkeypatch.setattr(fresh.logger, "warning", lambda msg, *a, **k: warnings.append(msg))
    fresh.load_theme(theme)
    fresh.open_overlay(fresh.State.DETAIL_PANEL)
    assert fresh.State.WEATHER_SURF_PANEL is fresh.State.DETAIL_PANEL and not warnings


def test_hero_block_is_visually_centered(fresh):
    from PIL import Image, ImageChops
    for temp, city in ((8, "New Taipei City"), (-3, "Xindian District"), (27, "Taipei")):
        fresh.State.JSON_DATA['current']['data'][0].update(temp=temp, city_name=city)
        img = fresh.Update.create_surface().convert("RGB")
        crop = img.crop((0, fresh.HERO_Y, 320, fresh.HERO_Y + 92))
        mask = ImageChops.difference(crop, Image.new("RGB", crop.size, fresh.BACKGROUND)).convert("L")
        x0, _, x1, _ = mask.point(lambda v: 255 if v > 25 else 0).getbbox()
        assert abs(x0 - (320 - x1)) <= 2, (temp, city, x0, 320 - x1)


def test_tomorrow_row(fresh, monkeypatch):
    texts = []
    from PIL import ImageDraw
    real_text = ImageDraw.ImageDraw.text
    monkeypatch.setattr(ImageDraw.ImageDraw, "text",
                        lambda self, xy, text, *a, **k: (texts.append(text), real_text(self, xy, text, *a, **k)))
    fresh.Update.create_surface()
    tomorrow = fresh.State.JSON_DATA['daily']['data'][1]
    assert "Tomorrow" in texts
    assert f"{int(round(tomorrow['low_temp']))}°" in texts and f"{int(round(tomorrow['high_temp']))}°" in texts


# --- day detail page (tap a calendar date) -------------------------------------
def test_tap_calendar_date_opens_day_page(fresh):
    import datetime
    S = fresh.State
    fresh.switch_panel(S.PANEL_CALENDAR)                    # renders -> fills CALENDAR.cells
    cal = S.PANELS[S.PANEL_CALENDAR]
    day = datetime.date.today().replace(day=15)
    x0, y0, x1, y1 = S.CALENDAR.cells[day]
    cal.on_tap(((x0 + x1) / 2, (y0 + y1) / 2))
    assert S.OVERLAY is S.DAY_PANEL and S.DAY_PANEL.day == day
    assert S.WEATHER_SURF_PANEL is S.DAY_PANEL


def test_day_page_swipes_days_and_closes_on_that_month(fresh):
    import datetime
    S = fresh.State
    fresh.switch_panel(S.PANEL_CALENDAR)
    today = datetime.date.today()
    last = today.replace(day=28)
    S.DAY_PANEL.show(last)
    for _ in range(10):                                     # into next month
        assert S.DAY_PANEL.on_horizontal_swipe(1)
    assert S.DAY_PANEL.day == last + datetime.timedelta(days=10)
    S.DAY_PANEL.on_tap((160, 240))                          # a tap closes
    assert S.OVERLAY is None
    assert S.PANELS[S.PANEL_CALENDAR].offset == 1           # calendar shows the viewed month


def test_tap_outside_dates_resets_month(fresh):
    S = fresh.State
    fresh.switch_panel(S.PANEL_CALENDAR)
    cal = S.PANELS[S.PANEL_CALENDAR]
    cal.offset = 2
    assert cal.on_tap((160, 440)) and cal.offset == 0 and S.OVERLAY is None


@pytest.mark.parametrize("theme", ["example.theme", "darcula.theme"])
def test_day_page_renders(fresh, theme, monkeypatch):
    import datetime
    warnings = []
    monkeypatch.setattr(fresh.logger, "warning", lambda msg, *a, **k: warnings.append(msg))
    fresh.load_theme(theme)
    fresh.State.CURRENT_PANEL = fresh.State.PANEL_CALENDAR
    for day in (datetime.date.today(), datetime.date(2026, 12, 25), datetime.date(2030, 2, 3)):
        fresh.State.DAY_PANEL.show(day)
        assert fresh.State.WEATHER_SURF_PANEL is fresh.State.DAY_PANEL
    assert not warnings


def test_tap_calendar_header_opens_today(fresh):
    import datetime
    S = fresh.State
    fresh.switch_panel(S.PANEL_CALENDAR)
    cal = S.PANELS[S.PANEL_CALENDAR]
    cal.offset = 3                                          # even when another month is shown
    fresh.Update.create_surface()
    cal.on_tap((160, 40))
    assert S.OVERLAY is S.DAY_PANEL and S.DAY_PANEL.day == datetime.date.today()
    S.DAY_PANEL.on_tap(None)                                # closing returns to today's month
    assert S.OVERLAY is None and cal.offset == 0


# --- sun & moon panel ------------------------------------------------------------
@pytest.mark.parametrize("theme", ["example.theme", "darcula.theme"])
def test_sky_panel_renders(fresh, theme, monkeypatch):
    pytest.importorskip("astral")
    warnings = []
    monkeypatch.setattr(fresh.logger, "warning", lambda msg, *a, **k: warnings.append(msg))
    fresh.load_theme(theme)
    sky = fresh.State.SKY_PANEL
    fresh.open_overlay(sky)
    assert fresh.State.WEATHER_SURF_PANEL is sky and not warnings
    assert sky._data.get("sun") and len(sky._data["curve"]) > 100
    assert not sky.needs_redraw()


def test_sky_panel_without_astral(fresh, monkeypatch):
    import builtins
    real_import = builtins.__import__

    def no_astral(name, *a, **k):
        if name.startswith("astral"):
            raise ImportError(name)
        return real_import(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_astral)
    fresh.open_overlay(fresh.State.SKY_PANEL)                 # still renders (no times)
    assert fresh.State.WEATHER_SURF_PANEL is fresh.State.SKY_PANEL


def test_tap_clock_opens_sky_elsewhere_detail(fresh):
    S = fresh.State
    weather = S.PANELS[S.PANEL_WEATHER]
    weather.on_tap((160, fresh.z(fresh.CLOCK_Y)))             # clock
    assert S.OVERLAY is S.SKY_PANEL
    S.SKY_PANEL.on_tap((160, 240))                             # a tap returns
    assert S.OVERLAY is None
    weather.on_tap((280, fresh.z(fresh.DATE_Y)))               # date / moon
    assert S.OVERLAY is S.SKY_PANEL
    S.SKY_PANEL.on_tap(None)
    weather.on_tap((160, 300))                                 # below: 7-day detail
    assert S.OVERLAY is S.DETAIL_PANEL
