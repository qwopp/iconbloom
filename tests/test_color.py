"""Contrast and readable shades."""

import colorsys

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from engine.color import BLACK, WHITE, contrast, readable
from engine.ops import RGB

PINK: RGB = (201, 125, 155)


def _rgb() -> st.SearchStrategy[RGB]:
    return st.tuples(st.integers(0, 255), st.integers(0, 255), st.integers(0, 255))


def test_contrast_bounds() -> None:
    assert contrast(BLACK, WHITE) == pytest.approx(21)
    assert contrast(PINK, PINK) == pytest.approx(1)
    assert contrast(PINK, WHITE) == contrast(WHITE, PINK)


@settings(max_examples=80, deadline=None)
@given(color=_rgb(), background=_rgb(), ratio=st.floats(1.0, 4.5))
def test_readable_reaches_the_ratio_and_keeps_readable_colors(
    color: RGB, background: RGB, ratio: float
) -> None:
    result = readable(color, background, ratio)
    # Black or white is as far as a shade can go; some backgrounds can't reach the ratio.
    assert contrast(result, background) >= ratio or result in (BLACK, WHITE)
    if contrast(color, background) >= ratio:
        assert result == color


def test_a_pastel_deepens_into_its_own_hue() -> None:
    pastel = (255, 158, 196)
    shade = readable(pastel, WHITE, 4.5)
    assert contrast(shade, WHITE) >= 4.5
    hue = colorsys.rgb_to_hls(*(c / 255 for c in pastel))[0]
    assert colorsys.rgb_to_hls(*(c / 255 for c in shade))[0] == pytest.approx(hue, abs=0.01)
