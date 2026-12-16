"""calendar_panel.py: pure Pillow rendering + holiday logic (no pygame needed)."""
import datetime
import os

import pytest
from PIL import Image, ImageChops

from calendar_panel import (CalendarPanel, HolidayProvider, MONTH_NAMES, blend, is_dark,
                            season_colors, shift_month)

FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts") + "/"


@pytest.mark.parametrize("y, m, off, expected", [
    (2026, 12, 1, (2027, 1)), (2026, 1, -1, (2025, 12)), (2026, 6, 0, (2026, 6)),
    (2026, 3, -14, (2025, 1)), (2026, 11, 26, (2029, 1)),
])
def test_shift_month(y, m, off, expected):
    assert shift_month(y, m, off) == expected


def test_season_colors_follow_quarter_and_theme():
    light, dark = (246, 246, 243), (18, 18, 20)
    assert season_colors(1, light)["accent"] == season_colors(3, light)["accent"]
    assert season_colors(3, light)["accent"] != season_colors(4, light)["accent"]
    # accent text is lightened on dark backgrounds, unchanged on light ones
    assert season_colors(12, light)["accent_text"] == season_colors(12, light)["accent"]
    assert sum(season_colors(12, dark)["accent_text"]) > sum(season_colors(12, dark)["accent"])
    assert is_dark(dark) and not is_dark(light)
    assert blend((0, 0, 0), (255, 255, 255), 0.5) == (128, 128, 128)


def test_holiday_provider_config_overrides_without_package():
    hp = HolidayProvider({"COUNTRY": None, "HOLIDAYS": {"2026-12-24": "Xmas Eve", "bad-date": "x"}})
    assert hp.get(2026) == {datetime.date(2026, 12, 24): "Xmas Eve"}
    assert hp.get(2025) == {}


def test_holiday_names_default_to_english():
    pytest.importorskip("holidays")
    hp = HolidayProvider({"COUNTRY": "TW"})
    assert hp.language == "en_US"
    assert hp.get(2026)[datetime.date(2026, 12, 25)] == "Constitution Day"


def test_empty_name_removes_package_holiday():
    pytest.importorskip("holidays")
    hp = HolidayProvider({"COUNTRY": "TW", "HOLIDAYS": {"2026-12-25": ""}})
    assert datetime.date(2026, 12, 25) not in hp.get(2026)


def test_group_holidays_merges_runs_and_observed():
    d = datetime.date
    groups = CalendarPanel.group_holidays({
        d(2026, 2, 15): "Chinese New Year's Eve", d(2026, 2, 16): "Chinese New Year's Eve",
        d(2026, 2, 17): "Chinese New Year", d(2026, 2, 20): "Chinese New Year's Eve (observed)",
        d(2026, 2, 18): "Chinese New Year", d(2026, 2, 19): "Chinese New Year",
        d(2026, 2, 28): "Peace Memorial Day",
    })
    assert groups == [[d(2026, 2, 15), d(2026, 2, 20), "Chinese New Year"],
                      [d(2026, 2, 28), d(2026, 2, 28), "Peace Memorial Day"]]


def test_next_holiday_includes_ongoing_run():
    panel = CalendarPanel(320, 450, FONTS, {"COUNTRY": None, "HOLIDAYS": {
        "2026-02-16": "A", "2026-02-17": "A", "2026-02-18": "A"}})
    assert panel.next_holiday(datetime.date(2026, 2, 17))[:2] == (datetime.date(2026, 2, 16),
                                                                  datetime.date(2026, 2, 18))
    assert panel.next_holiday(datetime.date(2026, 3, 1)) is None


def _header_ink_box(panel, month):
    img = Image.new("RGB", (320, 450))
    panel.render(img, 2026, month, today=datetime.date(2026, month, 1))
    head = img.crop((0, 0, 320, 135))
    bg = Image.new("RGB", head.size, head.getpixel((2, 2)))
    mask = ImageChops.difference(head, bg).convert("L").point(lambda v: 255 if v > 60 else 0)
    return mask.getbbox()


def test_header_group_is_horizontally_symmetric_for_every_month():
    panel = CalendarPanel(320, 450, FONTS, {"COUNTRY": None})
    for month in range(1, 13):
        x0, _, x1, _ = _header_ink_box(panel, month)
        assert abs(x0 - (320 - x1)) <= 2, (MONTH_NAMES[month - 1], x0, 320 - x1)


def test_header_layout_is_month_independent():
    panel = CalendarPanel(320, 450, FONTS, {"COUNTRY": None})
    layout = panel.header_layout(135)
    assert layout["month_cap"] == layout["block_h"]  # abbreviation as tall as number + pill
    boxes = [_header_ink_box(panel, m) for m in range(1, 13)]
    assert len({(b[1], b[3]) for b in boxes}) <= 2  # same top/bottom lines (+-1px AA)


def test_render_marks_today_and_returns_context():
    panel = CalendarPanel(320, 450, FONTS, {"COUNTRY": None, "HOLIDAYS": {"2026-12-25": "X"}})
    img = Image.new("RGB", (320, 450))
    ctx = panel.render(img, 2026, 12, today=datetime.date(2026, 12, 16))
    assert ctx.holidays == {datetime.date(2026, 12, 25): "X"}
    assert ctx.extras_box[3] == 450
