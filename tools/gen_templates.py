# Generate 100 complete mouse-cursor template schemes.
#
# Each scheme is a folder under MouseCursorCustomizer/templates/<nn_name>/
# containing one .cur per Windows cursor role (Arrow, Help, Wait, ...).
# Colors/styles vary per scheme; every .cur is packed at 32bpp for sizes
# 32 and 48 via cur_pack.pack_cur, drawn by cursor_draw.
import colorsys
import os

import cursor_draw as cd
import cur_pack as cp

OUT_ROOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "MouseCursorCustomizer", "templates")

# Full native-size ladder covering every Windows "pointer size" step
# (CursorBaseSize = 32 + (n-1)*16, n=1..15 -> 32..256). Shipping every exact
# size means Windows never has to upscale, so cursors stay sharp at any size.
SIZES = (32, 48, 64, 80, 96, 112, 128, 144, 160, 176, 192, 208, 224, 240, 256)

# role file name -> draw function ('.cur' appended). Wait is filled in per scheme.
ROLES = [
    ("Arrow", cd.draw_arrow),
    ("Help", cd.draw_help),
    ("AppStarting", cd.draw_appstarting),
    ("Crosshair", cd.draw_crosshair),
    ("IBeam", cd.draw_ibeam),
    ("NWPen", cd.draw_pen),
    ("No", cd.draw_no),
    ("SizeNS", cd.draw_size_ns),
    ("SizeWE", cd.draw_size_we),
    ("SizeNWSE", cd.draw_size_nwse),
    ("SizeNESW", cd.draw_size_nesw),
    ("SizeAll", cd.draw_sizeall),
    ("UpArrow", cd.draw_uparrow),
    ("Hand", cd.draw_hand),
    ("Pin", cd.draw_pin),
    ("Person", cd.draw_person),
]

HUE_NAMES = [
    (0, "Crimson"), (12, "Scarlet"), (25, "Orange"), (38, "Amber"),
    (50, "Gold"), (62, "Lime"), (85, "Green"), (110, "Emerald"),
    (140, "Teal"), (165, "Cyan"), (190, "Azure"), (210, "Sky"),
    (230, "Blue"), (250, "Indigo"), (270, "Violet"), (290, "Purple"),
    (310, "Magenta"), (330, "Rose"), (350, "Ruby"),
]


def hue_name(h):
    best = min(HUE_NAMES, key=lambda t: abs(((h - t[0] + 180) % 360) - 180))
    return best[1]


def hsv(h, s, v, a=255):
    r, g, b = colorsys.hsv_to_rgb(h / 360.0, s, v)
    return (int(r * 255), int(g * 255), int(b * 255), a)


def palette(i, hue):
    """Return (fill, outline, accent) with varied but legible combos."""
    variant = i % 6
    if variant == 0:      # light fill, dark colored outline
        return hsv(hue, 0.12, 0.99), hsv(hue, 0.85, 0.35), hsv(hue, 0.90, 0.95)
    if variant == 1:      # saturated fill, near-black outline
        return hsv(hue, 0.75, 0.95), (20, 20, 24, 255), hsv((hue + 180) % 360, 0.8, 1.0)
    if variant == 2:      # dark fill, light outline (high contrast)
        return hsv(hue, 0.70, 0.40), hsv(hue, 0.20, 0.98), hsv((hue + 40) % 360, 0.9, 1.0)
    if variant == 3:      # pastel fill, colored outline
        return hsv(hue, 0.25, 1.0), hsv(hue, 0.80, 0.55), hsv((hue + 180) % 360, 0.85, 0.95)
    if variant == 4:      # near-white fill, colorful accent
        return (248, 248, 252, 255), hsv(hue, 0.9, 0.45), hsv(hue, 0.9, 1.0)
    # variant 5: monochrome dark with hue-tinted accent
    return (40, 40, 46, 255), (235, 235, 240, 255), hsv(hue, 0.95, 1.0)


STYLE_NAMES = ["Light", "Vivid", "Dark", "Pastel", "Ivory", "Mono"]
STYLE_NAMES_B = ["Aurora", "Cobalt", "Copper", "Forest", "Berry", "Slate"]


def build_scheme(idx, hue):
    if idx < 50:
        style = STYLE_NAMES[idx % 6]
    else:
        style = STYLE_NAMES_B[(idx - 50) % 6]
    name = f"{idx + 1:02d} {style} {hue_name(hue)}"
    folder = os.path.join(OUT_ROOT, name.replace(" ", "_"))
    os.makedirs(folder, exist_ok=True)
    fill, outline, accent = palette(idx, hue)
    c = {"fill": fill, "outline": outline, "accent": accent}
    wait_fn = cd.draw_wait_spinner if idx % 2 else cd.draw_wait_hourglass

    roles = list(ROLES) + [("Wait", wait_fn)]
    for role_name, fn in roles:
        images = []
        for size in SIZES:
            # 4x supersampled anti-aliasing for clean, crisp edges.
            canvas, (hx, hy) = cd.render(fn, size, c)
            # hotspots are given in the 32px reference space; scale to size.
            hot_x = max(0, min(size - 1, round(hx * size / 32.0)))
            hot_y = max(0, min(size - 1, round(hy * size / 32.0)))
            images.append({"w": size, "h": size, "hotX": hot_x, "hotY": hot_y,
                           "data": canvas})
        images.sort(key=lambda im: im["w"])  # small first
        buf = cp.pack_cur(images, png=True)  # PNG frames: tiny multi-res files
        with open(os.path.join(folder, role_name + ".cur"), "wb") as f:
            f.write(buf)
    return name


def _task(args):
    idx, hue = args
    return build_scheme(idx, hue)


def main():
    import multiprocessing as mp

    os.makedirs(OUT_ROOT, exist_ok=True)
    tasks = []
    # Batch 1: 50 schemes spread around the hue wheel.
    for i in range(50):
        tasks.append((i, (i * 360.0 / 50) % 360.0))
    # Batch 2: 50 more, offset half a hue step for distinct colors.
    for j in range(50):
        tasks.append((50 + j, (j * 360.0 / 50 + 3.6) % 360.0))

    workers = min(12, mp.cpu_count())
    with mp.Pool(workers) as pool:
        names = pool.map(_task, tasks)

    print(f"generated {len(names)} schemes into {OUT_ROOT}")
    for nm in names:
        print("  ", nm)


if __name__ == "__main__":
    main()
