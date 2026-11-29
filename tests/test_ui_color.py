"""The Color button: every style drawn in shades of one color."""

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog

from tests.fakes import group
from tests.ui_harness import Harness


def test_a_color_redraws_every_style_and_is_applied(harness: Harness) -> None:
    picker = harness.window.picker
    before = [card.image.copy() for card in picker.cards]
    picker.color_button.preset_actions["#4F8FE0"].trigger()
    harness.wait_for_previews()
    assert picker.color_button.text() == "Blue"
    assert all(card.choice.color == "#4F8FE0" for card in picker.cards if not card.choice.as_is)
    assert any(a != b.image for a, b in zip(before, picker.cards, strict=True))

    picker.choose(picker.cards[1])
    harness.window.apply_chosen()
    harness.settle()
    choice = harness.service.choices.get(group(harness.service, "Arcade").key)
    assert choice is not None
    assert choice.color == "#4F8FE0"


def test_any_color_asks_for_one(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor("#123456"))
    harness.window.picker.color_button.choose_any()
    harness.wait_for_previews()
    assert harness.window.picker.color_button.color == "#123456"
    assert harness.window.picker.cards[0].choice.color == "#123456"


def test_a_cancelled_color_dialog_changes_nothing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QColorDialog, "getColor", lambda *args: QColor())
    harness.window.picker.color_button.choose_any()
    assert harness.window.picker.color_button.color is None


def test_theme_colors_and_another_icon_go_back_to_the_theme(harness: Harness) -> None:
    button = harness.window.picker.color_button
    button.preset_actions["#4CAF6A"].trigger()
    harness.wait_for_previews()
    button.theme_action.trigger()
    harness.wait_for_previews()
    assert button.color is None
    assert all(card.choice.color is None for card in harness.window.picker.cards)

    button.preset_actions["#4CAF6A"].trigger()
    harness.wait_for_previews()
    harness.select("Browser")
    assert button.color is None
    assert button.text() == "Color"
