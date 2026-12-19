"""Monthly calendar panel (rendering lives in calendar_panel.CalendarPanel)."""
from __future__ import annotations

import datetime

from . import Panel


class CalendarView(Panel):
    name = "calendar"

    def __init__(self, app):
        super().__init__(app)
        self.offset = 0          # months relative to the current month
        self.last_date = None    # date of the last render (redraw after midnight)


    @property
    def idle_return(self) -> bool:
        return self.app.State.CALENDAR.idle_return

    def render(self, img, draw) -> None:
        a = self.app
        today = datetime.date.today()
        year, month = a.shift_month(today.year, today.month, self.offset)
        try:
            a.State.CALENDAR.render(img, year, month, today=today, theme_bg=a.BACKGROUND,
                                    theme_text=a.MAIN_FONT_COLOR, theme_muted=a.MUTED_COLOR)
        except Exception as e:
            a.logger.warning(f"Calendar rendering failed: {e}")
            a.DrawString(draw, "Calendar Unavailable", a.FONT_BIG_BOLD, a.RED, 100).center(1, 0)
        self.last_date = today

    def needs_redraw(self) -> bool:
        return self.last_date is not None and self.last_date != datetime.date.today()

    def on_leave(self) -> None:
        self.offset = 0

    def on_vertical_swipe(self, direction: int) -> bool:
        self.offset += direction  # swipe up -> next month
        self.app.logger.info(f"Calendar month offset: {self.offset}")
        return True

    def _date_at(self, pos):
        if pos is None:
            return None
        for d, (x0, y0, x1, y1) in self.app.State.CALENDAR.cells.items():
            if x0 <= pos[0] < x1 and y0 <= pos[1] < y1:
                return d
        return None

    def on_tap(self, pos) -> bool:
        """
        Tap a date: open its full-page details. Tap the month header: today's details.
        Elsewhere: back to the current month.
        """
        d = self._date_at(pos)
        box = self.app.State.CALENDAR.header_box
        if d is None and pos is not None and box and box[0] <= pos[0] < box[2] and box[1] <= pos[1] < box[3]:
            d = datetime.date.today()
        if d is not None:
            self.app.State.DAY_PANEL.show(d)
            return False
        if self.offset != 0:
            self.offset = 0
            return True
        return False

    def on_idle(self) -> bool:
        return self.on_tap(None)
