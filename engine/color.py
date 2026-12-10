"""Readable color: WCAG contrast, and the shade of a color that reaches a contrast."""

import colorsys

from engine.ops import RGB

WHITE: RGB = (255, 255, 255)
BLACK: RGB = (0, 0, 0)
# A deepened pastel keeps at most this saturation (HLS), so it reads as calm, not neon.
_DEEPENED_SATURATION = 0.7


def contrast(a: RGB, b: RGB) -> float:
    """WCAG contrast ratio, from 1 (same) to 21 (black on white)."""
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def luminance(color: RGB) -> float:
    """WCAG relative luminance, 0 (black) to 1 (white)."""

    def channel(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def readable(color: RGB, background: RGB, ratio: float) -> RGB:
    """``color`` made darker or lighter (whichever stands out more from ``background``)
    only as far as ``ratio`` needs; readable colors stay. The hue stays, so a pastel
    deepens into a clear shade of itself instead of turning muddy as it would mixed with
    black, and calm rather than neon."""
    if contrast(color, background) >= ratio:
        return color
    hue, lightness, saturation = colorsys.rgb_to_hls(*(c / 255 for c in color))
    saturation = min(saturation, _DEEPENED_SATURATION)
    end = 0.0 if contrast(BLACK, background) >= contrast(WHITE, background) else 1.0
    for step in range(1, 101):
        r, g, b = colorsys.hls_to_rgb(hue, lightness + (end - lightness) * step / 100, saturation)
        candidate = (round(r * 255), round(g * 255), round(b * 255))
        if contrast(candidate, background) >= ratio:
            return candidate
    return BLACK if end == 0.0 else WHITE
