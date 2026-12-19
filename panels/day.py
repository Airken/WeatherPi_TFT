"""Day detail page: a sub-page of the calendar (tap a date).

Shows the date, lunar date, holiday / solar term, the weather forecast (if the day is
within it) and the farmer's almanac (宜 / 忌 / 沖煞). Swipe left/right for the next /
previous day; tap, swipe down or the idle timeout returns to the calendar (which then
shows the month of the last viewed day).

Sections are drawn top to bottom by ``_sections`` so more information can be added later.
"""
from __future__ import annotations

import datetime

from . import Panel

HEADER_H = 96       # reference px
PAD = 14


class DayPanel(Panel):
    name = "day"

    def __init__(self, app):
        super().__init__(app)
        self.day = datetime.date.today()

    def show(self, day: datetime.date) -> None:
        self.day = day
        self.app.open_overlay(self)

    # --- drawing ---------------------------------------------------------
    def render(self, img, draw) -> None:
        a = self.app
        cal = a.State.CALENDAR
        W = a.SURFACE_WIDTH
        d = self.day
        colors = cal.colors(d.month, a.BACKGROUND)
        accent, accent_text = colors["accent"], colors["accent_text"]
        cjk_s, cjk_m, cjk_l = cal.cjk_font(13), cal.cjk_font(15), cal.cjk_font(18)
        alm = a.almanac(d) if cal.lunar else None

        # Header band: big day number, weekday / month, lunar date
        hh = a.z(HEADER_H)
        draw.rectangle([0, 0, W, hh], fill=accent)
        big = cal.fonts["month_num"].font_variant(size=a.z(64))
        x = a.z(PAD)
        draw.text((x, hh / 2 + a.z(2)), str(d.day), font=big, fill=a.WHITE, anchor="lm")
        x += draw.textlength(str(d.day), font=big) + a.z(14)
        label = "Today · " if d == datetime.date.today() else ""
        draw.text((x, hh / 2 - a.z(14)), label + d.strftime("%A"), font=a.FONT_STD_BOLD, fill=a.WHITE, anchor="lm")
        draw.text((x, hh / 2 + a.z(10)), d.strftime("%B %Y"), font=a.FONT_SMALL, fill=a.WHITE, anchor="lm")
        if alm:
            text = f"{alm['year']}（{alm['zodiac']}）{alm['lunar']}"
            a.draw_mixed(draw, (x, hh / 2 + a.z(32)), text, a.FONT_SMALL, cjk_s, a.WHITE)

        y = hh + a.z(12)                       # sections take a top y and return the next top y
        for section in self._sections(d, alm):
            y = section(draw, img, y, accent_text, cjk_m, cjk_l) + a.z(8)

    def _sections(self, d, alm):
        out = [self._section_events]
        if self._forecast(d):
            out.append(self._section_weather)
        if alm:
            out.append(self._section_almanac)
        return out

    def _section_events(self, draw, img, top, accent_text, cjk_m, cjk_l):
        """Holiday and solar term (or a quiet 'No holiday' line)."""
        a = self.app
        cal = a.State.CALENDAR
        notes = []
        holiday = cal.holidays.get(self.day.year).get(self.day)
        if holiday:
            notes.append(holiday.replace("(observed)", "").replace("（補假）", "").strip())
        label = a.lunar_label(self.day) if cal.lunar else None
        if label and label[1] == "term":
            notes.append(label[0])
        x = a.z(PAD)
        line_h = a.z(26)
        if not notes:
            draw.text((x, top + line_h / 2), "No holiday", font=a.FONT_SMALL, fill=a.MUTED_COLOR, anchor="lm")
            return top + line_h
        for i, n in enumerate(notes):
            cy = top + i * line_h + line_h / 2
            r = a.z(4)
            draw.ellipse([x, cy - r, x + 2 * r, cy + r], fill=accent_text)
            text = a.fit_mixed(draw, n, a.FONT_STD_BOLD, cjk_l, a.SURFACE_WIDTH - a.z(40))
            a.draw_mixed(draw, (x + a.z(14), cy), text, a.FONT_STD_BOLD, cjk_l, accent_text)
        return top + len(notes) * line_h

    def _forecast(self, d):
        try:
            for item in self.app.State.JSON_DATA['daily']['data']:
                if item['datetime'] == d.isoformat():
                    return item
        except (KeyError, TypeError):
            pass
        return None

    def _section_weather(self, draw, img, top, accent_text, cjk_m, cjk_l):
        """Icon, low/high, then rain chance, UV and sunrise/sunset for that day."""
        a = self.app
        w = self._forecast(self.day)
        x = a.z(PAD)
        a.paste_icon(img, w['weather']['icon'], x, top, 44, shadow=True)
        cy = top + a.z(22)
        tx = x + a.z(56)
        lo, hi = f"{int(round(w['low_temp']))}°", f"{int(round(w['high_temp']))}°"
        draw.text((tx, cy), lo, font=a.FONT_BIG_BOLD, fill=a.BLUE, anchor="lm")
        tx += draw.textlength(lo, font=a.FONT_BIG_BOLD) + a.z(8)
        draw.text((tx, cy), "–", font=a.FONT_STD, fill=a.MUTED_COLOR, anchor="lm")
        tx += draw.textlength("–", font=a.FONT_STD) + a.z(8)
        draw.text((tx, cy), hi, font=a.FONT_BIG_BOLD, fill=a.ORANGE, anchor="lm")

        cy = top + a.z(58)
        items = []
        if w.get('pop') is not None:
            items.append(("Rain", f"{int(w['pop'])}%", a.BLUE))
        if w.get('uv_max') is not None:
            items.append(("UV", str(int(round(w['uv_max']))), a.uv_color(int(round(w['uv_max'])))))
        df = a.theme["DATE_FORMAT"]["SUNRISE_SUNSET"]
        items.append(("Sun", f"{a.convert_timestamp(w['sunrise_ts'], df)}–{a.convert_timestamp(w['sunset_ts'], df)}",
                      a.MAIN_FONT_COLOR))
        cx = x
        for label, value, color in items:
            draw.text((cx, cy), label, font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lm")
            cx += draw.textlength(label + " ", font=a.FONT_TINY)
            draw.text((cx, cy), value, font=a.FONT_SMALL_BOLD, fill=color, anchor="lm")
            cx += draw.textlength(value, font=a.FONT_SMALL_BOLD) + a.z(16)
        return top + a.z(70)

    def _section_almanac(self, draw, img, top, accent_text, cjk_m, cjk_l):
        """宜 / 忌 (wrapped words) and 沖煞."""
        a = self.app
        alm = a.almanac(self.day)
        W = a.SURFACE_WIDTH
        x0 = a.z(PAD)
        sep = a.blend(a.MUTED_COLOR, a.BACKGROUND, 0.7)
        draw.line([x0, top, W - x0, top], fill=sep, width=1)
        y = top + a.z(12)
        line_h = a.z(26)
        for tag, words, color in (("宜", alm['yi'], a.GREEN), ("忌", alm['ji'], a.RED)):
            r = a.z(12)
            cy = y + line_h / 2
            draw.ellipse([x0, cy - r, x0 + 2 * r, cy + r], fill=color)
            draw.text((x0 + r, cy), tag, font=cjk_m, fill=a.WHITE, anchor="mm")
            lines = self._wrap_words(draw, words, x0 + 2 * r + a.z(10), cy, W - x0, cjk_l, line_h)
            y += lines * line_h + a.z(8)
        cy = y + line_h / 2
        a.draw_mixed(draw, (x0, cy), f"{alm['chong']}  煞{alm['sha']}", a.FONT_SMALL, cjk_m, a.MUTED_COLOR)
        return y + line_h

    def _wrap_words(self, draw, words, x0, cy, x1, font, line_h):
        """Draws words separated by gaps, wrapping lines; returns the number of lines."""
        a = self.app
        x, lines = x0, 1
        gap = a.z(12)
        for wd in words or ["—"]:
            w = draw.textlength(wd, font=font)
            if x > x0 and x + w > x1:
                x, cy, lines = x0, cy + line_h, lines + 1
            draw.text((x, cy), wd, font=font, fill=self.app.MAIN_FONT_COLOR, anchor="lm")
            x += w + gap
        return lines

    # --- input -----------------------------------------------------------
    def on_tap(self, pos) -> bool:
        self._close()
        return False

    def on_vertical_swipe(self, direction: int) -> bool:
        if direction < 0:
            self._close()
        return False

    def on_horizontal_swipe(self, direction: int) -> bool:
        """direction +1 = swipe left (next day), -1 = swipe right (previous day)."""
        self.day += datetime.timedelta(days=direction)
        return True

    def _close(self) -> None:
        a = self.app
        cal_view = a.State.PANELS[a.State.PANEL_CALENDAR]
        today = datetime.date.today()
        cal_view.offset = (self.day.year - today.year) * 12 + self.day.month - today.month
        a.close_overlay()
