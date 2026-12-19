"""Shared chart drawing (weather page 12h chart, detail page 24h chart)."""


def draw_hourly_chart(a, draw, img, hourly: list, daily: list, box, hours: int = 12, label_every: int = 3,
                      label_font=None):
    """
    Temperature line (orange) over precipitation-probability bars (blue) for the next
    ``hours`` hours. No legend: the first/min/max/last temperatures are labelled on the
    line, and sunrise/sunset are marked on the time axis where they fall.

    box = (x0, top, x1, bottom) in pixels; ``bottom`` is the axis line, the hour labels
    are drawn below it (~12px) and the temperature labels inside the top ~14px.
    """
    lf = label_font or a.FONT_TINY
    head = a.z(14) if lf is a.FONT_TINY else a.z(18)
    now = a.time.time()
    points = [h for h in hourly if h.get('ts', 0) >= now - 3600][:hours + 1]
    if len(points) < 2:
        return

    x0, top, x1, bot = box
    t0, t1 = points[0]['ts'], points[-1]['ts']
    step = (x1 - x0) / (len(points) - 1)

    half_bar = max(1, min(a.z(4), step * 0.3))
    bar_color = a.blend(a.BLUE, a.BACKGROUND, 0.45)
    axis_color = a.blend(a.MUTED_COLOR, a.BACKGROUND, 0.6)

    def x_at(ts):
        return x0 + (ts - t0) / (t1 - t0) * (x1 - x0)

    # Baseline + precipitation bars
    draw.line([x0 - a.z(6), bot, x1 + a.z(6), bot], fill=axis_color, width=1)
    for i, h in enumerate(points):
        x = x0 + i * step
        bh = (bot - top - head) * (h.get('pop') or 0) / 100
        if bh > 0:
            draw.rectangle([x - half_bar, bot - bh, x + half_bar, bot], fill=bar_color)

    # Temperature line (leave ~14px headroom for the labels)
    temps = [h['temp'] for h in points]
    tmin, tmax = min(temps) - 1, max(temps) + 1
    line_top, line_bot = top + head, bot - a.z(4)
    pts = [(x0 + i * step, line_bot - (t - tmin) / (tmax - tmin) * (line_bot - line_top))
           for i, t in enumerate(temps)]
    draw.line(pts, fill=a.ORANGE, width=max(1, a.z(2)))
    last = len(temps) - 1
    for i in sorted({0, temps.index(min(temps)), temps.index(max(temps)), last}):
        x, y = pts[i]
        draw.ellipse([x - a.z(2), y - a.z(2), x + a.z(2), y + a.z(2)], fill=a.ORANGE)
        draw.text((x, y - a.z(4)), f"{int(round(temps[i]))}°", font=lf, fill=a.ORANGE, anchor="mb")

    # Sunrise / sunset markers on the axis (only those inside the window)
    df_sun = a.theme["DATE_FORMAT"]["SUNRISE_SUNSET"]
    markers = []
    for d in daily:
        for key, icon in (('sunrise_ts', 'sunrise'), ('sunset_ts', 'sunset')):
            ts = d.get(key)
            if ts and t0 <= ts <= t1:
                markers.append((ts, icon))
    small = lf is a.FONT_TINY
    axis_font = a.FONT_TINY if small else a.FONT_SMALL
    marker_spans = []  # (center x, half width) of the sun-time labels
    for ts, icon in sorted(markers):
        x = x_at(ts)
        text = a.convert_timestamp(ts, df_sun)
        marker_spans.append((x, draw.textlength(text, font=axis_font) / 2))
        a.paste_icon(img, icon, x - a.z(7), bot - a.z(15), 14)
        draw.text((x, bot + a.z(3)), text, font=axis_font, fill=a.MAIN_FONT_COLOR, anchor="mt")

    # Hour labels, skipped where they would touch a sun-time label
    for i in range(0, len(points), label_every):
        x = x0 + i * step
        label = a.time.strftime('%H', a.time.localtime(points[i]['ts']))
        half = draw.textlength(label, font=axis_font) / 2
        if any(abs(x - mx) < mh + half + a.z(4) for mx, mh in marker_spans):
            continue
        draw.text((x, bot + a.z(3)), label, font=axis_font, fill=a.MUTED_COLOR, anchor="mt")
