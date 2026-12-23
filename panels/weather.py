"""Weather dashboard panel: city, current conditions, stats, 12h chart, forecast.

The clock, date, moon icon and holiday hint are drawn by the main program's time
layer (``shows_clock = True``) because they change every minute independently of
the weather data.
"""
from __future__ import annotations

from . import Panel
from .charts import draw_hourly_chart


class WeatherPanel(Panel):
    name = "weather"
    shows_clock = True

    def available(self) -> bool:
        return bool(self.app.State.JSON_DATA)

    def on_tap(self, pos) -> bool:
        a = self.app
        if pos is not None and pos[1] < a.z(a.HOLIDAY_Y - 8):   # clock / date / moon
            a.open_overlay(a.State.SKY_PANEL)                  # sun & moon sub-page
        else:
            a.open_overlay(a.State.DETAIL_PANEL)               # 7-day detail sub-page
        return False

    def on_vertical_swipe(self, direction: int) -> bool:
        if direction > 0:                                    # swipe up
            self.app.open_overlay(self.app.State.DETAIL_PANEL)
        return False

    def render(self, img, draw) -> None:
        a = self.app
        try:
            data = a.State.JSON_DATA
            curr, daily = data['current']['data'][0], data['daily']['data']
            temp_unit = '°C' if a.METRIC else '°F'

            # Header: city (clock, date, moon and holiday hint live in the time layer)
            if a.CITY_MODE == 'normal':
                draw.text((a.SURFACE_WIDTH / 2, a.z(a.TITLE_Y)), curr['city_name'], font=a.FONT_STD_BOLD,
                          fill=a.ACCENT_TEXT, anchor="mm")
            elif a.CITY_MODE == 'small':
                draw.text((a.SURFACE_WIDTH / 2, a.z(a.TITLE_Y)), curr['city_name'], font=a.FONT_TINY,
                          fill=a.ACCENT_TEXT, anchor="mm")

            self._draw_hero_area(draw, img, curr, temp_unit)
            self._draw_stats_grid(draw, img, curr, daily, temp_unit)
            self._draw_hourly(draw, img, data.get('hourly', {}).get('data', []), daily)
            if a.FORECAST_STYLE == 'tomorrow':
                self._draw_tomorrow(draw, img, daily)
            elif a.FORECAST_STYLE != 'none':
                self._draw_forecast(draw, img, daily)
        except Exception as e:
            a.logger.warning(f"Weather rendering failed: {e}")
            a.DrawString(draw, "Weather Data Unavailable", a.FONT_BIG_BOLD, a.RED, 100).center(1, 0)

    def _draw_pin(self, draw, x, cy, color) -> float:
        """Small map-pin glyph with its left edge at x, centered on cy. Returns its width."""
        a = self.app
        r = a.z(3.5)
        px = x + r
        draw.polygon([(px - r, cy - a.z(1)), (px + r, cy - a.z(1)), (px, cy + a.z(5))], fill=color)
        draw.ellipse([px - r, cy - a.z(5) - r, px + r, cy - a.z(5) + r], fill=color)
        hole = a.z(1.3)
        draw.ellipse([px - hole, cy - a.z(5) - hole, px + hole, cy - a.z(5) + hole], fill=a.BACKGROUND)
        return a.z(12)

    def _draw_warning(self, draw, x, cy, color) -> float:
        """Small warning triangle with its left edge at x, centered on cy. Returns its width."""
        a = self.app
        h, w = a.z(10), a.z(11)
        draw.polygon([(x, cy + h / 2), (x + w, cy + h / 2), (x + w / 2, cy - h / 2)], fill=color)
        draw.line([(x + w / 2, cy - a.z(2)), (x + w / 2, cy + a.z(1))], fill=a.BACKGROUND, width=max(1, a.z(1.5)))
        draw.point((x + w / 2, cy + a.z(3)), fill=a.BACKGROUND)
        return a.z(15)

    def _draw_hero_area(self, draw, img, curr: dict, temp_unit: str) -> None:
        """
        Draws the hero block on a transparent layer, measures its visible (ink) extent and
        pastes it horizontally centered, so icon padding, digit widths or a long city name
        never make the block look off-center.
        """
        a = self.app
        layer = a.Image.new("RGBA", img.size, (0, 0, 0, 0))
        self._draw_hero_layer(a.ImageDraw.Draw(layer), layer, curr, temp_unit)
        bbox = layer.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        dx = 0
        if bbox:
            dx = round(((a.SURFACE_WIDTH - bbox[2]) - bbox[0]) / 2)
        img.alpha_composite(layer, (dx, 0)) if dx >= 0 else img.alpha_composite(layer.crop((-dx, 0, img.width, img.height)), (0, 0))

    def _draw_hero_layer(self, draw, img, curr: dict, temp_unit: str) -> None:
        """
        Weather icon + text block (centered as a group). The text block depends on
        LAYOUT.CITY:
          default      temperature / description
          hero         temperature / description / small location line
          hero_above   location / temperature        (description replaced by location)
          hero_below   temperature / location        (description replaced by location)
        """
        a = self.app
        mode = a.CITY_MODE
        temp_val = str(int(round(curr['temp'])))
        desc_str = curr['weather']['description']
        city_str = curr.get('city_name', '')
        pin_w = a.z(12)
        stale = a.stale_age_text()                      # e.g. "2h ago" when the data is old
        stale_style = str(a.config.get('LAYOUT', {}).get('STALE_STYLE', 'replace'))
        stale_str = None
        if stale:
            stale_str = f"Updated {stale}" if stale_style == 'replace' else f" · {stale}"

        # Lines: (kind, font, y_mid offset from HERO_Y) ; temp is placed by baseline/top offsets
        if mode == 'hero_above':
            t_base, u_top = 78, 23
            lines = [('city', a.FONT_SMALL, 9)]
        elif mode == 'hero_below':
            t_base, u_top = 58, 8
            lines = [('city', a.FONT_SMALL, 76)]
        elif mode == 'hero':
            t_base, u_top = 52, 2
            lines = [('desc', a.FONT_SMALL, 69), ('city_small', a.FONT_TINY, 86)]
        else:
            t_base, u_top = 58, 8
            lines = [('desc', a.FONT_SMALL, 76)]

        def line_text(kind):
            return desc_str if kind == 'desc' else city_str

        def line_width(kind, font):
            if kind == 'city' and stale_str and stale_style == 'replace':
                return a.z(15) + draw.textlength(stale_str, font=font)
            w = draw.textlength(line_text(kind), font=font)
            if kind == 'city' and stale_str:
                w += draw.textlength(stale_str, font=font)
            return w + pin_w if kind.startswith('city') else w

        temp_w = draw.textlength(temp_val, font=a.TEMP_FONT)
        unit_w = draw.textlength(temp_unit, font=a.FONT_BIG_BOLD)
        icon_px, gap = a.z(a.HERO_ICON_SIZE), a.z(14)
        text_w = max([temp_w + a.z(4) + unit_w] + [line_width(k, f) for k, f, _ in lines])
        start_x = max(a.z(a.MARGIN), (a.SURFACE_WIDTH - (icon_px + gap + text_w)) / 2)

        a.paste_icon(img, a.State.WEATHER_ICON, start_x, a.z(a.HERO_Y), a.HERO_ICON_SIZE, shadow=True)
        tx = start_x + icon_px + gap
        draw.text((tx, a.z(a.HERO_Y + t_base)), temp_val, font=a.TEMP_FONT, fill=a.ORANGE, anchor="ls")
        draw.text((tx + temp_w + a.z(4), a.z(a.HERO_Y + u_top)), temp_unit, font=a.FONT_BIG_BOLD,
                  fill=a.ORANGE, anchor="lt")

        for kind, font, mid in lines:
            y = a.z(a.HERO_Y + mid)
            if kind == 'desc':
                draw.text((tx, y), desc_str, font=font, fill=a.ACCENT_TEXT, anchor="lm")
            elif kind == 'city' and stale_str and stale_style == 'replace':
                # Old data: the location line becomes a warning
                wx = tx + self._draw_warning(draw, tx, y, a.RED)
                draw.text((wx, y), stale_str, font=font, fill=a.RED, anchor="lm")
            else:
                color = a.MUTED_COLOR if kind == 'city_small' else a.ACCENT_TEXT
                self._draw_pin(draw, tx, y, color)
                draw.text((tx + pin_w, y), city_str, font=font, fill=color, anchor="lm")
                if kind == 'city' and stale_str:
                    sx = tx + pin_w + draw.textlength(city_str, font=font)
                    draw.text((sx, y), stale_str, font=font, fill=a.RED, anchor="lm")

    def _draw_stat(self, draw, img, x, y, icon, value, color=None, unit=None, icon_fill=None, angle=None) -> float:
        """Draws one 'icon + value [unit]' cell centered on line y. Returns the value's right edge."""
        a = self.app
        a.paste_icon(img, icon, a.z(x), a.z(y) - a.z(a.STATS_ICON_SIZE) / 2, a.STATS_ICON_SIZE, fill=icon_fill, angle=angle)
        vx = a.z(x + a.STATS_ICON_SIZE + 6)
        draw.text((vx, a.z(y)), value, font=a.FONT_STD_BOLD, fill=color or a.MAIN_FONT_COLOR, anchor="lm")
        right = vx + draw.textlength(value, font=a.FONT_STD_BOLD)
        if unit:
            draw.text((right + a.z(2), a.z(y + 2)), unit, font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lm")
        return right

    def _draw_stats_grid(self, draw, img, curr: dict, daily: list, temp_unit: str) -> None:
        """Draws the 3x2 grid of weather statistics."""
        a = self.app
        c1, c2, c3 = 12, 118, 222
        y1, y2 = a.STATS_Y, a.STATS_Y + a.STATS_ROW_H

        # Row 1: Humidity | Rain probability (next 12h) | Air quality
        blue = lambda v: a.BLUE
        self._draw_level(draw, c1, y1, "Hum", curr.get('rh'), blue, suffix="%")
        self._draw_level(draw, c2, y1, "Rain", self._rain_chance(daily), blue, suffix="%")
        air = a.State.JSON_DATA.get('air', {})
        self._draw_level(draw, c3, y1, "AQI", air.get('aqi'), a.aqi_color)


        # Row 2: Wind | Feels like | UV index (today's max)
        speed_unit = 'km/h' if a.METRIC else 'mph'
        speed = str(int(round(curr['wind_spd'])))
        cdir = curr['wind_cdir']
        # Fit the wind cell into its column: drop the unit, then the cardinal text
        # (the arrow already shows the direction), e.g. "ESE 24 km/h" -> "ESE 24" -> "24".
        max_w = a.z(c2 - c1 - 8) - a.z(a.STATS_ICON_SIZE + 6)
        unit_w = a.z(2) + draw.textlength(speed_unit, font=a.FONT_TINY)
        value, unit = f"{cdir} {speed}", speed_unit
        if draw.textlength(value, font=a.FONT_STD_BOLD) + unit_w > max_w:
            unit = None
            if draw.textlength(value, font=a.FONT_STD_BOLD) > max_w:
                value = speed
        self._draw_stat(draw, img, c1, y2, 'arrow', value, unit=unit, icon_fill=a.MUTED_COLOR,
                        angle=a.wind_arrow_angle(cdir))
        draw.text((a.z(c2), a.z(y2)), "Feels", font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lm")
        draw.text((a.z(c2) + draw.textlength("Feels ", font=a.FONT_TINY), a.z(y2)),
                  f"{int(round(curr['app_temp']))}°", font=a.FONT_STD_BOLD, fill=a.ORANGE, anchor="lm")
        self._draw_level(draw, c3, y2, "UV", daily[0].get('uv_max'), a.uv_color)

    def _draw_level(self, draw, x, y, label, value, color_fn, suffix="") -> float:
        """'LABEL value' cell; the value is coloured by color_fn(value). Returns the right edge."""
        a = self.app
        draw.text((a.z(x), a.z(y)), label, font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lm")
        vx = a.z(x) + draw.textlength(label + " ", font=a.FONT_TINY)
        if value is None:
            text, color = "--", a.MUTED_COLOR
        else:
            v = int(round(value))
            text, color = f"{v}{suffix}", color_fn(v)
        draw.text((vx, a.z(y)), text, font=a.FONT_STD_BOLD, fill=color, anchor="lm")
        return vx + draw.textlength(text, font=a.FONT_STD_BOLD)

    def _rain_chance(self, daily):
        """Highest precipitation probability in the next 12h (same window as the chart)."""
        a = self.app
        now = a.time.time()
        hourly = a.State.JSON_DATA.get('hourly', {}).get('data', [])
        pops = [h.get('pop') for h in hourly if h.get('ts', 0) >= now - 3600][:a.HOURLY_HOURS + 1]
        pops = [p for p in pops if p is not None]
        if pops:
            return max(pops)
        return daily[0].get('pop') if daily else None  # fallback: today's max

    def _draw_hourly(self, draw, img, hourly: list, daily: list) -> None:
        """Next-12h chart between the stats grid and the forecast (see panels/charts.py)."""
        a = self.app
        tall = a.HOURLY_H > 100                      # bigger labels when the chart has the space
        draw_hourly_chart(a, draw, img, hourly, daily,
                          (a.z(22), a.z(a.HOURLY_Y + 2), a.SURFACE_WIDTH - a.z(14),
                           a.z(a.HOURLY_Y + a.HOURLY_H - (18 if tall else 15))),
                          hours=a.HOURLY_HOURS, label_font=a.FONT_SMALL_BOLD if tall else None)

    def _draw_tomorrow(self, draw, img, daily: list) -> None:
        """One compact row: 'Tomorrow  [icon]  13° – 16°  · 60%' (centered)."""
        a = self.app
        if len(daily) < 2:
            return
        d = daily[1]
        cy = a.z(a.TOMORROW_Y)
        icon = a.z(26)
        parts = [("Tomorrow", a.FONT_STD_BOLD, a.MAIN_FONT_COLOR), None,
                 (f"{int(round(d['low_temp']))}°", a.FONT_STD_BOLD, a.BLUE),
                 ("–", a.FONT_STD, a.MUTED_COLOR),
                 (f"{int(round(d['high_temp']))}°", a.FONT_STD_BOLD, a.ORANGE)]
        if d.get('pop') is not None:
            parts.append((f"  {int(d['pop'])}%", a.FONT_STD_BOLD, a.BLUE if d['pop'] >= 30 else a.MUTED_COLOR))
        gap = a.z(8)
        widths = [icon if p is None else draw.textlength(p[0], font=p[1]) for p in parts]
        x = (a.SURFACE_WIDTH - (sum(widths) + gap * (len(parts) - 1))) / 2
        for p, w in zip(parts, widths):
            if p is None:
                a.paste_icon(img, d['weather']['icon'], x, cy - icon / 2, 26, shadow=True)
            else:
                draw.text((x, cy), p[0], font=p[1], fill=p[2], anchor="lm")
            x += w + gap

    def _draw_forecast(self, draw, img, daily: list) -> None:
        """Draws the multi-day weather forecast (tomorrow onwards)."""
        a = self.app
        df_forecast = a.theme["DATE_FORMAT"]["FORECAST_DAY"]
        days = daily[1:a.FORECAST_DAYS + 1]
        if not days:
            return
        col_w = a.SURFACE_WIDTH / len(days)
        icon_px = a.z(a.FORECAST_ICON_SIZE)
        for i, d in enumerate(days):
            cx = col_w * i + col_w / 2
            ts = a.convert_timestamp(a.time.mktime(a.time.strptime(d['datetime'], '%Y-%m-%d')), df_forecast)
            min_max = f"{int(round(d['low_temp']))}|{int(round(d['high_temp']))}"
            draw.text((cx, a.z(a.FORECAST_Y)), ts, font=a.FONT_STD_BOLD, fill=a.MAIN_FONT_COLOR, anchor="mt")
            a.paste_icon(img, d['weather']['icon'], cx - icon_px / 2, a.z(a.FORECAST_Y + 21), a.FORECAST_ICON_SIZE, shadow=True)
            draw.text((cx, a.z(a.FORECAST_Y + 22) + icon_px), min_max, font=a.FONT_STD_BOLD, fill=a.ORANGE, anchor="mt")
