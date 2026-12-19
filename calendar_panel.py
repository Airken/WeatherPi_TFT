#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Monthly calendar panel for WeatherPiTFT.

Design inspired by a desk calendar: a seasonal coloured header with a large
month abbreviation, a weekday bar, a date grid (weekends / holidays in the
accent colour, today highlighted) and an "extras" area at the bottom.

The module only depends on Pillow so it can be rendered and tested without
pygame. Extension points:

* ``HolidayProvider``  - combine the optional ``holidays`` package with
  holidays defined in config.json; subclass or replace for other sources.
* ``CalendarPanel.decorators`` - list of callables
  ``fn(img, draw, ctx) -> bool``. They are called in order for the bottom
  "extras" area; the first one returning True wins. Default decorator lists
  the month's holidays. A future illustration decorator (e.g. drawing
  ``icons/calendar/MM.png``) can simply be inserted at the front.
* ``SEASON_PALETTES`` / ``CALENDAR.PALETTES`` in config - per-month colours.
"""

import calendar
import datetime
import logging
import os
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

# (accent, light tint) per quarter: Q1 blue, Q2 red, Q3 orange, Q4 green
SEASON_PALETTES = [
    ((26, 115, 232), (212, 228, 250)),
    ((234, 67, 53), (250, 218, 214)),
    ((242, 153, 0), (253, 232, 196)),
    ((24, 128, 56), (206, 234, 214)),
]
GOOGLE_COLORS = [(66, 133, 244), (234, 67, 53), (251, 188, 5), (52, 168, 83)]

PAPER_BG = (246, 246, 243)
PAPER_TEXT = (60, 64, 67)
PAPER_MUTED = (154, 160, 166)
WHITE = (255, 255, 255)

WEEKDAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
MONTH_NAMES = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
               "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


CJK_FONT_DEFAULT = "DroidSansFallback-TW-subset.ttf"  # Apache-2.0, subset for lunar/holiday text


def has_cjk(text: str) -> bool:
    """True if text contains CJK characters (needs the CJK font; Roboto has none)."""
    return any(ord(ch) >= 0x2E80 for ch in text)


def _runs(text: str):
    """Splits text into (is_cjk, chunk) runs."""
    runs = []
    for ch in text:
        cjk = ord(ch) >= 0x2E80
        if runs and runs[-1][0] == cjk:
            runs[-1][1] += ch
        else:
            runs.append([cjk, ch])
    return runs


def mixed_length(draw, text: str, latin, cjk) -> float:
    """Width of text drawn with draw_mixed()."""
    return sum(draw.textlength(chunk, font=cjk if is_cjk else latin) for is_cjk, chunk in _runs(text))


def draw_mixed(draw, xy, text: str, latin, cjk, fill, anchor="lm") -> float:
    """
    Draws text left-aligned at xy, switching between a Latin font and a CJK font per run
    (the CJK subset font has no Latin glyphs, Roboto has no CJK). anchor: 'l?' only.
    Returns the drawn width.
    """
    x, y = xy
    for is_cjk, chunk in _runs(text):
        font = cjk if is_cjk else latin
        draw.text((x, y), chunk, font=font, fill=fill, anchor=anchor)
        x += draw.textlength(chunk, font=font)
    return x - xy[0]


def fit_mixed(draw, text: str, latin, cjk, max_w) -> str:
    """Truncates text with an ellipsis so mixed_length() <= max_w."""
    if mixed_length(draw, text, latin, cjk) <= max_w:
        return text
    while text and mixed_length(draw, text + "…", latin, cjk) > max_w:
        text = text[:-1]
    return text + "…"


# lunar_python returns Simplified Chinese; convert what can appear in labels (Taiwan style)
_S2T_PAIRS = {
    # solar terms / months
    "惊": "驚", "蛰": "蟄", "谷": "穀", "满": "滿", "种": "種", "处": "處", "腊": "臘", "闰": "閏",
    # almanac (宜/忌, 沖煞, zodiac) vocabulary used by lunar_python
    "东": "東", "丧": "喪", "习": "習", "产": "產", "亲": "親", "仓": "倉", "会": "會", "佣": "傭",
    "养": "養", "动": "動", "医": "醫", "厕": "廁", "发": "髮", "启": "啟", "坏": "壞", "坟": "墳",
    "墙": "牆", "学": "學", "宁": "寧", "寿": "壽", "帐": "帳", "庙": "廟", "开": "開", "归": "歸",
    "扫": "掃", "挂": "掛", "斋": "齋", "断": "斷", "无": "無", "机": "機", "桥": "橋", "殓": "殮",
    "涂": "塗", "渔": "漁", "猎": "獵", "猪": "豬", "盖": "蓋", "竖": "豎", "筑": "築", "纳": "納",
    "绘": "繪", "络": "絡", "经": "經", "结": "結", "网": "網", "艺": "藝", "蚁": "蟻", "补": "補",
    "订": "訂", "讼": "訟", "词": "詞", "诸": "諸", "谢": "謝", "财": "財", "货": "貨", "车": "車",
    "进": "進", "针": "針", "钻": "鑽", "门": "門", "问": "問", "饰": "飾", "馀": "餘", "马": "馬",
    "鸡": "雞", "龙": "龍", "岁": "歲", "冲": "沖", "煞": "煞",
}
_S2T = str.maketrans(_S2T_PAIRS)
_MONTH_TW = {"冬": "十一", "臘": "十二"}


_LUNAR_YEARS = {}


def _lunar(d: datetime.date):
    """
    lunar_python's Lunar for a date. lunar_python caches only ONE LunarYear (~0.1s to
    compute on a Pi Zero 2), and dates in January / early February need two (solar and
    lunar year differ), so the cache thrashes and a month took 3+ s. Keep every year.
    Raises ImportError if lunar_python is not installed.
    """
    from lunar_python import Solar, LunarYear
    if not getattr(LunarYear, "_weatherpi_cached", False):
        original = LunarYear.fromYear

        def from_year(year):
            if year not in _LUNAR_YEARS:
                if len(_LUNAR_YEARS) >= 8:
                    _LUNAR_YEARS.clear()
                _LUNAR_YEARS[year] = original(year)
            return _LUNAR_YEARS[year]
        LunarYear.fromYear = staticmethod(from_year)
        LunarYear._weatherpi_cached = True
    return Solar.fromYmd(d.year, d.month, d.day).getLunar()


def lunar_label(d: datetime.date):
    """
    (text, kind) for the lunar calendar line under a date, Taiwan style:
      kind "term"  - one of the 24 solar terms (e.g. 冬至)
      kind "month" - first day of a lunar month (e.g. 正月, 閏六月, 十二月)
      kind "day"   - lunar day (e.g. 十五, 廿三)
    Returns None if lunar_python is not installed.
    """
    try:
        lunar = _lunar(d)
    except ImportError:
        return None
    term = lunar.getJieQi()
    if term:
        return term.translate(_S2T), "term"
    day = lunar.getDayInChinese()
    if day == "初一":
        month = lunar.getMonthInChinese().translate(_S2T)
        leap = month.startswith("閏")
        month = _MONTH_TW.get(month.lstrip("閏"), month.lstrip("閏"))
        return ("閏" if leap else "") + month + "月", "month"
    return day, "day"


def lunar_full(d: datetime.date):
    """Full lunar date in Traditional Chinese, Taiwan style, e.g. '十一月十五' / '閏六月初一'."""
    try:
        lunar = _lunar(d)
    except ImportError:
        return None
    month = lunar.getMonthInChinese().translate(_S2T)
    leap = month.startswith("閏")
    month = _MONTH_TW.get(month.lstrip("閏"), month.lstrip("閏"))
    return ("閏" if leap else "") + month + "月" + lunar.getDayInChinese()


def _chong(desc: str) -> str:
    """'(丁卯)兔' -> '沖兔（丁卯）'."""
    if desc.startswith("(") and ")" in desc:
        gz, animal = desc[1:desc.index(")")], desc[desc.index(")") + 1:]
        return f"沖{animal}（{gz}）"
    return "沖" + desc


def almanac(d: datetime.date):
    """
    Farmer's almanac (農民曆) data for a date, Traditional Chinese, or None without lunar_python:
      {'lunar': '十一月十七', 'year': '丙午年', 'zodiac': '馬', 'day_ganzhi': '癸酉',
       'yi': [...], 'ji': [...], 'chong': '沖兔(丁卯)', 'sha': '東'}
    """
    try:
        lunar = _lunar(d)
    except ImportError:
        return None
    t = lambda x: x.translate(_S2T)
    return {
        'lunar': lunar_full(d),
        'year': t(lunar.getYearInGanZhi()) + "年",
        'zodiac': t(lunar.getYearShengXiao()),
        'day_ganzhi': t(lunar.getDayInGanZhi()),
        'yi': [t(x) for x in lunar.getDayYi()],
        'ji': [t(x) for x in lunar.getDayJi()],
        'chong': _chong(t(lunar.getDayChongDesc())),
        'sha': t(lunar.getDaySha()),
    }


def shift_month(year: int, month: int, offset: int) -> tuple:
    """Returns (year, month) shifted by ``offset`` months."""
    m = month - 1 + offset
    return year + m // 12, m % 12 + 1


def blend(a: tuple, b: tuple, t: float) -> tuple:
    """Linear blend from colour a (t=0) to colour b (t=1)."""
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def is_dark(color: tuple) -> bool:
    r, g, b = color[:3]
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128


def season_colors(month: int, background: tuple, palettes: list = None) -> dict:
    """
    Shared accent colours for all panels, derived from the month and the
    current theme background.

    Returns dict with:
      accent      - solid fill colour (header band, today circle)
      accent_text - accent for text/lines on ``background`` (lighter on dark themes)
      tint        - subtle accent-tinted surface on ``background``
    """
    if isinstance(palettes, list) and len(palettes) == 12:
        accent = tuple(palettes[month - 1][0])
    else:
        accent = SEASON_PALETTES[(month - 1) // 3][0]
    bg = tuple(background[:3])
    dark = is_dark(bg)
    return {
        "accent": accent,
        "accent_text": blend(accent, (255, 255, 255), 0.4) if dark else accent,
        "tint": blend(accent, bg, 0.72 if dark else 0.78),
    }


# --------------------------------------------------------------------------
# Holidays
# --------------------------------------------------------------------------
class HolidayProvider:
    """
    Supplies {date: name} for a year.

    Sources (later ones override earlier ones):
      1. ``holidays`` python package (optional) for ``COUNTRY``
      2. ``CALENDAR.HOLIDAYS`` in config: {"YYYY-MM-DD": "Name"}
         An empty name removes a holiday coming from the package.
    """

    def __init__(self, cal_config: dict):
        self.country = cal_config.get("COUNTRY")
        self.subdiv = cal_config.get("SUBDIV")
        # Always pass an explicit language: otherwise the holidays package picks one
        # from the LANG environment variable, which differs between machines/sudo
        # (e.g. en_GB is unsupported for TW and falls back to Chinese names, which
        # Latin-only fonts like Roboto cannot render).
        self.language = cal_config.get("LANGUAGE") or "en_US"
        self.custom = cal_config.get("HOLIDAYS", {}) or {}
        self._cache = {}

    def _from_package(self, year: int) -> dict:
        if not self.country:
            return {}
        try:
            import holidays as hol_pkg
        except ImportError:
            logger.info("python package 'holidays' not installed; using config holidays only")
            return {}
        kwargs = {"years": year}
        if self.subdiv:
            kwargs["subdiv"] = self.subdiv
        if self.language:
            kwargs["language"] = self.language
        try:
            return dict(hol_pkg.country_holidays(self.country, **kwargs))
        except Exception as e:  # unknown country / language etc.
            logger.warning(f"holidays package failed for {self.country}: {e}")
            return {}

    def get(self, year: int) -> dict:
        if year in self._cache:
            return self._cache[year]
        result = self._from_package(year)
        for key, name in self.custom.items():
            try:
                d = datetime.date.fromisoformat(key)
            except ValueError:
                logger.warning(f"Invalid holiday date in config: {key}")
                continue
            if d.year != year:
                continue
            if name:
                result[d] = name
            else:
                result.pop(d, None)
        self._cache[year] = result
        return result

    def get_range(self, start: datetime.date, end: datetime.date) -> dict:
        """Holidays with start <= date <= end (may span years)."""
        out = {}
        for y in range(start.year, end.year + 1):
            out.update({d: n for d, n in self.get(y).items() if start <= d <= end})
        return out


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------
@dataclass
class CalendarContext:
    """Everything a decorator needs to draw into the extras area."""
    year: int
    month: int
    today: datetime.date
    accent: tuple                      # accent for text/lines on bg
    tint: tuple
    bg: tuple
    text: tuple
    muted: tuple
    holidays: dict                     # holidays within the shown month
    extras_box: tuple                  # (x0, y0, x1, y1)
    fonts: dict = field(default_factory=dict)


class CalendarPanel:
    def __init__(self, width: int, height: int, font_path: str, cal_config: dict = None, zoom: float = 1.0):
        self.cfg = cal_config or {}
        self.width = width
        self.height = height
        self.zoom = zoom
        self.font_path = font_path
        self.first_weekday = int(self.cfg.get("FIRST_WEEKDAY", 6))  # 6 = Sunday
        self.follow_theme = bool(self.cfg.get("FOLLOW_THEME", True))
        # Lunar date / solar term under each day (needs lunar_python + the CJK font)
        self.lunar = bool(self.cfg.get("LUNAR", True))
        # Return to the weather panel after the global idle timeout?
        self.idle_return = bool(self.cfg.get("IDLE_RETURN", True))
        self.holidays = HolidayProvider(self.cfg)
        self.decorators = [self.draw_holiday_list]
        self.cells = {}          # date -> (x0, y0, x1, y1) of the last render, for hit-testing
        self.header_box = None   # (x0, y0, x1, y1) of the month header band
        self._fonts = None

    # ---- helpers ---------------------------------------------------------
    def cjk_font(self, size: int):
        """CJK-capable font (CALENDAR.FONT_CJK, default the bundled Traditional Chinese subset)."""
        name = self.cfg.get("FONT_CJK", CJK_FONT_DEFAULT)
        path = name if os.path.isabs(name) else self.font_path + name
        try:
            return ImageFont.truetype(path, self.s(size))
        except OSError:
            logger.warning(f"CJK font {path} not found; Chinese text will not render")
            return ImageFont.truetype(self.font_path + "Roboto-Medium.ttf", self.s(size))

    def font_for(self, text: str, latin, cjk):
        return cjk if has_cjk(text) else latin

    def s(self, v: float) -> int:
        return int(round(v * self.zoom))

    @property
    def fonts(self) -> dict:
        if self._fonts is None:
            bold = self.font_path + self.cfg.get("FONT_BOLD", "Roboto-Bold.ttf")
            medium = self.font_path + self.cfg.get("FONT_MEDIUM", "Roboto-Medium.ttf")
            self._fonts = {
                "month_num": ImageFont.truetype(bold, self.s(self.HEADER_NUM_SIZE)),
                "year": ImageFont.truetype(bold, self.s(self.HEADER_YEAR_SIZE)),
                "weekday": ImageFont.truetype(bold, self.s(13)),
                "day": ImageFont.truetype(medium, self.s(19)),
                "day_bold": ImageFont.truetype(bold, self.s(19)),
                "small": ImageFont.truetype(medium, self.s(13)),
                "lunar": self.cjk_font(11),
                "small_cjk": self.cjk_font(13),
            }
        return self._fonts

    # Header geometry (reference px at zoom 1.0)
    HEADER_PAD = 14          # minimum left/right margin
    HEADER_NUM_SIZE = 48     # month number font size
    HEADER_YEAR_SIZE = 17
    HEADER_PILL_H = 24
    HEADER_GAP = 5           # number ink bottom -> pill top
    HEADER_SPACE = 14        # space between month abbreviation and right block
    HEADER_RAISE = 4         # shift the whole block up from vertical center

    def header_layout(self, header_h: int) -> dict:
        """
        Computes (and caches) vertical header geometry and the abbreviation font.
        The font size is derived so its cap height equals the right block height,
        then capped so the widest month + HEADER_SPACE + block still fits within
        HEADER_PAD margins. Horizontal centering is done per month in render().
        """
        key = (header_h, self.width)
        if getattr(self, "_header_cache", (None,))[0] == key:
            return self._header_cache[1]
        f = self.fonts
        bold = self.font_path + self.cfg.get("FONT_BOLD", "Roboto-Bold.ttf")
        pad = self.s(self.HEADER_PAD)
        space = self.s(self.HEADER_SPACE)

        num_h = max(-self.ink_box(f["month_num"], f"{m:02d}")[1] for m in range(1, 13))
        pill_h, gap = self.s(self.HEADER_PILL_H), self.s(self.HEADER_GAP)
        block_h = num_h + gap + pill_h
        top = (header_h - block_h) / 2 - self.s(self.HEADER_RAISE)

        # Widest possible right block (number ink or year pill)
        num_w = max(self.ink_width(f["month_num"], f"{m:02d}") for m in range(1, 13))
        pill_w = f["year"].getlength("2026") + self.s(20)
        max_w = self.width - 2 * pad - space - max(num_w, pill_w)

        def cap_h(font):
            return -self.ink_box(font, "H")[1]

        def widest(font):
            return max(self.ink_width(font, m) for m in MONTH_NAMES)

        size = int(block_h / cap_h(ImageFont.truetype(bold, 100)) * 100)
        month_font = ImageFont.truetype(bold, size)
        while size > 10 and widest(month_font) > max_w:
            size -= 1
            month_font = ImageFont.truetype(bold, size)

        layout = {
            "space": space, "top": top, "bottom": top + block_h,
            "num_baseline": top + num_h, "pill_h": pill_h,
            "pill_cy": top + num_h + gap + pill_h / 2,
            "month_font": month_font, "month_size": size,
            "month_cap": cap_h(month_font), "block_h": block_h,
        }
        self._header_cache = (key, layout)
        return layout

    @staticmethod
    def ink_box(font, text, anchor="ls"):
        """
        Exact ink bounding box (x0, y0, x1, y1) relative to the anchor point.
        font.getbbox()/textbbox() include side bearings horizontally, which would
        make the visual margins uneven (e.g. 'M', 'J', '1').
        """
        mask, (ox, oy) = font.getmask2(text, anchor=anchor)
        b = mask.getbbox()
        if not b:
            return (0, 0, 0, 0)
        return (ox + b[0], oy + b[1], ox + b[2], oy + b[3])

    @classmethod
    def ink_width(cls, font, text):
        x0, _, x1, _ = cls.ink_box(font, text)
        return x1 - x0

    def colors(self, month: int, background: tuple) -> dict:
        """Accent colours for ``month`` on ``background`` (see season_colors)."""
        return season_colors(month, background, self.cfg.get("PALETTES"))

    @staticmethod
    def _fit_text(draw, text, font, max_w):
        if draw.textlength(text, font=font) <= max_w:
            return text
        while text and draw.textlength(text + "…", font=font) > max_w:
            text = text[:-1]
        return text + "…"

    # ---- main entry ------------------------------------------------------
    def render(self, img: Image.Image, year: int, month: int, today: datetime.date = None,
               theme_bg: tuple = None, theme_text: tuple = None,
               theme_muted: tuple = None) -> CalendarContext:
        """
        Draws the calendar into ``img`` occupying (0, 0, width, height).
        ``self.cells`` maps each drawn date to its cell box (for tap hit-testing).
        """
        today = today or datetime.date.today()
        draw = ImageDraw.Draw(img)
        f = self.fonts
        W, H = self.width, self.height
        if self.follow_theme and theme_bg and theme_text:
            bg, text = tuple(theme_bg[:3]), tuple(theme_text[:3])
            muted = tuple(theme_muted[:3]) if theme_muted else PAPER_MUTED
        else:
            bg, text, muted = PAPER_BG, PAPER_TEXT, PAPER_MUTED
        col = self.colors(month, bg)
        accent, accent_text, tint = col["accent"], col["accent_text"], col["tint"]

        # Card background
        draw.rectangle([0, 0, W, H], fill=bg)

        # 1) Header band
        header_h = int(H * 0.30)
        self.header_box = (0, 0, W, header_h)      # tap target: today's details
        draw.rectangle([0, 0, W, header_h], fill=accent)
        L = self.header_layout(header_h)

        # Month abbreviation + number/year block form one group centered in the
        # header (equal ink distance to the left and right borders). The
        # abbreviation's cap height spans the right block (number top to pill
        # bottom), so both share the same top and bottom lines.
        # Roboto digits are tabular, but "1" has extra side bearing, so all
        # horizontal measurements use the *ink* box ("11" stays centered).
        abbr = MONTH_NAMES[month - 1]
        num_str = f"{month:02d}"
        ax0, _, ax1, _ = self.ink_box(L["month_font"], abbr)
        nx0, _, nx1, _ = self.ink_box(f["month_num"], num_str)
        pill_w = draw.textlength(str(year), font=f["year"]) + self.s(20)
        block_w = max(nx1 - nx0, pill_w)
        group_left = (W - ((ax1 - ax0) + L["space"] + block_w)) / 2
        right_cx = group_left + (ax1 - ax0) + L["space"] + block_w / 2

        draw.text((group_left - ax0, L["bottom"]), abbr, font=L["month_font"], fill=WHITE, anchor="ls")
        draw.text((right_cx - (nx0 + nx1) / 2, L["num_baseline"]), num_str,
                  font=f["month_num"], fill=WHITE, anchor="ls")
        year_str = str(year)
        pill_h, pill_cy = L["pill_h"], L["pill_cy"]
        draw.rounded_rectangle([right_cx - pill_w / 2, pill_cy - pill_h / 2,
                                right_cx + pill_w / 2 - 1, pill_cy + pill_h / 2],  # x1 is inclusive
                               radius=pill_h // 2, fill=WHITE)
        yx0, _, yx1, _ = self.ink_box(f["year"], year_str, anchor="lm")
        x = right_cx - (yx0 + yx1) / 2  # ink-centered, same reason as the month number
        for i, ch in enumerate(year_str):
            draw.text((x, pill_cy), ch, font=f["year"], fill=GOOGLE_COLORS[i % 4], anchor="lm")
            x += draw.textlength(ch, font=f["year"])

        # 2) Weekday bar
        bar_h = self.s(26)
        bar_y0 = header_h
        draw.rectangle([0, bar_y0, W, bar_y0 + bar_h], fill=tint)
        col_w = W / 7
        order = [(self.first_weekday + i) % 7 for i in range(7)]  # 0=Mon .. 6=Sun
        for col, wd in enumerate(order):
            color = accent_text if wd >= 5 else text
            draw.text((col_w * col + col_w / 2, bar_y0 + bar_h / 2), WEEKDAY_NAMES[wd],
                      font=f["weekday"], fill=color, anchor="mm")

        # 3) Date grid
        extras_h = self.s(62)
        grid_y0 = bar_y0 + bar_h + self.s(6)
        grid_y1 = H - extras_h
        weeks = calendar.Calendar(firstweekday=self.first_weekday).monthdatescalendar(year, month)
        row_h = (grid_y1 - grid_y0) / len(weeks)
        month_holidays = {d: n for d, n in self.holidays.get(year).items() if d.month == month}
        r_today = min(row_h, col_w) * 0.42
        self.cells = {}
        show_lunar = self.lunar and lunar_label(datetime.date(year, month, 1)) is not None

        for r, week in enumerate(weeks):
            for c, d in enumerate(week):
                if d.month != month:
                    continue
                cx = col_w * c + col_w / 2
                cy = grid_y0 + r * row_h + row_h / 2
                self.cells[d] = (cx - col_w / 2, cy - row_h / 2, cx + col_w / 2, cy + row_h / 2)
                is_holiday = d in month_holidays
                is_accent = d.weekday() >= 5 or is_holiday
                color = accent_text if is_accent else text
                font = f["day_bold"] if is_holiday else f["day"]
                if d == today:
                    draw.ellipse([cx - r_today, cy - r_today, cx + r_today, cy + r_today], fill=accent)
                    color = WHITE

                if show_lunar:
                    # Day number slightly above center, lunar date / solar term below it.
                    # Holidays are recognisable by their bold accent number (no dot needed).
                    label, kind = lunar_label(d)
                    draw.text((cx, cy - self.s(6)), str(d.day), font=font, fill=color, anchor="mm")
                    if d == today:
                        lcolor = WHITE
                    elif kind in ("term", "month") or is_holiday:
                        lcolor = accent_text
                    else:
                        lcolor = muted
                    draw.text((cx, cy + self.s(11)), label, font=f["lunar"], fill=lcolor, anchor="mm")
                    continue

                draw.text((cx, cy), str(d.day), font=font, fill=color, anchor="mm")
                if is_holiday:
                    dot_r = self.s(2)
                    dy = cy + r_today + self.s(1) if d != today else cy + r_today - self.s(5)
                    dot_c = accent_text if d != today else WHITE
                    draw.ellipse([cx - dot_r, dy - dot_r, cx + dot_r, dy + dot_r], fill=dot_c)

        # 4) Extras area (decorators)
        ctx = CalendarContext(year=year, month=month, today=today, accent=accent_text, tint=tint,
                              bg=bg, text=text, muted=muted, holidays=month_holidays,
                              extras_box=(0, grid_y1, W, H), fonts=f)
        draw.line([self.s(12), grid_y1, W - self.s(12), grid_y1], fill=tint, width=max(1, self.s(1)))
        for deco in self.decorators:
            try:
                if deco(img, draw, ctx):
                    break
            except Exception as e:
                logger.warning(f"Calendar decorator {getattr(deco, '__name__', deco)} failed: {e}")
        return ctx

    @staticmethod
    def group_holidays(holidays: dict) -> list:
        """
        Merges consecutive holiday days into [start, end, label].
        "(observed)" suffixes are dropped, and a name that extends another
        (e.g. "Chinese New Year's Eve" vs "Chinese New Year") collapses to the
        shorter one; remaining distinct names are joined with " / ".
        """
        runs = []  # [start, end, [names]]
        for d in sorted(holidays):
            base = holidays[d].replace("(observed)", "").replace("（補假）", "").strip()
            for sep in (";", ","):  # holidays pkg joins same-day names with "; "
                base = base.split(sep)[0].strip()
            if runs and (d - runs[-1][1]).days == 1:
                runs[-1][1] = d
                runs[-1][2].append(base)
            else:
                runs.append([d, d, [base]])

        groups = []
        for start, end, names in runs:
            uniq = []
            for n in names:
                if n not in uniq:
                    uniq.append(n)
            uniq = [n for n in uniq if not any(o != n and n.startswith(o) for o in uniq)]
            groups.append([start, end, " / ".join(uniq)])
        return groups

    # ---- default decorator ----------------------------------------------
    def next_holiday(self, today: datetime.date, within_days: int = 30):
        """Returns (start, end, label) of the next/ongoing holiday group, or None."""
        found = self.holidays.get_range(today - datetime.timedelta(days=7),
                                        today + datetime.timedelta(days=within_days))
        for start, end, label in self.group_holidays(found):
            if end >= today:
                return start, end, label
        return None

    def draw_holiday_list(self, img, draw, ctx: CalendarContext) -> bool:
        """Lists the month's holidays (consecutive days merged)."""
        x0, y0, x1, y1 = ctx.extras_box
        font = ctx.fonts["small"]
        line_h = self.s(17)
        max_lines = max(1, int((y1 - y0 - self.s(8)) // line_h))

        groups = self.group_holidays(ctx.holidays)

        # Prefer upcoming holidays when showing the current month
        if (ctx.year, ctx.month) == (ctx.today.year, ctx.today.month):
            upcoming = [g for g in groups if g[1] >= ctx.today]
            groups = upcoming or groups

        y = y0 + self.s(6) + line_h / 2
        pad = self.s(16)
        if not groups:
            draw.text(((x0 + x1) / 2, (y0 + y1) / 2), "No holidays this month",
                      font=font, fill=ctx.muted, anchor="mm")
            return True

        shown = groups if len(groups) <= max_lines else groups[:max_lines - 1]
        for start, end, name in shown:
            span = f"{start.month}/{start.day}" if start == end else f"{start.month}/{start.day}–{end.day}"
            draw.ellipse([x0 + pad, y - self.s(3), x0 + pad + self.s(6), y + self.s(3)], fill=ctx.accent)
            draw.text((x0 + pad + self.s(14), y), span, font=font, fill=ctx.accent, anchor="lm")
            name_x = x0 + pad + self.s(70)
            cjk = ctx.fonts["small_cjk"]
            draw_mixed(draw, (name_x, y), fit_mixed(draw, name, font, cjk, x1 - pad - name_x),
                       font, cjk, ctx.text)
            y += line_h
        if len(shown) < len(groups):
            draw.text((x0 + pad + self.s(14), y), f"+{len(groups) - len(shown)} more",
                      font=font, fill=ctx.muted, anchor="lm")
        return True


if __name__ == "__main__":
    # Standalone preview: python3 calendar_panel.py [YYYY-MM] [out.png]
    import sys
    base = os.path.dirname(os.path.abspath(__file__)) + "/fonts/"
    ym = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().strftime("%Y-%m")
    out = sys.argv[2] if len(sys.argv) > 2 else "calendar_preview.png"
    y, m = map(int, ym.split("-"))
    panel = CalendarPanel(320, 450, base, {"COUNTRY": "TW"})
    canvas = Image.new("RGB", (320, 450))
    panel.render(canvas, y, m)
    canvas.save(out)
    print(f"saved {out}")
