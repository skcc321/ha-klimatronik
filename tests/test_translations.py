"""Translation files stay complete and in step with the entities."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "klimatronik"
LANGUAGES = ("en", "uk")


def _load(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def _leaf_keys(data: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, value in data.items():
        if isinstance(value, dict):
            keys |= _leaf_keys(value, f"{prefix}{key}.")
        else:
            keys.add(f"{prefix}{key}")
    return keys


def _translation_keys(module: str) -> set[str]:
    """Every literal assigned to translation_key / _attr_translation_key."""
    tree = ast.parse((ROOT / module).read_text(encoding="utf-8"))
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "translation_key":
            keys.add(node.value.value)
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and target.attr == "_attr_translation_key"
                ):
                    keys.add(node.value.value)
    return keys


class TranslationTests(unittest.TestCase):
    def test_languages_have_the_same_keys(self) -> None:
        english = _leaf_keys(_load("translations/en.json"))
        for language in LANGUAGES:
            with self.subTest(language=language):
                keys = _leaf_keys(_load(f"translations/{language}.json"))
                self.assertEqual(english, keys)

    def test_strings_json_matches_english(self) -> None:
        self.assertEqual(_load("strings.json"), _load("translations/en.json"))

    def test_every_entity_has_a_translated_name(self) -> None:
        platforms = {"sensor": "sensor.py", "fan": "fan.py", "select": "select.py"}
        for language in LANGUAGES:
            entities = _load(f"translations/{language}.json")["entity"]
            for platform, module in platforms.items():
                for key in _translation_keys(module):
                    with self.subTest(language=language, platform=platform, key=key):
                        self.assertTrue(entities[platform][key]["name"].strip())

    def test_no_hard_coded_entity_names(self) -> None:
        for module in ("sensor.py", "fan.py", "select.py"):
            source = (ROOT / module).read_text(encoding="utf-8")
            with self.subTest(module=module):
                self.assertNotIn("_attr_name =", source)
                self.assertNotIn("        name=", source)


if __name__ == "__main__":
    unittest.main()
