"""The landing-card SVGs are exactly what scripts/make_card_previews.py draws."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_card_previews as cards  # noqa: E402


class CardPreviews(unittest.TestCase):
    def test_committed_cards_are_the_generators_output(self):
        # Edit the generator and run it; never edit a card by hand.
        for name, text in cards.render().items():
            with self.subTest(card=name):
                committed = (cards.PREVIEWS / name).read_bytes()
                self.assertEqual(committed, text.encode("utf-8"), f"run scripts/make_card_previews.py ({name})")

    def test_the_wall_has_the_documented_geometry(self):
        rendered = cards.render()
        # 12 storeys, each in 3 layers, one skew animation per group.
        moving = rendered["super-element.svg"]
        self.assertEqual(moving.count('type="skewX"'), 36)
        self.assertAlmostEqual(cards.PANEL_W / cards.PANEL_H, 1.2)
        # Connectors: 2 vertical joints at levels 1 to 12, none at the base.
        self.assertEqual(rendered["super-element-still.svg"].count('rx="1.2"'), 2 * 12)


if __name__ == "__main__":
    unittest.main()
