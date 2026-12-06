"""Tests for wordlist normalization, %EXT% expansion, and related-path expansion."""

from __future__ import annotations

from pathlib import Path
import unittest

from panel_scout.wordlist import (
    generate_related_paths,
    load_wordlist,
    normalize_wordlist_lines,
    parse_extensions,
)


class WordlistTests(unittest.TestCase):
    def test_parse_extensions_dedupes_and_strips_dots(self) -> None:
        self.assertEqual(
            parse_extensions(" .php, asp ,.php, , aspx "),
            ("php", "asp", "aspx"),
        )

    def test_normalize_wordlist_lines_expands_ext_and_dedupes(self) -> None:
        raw = [
            "",
            "# comment",
            "/admin/",
            "admin/",
            "administrator/login.%EXT%",
            "cpanel",
        ]
        result = normalize_wordlist_lines(raw, extensions=("php", "html"))
        self.assertEqual(
            result,
            [
                "admin/",
                "administrator/login.php",
                "administrator/login.html",
                "cpanel",
            ],
        )

    def test_bundled_link_txt_loads_cleanly(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        entries = load_wordlist(repo_root / "link.txt", extensions=("php", "asp"))
        self.assertGreater(len(entries), 1000)
        self.assertFalse(any("%EXT%" in item for item in entries))
        self.assertEqual(len(entries), len(set(entries)))

    def test_generate_related_paths_respects_seen_and_limit(self) -> None:
        seen = {"portal", "portal/login"}
        related = generate_related_paths(
            "portal/", seen=seen, extensions=("php", "asp"), max_items=4
        )
        self.assertEqual(len(related), 4)
        self.assertNotIn("portal/login", related)
        self.assertTrue(all(item.startswith("portal/") for item in related))

    def test_generate_related_paths_from_file_uses_parent_dir(self) -> None:
        related = generate_related_paths(
            "secret/index.html", seen={"secret/index.html"}, extensions=("php",), max_items=3
        )
        self.assertTrue(all(item.startswith("secret/") for item in related))


if __name__ == "__main__":
    unittest.main()
