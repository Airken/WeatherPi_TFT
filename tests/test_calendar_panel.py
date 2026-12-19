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


# --- lunar calendar & CJK text ---------------------------------------------------
@pytest.mark.parametrize("day, expected", [
    ((2026, 2, 17), ("正月", "month")),        # Lunar New Year
    ((2026, 12, 22), ("冬至", "term")),        # solar term (Traditional)
    ((2026, 3, 5), ("驚蟄", "term")),          # simplified 惊蛰 converted
    ((2026, 12, 9), ("十一月", "month")),      # 冬月 shown Taiwan style
    ((2025, 7, 25), ("閏六月", "month")),      # leap month
    ((2026, 12, 19), ("十一", "day")),
])
def test_lunar_label(day, expected):
    pytest.importorskip("lunar_python")
    from calendar_panel import lunar_label
    assert lunar_label(datetime.date(*day)) == expected


def test_mixed_text_helpers():
    from PIL import ImageDraw, ImageFont
    from calendar_panel import fit_mixed, has_cjk, mixed_length
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    latin = ImageFont.truetype(FONTS + "Roboto-Medium.ttf", 12)
    cjk = ImageFont.truetype(FONTS + "DroidSansFallback-TW-subset.ttf", 12)
    text = "12/25 行憲紀念日 · in 6 days"
    assert has_cjk(text) and not has_cjk("Constitution Day")
    w = mixed_length(draw, text, latin, cjk)
    assert w > draw.textlength("12/25  · in 6 days", font=latin)
    short = fit_mixed(draw, text, latin, cjk, w / 2)
    assert short.endswith("…") and mixed_length(draw, short, latin, cjk) <= w / 2


def test_cjk_subset_covers_lunar_and_tw_holiday_names():
    holidays = pytest.importorskip("holidays")
    ttlib = pytest.importorskip("fontTools.ttLib")
    TTFont = ttlib.TTFont
    font = TTFont(FONTS + "DroidSansFallback-TW-subset.ttf")
    cmap = font.getBestCmap()
    names = set()
    for y in range(2024, 2031):
        names.update(holidays.country_holidays("TW", years=y, language="zh_TW").values())
    needed = set("初一二三四五六七八九十廿正臘月閏立春驚蟄穀雨小滿芒種處暑霜降冬至") | set("".join(names))
    missing = {c for c in needed if ord(c) >= 0x2E80 and ord(c) not in cmap}
    assert not missing, missing


def test_group_holidays_strips_zh_observed():
    d = datetime.date
    groups = CalendarPanel.group_holidays({d(2026, 2, 27): "和平紀念日（補假）", d(2026, 2, 28): "和平紀念日"})
    assert groups == [[d(2026, 2, 27), d(2026, 2, 28), "和平紀念日"]]


@pytest.mark.parametrize("language", [None, "zh_TW"])
def test_render_with_lunar_and_language(language):
    pytest.importorskip("lunar_python")
    panel = CalendarPanel(320, 450, FONTS, {"COUNTRY": "TW", "LANGUAGE": language})
    img = Image.new("RGB", (320, 450))
    ctx = panel.render(img, 2026, 2, today=datetime.date(2026, 2, 17))
    assert ctx.holidays


def test_almanac_traditional_and_covered_by_font():
    pytest.importorskip("lunar_python")
    ttlib = pytest.importorskip("fontTools.ttLib")
    from calendar_panel import almanac
    a = almanac(datetime.date(2026, 12, 25))
    assert a["lunar"] == "十一月十七" and a["year"] == "丙午年" and a["zodiac"] == "馬"
    assert "理髮" in a["yi"] and "開市" in a["ji"] and a["chong"] == "沖兔（丁卯）" and a["sha"] == "東"
    cmap = ttlib.TTFont(FONTS + "DroidSansFallback-TW-subset.ttf").getBestCmap()
    d, missing = datetime.date(2026, 1, 1), set()
    while d.year == 2026:
        info = almanac(d)
        text = "".join(info["yi"] + info["ji"]) + info["chong"] + info["sha"] + info["year"] + info["zodiac"]
        missing |= {c for c in text if ord(c) >= 0x2E80 and ord(c) not in cmap}
        d += datetime.timedelta(days=1)
    assert not missing, missing


def test_lunar_years_are_cached_across_january():
    """January needs two lunar years; lunar_python alone recomputes them for every day."""
    pytest.importorskip("lunar_python")
    from lunar_python import LunarYear
    from calendar_panel import lunar_label
    calls = []
    real = LunarYear.compute
    LunarYear.compute = lambda self: (calls.append(1), real(self))[1]
    try:
        for day in range(1, 32):
            lunar_label(datetime.date(2031, 1, day))
    finally:
        LunarYear.compute = real
    assert len(calls) <= 2
