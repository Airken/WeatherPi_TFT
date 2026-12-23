"""Sun & Moon sub-page of the weather panel: daylight arc, moon phase and rise/set, next
phases, next solar term and a yearly day-length chart.

Opened by tapping the clock / date / moon at the top of the weather panel; a tap or the
idle timeout (DETAIL_IDLE_SECONDS) returns. Swipes are ignored here.

Sun/moon rise and set times come from the optional ``astral`` package (sections that need
it are skipped without it); moon phase dates use ``astro.moon_phases`` (Meeus).
Everything that only depends on the date is computed once per day.
"""
from __future__ import annotations

import datetime
import math
import time

import astro
from . import Panel

SUN_COLOR = (246, 170, 60)
PAD = 20                 # reference px, left/right margin of separators
CHART_STEP_DAYS = 3


class SkyPanel(Panel):
    name = "sky"

    def __init__(self, app):
        super().__init__(app)
        self._day = None          # date the cached values belong to
        self._data = {}
        self._stamp = None        # (date, 5-minute bucket) of the last render

    # --- data (once per day) ---------------------------------------------
    def _location(self):
        cfg = self.app.config
        return float(cfg['LATITUDE']), float(cfg['LONGITUDE'])

    def _daily(self, today):
        if self._day == today:
            return self._data
        lat, lon = self._location()
        tz = datetime.datetime.now().astimezone().tzinfo
        data = {}
        try:
            data["sun"] = astro.sun_times(today, lat, lon, tz)
            data["sun_y"] = astro.sun_times(today - datetime.timedelta(days=1), lat, lon, tz)
            data["moon"] = astro.moon_times(today, lat, lon, tz)
        except ImportError:
            self.app.logger.warning("python package 'astral' not installed: no sun/moon times")
        except Exception as e:   # polar day/night etc.
            self.app.logger.warning(f"Sun/moon times failed: {e}")
        days = range(-182, 183, CHART_STEP_DAYS)
        data["curve"] = [astro.day_length_hours(today + datetime.timedelta(days=k), lat) for k in days]
        data["term"] = None
        a = self.app
        if a.State.CALENDAR.lunar:
            for k in range(1, 20):
                d = today + datetime.timedelta(days=k)
                label = a.lunar_label(d)
                if label and label[1] == "term":
                    data["term"] = (label[0], d, k)
                    break
        self._day, self._data = today, data
        return data

    # --- drawing ---------------------------------------------------------
    def render(self, img, draw) -> None:
        a = self.app
        today = datetime.date.today()
        data = self._daily(today)
        self.W = a.SURFACE_WIDTH
        self.sep = a.blend(a.MUTED_COLOR, a.BACKGROUND, 0.35)
        y = self._section_sun(draw, data)
        y = self._section_moon(img, draw, y, data)
        y = self._section_phases(img, draw, y, today)
        self._section_year(draw, y, data, today)
        self._stamp = self._make_stamp()

    def _line(self, draw, y):
        z = self.app.z
        draw.line([(z(PAD), y), (self.W - z(PAD), y)], fill=self.sep, width=1)

    @staticmethod
    def _hm(t):
        return t.strftime("%H:%M") if t else "--:--"

    def _section_sun(self, draw, data):
        a, z = self.app, self.app.z
        cx, base, R = self.W / 2, z(110), z(88)
        txt, mut = a.MAIN_FONT_COLOR, a.MUTED_COLOR
        s = data.get("sun")
        draw.arc([cx - R, base - R, cx + R, base + R], 180, 360,
                 fill=a.blend(SUN_COLOR, a.BACKGROUND, 0.45), width=z(3))
        if s:
            now = datetime.datetime.now(s["sunrise"].tzinfo)
            span = s["sunset"] - s["sunrise"]
            frac = (now - s["sunrise"]) / span
            if 0 <= frac <= 1:
                ang = math.pi * (1 - frac)
                px, py = cx + R * math.cos(ang), base - R * math.sin(ang)
                draw.arc([cx - R, base - R, cx + R, base + R], 180, 180 + 180 * frac,
                         fill=SUN_COLOR, width=z(3))
                r = z(9)
                draw.ellipse([px - r, py - r, px + r, py + r], fill=SUN_COLOR)
            mins = int(span.total_seconds() // 60)
            draw.text((cx, base - z(44)), f"{mins // 60}h {mins % 60:02d}m", font=a.FONT_BIG_BOLD, fill=txt, anchor="mm")
            ys = data["sun_y"]
            delta = int(round((span - (ys["sunset"] - ys["sunrise"])).total_seconds()))
            sign = "+" if delta >= 0 else "−"
            draw.text((cx, base - z(20)), f"Daylight  {sign}{abs(delta) // 60}m{abs(delta) % 60:02d}s",
                      font=a.FONT_SMALL, fill=mut, anchor="mm")
            draw.text((cx, base + z(14)), f"Noon {self._hm(s['noon'])}", font=a.FONT_SMALL, fill=mut, anchor="mm")
            draw.text((cx, base + z(32)), f"Dusk {self._hm(s['dusk'])}", font=a.FONT_SMALL, fill=mut, anchor="mm")
        for x, key, label in ((cx - R, "sunrise", "Sunrise"), (cx + R, "sunset", "Sunset")):
            draw.text((x, base + z(14)), self._hm(s[key]) if s else "--:--", font=a.FONT_STD_BOLD, fill=txt, anchor="mm")
            draw.text((x, base + z(32)), label, font=a.FONT_SMALL, fill=mut, anchor="mm")
        draw.line([(z(PAD), base), (self.W - z(PAD), base)], fill=a.blend(a.MUTED_COLOR, a.BACKGROUND, 0.5), width=1)
        y = base + z(46)
        self._line(draw, y)
        return y

    def _section_moon(self, img, draw, y, data):
        a, z = self.app, self.app.z
        y += z(8)
        age = a.moon_age_days()
        disc = a.moon_disc(age, z(68))
        img.paste(disc, (z(26), int(y + z(2))), disc)
        tx = z(116)
        txt, mut = a.MAIN_FONT_COLOR, a.MUTED_COLOR
        draw.text((tx, y + z(12)), a.moon_phase_name(age) or "New Moon", font=a.FONT_STD_BOLD, fill=txt, anchor="lm")
        draw.text((tx, y + z(34)), f"{a.moon_illumination()}% lit · day {int(age)}", font=a.FONT_SMALL, fill=mut, anchor="lm")
        rise, set_ = data.get("moon", (None, None))
        draw.text((tx, y + z(60)), "Rise", font=a.FONT_SMALL, fill=mut, anchor="lm")
        draw.text((tx + z(36), y + z(60)), self._hm(rise), font=a.FONT_STD_BOLD, fill=txt, anchor="lm")
        draw.text((tx + z(98), y + z(60)), "Set", font=a.FONT_SMALL, fill=mut, anchor="lm")
        draw.text((tx + z(126), y + z(60)), self._hm(set_), font=a.FONT_STD_BOLD, fill=txt, anchor="lm")
        y += z(82)
        self._line(draw, y)
        return y

    def _section_phases(self, img, draw, y, today):
        a, z = self.app, self.app.z
        y += z(8)
        accent = a.State.CALENDAR.colors(today.month, a.BACKGROUND)["accent_text"]
        ages = {"New": 0.01, "1st Qtr": a.LUNARDAYS / 4, "Full": a.LUNARDAYS / 2, "Last Qtr": a.LUNARDAYS * 3 / 4}
        start = datetime.datetime.combine(today, datetime.time()).astimezone()   # include today's phase
        colw = (self.W - z(24)) / 4
        for i, (t, name) in enumerate(astro.moon_phases(start, 4)):
            local = t.astimezone()
            cx = z(12) + colw * (i + 0.5)
            disc = a.moon_disc(ages[name], z(30))
            img.paste(disc, (int(cx - disc.width / 2), int(y)), disc)
            draw.text((cx, y + z(44)), name, font=a.FONT_SMALL, fill=a.MUTED_COLOR, anchor="mm")
            draw.text((cx, y + z(62)), f"{local.month}/{local.day}", font=a.FONT_STD_BOLD,
                      fill=accent if name == "Full" else a.MAIN_FONT_COLOR, anchor="mm")
        y += z(78)
        self._line(draw, y)
        return y

    def _section_year(self, draw, y, data, today):
        a, z = self.app, self.app.z
        txt, mut = a.MAIN_FONT_COLOR, a.MUTED_COLOR
        y += z(16)
        term = data.get("term")
        if term:
            name, d, k = term
            a.draw_mixed(draw, (z(24), y), f"Next term  {name}", a.FONT_SMALL, a.State.CALENDAR.cjk_font(15), txt)
            draw.text((self.W - z(24), y), f"{d.month}/{d.day} · in {k} day{'s' if k > 1 else ''}",
                      font=a.FONT_SMALL, fill=mut, anchor="rm")
        # day length over the year, today in the middle
        y += z(40)
        x0, x1, ch = z(24), self.W - z(24), z(40)
        vals = data["curve"]
        lo, hi = min(vals), max(vals)
        span = (hi - lo) or 1
        n = len(vals)
        pts = [(x0 + (x1 - x0) * i / (n - 1), y + ch - (v - lo) / span * ch) for i, v in enumerate(vals)]
        draw.polygon(pts + [(x1, y + ch), (x0, y + ch)], fill=a.blend(SUN_COLOR, a.BACKGROUND, 0.22))
        draw.line(pts, fill=SUN_COLOR, width=z(2))
        draw.text((x1, y - z(2)), f"Longest {int(hi)}h{int(round(hi % 1 * 60)):02d}",
                  font=a.FONT_SMALL, fill=mut, anchor="rb")
        tx, ty = pts[n // 2]
        r = z(4)
        draw.ellipse([tx - r, ty - r, tx + r, ty + r], fill=txt)
        draw.text((tx + z(8), ty - z(6)), "Today", font=a.FONT_SMALL, fill=txt, anchor="lb")
        for k in range(-182, 183):
            d = today + datetime.timedelta(days=k)
            if d.day == 1:
                xx = x0 + (x1 - x0) * (k + 182) / 364
                draw.line([(xx, y + ch), (xx, y + ch + z(3))], fill=mut)
                if d.month in (1, 4, 7, 10):
                    draw.text((xx, y + ch + z(5)), d.strftime("%b"), font=a.FONT_SMALL, fill=mut, anchor="mt")

    def on_tap(self, pos) -> bool:
        self.app.close_overlay()
        return False

    # --- refresh ---------------------------------------------------------
    @staticmethod
    def _make_stamp():
        return datetime.date.today(), int(time.time() // 300)   # sun dot moves: every 5 min

    def needs_redraw(self) -> bool:
        return self._stamp is not None and self._stamp != self._make_stamp()
