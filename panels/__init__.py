"""
Panel framework for WeatherPiTFT.

Every screen is a ``Panel`` subclass in its own module. The main program owns the
display, the compositing and the touch/gesture recognition; panels only draw and
react to high-level events:

    render(img, draw)            draw the panel onto the surface image
    on_enter() / on_leave()      became / stopped being the visible panel
    on_tap(pos)                  short tap at pos (surface pixel coordinates)
    on_hover(pos)                finger/mouse moved over pos
    on_vertical_swipe(direction) +1 = swipe up, -1 = swipe down
    on_idle()                    idle timeout while visible (if idle_return is False)
    needs_redraw()               polled every frame (e.g. date changed)
    available()                  False if the panel cannot render yet (e.g. no data)
    visible()                    False to hide it from the swipe rotation and page dots

Handlers return True when the panel should be re-rendered.

Panels never import the main module. They receive it as ``app`` and access the
current theme, fonts and helpers as ``self.app.NAME``; attribute lookup happens at
call time, so theme reloads (day/night) are picked up automatically.

To add a panel: create ``panels/my_panel.py`` with a ``Panel`` subclass and add an
instance to ``State.PANELS`` in WeatherPiTFT.py (order = swipe order).
"""


class Panel:
    name = "panel"
    shows_clock = False   # overlay the clock/date layer (weather panel)
    chrome = True         # draw status icons, footer and the dynamic layer
    idle_return = True    # return to the home panel after the idle timeout

    def __init__(self, app):
        self.app = app

    # --- drawing ---------------------------------------------------------
    def render(self, img, draw) -> None:
        raise NotImplementedError

    def available(self) -> bool:
        return True

    def visible(self) -> bool:
        """Part of the swipe rotation right now (e.g. the LCD panel only with HDMI)."""
        return True

    def needs_redraw(self) -> bool:
        return False

    # --- lifecycle -------------------------------------------------------
    def on_enter(self) -> None:
        pass

    def on_leave(self) -> None:
        pass

    # --- input -----------------------------------------------------------
    def on_tap(self, pos) -> bool:
        return False

    def on_hover(self, pos) -> bool:
        return False

    def on_vertical_swipe(self, direction: int) -> bool:
        return False

    def on_horizontal_swipe(self, direction: int) -> bool:
        """Only asked for overlays (sub-pages); return True if handled, else the swipe
        closes the overlay and changes the panel. +1 = swipe left, -1 = swipe right."""
        return False

    def on_idle(self) -> bool:
        return False
