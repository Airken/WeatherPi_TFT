"""Monitor input switcher (DDC/CI via ddcutil): HDMI / DP / USB-C buttons."""
from __future__ import annotations

from . import Panel

HEADER_SPACE = 80   # reference px above the buttons
FOOTER_SPACE = 80   # reference px below the buttons
BUTTON_MARGIN = 5


class LcdPanel(Panel):
    name = "lcd"

    def visible(self) -> bool:
        """
        MONITOR.SHOW_PANEL: "auto" (default) = only while the Pi's HDMI is connected to the
        monitor (DDC/CI needs the cable); "always" / "never". Unknown HDMI state counts as shown.
        """
        mode = str(self.app.config.get('MONITOR', {}).get('SHOW_PANEL', 'auto')).lower()
        if mode in ('always', 'never'):
            return mode == 'always'
        return self.app.State.HDMI_CONNECTED is not False

    def _buttons(self):
        """(index, label, y_top, y_bottom) in reference coordinates; shared by drawing and hit-testing."""
        a = self.app
        labels = [inp['name'] for inp in a.MONITOR_INPUTS]
        btn_h = (a.SURFACE_HEIGHT - HEADER_SPACE - FOOTER_SPACE) // len(labels)
        return [(i, txt, HEADER_SPACE + i * btn_h + BUTTON_MARGIN, HEADER_SPACE + (i + 1) * btn_h - BUTTON_MARGIN)
                for i, txt in enumerate(labels)]

    def _hit(self, pos):
        for i, _, y0, y1 in self._buttons():
            if y0 <= pos[1] <= y1:
                return i
        return None

    def render(self, img, draw) -> None:
        a = self.app
        a.DrawString(draw, "LCD Input Control", a.FONT_BIG_BOLD, a.MAIN_FONT_COLOR, a.HEADER_Y).center(1, 0)
        if a.State.SWITCHING_INPUT:
            a.DrawString(draw, "Switching Input...", a.FONT_BIG_BOLD, a.ORANGE, 170).center(1, 0)
            return
        for i, txt, y0, y1 in self._buttons():
            box = [20, y0, a.SURFACE_WIDTH - 20, y1]
            if a.State.HOVERED_BUTTON == i:
                draw.rounded_rectangle(box, radius=a.z(12), fill=a.ACCENT)
            elif a.State.LAST_INPUT_INDEX == i:
                draw.rounded_rectangle(box, radius=a.z(12), outline=a.ACCENT_TEXT, width=3)
            color = a.WHITE if a.State.HOVERED_BUTTON == i else a.MAIN_FONT_COLOR
            draw.text((a.SURFACE_WIDTH // 2, (y0 + y1) // 2), txt, font=a.FONT_HUGE_BOLD, fill=color, anchor="mm")

    def on_enter(self) -> None:
        """Refresh the physical input state (the monitor may have been switched manually)."""
        a = self.app
        val = a.get_physical_monitor_input_value()
        if val is None:
            return
        for i, inp in enumerate(a.MONITOR_INPUTS):
            if inp['value'] == val:
                a.State.LAST_INPUT_INDEX = i
                a.State.HOVERED_BUTTON = i
                break

    def on_hover(self, pos) -> bool:
        new_hover = self._hit(pos)
        if new_hover != self.app.State.HOVERED_BUTTON:
            self.app.State.HOVERED_BUTTON = new_hover
            return True
        return False

    def on_tap(self, pos) -> bool:
        i = self._hit(pos)
        if i is not None:
            self.app.switch_monitor_input(i)  # redraws itself (shows "Switching Input...")
        return False
