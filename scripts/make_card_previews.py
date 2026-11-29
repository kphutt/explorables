#!/usr/bin/env python3
"""Draw the landing page's card previews: the source of truth for the four SVGs in
`pages/assets/previews/` (`super-element.svg`, `super-element-still.svg`,
`backup-power.svg`, `backup-power-still.svg`).

    python scripts/make_card_previews.py           # rewrite the four SVGs
    python scripts/make_card_previews.py --check   # fail if a committed SVG differs

Standard library only. Every number below is a drawing choice, not a measurement, and the
output is deterministic: `scripts/test_card_previews.py` runs this generator and fails if a
committed SVG is not exactly what it draws, so edit this file and regenerate; never edit the
SVGs by hand.

Both animated cards are built for low CPU use. They move only with `animateTransform` and
`calcMode="discrete"`, so the browser redraws a card when its pose changes, a few times a
second, instead of on every frame (see `pages/assets/README.md`).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

PREVIEWS = Path(__file__).resolve().parent.parent / "pages" / "assets" / "previews"

W, H = 640, 427  # every card is 640 x 427, the landing page's 3:2 card


# --------------------------------------------------------------------------------------
# super-element: a 12-storey, 3-bay wall of precast panels, swaying in its first mode
# --------------------------------------------------------------------------------------
#
# The wall follows the thesis's 12-storey panel wall (Chapter V, Fig. 5.1): three bays of
# panels, each 12 ft wide by 10 ft tall, so a panel is 1.2 wide to 1 tall. Connectors sit in
# the vertical joints between bays at floor levels 1 to 12 (the roof line is level 12) and
# none at the base, which is fixed. Horizontal joints are rigid, so stacked panels share an
# edge. One panel, on the seventh storey in the left bay, is highlighted with points along
# its edges: the super element.
#
# The sway is an illustrative first-mode bending shape, not a result from the thesis: the
# first flexural mode of a cantilever, fixed at the base, scaled so the roof moves by a
# fixed number of drawing units.

PAPER, INK, PANEL, NODE = "#F3F0E8", "#1E2A36", "#E3DED2", "#C4501C"
HIGHLIGHT = "#EBCDB9"       # the super element panel's fill
STOREYS, BAYS = 12, 3
PANEL_H = 28.5              # a panel's height in drawing units (10 ft)
PANEL_W = 1.2 * PANEL_H     # 12 ft wide, so 1.2 : 1
JOINT = 4                   # gap between bays, where the connectors sit
BASE_Y = 380                # the fixed base
SUPER = (6, 0)              # (storey, bay) of the super element: storey 7, left bay
CONN_W, CONN_H, NODE_R = 8, 3.5, 2.3
STILL_LEAN = 40             # still card: dashed outline's lean at the roof
SWAY = 12                   # animated card: roof displacement at each extreme
PERIOD = 5                  # seconds per full sway cycle
LEVELS = 16                 # animated card: pose steps in each half cycle

SE_TITLE_STILL = (
    "A tall wall of precast concrete panels, three panels wide and twelve storeys tall, on a fixed base, "
    "with a connector in each vertical joint at every floor above the base, roof included, shown in its "
    "first sway shape (illustrative). One panel is highlighted with points along its edges: the super element."
)
SE_TITLE_MOVING = (
    "A tall, narrow wall of precast concrete panels, three panels wide and twelve storeys tall, standing on a "
    "fixed base, with a connector in each vertical joint at every floor above the base, roof included. The "
    "wall sways gently in its first mode (illustrative), bending from the base, between two faint dashed "
    "outlines. One panel is highlighted with points along its edges: the super element."
)

_BETA_L = 1.8751040687  # first root of 1 + cos(x) * cosh(x) = 0: the cantilever's first mode
_SIGMA = (math.cosh(_BETA_L) + math.cos(_BETA_L)) / (math.sinh(_BETA_L) + math.sin(_BETA_L))


def mode_shape(xi: float) -> float:
    """First flexural mode of a cantilever fixed at xi=0, scaled to 1 at the top (xi=1)."""

    def raw(x: float) -> float:
        b = _BETA_L * x
        return math.cosh(b) - math.cos(b) - _SIGMA * (math.sinh(b) - math.sin(b))

    return raw(xi) / raw(1.0)


def num2(v: float) -> str:
    """A number to two decimals with no trailing zeros ("-0" becomes "0")."""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def num3(v: float) -> str:
    """A number to three decimals with no trailing zeros; near-zero values become "0"."""
    return ("%.3f" % v).rstrip("0").rstrip(".") if abs(v) > 5e-4 else "0"


# The wall's footprint: three bays side by side, centred on the card.
LEFT = (W - (BAYS * PANEL_W + (BAYS - 1) * JOINT)) / 2
RIGHT = LEFT + BAYS * PANEL_W + (BAYS - 1) * JOINT
TOP = BASE_Y - STOREYS * PANEL_H


def bay_x(c: int) -> float:
    return LEFT + c * (PANEL_W + JOINT)


def floor_y(k: int) -> float:
    """Height of floor level k: 0 is the base, 12 the roof."""
    return BASE_Y - k * PANEL_H


def leaning_outline(lean: float) -> str:
    """The wall's outline bent into the first mode, leaning `lean` units at the roof."""
    left, right = [], []
    steps = 48
    for i in range(steps + 1):
        xi = i / steps
        y = BASE_Y - xi * (BASE_Y - TOP)
        d = lean * mode_shape(xi)
        right.append((RIGHT + d, y))
        left.append((LEFT + d, y))
    path = "M" + " L".join(f"{num2(x)} {num2(y)}" for x, y in left)
    path += " L" + " L".join(f"{num2(x)} {num2(y)}" for x, y in reversed(right))
    return path + " Z"


def storey_parts(k: int, layer: int) -> str:
    """One storey's drawing, in its own coordinates (y = 0 at the storey's floor, up is negative).

    Layer 0 paints the panels (fill and outline), layer 1 repaints the outlines on top so a
    neighbour's fill never covers half of a shared edge, and layer 2 paints the connectors and
    the super element's edge points on top of everything.
    """
    h = PANEL_H
    if layer == 2:
        return _markers(k)
    out = []
    if layer == 0:
        for c in range(BAYS):
            fill = HIGHLIGHT if (k, c) == SUPER else PANEL
            out.append(f'<rect x="{num2(bay_x(c))}" y="{num2(-h)}" width="{num2(PANEL_W)}" height="{num2(h)}" fill="{fill}"/>')
    for c in range(BAYS):
        out.append(
            f'<rect x="{num2(bay_x(c))}" y="{num2(-h)}" width="{num2(PANEL_W)}" height="{num2(h)}" '
            f'fill="none" stroke="{INK}" stroke-width="2"/>'
        )
    return "".join(out)


def _markers(k: int) -> str:
    out = []
    h = PANEL_H
    # A connector in each vertical joint at this storey's floor level. The base (level 0) has
    # none; the top storey also carries level 12, the roof line.
    levels = ([0] if k > 0 else []) + ([-h] if k == STOREYS - 1 else [])
    for ly in levels:
        for c in range(BAYS - 1):
            jx = bay_x(c) + PANEL_W + JOINT / 2
            out.append(
                f'<rect x="{num2(jx - CONN_W / 2)}" y="{num2(ly - CONN_H / 2)}" width="{num2(CONN_W)}" '
                f'height="{num2(CONN_H)}" rx="1.2" fill="{NODE}"/>'
            )
    # The super element keeps only points on its edges: 3 x 2 divisions, so 4 points along the
    # top and bottom and 1 more on each side.
    if SUPER[0] == k:
        x = bay_x(SUPER[1])
        nx, ny = 3, 2
        pts = set()
        for i in range(nx + 1):
            pts.add((x + i * PANEL_W / nx, 0.0))
            pts.add((x + i * PANEL_W / nx, -h))
        for j in range(1, ny):
            pts.add((x, -j * h / ny))
            pts.add((x + PANEL_W, -j * h / ny))
        for px, py in sorted(pts):
            out.append(f'<circle cx="{num2(px)}" cy="{num2(py)}" r="{num2(NODE_R)}" fill="{NODE}"/>')
    return "".join(out)


def _backdrop(title: str) -> list[str]:
    """The svg element, its title, the faint graph-paper grid and the paper."""
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f"<title>{title}</title>",
        f'<defs><pattern id="g" patternUnits="userSpaceOnUse" width="24" height="24"><path d="M24 0H0V24" fill="none" stroke="{INK}" stroke-opacity="0.07"/></pattern></defs>',
        f'<rect width="{W}" height="{H}" fill="{PAPER}"/>',
        f'<rect width="{W}" height="{H}" fill="url(#g)"/>',
    ]


_DASH = (
    f'fill="{INK}" fill-opacity="0.035" stroke="{INK}" stroke-opacity="0.42" '
    'stroke-width="1.5" stroke-dasharray="7 5" stroke-linejoin="round"'
)
_GROUND = f'<rect x="80" y="{BASE_Y}" width="480" height="6" fill="{INK}"/>'


def super_element_still() -> str:
    """The wall at rest, leaning in its first mode; shown to visitors who prefer reduced motion."""
    lines = _backdrop(SE_TITLE_STILL)
    lines.append(f'<path d="{leaning_outline(STILL_LEAN)}" {_DASH}/>')
    for layer in (0, 1, 2):
        for k in range(STOREYS):
            lines.append(f'<g transform="translate(0 {num2(floor_y(k))})">{storey_parts(k, layer)}</g>')
    lines += [_GROUND, "</svg>"]
    return "\n".join(lines) + "\n"


def _ease(f: float) -> float:
    """Progress along the CSS-style ease-in-out curve (0.45, 0, 0.55, 1) at time fraction f.

    The curve's x(t) is inverted by bisection to find t, then y(t) is returned.
    """
    x1, y1, x2, y2 = 0.45, 0.0, 0.55, 1.0
    lo, hi = 0.0, 1.0
    t = 0.5
    for _ in range(60):
        t = (lo + hi) / 2
        x = 3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t**2 * x2 + t**3
        lo, hi = (t, hi) if x < f else (lo, t)
    return 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t**2 * y2 + t**3


def _pose(p: float) -> float:
    """The sway's signed position at cycle fraction p: +1 at the start, -1 at half time, +1 again."""
    if p <= 0.5:
        return 1 - 2 * _ease(p / 0.5)
    return -1 + 2 * _ease((p - 0.5) / 0.5)


def _step_times() -> tuple[list[float], list[float]]:
    """Key times and pose levels for the discrete sway.

    The smooth sway eases in and out. To keep that feel with few redraws, the pose moves in
    LEVELS equal steps per half cycle (`1 - 2j/LEVELS`), and each step fires at the moment the
    eased curve crosses halfway between two levels. Steps bunch up where the sway is fast and
    spread out near the extremes, and every step changes the pose by the same amount.
    """

    def when_pose_drops_to(target: float) -> float:
        lo, hi = 0.0, 0.5
        for _ in range(60):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if _pose(m) > target else (lo, m)
        return (lo + hi) / 2

    first_half = [when_pose_drops_to(1 - (2 * j - 1) / LEVELS) for j in range(1, LEVELS + 1)]
    times = [0.0] + first_half + [0.5 + t for t in first_half]
    levels = [1 - 2 * j / LEVELS for j in range(LEVELS + 1)] + [-1 + 2 * j / LEVELS for j in range(1, LEVELS + 1)]
    return times, levels


def super_element_moving() -> str:
    """The wall swaying between two faint dashed outlines, one discrete skew per storey.

    Each storey leans a little more than the one below, so the wall bends from its fixed base.
    A storey is a rectangle moved by a shear about a pivot below its floor: the shear tilts it
    to the slope of the mode shape across the storey, and the pivot's offset gives the shift
    the storey's floor needs. Storeys are grouped in three layers (panels, outlines, markers)
    so the paint order matches the still card.
    """
    times, levels = _step_times()
    key_times = ";".join("%.4f" % t for t in times)
    lines = _backdrop(SE_TITLE_MOVING)
    lines.append(f'<path d="{leaning_outline(SWAY)}" {_DASH}/>')
    lines.append(f'<path d="{leaning_outline(-SWAY)}" {_DASH}/>')
    for layer in (0, 1, 2):
        for k in range(STOREYS):
            y_floor = num2(floor_y(k))
            below, above = mode_shape(k / STOREYS), mode_shape((k + 1) / STOREYS)
            shift = SWAY * below  # how far this storey's floor moves at the extreme
            # The shear angle, in degrees, that puts the storey's top at the next floor's shift.
            angle = float(num2(math.degrees(math.atan(SWAY * (above - below) / PANEL_H))))
            dx = float(num2(-shift)) if shift else 0.0
            skew = (
                f'<animateTransform attributeName="transform" type="skewX" '
                f'values="{";".join(num3(angle * lv) for lv in levels)}" keyTimes="{key_times}" '
                f'dur="{PERIOD}s" repeatCount="indefinite" calcMode="discrete"/>'
            )
            body = storey_parts(k, layer)
            if dx == 0:  # the first storey sits on the fixed base: a plain shear about its floor
                lines.append(f'<g transform="translate(0 {y_floor})"><g>{skew}{body}</g></g>')
                continue
            # Pivot the shear below the floor so one skew gives both the lean and the shift.
            pivot = -dx / math.tan(math.radians(angle))
            lines.append(
                f'<g transform="translate(0 {num3(float(y_floor) + pivot)})"><g>{skew}'
                f'<g transform="translate(0 {num3(-pivot)})">{body}</g></g></g>'
            )
    lines += [_GROUND, "</svg>"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------
# backup-power: two houses in a winter storm outage, with a fuel gauge that runs down
# --------------------------------------------------------------------------------------
#
# The left house is lit by a gasoline generator. Its fuel gauge steps down over one 16-hour
# tank, the figure on the explainable's page, then refills. The right house ran its battery
# empty and is dark. The details are invented, like the rest of the page's household.

SEGMENTS = 8        # gauge segments: 2 hours of a 16-hour tank each
CYCLE = 8           # seconds per tank on the card
GX, GY, GW, GH, GAP = 180, 300, 12, 14, 3  # gauge origin and segment size
BP_TITLE = (
    "Two houses in a winter storm power outage: one stays lit on a gasoline generator "
    "that needs refilling about every 16 hours, and the other has run its battery empty and gone dark."
)
SNOW = [
    (37, 41), (92, 118), (151, 27), (203, 86), (268, 52), (331, 133), (389, 34), (447, 97), (509, 58),
    (583, 121), (612, 38), (24, 172), (71, 236), (139, 201), (247, 179), (296, 226), (358, 190), (418, 244),
    (476, 168), (541, 214), (601, 251), (118, 149), (561, 159), (431, 148), (173, 248), (318, 82), (488, 22),
]  # fixed positions, so the drawing is the same every time; every third flake is larger


def _snow() -> str:
    return "".join(
        f'<circle cx="{x}" cy="{y}" r="{1.6 if i % 3 else 2.4}"/>' for i, (x, y) in enumerate(SNOW)
    )


def _house(x: int, lit: bool) -> str:
    window = "#FFC94D" if lit else "#1C2A3C"
    glow = f'<circle cx="{x + 60}" cy="300" r="70" fill="#FFC94D" fill-opacity="0.2"/>' if lit else ""
    return (
        f'{glow}<path d="M{x} 300 L{x + 60} 248 L{x + 120} 300 Z" fill="#46566B"/>'
        f'<rect x="{x + 12}" y="298" width="96" height="64" fill="#5B6B80"/>'
        f'<rect x="{x + 24}" y="314" width="24" height="20" rx="2" fill="{window}"/>'
        f'<rect x="{x + 72}" y="314" width="24" height="20" rx="2" fill="{window}"/>'
        f'<rect x="{x + 50}" y="330" width="20" height="32" fill="#2E3A4A"/>'
    )


def _gauge(animated: bool) -> str:
    """Eight segments, dim underneath and lit on top; a clip window decides how many are lit."""
    pitch = GW + GAP
    segs = "".join(
        f'<rect x="{GX + i * pitch}" y="{GY}" width="{GW}" height="{GH}" rx="2"/>' for i in range(SEGMENTS)
    )
    if animated:
        # One discrete step per segment: the clip window slides left one segment at a time, so
        # the lit level drops every CYCLE / SEGMENTS seconds, then snaps back to full at the
        # loop. It is a transform animation, not an attribute one: Chromium redraws a discrete
        # transform only when it changes, but redraws a discrete `width` on every frame.
        shifts = ";".join(f"{-i * pitch} 0" for i in range(SEGMENTS))
        window = (
            f'<rect x="{GX}" y="{GY - 1}" width="{SEGMENTS * pitch}" height="{GH + 2}">'
            f'<animateTransform attributeName="transform" type="translate" values="{shifts}" '
            f'dur="{CYCLE}s" repeatCount="indefinite" calcMode="discrete"/></rect>'
        )
    else:
        window = f'<rect x="{GX}" y="{GY - 1}" width="{(SEGMENTS // 2) * pitch}" height="{GH + 2}"/>'
    return (
        f'<defs><clipPath id="lvl">{window}</clipPath></defs>'
        f'<g fill="#46566B">{segs}</g><g fill="#FFC94D" clip-path="url(#lvl)">{segs}</g>'
    )


def backup_power(animated: bool) -> str:
    """The two-house scene; `animated=False` is the still, with the gauge half full."""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        f"<title>{BP_TITLE}</title>",
        f'<rect width="{W}" height="{H}" fill="#2B3A4F"/>',
        f'<g fill="#DCE6F2" fill-opacity="0.55">{_snow()}</g>',
        '<g transform="translate(11 -68) scale(1.1)">',
        # Left: the generator house, lit.
        _house(40, True),
        '<rect x="-20" y="362" width="620" height="90" fill="#E8EEF5"/>',  # snow on the ground
        # A fuel pump glyph beside the gauge.
        '<g fill="#FFC94D"><rect x="160" y="299" width="9" height="16" rx="1.5"/><path d="M169 302 h3 v9 h2" fill="none" stroke="#FFC94D" stroke-width="1.6"/></g>',
        # The generator, with its hose.
        '<rect x="178" y="326" width="44" height="34" rx="5" fill="#D9711A"/>',
        '<rect x="186" y="334" width="28" height="6" rx="2" fill="#13202E" fill-opacity="0.35"/>',
        '<path d="M184 326 v-8 h32 v8" fill="none" stroke="#13202E" stroke-width="3"/>',
        '<circle cx="186" cy="362" r="5" fill="#13202E"/><circle cx="214" cy="362" r="5" fill="#13202E"/>',
        '<path d="M160 340 C168 340 170 344 178 344" fill="none" stroke="#13202E" stroke-width="2.5"/>',
        _gauge(animated),
        # Right: the battery house, dark, with an empty red battery outline.
        _house(360, False),
        '<rect x="500" y="322" width="34" height="40" rx="4" fill="none" stroke="#C0392B" stroke-width="3"/>',
        '<rect x="510" y="316" width="14" height="6" rx="1.5" fill="#C0392B"/>',
        '<rect x="505" y="354" width="24" height="4" rx="1" fill="#C0392B"/>',
        '<path d="M480 340 C488 340 492 344 500 344" fill="none" stroke="#13202E" stroke-width="2.5"/>',
        "</g>",
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def render() -> dict[str, str]:
    """Every card's SVG text, by file name."""
    return {
        "super-element.svg": super_element_moving(),
        "super-element-still.svg": super_element_still(),
        "backup-power.svg": backup_power(True),
        "backup-power-still.svg": backup_power(False),
    }


def main(argv: list[str]) -> int:
    check = "--check" in argv
    if set(argv) - {"--check"}:
        print(__doc__)
        return 2
    stale = []
    for name, text in render().items():
        path = PREVIEWS / name
        # Bytes, not text: the committed files are LF on every platform.
        data = text.encode("utf-8")
        if check:
            if not path.is_file() or path.read_bytes() != data:
                stale.append(name)
        else:
            path.write_bytes(data)
            print(f"wrote {path.relative_to(PREVIEWS.parent.parent.parent).as_posix()}")
    if stale:
        print("out of date, run scripts/make_card_previews.py: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
