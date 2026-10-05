#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rasterize app/static/favicon.svg into the multi-size favicon.ico.

The SVG is the source of truth for the mark; this script re-states the
same geometry in Pillow because no SVG rasterizer is a dependency of the
app. Keep the two in step: edit the SVG, mirror the change in `MARK`,
re-run.

Pillow is needed only to regenerate the icon, not to run or test Opcode,
so it is deliberately absent from both requirements files:

    pip install Pillow && python3 scripts/make_favicon.py

Supersampling at ``SCALE`` and downsampling with LANCZOS is what gives the
16px entry smooth diagonals; drawing directly at 16px does not.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

#: The SVG's viewBox edge, so coordinates below are the SVG's own.
VIEWBOX = 32

#: Supersample factor for the working canvas.
SCALE = 32

#: Sizes embedded in the .ico, smallest first.
SIZES = (16, 32, 48, 64)

CANVAS_INSET = "#1c2128"  # --canvas-inset
ACCENT = "#539bf5"  # --accent
FG = "#adbac7"  # --fg

CORNER_RADIUS = 6

#: (points, colour, stroke width) per stroked path, mirroring the SVG.
MARK: tuple[tuple[tuple[tuple[float, float], ...], str, float], ...] = (
    (((8.5, 9.0), (15.0, 16.0), (8.5, 23.0)), ACCENT, 4.0),
    (((18.5, 23.0), (24.0, 23.0)), FG, 3.5),
)

REPO = Path(__file__).resolve().parent.parent
TARGET = REPO / "app" / "static" / "favicon.ico"


def _stroke(
    draw: ImageDraw.ImageDraw,
    points: tuple[tuple[float, float], ...],
    colour: str,
    width: float,
) -> None:
    """Draw a round-capped, round-joined polyline.

    Pillow has no stroke-linecap, so the caps and joins are drawn as
    circles at every vertex.

    Args:
        draw: Target drawing context.
        points: Vertices in SVG user units.
        colour: Stroke colour.
        width: Stroke width in SVG user units.
    """
    scaled = [(x * SCALE, y * SCALE) for x, y in points]
    thickness = width * SCALE
    draw.line(scaled, fill=colour, width=round(thickness), joint="curve")
    radius = thickness / 2
    for x, y in scaled:
        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius), fill=colour
        )


def render() -> Image.Image:
    """Render the mark on the supersampled canvas.

    Returns:
        The RGBA master image, ``VIEWBOX * SCALE`` square.
    """
    edge = VIEWBOX * SCALE
    image = Image.new("RGBA", (edge, edge), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (0, 0, edge - 1, edge - 1),
        radius=CORNER_RADIUS * SCALE,
        fill=CANVAS_INSET,
    )
    for points, colour, width in MARK:
        _stroke(draw, points, colour, width)
    return image


def main() -> None:
    """Write the multi-size .ico next to the SVG."""
    master = render()
    frames = [
        master.resize((size, size), Image.Resampling.LANCZOS) for size in SIZES
    ]
    frames[-1].save(
        TARGET, format="ICO", sizes=[(size, size) for size in SIZES]
    )
    print(f"wrote {TARGET.relative_to(REPO)} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
