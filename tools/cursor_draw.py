# Cursor bitmap drawing library.
# Each draw function: (size, style) -> RGBA numpy array, hotspot hint.
# Drawn at 4x supersampling then downsampled for anti-aliasing.
import numpy as np

def _canvas(s):
    return np.zeros((s, s, 4), dtype=np.uint8)

# Outline polygons are drawn this much thicker than their reference width so
# the border stays clearly readable at small cursor sizes.
OUTLINE_SCALE = 1.5


def _downsample(img, ss):
    """Box-downsample a supersampled RGBA image using premultiplied alpha
    (avoids dark fringes on transparent edges -> clean anti-aliasing)."""
    h, w = img.shape[:2]
    H, W = h // ss, w // ss
    a = img[:, :, 3:4].astype(np.float32) / 255.0
    prem = img[:, :, :3].astype(np.float32) * a
    prem = prem.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))
    a2 = a.reshape(H, ss, W, ss, 1).mean(axis=(1, 3))
    rgb = np.where(a2 > 1e-6, prem / np.maximum(a2, 1e-6), 0.0)
    out = np.concatenate([rgb, a2 * 255.0], axis=2)
    return np.clip(out, 0, 255).round().astype(np.uint8)


def render(fn, size, c, ss=None):
    """Draw at ss* supersampling then downsample for smooth, crisp edges.
    Returns (rgba uint8 HxWx4, hotspot hint in 32px reference space)."""
    if ss is None:
        ss = 4 if size <= 64 else (3 if size <= 96 else 2)
    big, hk = fn(size * ss, c)
    return _downsample(big, ss), hk

def _blend_region(region, mask, color):
    """Alpha-blend `color` into `region` (a view) wherever `mask` is True."""
    if not mask.any():
        return
    px = np.array(color, dtype=np.float64)
    a = px[3] / 255.0
    sel = region[mask].astype(np.float64)
    if a >= 1.0:
        region[mask] = px.astype(np.uint8)
        return
    out = px[:3] * a + sel[:, :3] * (1 - a)
    outa = a + sel[:, 3] / 255.0 * (1 - a)
    region[mask] = np.clip(np.concatenate([out, (outa * 255)[:, None]], axis=1),
                           0, 255).astype(np.uint8)


def _fill_polygon(canvas, pts, color):
    # Even-odd scanline fill. Span pixels are written with vectorised slices.
    arr = canvas
    s = arr.shape[0]
    n = len(pts)
    ymin = max(0, int(min(p[1] for p in pts)))
    ymax = min(s - 1, int(np.ceil(max(p[1] for p in pts))))
    px = np.array(color, dtype=np.uint8)
    for y in range(ymin, ymax + 1):
        xs = []
        j = n - 1
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[j]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            j = i
        if not xs:
            continue
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            x0 = max(0, int(np.ceil(xs[k] - 0.5)))
            x1 = min(s - 1, int(np.floor(xs[k + 1] + 0.5)))
            if x1 < x0:
                continue
            arr[y, x0:x1 + 1] = px

def _stroke_polygon(canvas, pts, color, width):
    # draw outline strokes as thick lines
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        _draw_thick_line(canvas, a, b, color, width)

def _draw_thick_line(canvas, p1, p2, color, width):
    s = canvas.shape[0]
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    length = max(np.hypot(dx, dy), 1e-6)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    half = width / 2.0
    corners = [
        (x1 + nx * half, y1 + ny * half),
        (x1 - nx * half, y1 - ny * half),
        (x2 - nx * half, y2 - ny * half),
        (x2 + nx * half, y2 + ny * half),
    ]
    _fill_polygon(canvas, [corners[0], corners[1], corners[2], corners[3]], color)

def _draw_circle(canvas, cx, cy, r, color, filled=True, width=0):
    s = canvas.shape[0]
    y0, y1 = max(0, int(cy - r) - 1), min(s - 1, int(cy + r) + 1)
    x0, x1 = max(0, int(cx - r) - 1), min(s - 1, int(cx + r) + 1)
    if y1 < y0 or x1 < x0:
        return
    yy, xx = np.ogrid[y0:y1 + 1, x0:x1 + 1]
    d = np.hypot(xx - cx, yy - cy)
    mask = (d <= r) if filled else (np.abs(d - r) <= width / 2.0)
    _blend_region(canvas[y0:y1 + 1, x0:x1 + 1], mask, color)

def _set_px(canvas, x, y, color):
    px = np.array(color, dtype=np.float64)
    base = canvas[y, x].astype(np.float64)
    a = px[3] / 255.0
    out = px[:3] * a + base[:3] * (1 - a)
    outa = a + base[3] / 255.0 * (1 - a)
    canvas[y, x] = [int(c) for c in np.clip(np.append(out, outa * 255), 0, 255)]

def _scale_pts(pts, size, ref=32.0):
    f = size / ref
    return [(x * f, y * f) for x, y in pts]

def _stroke_poly_scaled(canvas, base_pts, color, size, ref=32.0, base_width=1.5):
    f = size / ref
    _stroke_polygon(canvas, _scale_pts(base_pts, size, ref),
                    color, max(1, base_width * f * OUTLINE_SCALE))

def _fill_poly_scaled(canvas, base_pts, color, size, ref=32.0):
    _fill_polygon(canvas, _scale_pts(base_pts, size, ref), color)

def _circle_scaled(canvas, cx, cy, r, color, size, ref=32.0, filled=True, width=1.5):
    f = size / ref
    _draw_circle(canvas, cx * f, cy * f, r * f, color, filled, max(1, width * f))

def _line_scaled(canvas, p1, p2, color, size, ref=32.0, width=1.5):
    f = size / ref
    _draw_thick_line(canvas, (p1[0] * f, p1[1] * f), (p2[0] * f, p2[1] * f), color, max(1, width * f))

# ---------------------------------------------------------------- shapes

ARROW = [(1,1),(1,22),(6,17),(10,26),(13,25),(9,16),(15,16)]
ARROW_UP = [(16,1),(4,14),(12,14),(12,26),(20,26),(20,14),(28,14)]

def draw_arrow(size, c):
    canvas = _canvas(size)
    _fill_poly_scaled(canvas, ARROW, c['fill'], size)
    _stroke_poly_scaled(canvas, ARROW, c['outline'], size, base_width=1.2)
    return (canvas, (1, 1))

def draw_uparrow(size, c):
    canvas = _canvas(size)
    _fill_poly_scaled(canvas, ARROW_UP, c['fill'], size)
    _stroke_poly_scaled(canvas, ARROW_UP, c['outline'], size, base_width=1.2)
    return (canvas, (16, 1))

def draw_crosshair(size, c):
    canvas = _canvas(size)
    _line_scaled(canvas, (16, 2), (16, 12), c['fill'], size, width=1.8)
    _line_scaled(canvas, (16, 20), (16, 30), c['fill'], size, width=1.8)
    _line_scaled(canvas, (2, 16), (12, 16), c['fill'], size, width=1.8)
    _line_scaled(canvas, (20, 16), (30, 16), c['fill'], size, width=1.8)
    _circle_scaled(canvas, 16, 16, 4, c['outline'], size, filled=False, width=1.2)
    _set_px_center(canvas, size, 16, 16, c['fill'])
    return (canvas, (16, 16))

def _set_px_center(canvas, size, cx, cy, color):
    _set_px(canvas, int(cx * size / 32), int(cy * size / 32), color)

def draw_ibeam(size, c):
    canvas = _canvas(size)
    _line_scaled(canvas, (16, 4), (16, 28), c['fill'], size, width=1.6)
    _line_scaled(canvas, (12, 4), (20, 4), c['fill'], size, width=1.6)
    _line_scaled(canvas, (12, 28), (20, 28), c['fill'], size, width=1.6)
    _line_scaled(canvas, (12, 6), (12, 2), c['outline'], size, width=0.9)
    _line_scaled(canvas, (20, 6), (20, 2), c['outline'], size, width=0.9)
    return (canvas, (16, 16))

def draw_wait_hourglass(size, c):
    canvas = _canvas(size)
    hourglass = [(6,4),(26,4),(26,6),(18,16),(26,26),(26,28),(6,28),(6,26),(14,16),(6,6)]
    _fill_poly_scaled(canvas, hourglass, c['fill'], size)
    _stroke_poly_scaled(canvas, hourglass, c['outline'], size, base_width=1.1)
    _fill_poly_scaled(canvas, [(8,6),(24,6),(16,14)], c['accent'], size)
    return (canvas, (16, 16))

def draw_wait_spinner(size, c):
    canvas = _canvas(size)
    s = canvas.shape[0]
    f = size / 32.0
    cx, cy, r = 16 * f, 16 * f, 10 * f
    thick = max(1.6, 3.0 * f)
    for y in range(s):
        for x in range(s):
            d = np.hypot(x - cx, y - cy)
            if abs(d - r) <= thick / 2.0:
                ang = np.degrees(np.arctan2(y - cy, x - cx)) % 360
                # ring with a gap on the right side -> reads as a spinner
                if not (40 <= ang <= 100):
                    color = c['accent'] if (100 <= ang <= 160) else c['fill']
                    _set_px(canvas, x, y, color)
    return (canvas, (16, 16))

def draw_appstarting(size, c):
    canvas = _canvas(size)
    # small spinner bottom-right + arrow top-left
    _circle_scaled(canvas, 22, 22, 7, c['accent'], size, filled=False, width=2.4)
    _circle_scaled(canvas, 22, 22, 3, c['fill'], size, filled=True)
    arrow = [(2,2),(2,17),(5,14),(8,20),(10,19),(7,13),(11,13)]
    _fill_poly_scaled(canvas, arrow, c['fill'], size)
    _stroke_poly_scaled(canvas, arrow, c['outline'], size, base_width=1.1)
    return (canvas, (2, 2))

def draw_hand(size, c):
    canvas = _canvas(size)
    # pointing hand: finger + fist
    palm = [(8,12),(8,24),(11,27),(22,27),(25,24),(25,16),(23,15),(18,14),(18,11),(16,10),(14,11),(14,15),(12,15),(12,12),(10,11)]
    _fill_poly_scaled(canvas, palm, c['fill'], size)
    _stroke_poly_scaled(canvas, palm, c['outline'], size, base_width=1.1)
    return (canvas, (16, 11))

def draw_no(size, c):
    canvas = _canvas(size)
    _circle_scaled(canvas, 16, 16, 11, c['fill'], size, filled=True)
    _circle_scaled(canvas, 16, 16, 11, c['outline'], size, filled=False, width=1.4)
    _line_scaled(canvas, (8, 24), (24, 8), c['outline'], size, width=2.6)
    return (canvas, (16, 16))

def draw_pen(size, c):
    canvas = _canvas(size)
    pen = [(4,27),(8,26),(26,8),(23,5),(5,23)]
    _fill_poly_scaled(canvas, pen, c['fill'], size)
    _stroke_poly_scaled(canvas, pen, c['outline'], size, base_width=1.1)
    _fill_poly_scaled(canvas, [(4,27),(8,26),(5,23)], c['accent'], size)
    return (canvas, (4, 27))

def draw_pin(size, c):
    canvas = _canvas(size)
    # push pin
    head = [(10,4),(22,4),(22,10),(18,14),(18,20),(14,22),(14,14),(10,10)]
    _fill_poly_scaled(canvas, head, c['fill'], size)
    _stroke_poly_scaled(canvas, head, c['outline'], size, base_width=1.1)
    _line_scaled(canvas, (16, 22), (16, 28), c['outline'], size, width=1.6)
    return (canvas, (16, 22))

def draw_person(size, c):
    canvas = _canvas(size)
    _circle_scaled(canvas, 16, 9, 5, c['fill'], size, filled=True)
    _circle_scaled(canvas, 16, 9, 5, c['outline'], size, filled=False, width=1.2)
    body = [(8,28),(10,20),(16,17),(22,20),(24,28)]
    _fill_poly_scaled(canvas, body, c['fill'], size)
    _stroke_poly_scaled(canvas, body, c['outline'], size, base_width=1.1)
    return (canvas, (16, 16))

def draw_help(size, c):
    canvas = _canvas(size)
    arrow = [(1,1),(1,20),(5,16),(8,23),(11,22),(8,15),(12,15)]
    _fill_poly_scaled(canvas, arrow, c['fill'], size)
    _stroke_poly_scaled(canvas, arrow, c['outline'], size, base_width=1.1)
    # question mark
    _circle_scaled(canvas, 21, 8, 4, c['accent'], size, filled=False, width=1.6)
    _line_scaled(canvas, (23, 11), (21, 15), c['accent'], size, width=1.6)
    _set_px(canvas, int(21 * size / 32), int(18 * size / 32), c['accent'])
    return (canvas, (1, 1))

def draw_sizeall(size, c):
    canvas = _canvas(size)
    _line_scaled(canvas, (16, 4), (16, 28), c['fill'], size, width=2.0)
    _line_scaled(canvas, (4, 16), (28, 16), c['fill'], size, width=2.0)
    arrow = [(16,1),(12,6),(20,6)]
    _fill_poly_scaled(canvas, arrow, c['fill'], size)
    _fill_poly_scaled(canvas, [(16,31),(12,26),(20,26)], c['fill'], size)
    _fill_poly_scaled(canvas, [(1,16),(6,12),(6,20)], c['fill'], size)
    _fill_poly_scaled(canvas, [(31,16),(26,12),(26,20)], c['fill'], size)
    return (canvas, (16, 16))

def _draw_size_arrow(size, c, direction):
    canvas = _canvas(size)
    # two arrows along an axis
    axis = {'ns': (16, 3, 16, 29), 'we': (3, 16, 29, 16),
            'nwse': (4, 4, 28, 28), 'nesw': (28, 4, 4, 28)}[direction]
    _line_scaled(canvas, (axis[0], axis[1]), (axis[2], axis[3]), c['fill'], size, width=2.2)
    tips = {
        'ns': [[(16,1),(12,7),(20,7)], [(16,31),(12,25),(20,25)]],
        'we': [[(1,16),(7,12),(7,20)], [(31,16),(25,12),(25,20)]],
        'nwse': [[(2,2),(3,10),(10,3)], [(30,30),(29,22),(22,29)]],
        'nesw': [[(30,2),(29,10),(22,3)], [(2,30),(3,22),(10,29)]],
    }[direction]
    for tip in tips:
        _fill_poly_scaled(canvas, tip, c['fill'], size)
    return (canvas, (16, 16))

def draw_size_ns(size, c): return _draw_size_arrow(size, c, 'ns')
def draw_size_we(size, c): return _draw_size_arrow(size, c, 'we')
def draw_size_nwse(size, c): return _draw_size_arrow(size, c, 'nwse')
def draw_size_nesw(size, c): return _draw_size_arrow(size, c, 'nesw')
