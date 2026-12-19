"""7-day forecast + 24h chart: a sub-page of the weather panel.

Opened from the weather panel with a tap or swipe up; a tap, swipe down or the idle
timeout (DETAIL_IDLE_SECONDS, 30 s) returns. It is not part of the swipe rotation, so
the page dots and the left/right order stay the same.
"""
from __future__ import annotations

import datetime

from . import Panel
from .charts import draw_hourly_chart

TITLE_Y = 18          # reference px
ROWS_Y = 40           # top of the first forecast row
ROW_H = 37
ICON = 30
CHART_TOP = 316       # temp labels start here
CHART_AXIS = 432      # baseline; hour labels below


class DetailPanel(Panel):
    name = "detail"
    idle_return = True

    def available(self) -> bool:
        return bool(self.app.State.JSON_DATA)

    def render(self, img, draw) -> None:
        a = self.app
        W = a.SURFACE_WIDTH
        data = a.State.JSON_DATA
        daily = data['daily']['data'][:7]
        curr = data['current']['data'][0]

        # Title
        title = f"7 days · {curr.get('city_name', '')}"
        draw.text((W / 2, a.z(TITLE_Y)), a.fit_text(draw, title, a.FONT_STD_BOLD, W - a.z(24)),
                  font=a.FONT_STD_BOLD, fill=a.ACCENT_TEXT, anchor="mm")

        # One shared temperature scale for all bars
        lo = min(d['low_temp'] for d in daily)
        hi = max(d['high_temp'] for d in daily)
        span = max(1.0, hi - lo)
        bar_x0, bar_x1 = a.z(152), a.z(232)
        track = a.blend(a.MUTED_COLOR, a.BACKGROUND, 0.75)
        today = datetime.date.today()

        for i, d in enumerate(daily):
            cy = a.z(ROWS_Y + i * ROW_H + ROW_H / 2)
            day = datetime.date.fromisoformat(d['datetime'])
            label = "Today" if day == today else day.strftime("%a")
            color = a.ACCENT_TEXT if day == today else a.MAIN_FONT_COLOR
            draw.text((a.z(12), cy), label, font=a.FONT_STD_BOLD, fill=color, anchor="lm")
            a.paste_icon(img, d['weather']['icon'], a.z(74), cy - a.z(ICON) / 2, ICON, shadow=True)

            low, high = d['low_temp'], d['high_temp']
            draw.text((bar_x0 - a.z(8), cy), f"{int(round(low))}°", font=a.FONT_SMALL_BOLD,
                      fill=a.BLUE, anchor="rm")
            draw.text((bar_x1 + a.z(8), cy), f"{int(round(high))}°", font=a.FONT_SMALL_BOLD,
                      fill=a.ORANGE, anchor="lm")
            r = a.z(3)
            draw.rounded_rectangle([bar_x0, cy - r, bar_x1, cy + r], radius=r, fill=track)
            sx = bar_x0 + (low - lo) / span * (bar_x1 - bar_x0)
            ex = bar_x0 + (high - lo) / span * (bar_x1 - bar_x0)
            draw.rounded_rectangle([sx, cy - r, max(ex, sx + 2 * r), cy + r], radius=r, fill=a.ORANGE)

            pop = d.get('pop')
            if pop is not None:
                draw.text((W - a.z(12), cy), f"{int(pop)}%", font=a.FONT_SMALL_BOLD,
                          fill=a.BLUE if pop >= 30 else a.MUTED_COLOR, anchor="rm")

        # Separator + 24h chart
        sep_y = a.z(ROWS_Y + 7 * ROW_H + 6)
        draw.line([a.z(12), sep_y, W - a.z(12), sep_y], fill=track, width=1)
        draw.text((a.z(12), sep_y + a.z(8)), "Next 24h", font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lt")
        draw_hourly_chart(a, draw, img, data.get('hourly', {}).get('data', []), data['daily']['data'],
                          (a.z(22), a.z(CHART_TOP), W - a.z(14), a.z(CHART_AXIS)), hours=24, label_every=3)

    def on_tap(self, pos) -> bool:
        self.app.close_overlay()
        return False

    def on_vertical_swipe(self, direction: int) -> bool:
        if direction < 0:          # swipe down: back to the weather page
            self.app.close_overlay()
        return False
