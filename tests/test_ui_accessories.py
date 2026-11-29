"""The accessory row: one decoration worn on every style, instead of each style's own."""

from app.service import Status
from engine.recipes import CORNERS, NO_ACCESSORY, Accessory
from tests.fakes import group
from tests.ui_harness import Harness


def _pick(harness: Harness, accessory: str | None, corner: str | None = None) -> None:
    bar = harness.window.picker.accessories
    bar.chips[accessory].click()
    if corner is not None:
        bar.corner_buttons[corner].click()
    harness.wait_for_previews()


def test_an_accessory_goes_on_every_style_and_is_applied(harness: Harness) -> None:
    picker = harness.window.picker
    before = [card.image.copy() for card in picker.cards]
    _pick(harness, "heart", "bottom-left")
    assert all(c.choice.decorations == (Accessory("heart", "bottom-left"),) for c in picker.cards)
    assert any(a != b.image for a, b in zip(before, picker.cards, strict=True))

    picker.choose(picker.cards[2])
    harness.window.apply_chosen()
    harness.settle()
    service = harness.service
    choice = service.choices.get(group(service, "Arcade").key)
    assert choice is not None
    assert choice.accessory == "heart"
    assert choice.corner == "bottom-left"
    assert harness.status("Arcade") is Status.THEMED


def test_corners_show_only_for_a_drawing_that_sits_in_one(harness: Harness) -> None:
    bar = harness.window.picker.accessories
    corners = bar.corner_group
    assert not corners.isVisible()  # each style's own decoration
    _pick(harness, "star")
    assert corners.isVisible()
    _pick(harness, "face")
    assert not corners.isVisible()
    assert harness.window.picker.cards[0].choice.decorations == (Accessory("face", "top-right"),)
    _pick(harness, NO_ACCESSORY)
    assert not corners.isVisible()
    assert all(card.choice.decorations == () for card in harness.window.picker.cards)


def test_another_icon_starts_from_each_styles_own_again(harness: Harness) -> None:
    _pick(harness, "bow", "bottom-right")
    harness.select("Browser")
    bar = harness.window.picker.accessories
    assert bar.accessory is None
    assert bar.corner == "top-right"
    assert all(card.choice.accessory is None for card in harness.window.picker.cards)


def test_a_theme_switch_keeps_the_accessory(harness: Harness) -> None:
    _pick(harness, "moon", "top-left")
    window = harness.window
    window.theme_box.setCurrentIndex(window.theme_box.findData("mint_matcha"))
    harness.wait_for_previews()
    assert window.picker.accessories.chips["moon"].isChecked()
    assert all(
        c.choice.decorations == (Accessory("moon", "top-left"),) for c in window.picker.cards
    )


def test_there_is_a_button_for_every_corner(harness: Harness) -> None:
    assert set(harness.window.picker.accessories.corner_buttons) == set(CORNERS)


def test_the_picked_style_stays_picked_through_a_look_change(harness: Harness) -> None:
    picker = harness.window.picker
    picker.choose(picker.cards[5])
    picked = picker.cards[5].choice.recipe
    _pick(harness, "star", "top-left")
    chosen = picker.chosen
    assert chosen is not None
    assert chosen.choice.recipe == picked
    assert chosen.choice.accessory == "star"


def test_clicking_the_current_pick_redraws_nothing(harness: Harness) -> None:
    _pick(harness, "heart")
    bar = harness.window.picker.accessories
    redraws: list[None] = []
    bar.changed.connect(lambda: redraws.append(None))
    bar.chips["heart"].click()
    bar.corner_buttons[bar.corner].click()
    assert redraws == []
