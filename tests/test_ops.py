import colorsys
import itertools
from collections.abc import Callable

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from PIL import Image, ImageDraw

from engine import ops
from tests.conftest import load_sample

PINK = (255, 158, 196)
CREAM = (255, 247, 240)
INK = (168, 67, 111)
LAVENDER = (201, 182, 255)
PEACH = (255, 194, 166)
DECORATION = Image.new("RGBA", (40, 30), (*INK, 255))


@st.composite
def icons(draw: st.DrawFn) -> Image.Image:
    """Random icons: a few shapes of random color, alpha and placement."""
    size = draw(st.integers(8, 96))
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas = ImageDraw.Draw(img)
    for _ in range(draw(st.integers(1, 4))):
        x0, y0 = draw(st.integers(0, size - 2)), draw(st.integers(0, size - 2))
        x1, y1 = draw(st.integers(x0 + 1, size - 1)), draw(st.integers(y0 + 1, size - 1))
        color = tuple(draw(st.integers(0, 255)) for _ in range(3))
        alpha = draw(st.integers(40, 255))
        shape = canvas.ellipse if draw(st.booleans()) else canvas.rectangle
        shape((x0, y0, x1, y1), fill=(*color, alpha))
    prepared, _ = ops.prepare(img)
    return prepared


def _rgb() -> st.SearchStrategy[tuple[int, int, int]]:
    return st.tuples(st.integers(0, 255), st.integers(0, 255), st.integers(0, 255))


PATTERNS = ops.PATTERNS

OPS: dict[str, Callable[[Image.Image, st.DataObject], Image.Image]] = {
    "tint": lambda img, d: ops.tint(
        img,
        stops=d.draw(st.lists(_rgb(), min_size=2, max_size=4)),
        strength=d.draw(st.floats(0, 1)),
    ),
    "soft_tint": lambda img, d: ops.soft_tint(
        img, color=d.draw(_rgb()), amount=d.draw(st.floats(0, 1))
    ),
    "recolor": lambda img, d: ops.recolor(
        img,
        stops=d.draw(st.lists(_rgb(), min_size=2, max_size=4)),
        strength=d.draw(st.floats(0, 1)),
    ),
    "mono": lambda img, d: ops.mono(img, color=d.draw(_rgb()), knockout=d.draw(st.booleans())),
    "duotone": lambda img, d: ops.duotone(
        img, body=d.draw(st.none() | _rgb()), detail=d.draw(st.none() | _rgb())
    ),
    "gradient_fill": lambda img, d: ops.gradient_fill(
        img, stops=[d.draw(_rgb()), d.draw(_rgb())], angle=d.draw(st.floats(-360, 360))
    ),
    "tile": lambda img, d: ops.tile(
        img,
        fill=d.draw(st.lists(_rgb(), min_size=1, max_size=2)),
        shape=d.draw(st.sampled_from(["squircle", "circle", "rounded"])),
        scale=d.draw(st.floats(0.3, 1.0)),
        shadow=d.draw(st.booleans()),
        outline=d.draw(st.none() | _rgb()),
        pattern=d.draw(st.none() | st.sampled_from(PATTERNS)),
        pattern_color=d.draw(_rgb()),
    ),
    "sticker_outline": lambda img, d: ops.sticker_outline(
        img, thickness=d.draw(st.floats(1, 24)), shadow=d.draw(st.booleans())
    ),
    "glow": lambda img, d: ops.glow(
        img, color=d.draw(_rgb()), radius=d.draw(st.floats(1, 24)), strength=d.draw(st.floats(0, 1))
    ),
    "overlay_face": lambda img, d: ops.overlay_face(
        img,
        face=DECORATION,
        scale=d.draw(st.floats(0.1, 0.9)),
        offset_x=d.draw(st.floats(-0.5, 0.5)),
        offset_y=d.draw(st.floats(-0.5, 0.5)),
    ),
    "badge": lambda img, d: ops.badge(
        img,
        asset=DECORATION,
        corner=d.draw(st.sampled_from(["top-left", "top-right", "bottom-left", "bottom-right"])),
        scale=d.draw(st.floats(0.1, 0.6)),
        rotation=d.draw(st.floats(-180, 180)),
    ),
    "remove_background": lambda img, _d: ops.remove_background(img),
}


def _px(img: Image.Image, xy: tuple[int, int]) -> tuple[int, ...]:
    value = img.getpixel(xy)
    assert isinstance(value, tuple)
    return value


def _alpha(img: Image.Image) -> np.ndarray[tuple[int, int], np.dtype[np.uint8]]:
    return np.asarray(img.getchannel("A"))


@pytest.mark.parametrize("op_name", sorted(OPS))
@settings(max_examples=25, deadline=None)
@given(icon=icons(), data=st.data())
def test_op_properties(op_name: str, icon: Image.Image, data: st.DataObject) -> None:
    out = OPS[op_name](icon, data)
    alpha = _alpha(out)
    assert out.size == icon.size
    assert out.mode == "RGBA"
    assert alpha.max() > 0, "output must never be fully transparent"
    pad = ops.PAD
    border = np.concatenate(
        [alpha[:pad].ravel(), alpha[-pad:].ravel(), alpha[:, :pad].ravel(), alpha[:, -pad:].ravel()]
    )
    assert not border.any(), "ops must leave the padding ring transparent"


def test_prepare_centers_and_fills_canvas() -> None:
    small = Image.new("RGBA", (10, 20), (*PINK, 255))
    canvas, upscaled = ops.prepare(small)
    assert canvas.size == (ops.CANVAS, ops.CANVAS)
    assert upscaled
    left, top, right, bottom = canvas.getbbox() or (0, 0, 0, 0)
    assert bottom - top == round(ops.CANVAS * ops.CONTENT_FILL)
    assert abs((left + right) - ops.CANVAS) <= 1
    assert abs((top + bottom) - ops.CANVAS) <= 1


def test_prepare_takes_a_fill() -> None:
    canvas, _ = ops.prepare(Image.new("RGBA", (40, 20), (*PINK, 255)), fill=0.5)
    left, _, right, _ = canvas.getbbox() or (0, 0, 0, 0)
    assert right - left == round(ops.CANVAS * 0.5)


def test_fit_output_sizes_any_result_alike() -> None:
    framed = Image.new("RGBA", (256, 256), (*PINK, 255))
    small = ops.prepare(Image.new("RGBA", (10, 10), (*PINK, 255)), fill=0.4)[0]
    for img in (framed, small):
        left, top, right, bottom = ops.fit_output(img, ops.OUTPUT_FILL).getbbox() or (0, 0, 0, 0)
        assert right - left == bottom - top == round(ops.CANVAS * ops.OUTPUT_FILL)


def test_prepare_remembers_how_much_of_its_frame_the_original_filled() -> None:
    full, _ = ops.prepare(Image.new("RGBA", (64, 64), (*PINK, 255)))
    assert ops.target_fill(full) == ops.MAX_FILL
    padded = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    padded.paste((*PINK, 255), (20, 20, 80, 80))
    icon, _ = ops.prepare(padded)
    assert icon.info[ops.SOURCE_FILL] == pytest.approx(0.6)
    assert ops.target_fill(icon) == ops.OUTPUT_FILL


def test_fit_output_never_clips_a_soft_edge() -> None:
    glow = ops.glow(ops.prepare(Image.new("RGBA", (64, 64), (*PINK, 255)))[0], color=PINK)
    out = ops.fit_output(glow, ops.MAX_FILL)
    alpha = np.asarray(out.getchannel("A"))
    assert not alpha[: ops.PAD].any()
    assert not alpha[-ops.PAD :].any()
    assert alpha[ops.PAD : ops.PAD + 3].any() or alpha[:, ops.PAD : ops.PAD + 3].any()


def test_16_bit_grayscale_keeps_its_shading() -> None:
    ramp = np.tile(np.linspace(0, 65535, 64, dtype=np.uint16), (64, 1))
    sixteen = Image.fromarray(ramp)
    assert sixteen.mode.startswith("I;16")
    icon, _ = ops.prepare(sixteen)
    gray = np.asarray(icon.convert("L"))
    row = gray[ops.CANVAS // 2][gray[ops.CANVAS // 2] > 0]
    assert row.max() - row.min() > 150


def test_an_image_that_vanishes_at_icon_size_is_refused() -> None:
    faint = Image.new("RGBA", (4000, 4000), (0, 0, 0, 0))
    faint.putpixel((2000, 2000), (0, 0, 0, 255))
    faint.putpixel((10, 10), (0, 0, 0, 255))
    with pytest.raises(ValueError, match="too thin or faint"):
        ops.prepare(faint)


def test_prepare_large_icon_is_not_flagged_upscaled() -> None:
    _, upscaled = ops.prepare(Image.new("RGBA", (256, 256), (*PINK, 255)))
    assert not upscaled


def test_prepare_rejects_invisible_icon() -> None:
    with pytest.raises(ValueError, match="no visible pixels"):
        ops.prepare(Image.new("RGBA", (32, 32), (255, 0, 0, 0)))


def test_tint_maps_flat_glyph_to_darkest_stop() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (20, 20, 20, 255)))
    out = ops.tint(icon, stops=[INK, PINK, CREAM])
    assert _px(out, (128, 128)) == (*INK, 255)


def test_tint_spreads_light_and_dark_over_stops() -> None:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 255))
    ImageDraw.Draw(img).rectangle((32, 0, 63, 63), fill=(255, 255, 255, 255))
    icon, _ = ops.prepare(img)
    out = ops.tint(icon, stops=[INK, CREAM])
    assert _px(out, (60, 128)) == (*INK, 255)
    assert _px(out, (196, 128)) == (*CREAM, 255)


def test_tint_needs_two_stops() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (8, 8), (*PINK, 255)))
    with pytest.raises(ValueError, match="at least two"):
        ops.tint(icon, stops=[PINK])


def test_tint_strength_zero_keeps_original() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (8, 8), (10, 200, 30, 255)))
    assert ops.tint(icon, stops=[INK, CREAM], strength=0).getpixel((128, 128)) == (10, 200, 30, 255)


def _hue_of(pixel: tuple[int, ...]) -> float:
    return colorsys.rgb_to_hsv(*(c / 255 for c in pixel[:3]))[0] * 360


def test_recolor_keeps_separate_color_blocks_apart() -> None:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i, color in enumerate([(230, 40, 40), (40, 180, 60), (50, 90, 230), (250, 200, 20)]):
        draw.rectangle((i * 16, 0, i * 16 + 15, 63), fill=(*color, 255))
    icon, _ = ops.prepare(img)
    out = ops.recolor(icon, stops=[PINK, LAVENDER, PEACH])
    shades = [_px(out, (x, 128)) for x in (45, 95, 160, 210)]
    # Four distinct inputs stay four distinguishable outputs.
    assert len({tuple(round(c / 24) for c in shade[:3]) for shade in shades}) == 4


def test_recolor_keeps_a_gradient_smooth() -> None:
    gradient = ops.linear_gradient((64, 64), (255, 140, 0), (150, 40, 220), 0).convert("RGBA")
    icon, _ = ops.prepare(gradient)
    out = ops.recolor(icon, stops=[PINK, LAVENDER, PEACH])
    row = [_px(out, (x, 128)) for x in range(40, 216)]
    steps = [max(abs(a - b) for a, b in zip(p, q, strict=True)) for p, q in itertools.pairwise(row)]
    assert max(steps) <= 12


def test_recolor_leaves_the_grays_of_a_colorful_icon_neutral() -> None:
    img = Image.new("RGBA", (32, 32), (230, 40, 40, 255))
    ImageDraw.Draw(img).rectangle((16, 0, 31, 31), fill=(90, 90, 90, 255))
    icon, _ = ops.prepare(img)
    r, g, b, _ = _px(ops.recolor(icon, stops=[PINK, LAVENDER]), (180, 128))
    assert max(r, g, b) - min(r, g, b) <= 2


def test_recolor_paints_a_colorless_icon_and_keeps_it_readable() -> None:
    img = Image.new("RGBA", (32, 32), (255, 255, 255, 255))
    ImageDraw.Draw(img).rectangle((10, 10, 21, 21), fill=(0, 0, 0, 255))
    icon, _ = ops.prepare(img)
    out = ops.recolor(icon, stops=[PINK, LAVENDER, PEACH])
    light, dark = _px(out, (40, 40)), _px(out, (128, 128))
    for shade in (light, dark):
        assert max(shade[:3]) - min(shade[:3]) > 20  # took the stops' color
    # Pastel stops are all light; the dark part is taken deeper so the shape stays readable.
    assert max(light[:3]) - max(dark[:3]) >= 0.45 * 255


def test_recolor_needs_two_stops() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (8, 8), (*PINK, 255)))
    with pytest.raises(ValueError, match="at least two"):
        ops.recolor(icon, stops=[PINK])


def test_mono_knocks_out_contrasting_detail() -> None:
    img = Image.new("RGBA", (64, 64), (30, 30, 30, 255))
    ImageDraw.Draw(img).rectangle((24, 24, 40, 40), fill=(255, 255, 255, 255))
    icon, _ = ops.prepare(img)
    knocked = ops.mono(icon, color=PINK)
    solid = ops.mono(icon, color=PINK, knockout=False)
    assert _px(knocked, (128, 128))[3] < 40
    assert _px(knocked, (40, 128))[3] == 255
    assert _px(solid, (128, 128)) == (*PINK, 255)


def test_mono_keeps_flat_glyph_whole() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (30, 30, 30, 255)))
    assert ops.mono(icon, color=PINK).getpixel((128, 128)) == (*PINK, 255)


WHITE = (255, 255, 255)
YELLOW = (255, 204, 40)


def _two_tone(body: tuple[int, int, int], detail: tuple[int, int, int]) -> Image.Image:
    """A body color with a thin bar of detail across the middle, like a cat's whiskers."""
    img = Image.new("RGBA", (64, 64), (*body, 255))
    ImageDraw.Draw(img).rectangle((8, 30, 56, 34), fill=(*detail, 255))
    return ops.prepare(img)[0]


@pytest.mark.parametrize(
    ("icon", "kwargs", "body", "detail"),
    [
        ((WHITE, PINK), {}, PINK, WHITE),
        ((WHITE, PINK), {"body": LAVENDER, "detail": INK}, LAVENDER, INK),
        # Close in brightness, so mono sees one tone; duotone goes by color.
        ((WHITE, YELLOW), {}, YELLOW, WHITE),
    ],
)
def test_duotone_paints_body_and_detail(
    icon: tuple[ops.RGB, ops.RGB], kwargs: dict[str, ops.RGB], body: ops.RGB, detail: ops.RGB
) -> None:
    """Colors left out swap: the body takes the detail's color and the detail the body's."""
    out = ops.duotone(_two_tone(*icon), **kwargs)
    assert _px(out, (128, 60)) == (*body, 255)
    assert _px(out, (128, 128)) == (*detail, 255)


def test_duotone_on_a_flat_glyph() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (30, 30, 30, 255)))
    assert _px(ops.duotone(icon, body=PINK), (128, 128)) == (*PINK, 255)
    assert _px(ops.duotone(icon), (128, 128)) == (30, 30, 30, 255)


def test_gradient_fill_runs_between_stops() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (0, 0, 0, 255)))
    out = ops.gradient_fill(icon, stops=[PINK, INK], angle=90)
    assert _px(out, (128, 40))[0] > _px(out, (128, 215))[0]


def test_gradient_fill_needs_two_stops() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (8, 8), (*PINK, 255)))
    with pytest.raises(ValueError, match="exactly two"):
        ops.gradient_fill(icon, stops=[PINK, INK, CREAM])


def test_tile_puts_fill_behind_shrunken_icon() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (0, 0, 0, 255)))
    out = ops.tile(icon, fill=[CREAM], shadow=False)
    assert _px(out, (30, 128)) == (*CREAM, 255)
    assert _px(out, (128, 128)) == (0, 0, 0, 255)


@pytest.mark.parametrize("pattern", PATTERNS)
def test_tile_pattern_paints_only_the_tile(pattern: ops.Pattern) -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (0, 0, 0, 255)))
    plain = ops.tile(icon, fill=[PINK], shadow=False)
    patterned = ops.tile(icon, fill=[PINK], shadow=False, pattern=pattern, pattern_color=CREAM)
    changed = np.any(np.asarray(plain) != np.asarray(patterned), axis=2)
    assert changed.any()
    # The pattern stays inside the tile: its shape and the icon on top are untouched.
    assert np.array_equal(_alpha(plain), _alpha(patterned))
    assert _px(patterned, (128, 128)) == (0, 0, 0, 255)
    # On the flat fill, pattern pixels blend the fill and the pattern color, nothing else.
    flat = (np.asarray(plain) == (*PINK, 255)).all(axis=2)
    blended = np.asarray(patterned.convert("RGB"))[flat].astype(int)
    assert np.all(blended >= np.minimum(PINK, CREAM) - 1)
    assert np.all(blended <= np.maximum(PINK, CREAM) + 1)


@pytest.mark.parametrize("pattern", PATTERNS)
def test_pattern_masks_repeat_and_scale(pattern: ops.Pattern) -> None:
    small = np.asarray(ops.pattern_mask((128, 128), pattern), dtype=float)
    large = np.asarray(ops.pattern_mask((256, 256), pattern), dtype=float)
    assert 0.03 < small.mean() / 255 < 0.6
    # Same design at any size: coverage barely changes.
    assert abs(small.mean() - large.mean()) < 12


def test_pattern_mask_is_a_fresh_copy() -> None:
    mask = ops.pattern_mask((64, 64), "dots")
    mask.paste(0, (0, 0, 64, 64))
    assert ops.pattern_mask((64, 64), "dots").getbbox() is not None


def test_tile_rejects_three_fill_colors() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (8, 8), (*PINK, 255)))
    with pytest.raises(ValueError, match="one or two"):
        ops.tile(icon, fill=[PINK, INK, CREAM])


def test_sticker_outline_grows_border_around_icon() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (0, 0, 0, 255)))
    before = icon.getbbox()
    out = ops.sticker_outline(icon, thickness=10, shadow=False)
    after = out.getbbox()
    assert before is not None
    assert after is not None
    assert after[0] <= before[0] - 8
    assert _px(out, (before[0] - 4, 128)) == (255, 255, 255, 255)


def test_overlay_face_on_invisible_canvas_is_noop() -> None:
    empty = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    assert ops.overlay_face(empty, face=DECORATION).getbbox() is None


def test_badge_lands_in_requested_corner() -> None:
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (*CREAM, 255)))
    out = ops.badge(icon, asset=DECORATION, corner="bottom-left", scale=0.3)
    assert _px(out, (12, 240)) == (*INK, 255)
    assert _px(out, (243, 12))[3] == 0


def test_mix_endpoints() -> None:
    assert ops.mix(PINK, INK, 0) == PINK
    assert ops.mix(PINK, INK, 1) == INK


@pytest.mark.parametrize("shape", ["squircle", "circle", "rounded"])
def test_shape_mask_is_filled_in_the_middle_and_empty_at_corners(shape: ops.Shape) -> None:
    mask = ops.shape_mask((64, 64), (4, 4, 60, 60), shape)
    assert mask.getpixel((32, 32)) == 255
    assert mask.getpixel((5, 5)) == 0


def _plated() -> Image.Image:
    icon, _ = ops.prepare(load_sample("plate_glyph"))
    return icon


def test_plate_is_cut_away_and_logo_kept() -> None:
    icon = _plated()
    assert ops.has_plate(icon)
    out = ops.remove_background(icon)
    rgba = np.asarray(out, dtype=np.int16)
    visible = rgba[..., 3] > 200
    plate = np.array((255, 170, 200))
    # Nothing plate-colored is left, not even a fringe at the logo's edge.
    assert not (np.abs(rgba[..., :3] - plate).sum(axis=-1)[visible] < 40).any()
    # The logo (white disc, yellow bolt) survives, enlarged to fill the canvas.
    assert (rgba[visible][:, :3] > 240).all(axis=-1).any()
    assert ((rgba[..., 0] > 220) & (rgba[..., 2] < 90) & visible).any()
    bbox = ops.prepare(out)[0].getbbox()
    assert bbox == out.getbbox()


@pytest.mark.parametrize("name", ["multicolor", "simple_glyph", "thin_line", "gradient_app"])
def test_icons_without_a_plate_are_left_alone(name: str) -> None:
    icon, _ = ops.prepare(load_sample(name))
    assert not ops.has_plate(icon)
    assert ops.remove_background(icon).tobytes() == icon.tobytes()


def test_solid_glyph_is_not_mistaken_for_a_plate() -> None:
    """A one-color shape's edge is uniform too; cutting it would leave nothing."""
    icon, _ = ops.prepare(Image.new("RGBA", (64, 64), (*INK, 255)))
    assert not ops.has_plate(icon)


def test_transparent_image_has_no_plate() -> None:
    assert not ops.has_plate(Image.new("RGBA", (256, 256)))


def _glyph(color: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGBA", (ops.CANVAS, ops.CANVAS), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((70, 70, 186, 186), fill=(*color, 255))
    return img


def _rim_pixels(icon: tuple[int, int, int], fill: tuple[int, int, int]) -> np.ndarray:
    """The colors the rim added: what differs from the same tile drawn without one."""

    def drawn(rim: bool) -> np.ndarray:
        return np.asarray(ops.tile(_glyph(icon), fill=[fill], shadow=False, rim=rim), np.int16)

    out = drawn(rim=True)
    changed = np.abs(out - drawn(rim=False)).sum(axis=-1) > 30
    return out[changed][:, :3]


@pytest.mark.parametrize(
    ("icon", "fill"),
    [((255, 255, 255), (255, 158, 196)), ((30, 30, 30), (255, 247, 240))],
    ids=["white on pastel pink", "black on cream"],
)
def test_an_icon_that_stands_out_gets_no_rim(
    icon: tuple[int, int, int], fill: tuple[int, int, int]
) -> None:
    assert _rim_pixels(icon, fill).size == 0


def test_a_dark_icon_on_a_dark_tile_gets_a_white_rim() -> None:
    rim = _rim_pixels((40, 40, 40), (43, 43, 50))
    assert rim.size
    assert (np.median(rim, axis=0) > 240).all()


def test_a_light_icon_on_a_light_tile_gets_a_darker_rim() -> None:
    fill = (240, 240, 244)
    rim = _rim_pixels((250, 250, 250), fill)
    assert rim.size
    assert np.median(rim, axis=0).sum() < sum(fill) - 150
