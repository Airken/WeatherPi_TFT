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
            draw.text((a.SURFACE_WIDTH / 2, a.z(a.TITLE_Y)), curr['city_name'], font=a.FONT_STD_BOLD,
                      fill=a.ACCENT_TEXT, anchor="mm")

            self._draw_hero_area(draw, img, curr, temp_unit)
            self._draw_stats_grid(draw, img, curr, daily, temp_unit)
            df_sun = a.theme["DATE_FORMAT"]["SUNRISE_SUNSET"]
            sun_times = (a.convert_timestamp(daily[0]['sunrise_ts'], df_sun),
                         a.convert_timestamp(daily[0]['sunset_ts'], df_sun))
            self._draw_hourly(draw, img, data.get('hourly', {}).get('data', []), sun_times)
            self._draw_forecast(draw, img, daily)
        except Exception as e:
            a.logger.warning(f"Weather rendering failed: {e}")
            a.DrawString(draw, "Weather Data Unavailable", a.FONT_BIG_BOLD, a.RED, 100).center(1, 0)

    def _draw_hero_area(self, draw: ImageDraw.Draw, img: Image.Image, curr: dict, temp_unit: str) -> None:
        """Draws the main weather icon, temperature and description as a centered block."""
        a = self.app
        temp_val = str(int(round(curr['temp'])))
        desc_str = curr['weather']['description']

        temp_w = draw.textlength(temp_val, font=a.TEMP_FONT)
        unit_w = draw.textlength(temp_unit, font=a.FONT_BIG_BOLD)
        desc_w = draw.textlength(desc_str, font=a.FONT_SMALL)
        icon_px, gap = a.z(a.HERO_ICON_SIZE), a.z(14)
        text_w = max(temp_w + a.z(4) + unit_w, desc_w)
        start_x = max(a.z(a.MARGIN), (a.SURFACE_WIDTH - (icon_px + gap + text_w)) / 2)

        a.paste_icon(img, a.State.WEATHER_ICON, start_x, a.z(a.HERO_Y), a.HERO_ICON_SIZE, shadow=True)
        tx = start_x + icon_px + gap
        draw.text((tx, a.z(a.HERO_Y + 58)), temp_val, font=a.TEMP_FONT, fill=a.ORANGE, anchor="ls")
        draw.text((tx + temp_w + a.z(4), a.z(a.HERO_Y + 8)), temp_unit, font=a.FONT_BIG_BOLD, fill=a.ORANGE, anchor="lt")
        draw.text((tx, a.z(a.HERO_Y + 76)), desc_str, font=a.FONT_SMALL, fill=a.ACCENT_TEXT, anchor="lm")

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

        # Row 1: Humidity | Rain probability | Air quality
        self._draw_stat(draw, img, c1, y1, 'humidity', f"{int(curr['rh'])}%", a.BLUE)
        pop_icon = 'precipsnow' if a.State.PRECIP_TYPE == a.config['LOCALE']['SNOW_STR'] else 'preciprain'
        rain_right = self._draw_stat(draw, img, c2, y1, pop_icon, f"{daily[0]['pop']}%", a.BLUE, icon_fill=a.BLUE)
        air = a.State.JSON_DATA.get('air', {})
        self._draw_level(draw, c3, y1, "AQI", air.get('aqi'), a.aqi_color)

        # Optional precipitation particles next to the rain value
        a.State.ANIME_X = int(rain_right / a.ZOOM + 6)
        a.State.ANIME_Y = y1 - 12

        # Row 2: Wind | Feels like | UV index (today's max)
        speed_unit = 'km/h' if a.METRIC else 'mph'
        self._draw_stat(draw, img, c1, y2, 'arrow', f"{curr['wind_cdir']} {int(round(curr['wind_spd']))}",
                        unit=speed_unit, icon_fill=a.MUTED_COLOR, angle=a.wind_arrow_angle(curr['wind_cdir']))
        draw.text((a.z(c2), a.z(y2)), "Feels", font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lm")
        draw.text((a.z(c2) + draw.textlength("Feels ", font=a.FONT_TINY), a.z(y2)),
                  f"{int(round(curr['app_temp']))}°", font=a.FONT_STD_BOLD, fill=a.ORANGE, anchor="lm")
        self._draw_level(draw, c3, y2, "UV", daily[0].get('uv_max'), a.uv_color)

    def _draw_level(self, draw, x, y, label, value, color_fn) -> None:
        """'LABEL value' cell where the value is coloured by its severity level."""
        a = self.app
        draw.text((a.z(x), a.z(y)), label, font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lm")
        vx = a.z(x) + draw.textlength(label + " ", font=a.FONT_TINY)
        if value is None:
            draw.text((vx, a.z(y)), "--", font=a.FONT_STD_BOLD, fill=a.MUTED_COLOR, anchor="lm")
            return
        v = int(round(value))
        draw.text((vx, a.z(y)), str(v), font=a.FONT_STD_BOLD, fill=color_fn(v), anchor="lm")

    def _draw_hourly(self, draw: ImageDraw.Draw, img: Image.Image, hourly: list, sun_times: tuple = None) -> None:
        """Draws the next-12h chart: temperature line over precipitation-probability bars."""
        a = self.app
        now = a.time.time()
        points = [h for h in hourly if h.get('ts', 0) >= now - 3600][:a.HOURLY_HOURS + 1]
        if len(points) < 2:
            return

        x0, x1 = a.z(22), a.SURFACE_WIDTH - a.z(14)
        y0 = a.z(a.HOURLY_Y)
        top, bot = a.z(a.HOURLY_Y + 26), a.z(a.HOURLY_Y + a.HOURLY_H - 16)
        step = (x1 - x0) / (len(points) - 1)
        bar_color = a.blend(a.BLUE, a.BACKGROUND, 0.45)

        # Legend
        draw.text((a.z(12), y0), "Next 12h", font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="lt")
        lx = a.z(82)
        draw.rectangle([lx, y0 + a.z(2), lx + a.z(8), y0 + a.z(10)], fill=bar_color)
        draw.text((lx + a.z(12), y0), "rain %", font=a.FONT_TINY, fill=a.BLUE, anchor="lt")
        lx += a.z(70)
        draw.line([lx, y0 + a.z(6), lx + a.z(10), y0 + a.z(6)], fill=a.ORANGE, width=max(1, a.z(2)))
        draw.text((lx + a.z(14), y0), "temp", font=a.FONT_TINY, fill=a.ORANGE, anchor="lt")

        # Sunrise / sunset (moved here from the stats grid)
        if sun_times:
            sunrise, sunset = sun_times
            rx = a.SURFACE_WIDTH - a.z(12)
            draw.text((rx, y0), sunset, font=a.FONT_TINY, fill=a.MAIN_FONT_COLOR, anchor="rt")
            rx -= draw.textlength(sunset, font=a.FONT_TINY) + a.z(15)
            a.paste_icon(img, 'sunset', rx, y0 - a.z(1), 13)
            rx -= a.z(6)
            draw.text((rx, y0), sunrise, font=a.FONT_TINY, fill=a.MAIN_FONT_COLOR, anchor="rt")
            rx -= draw.textlength(sunrise, font=a.FONT_TINY) + a.z(15)
            a.paste_icon(img, 'sunrise', rx, y0 - a.z(1), 13)

        # Precipitation bars
        for i, h in enumerate(points):
            x = x0 + i * step
            bh = (bot - top) * (h.get('pop') or 0) / 100
            if bh > 0:
                draw.rectangle([x - a.z(4), bot - bh, x + a.z(4), bot], fill=bar_color)

        # Temperature line
        temps = [h['temp'] for h in points]
        tmin, tmax = min(temps) - 1, max(temps) + 1
        pts = [(x0 + i * step, bot - (t - tmin) / (tmax - tmin) * (bot - top)) for i, t in enumerate(temps)]
        draw.line(pts, fill=a.ORANGE, width=max(1, a.z(2)))
        last = len(temps) - 1
        for i in sorted({0, temps.index(min(temps)), temps.index(max(temps)), last}):
            x, y = pts[i]
            draw.ellipse([x - a.z(2), y - a.z(2), x + a.z(2), y + a.z(2)], fill=a.ORANGE)
            draw.text((x, y - a.z(4)), f"{int(round(temps[i]))}°", font=a.FONT_TINY, fill=a.ORANGE, anchor="mb")

        # Hour labels
        for i in range(0, len(points), 3):
            label = a.time.strftime('%H', a.time.localtime(points[i]['ts']))
            draw.text((x0 + i * step, bot + a.z(3)), label, font=a.FONT_TINY, fill=a.MUTED_COLOR, anchor="mt")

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
