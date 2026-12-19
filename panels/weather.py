"""Weather dashboard panel: city, current conditions, stats, 12h chart, forecast.

The clock, date, moon icon and holiday hint are drawn by the main program's time
layer (``shows_clock = True``) because they change every minute independently of
the weather data.
"""
from __future__ import annotations

from . import Panel


class WeatherPanel(Panel):
    name = "weather"
    shows_clock = True

    def available(self) -> bool:
        return bool(self.app.State.JSON_DATA)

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

    def _draw_stats_grid(self, draw: ImageDraw.Draw, img: Image.Image, curr: dict, daily: list, temp_unit: str) -> None:
        """Draws the 3x2 grid of weather statistics."""
        a = self.app
        c1, c2, c3 = 12, 118, 222
        y1, y2 = a.STATS_Y, a.STATS_Y + a.STATS_ROW_H

        # Row 1: Humidity | Rain probability (next 12h) | Air quality
        blue = lambda v: a.BLUE
        self._draw_level(draw, c1, y1, "Hum", curr.get('rh'), blue, suffix="%")
        rain_right = self._draw_level(draw, c2, y1, "Rain", self._rain_chance(daily), blue, suffix="%")
        air = a.State.JSON_DATA.get('air', {})
        self._draw_level(draw, c3, y1, "AQI", air.get('aqi'), a.aqi_color)

        # Optional precipitation particles next to the rain value
        a.State.ANIME_X = int(rain_right / a.ZOOM + 6)
        a.State.ANIME_Y = y1 - 12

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
        """
        Next-12h chart: temperature line (orange) over precipitation-probability bars
        (blue). No legend: the min/max temperatures are labelled on the line, and
        sunrise/sunset are marked on the time axis where they fall.
        """
        a = self.app
        now = a.time.time()
        points = [h for h in hourly if h.get('ts', 0) >= now - 3600][:a.HOURLY_HOURS + 1]
        if len(points) < 2:
            return

        x0, x1 = a.z(22), a.SURFACE_WIDTH - a.z(14)
        top = a.z(a.HOURLY_Y + 2)                   # temp labels sit above the line
        bot = a.z(a.HOURLY_Y + a.HOURLY_H - 15)     # hour labels below
        t0, t1 = points[0]['ts'], points[-1]['ts']
        step = (x1 - x0) / (len(points) - 1)
        bar_color = a.blend(a.BLUE, a.BACKGROUND, 0.45)
        axis_color = a.blend(a.MUTED_COLOR, a.BACKGROUND, 0.6)

        def x_at(ts):
            return x0 + (ts - t0) / (t1 - t0) * (x1 - x0)

        # Baseline + precipitation bars
        draw.line([x0 - a.z(6), bot, x1 + a.z(6), bot], fill=axis_color, width=1)
        for i, h in enumerate(points):
            x = x0 + i * step
            bh = (bot - top - a.z(14)) * (h.get('pop') or 0) / 100
            if bh > 0:
                draw.rectangle([x - a.z(4), bot - bh, x + a.z(4), bot], fill=bar_color)

        # Temperature line (leave ~14px headroom for the labels)
        temps = [h['temp'] for h in points]
        tmin, tmax = min(temps) - 1, max(temps) + 1
        line_top, line_bot = top + a.z(14), bot - a.z(4)
        pts = [(x0 + i * step, line_bot - (t - tmin) / (tmax - tmin) * (line_bot - line_top))
               for i, t in enumerate(temps)]
        draw.line(pts, fill=a.ORANGE, width=max(1, a.z(2)))
        last = len(temps) - 1
        for i in sorted({0, temps.index(min(temps)), temps.index(max(temps)), last}):
            x, y = pts[i]
            draw.ellipse([x - a.z(2), y - a.z(2), x + a.z(2), y + a.z(2)], fill=a.ORANGE)
            draw.text((x, y - a.z(4)), f"{int(round(temps[i]))}°", font=a.FONT_TINY, fill=a.ORANGE, anchor="mb")

        # Sunrise / sunset markers on the axis (only those inside the window)
        df_sun = a.theme["DATE_FORMAT"]["SUNRISE_SUNSET"]
        markers = []
        for d in daily:
            for key, icon in (('sunrise_ts', 'sunrise'), ('sunset_ts', 'sunset')):
                ts = d.get(key)
                if ts and t0 <= ts <= t1:
                    markers.append((ts, icon))
        marker_xs = []
        for ts, icon in sorted(markers):
            x = x_at(ts)
            marker_xs.append(x)
            a.paste_icon(img, icon, x - a.z(7), bot - a.z(15), 14)
            draw.text((x, bot + a.z(3)), a.convert_timestamp(ts, df_sun), font=a.FONT_TINY,
                      fill=a.MAIN_FONT_COLOR, anchor="mt")

        # Hour labels every 3h, skipped where a sun marker label sits
        for i in range(0, len(points), 3):
            x = x0 + i * step
            if any(abs(x - mx) < a.z(26) for mx in marker_xs):
                continue
            label = a.time.strftime('%H', a.time.localtime(points[i]['ts']))
            draw.text((x, bot + a.z(3)), label, font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="mt")

    def _draw_forecast(self, draw: ImageDraw.Draw, img: Image.Image, daily: list) -> None:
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
