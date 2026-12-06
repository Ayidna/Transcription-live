"""SVG icons for the buttons, read from `assets/icons/*.svg`.

The buttons used Unicode symbols and emoji (a play triangle, a dustbin, a
folder...). Their look depends on whichever font Windows picks for them, so
they came out at odd sizes, in colour for the emoji, and unlike each other.

Tk cannot display SVG, and the usual readers (cairosvg, svglib) pull in a C
library or a PDF toolkit. Icons only need a small part of SVG, so this reads
that part itself: <path>, <circle>, <ellipse>, <rect>, <line>, <polyline> and
<polygon>, with stroke, fill, stroke-width and `currentColor`. Shapes are
drawn four times too large and reduced, which is what makes them smooth.

Any 24x24 stroke icon written with those elements can be dropped into the
folder and used by its file name.
"""
from __future__ import annotations

import math
import os
import re
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(HERE, "assets", "icons")
SS = 4          # supersampling factor
CURVE_STEPS = 18

_CACHE: dict = {}
_PARSED: dict = {}

_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


# ------------------------------------------------------------------ parsing


def _bezier(p0, p1, p2, p3):
    out = []
    for i in range(1, CURVE_STEPS + 1):
        t = i / CURVE_STEPS
        u = 1 - t
        out.append((
            u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
            u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1],
        ))
    return out


def _quad(p0, p1, p2):
    c1 = (p0[0] + 2 / 3 * (p1[0] - p0[0]), p0[1] + 2 / 3 * (p1[1] - p0[1]))
    c2 = (p2[0] + 2 / 3 * (p1[0] - p2[0]), p2[1] + 2 / 3 * (p1[1] - p2[1]))
    return _bezier(p0, c1, c2, p2)


def _arc(p0, rx, ry, phi, large, sweep, p1):
    """SVG elliptical arc, endpoint form, as points (SVG spec, F.6.5)."""
    if p0 == p1:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return [p1]
    cos, sin = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1 = cos * dx + sin * dy
    y1 = -sin * dx + cos * dy
    # Radii too small to reach the end point are scaled up, as the spec says.
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    k = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        k = -k
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx = cos * cx1 - sin * cy1 + (p0[0] + p1[0]) / 2
    cy = sin * cx1 + cos * cy1 + (p0[1] + p1[1]) / 2

    def angle(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    t0 = angle(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = angle((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    steps = max(4, int(abs(dt) / (math.pi / 2) * CURVE_STEPS / 2))
    out = []
    for i in range(1, steps + 1):
        t = t0 + dt * i / steps
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        out.append((cos * ex - sin * ey + cx, sin * ex + cos * ey + cy))
    out[-1] = p1
    return out


def parse_path(d: str) -> list[tuple[list, bool]]:
    """`d` as a list of (points, closed) sub-paths, curves flattened."""
    tokens = _TOKEN.findall(d)
    subs: list[tuple[list, bool]] = []
    pts: list = []
    cur = (0.0, 0.0)
    start = (0.0, 0.0)
    last_ctrl = None
    cmd = None
    i = 0

    def num():
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    def flush(closed):
        nonlocal pts
        if len(pts) > 1:
            subs.append((pts, closed))
        pts = []

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                if pts:
                    pts.append(start)
                flush(True)
                cur = start
                pts = [cur]
                last_ctrl = None
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = cur if rel else (0.0, 0.0)
        if c == "M":
            flush(False)
            cur = (ox + num(), oy + num())
            start = cur
            pts = [cur]
            # Further pairs after a moveto are implicit linetos.
            cmd = "l" if rel else "L"
            last_ctrl = None
        elif c == "L":
            cur = (ox + num(), oy + num())
            pts.append(cur)
            last_ctrl = None
        elif c == "H":
            cur = ((cur[0] if rel else 0.0) + num(), cur[1])
            pts.append(cur)
            last_ctrl = None
        elif c == "V":
            cur = (cur[0], (cur[1] if rel else 0.0) + num())
            pts.append(cur)
            last_ctrl = None
        elif c == "C":
            c1 = (ox + num(), oy + num())
            c2 = (ox + num(), oy + num())
            end = (ox + num(), oy + num())
            pts += _bezier(cur, c1, c2, end)
            last_ctrl, cur = c2, end
        elif c == "S":
            c1 = (2 * cur[0] - last_ctrl[0], 2 * cur[1] - last_ctrl[1]) if last_ctrl else cur
            c2 = (ox + num(), oy + num())
            end = (ox + num(), oy + num())
            pts += _bezier(cur, c1, c2, end)
            last_ctrl, cur = c2, end
        elif c == "Q":
            q = (ox + num(), oy + num())
            end = (ox + num(), oy + num())
            pts += _quad(cur, q, end)
            last_ctrl, cur = q, end
        elif c == "T":
            q = (2 * cur[0] - last_ctrl[0], 2 * cur[1] - last_ctrl[1]) if last_ctrl else cur
            end = (ox + num(), oy + num())
            pts += _quad(cur, q, end)
            last_ctrl, cur = q, end
        elif c == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = bool(num()), bool(num())
            end = (ox + num(), oy + num())
            pts += _arc(cur, rx, ry, phi, large, sweep, end)
            cur = end
            last_ctrl = None
        else:
            i += 1
    flush(False)
    return subs


def _attr(el, name):
    v = el.get(name)
    if v is None:
        m = re.search(r"(?:^|;)\s*%s\s*:\s*([^;]+)" % re.escape(name), el.get("style", ""))
        v = m.group(1).strip() if m else None
    return v


def load(name: str):
    """(viewBox, shapes) of `assets/icons/<name>.svg`, in its own units."""
    if name in _PARSED:
        return _PARSED[name]
    root = ET.parse(os.path.join(FOLDER, name + ".svg")).getroot()
    vb = [float(v) for v in (root.get("viewBox") or "0 0 24 24").replace(",", " ").split()]
    shapes: list[dict] = []

    def walk(el, inherited):
        here = dict(inherited)
        for key in ("fill", "stroke", "stroke-width"):
            v = _attr(el, key)
            if v is not None:
                here[key] = v
        tag = el.tag.rsplit("}", 1)[-1]

        def f(k, d=0.0):
            return float(el.get(k, d))

        geo = None
        if tag == "path":
            geo = ("subs", parse_path(el.get("d", "")))
        elif tag == "circle":
            geo = ("ellipse", (f("cx"), f("cy"), f("r"), f("r")))
        elif tag == "ellipse":
            geo = ("ellipse", (f("cx"), f("cy"), f("rx"), f("ry")))
        elif tag == "rect":
            geo = ("rect", (f("x"), f("y"), f("width"), f("height"),
                            f("rx", el.get("ry", 0))))
        elif tag == "line":
            geo = ("subs", [([(f("x1"), f("y1")), (f("x2"), f("y2"))], False)])
        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", el.get("points", ""))]
            geo = ("subs", [(list(zip(nums[::2], nums[1::2])), tag == "polygon")])
        if geo is not None:
            shapes.append({
                "geo": geo,
                "fill": here.get("fill", "black"),
                "stroke": here.get("stroke", "none"),
                "width": float(here.get("stroke-width", 1)),
            })
        for child in el:
            walk(child, here)

    walk(root, {})
    _PARSED[name] = (vb, shapes)
    return _PARSED[name]


# ---------------------------------------------------------------- drawing


def image(name: str, size: int, color: str):
    """The icon as a PIL RGBA image, `size` pixels square, in `color`.
    None when Pillow or the file is missing."""
    key = (name, size, color)
    if key in _CACHE:
        return _CACHE[key]
    try:
        from PIL import Image, ImageDraw
        vb, shapes = load(name)
    except Exception:
        _CACHE[key] = None
        return None
    big = size * SS
    s = min(big / vb[2], big / vb[3])
    mask = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(mask)

    def P(pt):
        return ((pt[0] - vb[0]) * s, (pt[1] - vb[1]) * s)

    def painted(v):
        return v is not None and v != "none"

    for shp in shapes:
        kind, g = shp["geo"]
        sw = max(1.0, shp["width"] * s)
        fill, stroke = painted(shp["fill"]), painted(shp["stroke"])
        if kind == "ellipse":
            cx, cy, rx, ry = g
            (x0, y0), (x1, y1) = P((cx - rx, cy - ry)), P((cx + rx, cy + ry))
            if fill:
                d.ellipse([x0, y0, x1, y1], fill=255)
            if stroke:
                h = sw / 2
                d.ellipse([x0 - h, y0 - h, x1 + h, y1 + h], outline=255, width=int(round(sw)))
        elif kind == "rect":
            x, y, w, h, rx = g
            (x0, y0), (x1, y1) = P((x, y)), P((x + w, y + h))
            r = rx * s
            if fill:
                d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)
            if stroke:
                hw = sw / 2
                d.rounded_rectangle([x0 - hw, y0 - hw, x1 + hw, y1 + hw], radius=r + hw,
                                    outline=255, width=int(round(sw)))
        else:
            for pts, _closed in g:
                ps = [P(p) for p in pts]
                if fill and len(ps) > 2:
                    d.polygon(ps, fill=255)
                if stroke and len(ps) > 1:
                    d.line(ps, fill=255, width=int(round(sw)), joint="curve")
                    # Round caps and joins: a dot of the stroke's width at
                    # every vertex covers the notches a wide polyline leaves.
                    r = sw / 2
                    for x, y in ps:
                        d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    out = Image.new("RGBA", (size, size), color)
    out.putalpha(mask.resize((size, size), Image.BOX))
    if len(_CACHE) > 300:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def names() -> list[str]:
    try:
        return sorted(f[:-4] for f in os.listdir(FOLDER) if f.endswith(".svg"))
    except OSError:
        return []
