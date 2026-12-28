#!/usr/bin/env python3
"""Sanity checks for the root browser emulator and its static game mounts."""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WebEmulatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.manifest = json.loads((ROOT / "games-manifest.json").read_text(encoding="utf-8"))

    def test_picker_keeps_empty_arena_disabled_and_strike_bootable(self):
        arena_card = self.html.split('class="game-card arena"', 1)[1].split("</button>", 1)[0]
        self.assertIn("disabled", arena_card)
        self.assertIn("Under reconstruction", arena_card)
        self.assertNotIn('data-game="Skyline-Arena"', arena_card)
        self.assertEqual(self.manifest["Skyline-Arena"], [])

        self.assertIn('data-game="Skyline-Strike"', self.html)
        self.assertIn("/games/Skyline-Strike/", self.html)
        self.assertIn("/games/${name}", self.html)
        self.assertIn("main.py", [Path(p).name for p in self.manifest["Skyline-Strike"]])

    def test_manifest_contains_only_existing_game_files(self):
        for filename in (
            "bg_forest_far.bmp", "bg_forest_mid.bmp", "bg_lava_far.bmp",
            "bg_lava_mid.bmp", "bg_ice_far.bmp", "bg_ice_mid.bmp",
        ):
            self.assertIn(f"Skyline-Strike/assets/{filename}", self.manifest["Skyline-Strike"])
        for game, paths in self.manifest.items():
            with self.subTest(game=game):
                self.assertEqual(len(paths), len(set(paths)))
                if game == "Skyline-Arena":
                    self.assertEqual(paths, [])
                    self.assertFalse((ROOT / game / "main.py").exists())
                    continue
                self.assertGreater(len(paths), 1)
                for rel in paths:
                    self.assertTrue((ROOT / rel).is_file(), rel)
                    self.assertTrue(rel.startswith(f"{game}/"), rel)

    def test_manifest_includes_all_strike_files(self):
        game = ROOT / "Skyline-Strike"
        disk = {p.relative_to(ROOT).as_posix() for p in game.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc")}
        self.assertEqual(set(self.manifest["Skyline-Strike"]), disk)

    def test_web_assets_resolve_relative_to_page_deployment_path(self):
        from urllib.parse import urljoin

        page_url = "https://example.test/Pixel-Shooter/"
        self.assertEqual(
            urljoin(page_url, "./games-manifest.json"),
            "https://example.test/Pixel-Shooter/games-manifest.json",
        )
        self.assertEqual(
            urljoin(page_url, "Skyline-Arena/main.py"),
            "https://example.test/Pixel-Shooter/Skyline-Arena/main.py",
        )
        self.assertIn("new URL('./games-manifest.json', import.meta.url)", self.html)
        self.assertIn("new URL(relativePath, import.meta.url)", self.html)
        self.assertNotIn("fetch('/games-manifest.json'", self.html)
        self.assertNotIn("const url = `/${rel", self.html)

    def test_browser_uses_local_pinned_emulator_files(self):
        html = self.html
        self.assertIn("./vendor/micropython.mjs", html)
        self.assertTrue((ROOT / "vendor/micropython.wasm").is_file())
        self.assertEqual(
            hashlib.sha256((ROOT / "vendor/micropython.mjs").read_bytes()).hexdigest(),
            "bb299547961046c929261e4dd294a7900ed2cb021a82a467f74e5eb906620f29",
        )
        self.assertEqual(
            hashlib.sha256((ROOT / "vendor/micropython.wasm").read_bytes()).hexdigest(),
            "e04d11dfa3171bead3ec6996db719c81e67a883a358a8ac3b62b8e4dbaa04648",
        )


if __name__ == "__main__":
    unittest.main()
