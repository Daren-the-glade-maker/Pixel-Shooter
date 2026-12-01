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

    def test_picker_mounts_both_games_at_requested_virtual_paths(self):
        for name in ("Skyline-Arena", "Skyline-Strike"):
            with self.subTest(game=name):
                self.assertIn(f'data-game="{name}"', self.html)
                self.assertIn(f"/games/{name}/", self.html)
                self.assertTrue(self.manifest[name])
                self.assertIn(f"/games/${{name}}", self.html)
                self.assertIn("main.py", [Path(p).name for p in self.manifest[name]])

    def test_manifest_contains_only_existing_game_files(self):
        for game, paths in self.manifest.items():
            with self.subTest(game=game):
                self.assertGreater(len(paths), 1)
                self.assertEqual(len(paths), len(set(paths)))
                for rel in paths:
                    self.assertTrue((ROOT / rel).is_file(), rel)
                    self.assertTrue(rel.startswith(f"{game}/"), rel)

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
