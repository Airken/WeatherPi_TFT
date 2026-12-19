"""Night mode: a dim, chrome-less big clock shown during configured hours.

Not part of the swipe rotation; the main program switches to it based on
``NIGHT_MODE`` in config.json and lowers the backlight. Any touch wakes the
normal UI for ``WAKE_SECONDS``.
"""
from __future__ import annotations

import datetime
import time

from PIL import ImageFont

from . import Panel

NIGHT_BG = (0, 0, 0)


class NightPanel(Panel):
    name = "night"
    chrome = False

    def __init__(self, app):
        super().__init__(app)
        self._fonts = None
        self._last_minute = None

    def _get_fonts(self):
        if self._fonts is None:
            a = self.app
            path = a.FONT_PATH
            self._fonts = {
                "clock": ImageFont.truetype(path + "Roboto-Medium.ttf", a.z(112)),
                "date": ImageFont.truetype(path + "Roboto-Medium.ttf", a.z(20)),
                "small": ImageFont.truetype(path + "Roboto-Medium.ttf", a.z(16)),
            }
        return self._fonts

    def render(self, img, draw) -> None:
        a = self.app
        f = self._get_fonts()
        cfg = a.config.get('NIGHT_MODE', {})
        text = tuple(cfg.get('COLOR', (110, 110, 110)))
        dim = a.blend(text, NIGHT_BG, 0.45)

        draw.rectangle([0, 0, a.SURFACE_WIDTH, a.SURFACE_HEIGHT], fill=NIGHT_BG)
        cx, cy = a.SURFACE_WIDTH / 2, a.SURFACE_HEIGHT * 0.42

        if cfg.get('MOON', True):
            # Big, dimmed moon phase above the clock
            moon, name = a.get_moon_image(a.z(56))
            r, g, b, al = moon.split()
            al = al.point(lambda v: int(v * 0.55))
            moon = a.Image.merge("RGBA", (r, g, b, al))
            img.paste(moon, (int(cx - moon.width / 2), int(cy - a.z(130))), moon)
            draw.text((cx, cy - a.z(64)), f"{name} · {a.moon_illumination()}%", font=f["small"], fill=dim, anchor="mm")
        now = time.time()
        draw.text((cx, cy), a.convert_timestamp(now, a.theme["DATE_FORMAT"]["TIME"]),
                  font=f["clock"], fill=text, anchor="mm")
        draw.text((cx, cy + a.z(78)), a.convert_timestamp(now, a.theme["DATE_FORMAT"]["DATE"]),
                  font=f["date"], fill=dim, anchor="mm")

        try:
            curr = a.State.JSON_DATA['current']['data'][0]
            unit = '°C' if a.METRIC else '°F'
            line = f"{int(round(curr['temp']))}{unit}  {curr['weather']['description']}"
            stale = a.stale_age_text()
            if stale:
                line += f"  ({stale})"
            draw.text((cx, cy + a.z(110)), line, font=f["small"], fill=dim, anchor="mm")
        except (KeyError, IndexError, TypeError):
            pass
        self._last_minute = datetime.datetime.now().strftime("%Y%m%d%H%M")

    def needs_redraw(self) -> bool:
        return self._last_minute != datetime.datetime.now().strftime("%Y%m%d%H%M")

    def on_tap(self, pos) -> bool:
        self.app.wake_from_night()
        return False
