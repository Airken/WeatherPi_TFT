"""Drives the real main loop with scripted pygame events (headless, no network)."""
import pygame
import pytest


class FakeClock:
    def tick(self, fps):
        return 0

    def get_fps(self):
        return 0.0


def run_loop(app, monkeypatch, script):
    """
    script: list of (events, check). Each step's events are delivered, the loop runs a few
    frames, then check() must be truthy. The loop is stopped with a QUIT event.
    """
    E = pygame.event.Event
    monkeypatch.setattr(app.Update, "run", staticmethod(lambda: None))   # no fetch threads
    monkeypatch.setattr(app, "clock", FakeClock())

    def fake_quit():
        raise SystemExit
    monkeypatch.setattr(app, "quit_all", fake_quit)

    state = {"i": 0, "frames": 0, "failed": None}
    real_get = pygame.event.get

    def fake_get():
        real_get()
        state["frames"] += 1
        if state["frames"] % 3:
            return []
        i = state["i"]
        if i > 0 and not script[i - 1][1]():
            state["failed"] = i - 1
            return [E(pygame.QUIT)]
        if i >= len(script):
            return [E(pygame.QUIT)]
        state["i"] += 1
        return script[i][0]

    monkeypatch.setattr(pygame.event, "get", fake_get)
    with pytest.raises(SystemExit):
        app.loop()
    assert state["failed"] is None, f"step {state['failed']} failed"
    assert state["i"] == len(script)


def down(x, y):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(x, y), button=1)


def up(x, y):
    return pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(x, y), button=1)


def test_gestures_drive_panels(fresh, monkeypatch):
    app = fresh
    S = app.State
    cal = S.PANELS[S.PANEL_CALENDAR]
    monkeypatch.setattr(app, "get_physical_monitor_input_value", lambda: None)  # no ddcutil
    run_loop(app, monkeypatch, [
        ([], lambda: S.CURRENT_PANEL == 0),
        ([down(250, 240), up(50, 240)], lambda: S.CURRENT_PANEL == 1),            # swipe left
        ([down(250, 240), up(50, 240)], lambda: S.CURRENT_PANEL == 2),            # swipe left
        ([down(160, 400), up(160, 200)], lambda: cal.offset == 1),                # swipe up
        ([down(160, 425), up(160, 425)], lambda: cal.offset == 0),                # tap (not on a date)
        ([down(160, 200), up(160, 400)], lambda: cal.offset == -1),               # swipe down
        ([down(50, 240), up(250, 240)], lambda: S.CURRENT_PANEL == 1 and cal.offset == 0),
        ([down(50, 240), up(250, 240)], lambda: S.CURRENT_PANEL == 0
         and S.WEATHER_SURF_PANEL is S.PANELS[0]),                                # clock overlay ok
    ])


def test_touch_during_night_only_wakes(fresh, monkeypatch):
    import datetime
    app = fresh
    S = app.State
    now = datetime.datetime.now()
    app.config['NIGHT_MODE'] = {"ENABLED": True, "START": f"{now.hour:02d}:00",
                                "END": f"{(now.hour + 1) % 24:02d}:59", "WAKE_SECONDS": 30}
    run_loop(app, monkeypatch, [
        ([], lambda: S.NIGHT_ACTIVE),
        ([down(250, 240), up(50, 240)], lambda: not S.NIGHT_ACTIVE and S.CURRENT_PANEL == 0),  # swipe = wake only
    ])


def test_wake_tap_that_drifts_is_not_a_swipe(fresh, monkeypatch):
    """Night mode ends while the finger is down; the release must not count as a swipe."""
    import datetime
    app = fresh
    S = app.State
    now = datetime.datetime.now()
    app.config['NIGHT_MODE'] = {"ENABLED": True, "START": f"{now.hour:02d}:00",
                                "END": f"{(now.hour + 1) % 24:02d}:59", "WAKE_SECONDS": 30}
    run_loop(app, monkeypatch, [
        ([], lambda: S.NIGHT_ACTIVE),
        ([down(130, 90)], lambda: not S.NIGHT_ACTIVE),                            # woken while down
        ([up(90, 120)], lambda: S.CURRENT_PANEL == 0 and S.OVERLAY is None),     # 40px drift: ignored
        ([down(250, 240), up(50, 240)], lambda: S.CURRENT_PANEL != 0),           # next touch works
    ])


def test_sub_page_ignores_swipes_and_closes_on_tap(fresh, monkeypatch):
    app = fresh
    S = app.State
    run_loop(app, monkeypatch, [
        ([], lambda: S.OVERLAY is None),
        ([down(160, 300), up(160, 300)], lambda: S.OVERLAY is S.DETAIL_PANEL),        # tap weather
        ([down(160, 200), up(160, 400)], lambda: S.OVERLAY is S.DETAIL_PANEL),        # swipe down: stays
        ([down(250, 240), up(50, 240)], lambda: S.OVERLAY is S.DETAIL_PANEL
         and S.CURRENT_PANEL == 0),                                                   # swipe left: stays
        ([down(160, 300), up(160, 300)], lambda: S.OVERLAY is None),                  # tap closes
        ([down(160, 400), up(160, 200)], lambda: S.OVERLAY is None),                  # swipe up: nothing
        ([down(160, 300), up(176, 278)], lambda: S.OVERLAY is S.DETAIL_PANEL),        # drifting tap opens
    ])


def test_background_threads_only_request_redraws(fresh):
    import threading
    S = fresh.State
    before = S.WEATHER_SURF
    t = threading.Thread(target=fresh.Update.create_surface)
    t.start(); t.join()
    assert S.REDRAW_REQUESTED and S.WEATHER_SURF is before       # nothing rendered off-thread
    fresh.Update.create_surface()                                  # main thread
    assert not S.REDRAW_REQUESTED and S.WEATHER_SURF is not before


def test_main_loop_performs_requested_switch(fresh, monkeypatch):
    app = fresh
    S = app.State
    S.CURRENT_PANEL = S.PANEL_CALENDAR
    S.USER_INTERACTED = False
    S.SWITCH_REQUESTED = S.PANEL_WEATHER
    run_loop(app, monkeypatch, [([], lambda: S.CURRENT_PANEL == S.PANEL_WEATHER and S.SWITCH_REQUESTED is None)])
