#!/usr/bin/env python3
"""Tests for the shared annotation store.

Run: cd ~/overnight/tools && python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import annot_store  # noqa: E402


def text_payload(**kw):
    base = {"kind": "text", "color": "yellow", "note": "check this",
            "exact": "the quoted sentence", "prefix": "before ",
            "suffix": " after", "heading": "Setup"}
    base.update(kw)
    return base


def ink_payload(**kw):
    base = {"kind": "ink", "color": "blue", "note": "",
            "block_key": "paragraph one starts like this",
            "points": [[0.1, 0.2, 0.5], [0.3, 0.4, 0.8]]}
    base.update(kw)
    return base


class StoreCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._saved = annot_store.ANN_DIR
        annot_store.ANN_DIR = self.tmp / "annos"
        self.doc = self.tmp / "doc.md"
        self.doc.write_text("# Doc\n\nsome text\n")

    def tearDown(self):
        annot_store.ANN_DIR = self._saved
        self._tmp.cleanup()

    def key(self, doc=None):
        return annot_store.key_for(doc or self.doc)


class KeyTest(StoreCase):
    def test_key_is_stable_and_hex(self):
        a = annot_store.key_for(self.doc)
        b = annot_store.key_for(str(self.doc))
        self.assertEqual(a, b)
        self.assertRegex(a, r"^[0-9a-f]{16}$")

    def test_two_docs_with_same_stem_get_different_keys(self):
        d1 = self.tmp / "one" / "README.md"
        d2 = self.tmp / "two" / "README.md"
        d1.parent.mkdir()
        d2.parent.mkdir()
        d1.write_text("a")
        d2.write_text("b")
        self.assertNotEqual(annot_store.key_for(d1), annot_store.key_for(d2))

    def test_empty_doc_rejected(self):
        with self.assertRaises(ValueError):
            annot_store.key_for("")


class AddTest(StoreCase):
    def test_add_text_roundtrip(self):
        rec = annot_store.add(self.key(), str(self.doc), text_payload())
        self.assertRegex(rec["id"], r"^[0-9a-f]{32}$")
        got = annot_store.load(self.key())
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["exact"], "the quoted sentence")
        self.assertEqual(got[0]["kind"], "text")
        self.assertEqual(got[0]["color"], "yellow")
        self.assertTrue(got[0]["doc_sha256"])

    def test_add_ink_normalises_points(self):
        rec = annot_store.add(self.key(), str(self.doc),
                              ink_payload(points=[[0.1, 0.2], [-3, 9, 4]]))
        self.assertEqual(rec["kind"], "ink")
        self.assertEqual(rec["points"][0], [0.1, 0.2, 0.5])
        self.assertEqual(rec["points"][1], [0.0, 1.0, 1.0])

    def test_ink_keeps_region_key(self):
        """A stroke in the gutter has no block_key but must keep its locator."""
        rec = annot_store.add(self.key(), str(self.doc), ink_payload(block_key="", region_key="Heading above"))
        self.assertEqual(rec["block_key"], "")
        self.assertEqual(rec["region_key"], "Heading above")
        again = annot_store.load(self.key())[0]
        self.assertEqual(again["region_key"], "Heading above")

    def test_ink_without_any_anchor_still_saves(self):
        """Marginalia is legitimate: no block, no region, still a valid stroke."""
        rec = annot_store.add(self.key(), str(self.doc), ink_payload(block_key="", region_key=""))
        self.assertEqual(rec["kind"], "ink")
        self.assertGreaterEqual(len(rec["points"]), 2)
        self.assertEqual(rec["space"], "page")

    def test_ink_needs_no_block_key(self):
        """Page-space strokes are the pen: they are not anchored to a block."""
        rec = annot_store.add(self.key(), str(self.doc), ink_payload(block_key=""))
        self.assertEqual(rec["kind"], "ink")
        self.assertEqual(rec["space"], "page")
        self.assertEqual(rec["block_key"], "")
        self.assertGreaterEqual(len(rec["points"]), 2)

    def test_ink_with_single_point_rejected(self):
        with self.assertRaises(ValueError):
            annot_store.add(self.key(), str(self.doc), ink_payload(points=[[0.1, 0.1]]))

    def test_text_without_exact_rejected(self):
        with self.assertRaises(ValueError):
            annot_store.add(self.key(), str(self.doc), text_payload(exact="  "))

    def test_unknown_kind_rejected(self):
        with self.assertRaises(ValueError):
            annot_store.add(self.key(), str(self.doc), {"kind": "blob"})

    def test_bad_colour_falls_back_to_yellow(self):
        rec = annot_store.add(self.key(), str(self.doc), text_payload(color="chartreuse"))
        self.assertEqual(rec["color"], "yellow")

    def test_two_adds_both_survive(self):
        annot_store.add(self.key(), str(self.doc), text_payload(note="first"))
        annot_store.add(self.key(), str(self.doc), ink_payload(note="second"))
        notes = sorted(r["note"] for r in annot_store.load(self.key()))
        self.assertEqual(notes, ["first", "second"])

    def test_no_tmp_file_left_behind(self):
        annot_store.add(self.key(), str(self.doc), text_payload())
        self.assertEqual(list((self.tmp / "annos").glob("*.tmp")), [])


class DeleteClearTest(StoreCase):
    def test_delete_removes_only_that_id(self):
        a = annot_store.add(self.key(), str(self.doc), text_payload(note="one"))
        annot_store.add(self.key(), str(self.doc), text_payload(note="two"))
        self.assertTrue(annot_store.delete(self.key(), a["id"]))
        self.assertEqual([r["note"] for r in annot_store.load(self.key())], ["two"])

    def test_delete_unknown_id_returns_false(self):
        annot_store.add(self.key(), str(self.doc), text_payload())
        self.assertFalse(annot_store.delete(self.key(), "nope"))

    def test_clear_empties_file(self):
        annot_store.add(self.key(), str(self.doc), text_payload())
        self.assertTrue(annot_store.clear(self.key()))
        self.assertEqual(annot_store.load(self.key()), [])

    def test_corrupt_line_is_skipped(self):
        annot_store.add(self.key(), str(self.doc), text_payload())
        p = annot_store.jsonl_path(self.key())
        with p.open("a", encoding="utf-8") as fh:
            fh.write("{not json\n")
        self.assertEqual(len(annot_store.load(self.key())), 1)


class StalenessTest(StoreCase):
    def test_stale_when_source_changes(self):
        rec = annot_store.add(self.key(), str(self.doc), text_payload())
        self.assertFalse(annot_store.is_stale(rec))
        self.doc.write_text("# Doc\n\nrewritten\n")
        self.assertTrue(annot_store.is_stale(rec))

    def test_missing_source_is_not_stale(self):
        rec = annot_store.add(self.key(), str(self.doc), text_payload())
        self.doc.unlink()
        self.assertFalse(annot_store.is_stale(rec))


class ExportTest(StoreCase):
    def test_as_markdown_lists_both_kinds(self):
        annot_store.add(self.key(), str(self.doc), text_payload(note="note one"))
        annot_store.add(self.key(), str(self.doc), ink_payload())
        md = annot_store.as_markdown(str(self.doc))
        self.assertIn("## Annotations — doc.md", md)
        self.assertIn("the quoted sentence", md)
        self.assertIn("ink/blue", md)
        self.assertIn("note one", md)

    def test_as_markdown_empty_when_no_marks(self):
        self.assertEqual(annot_store.as_markdown(str(self.doc)), "")

    def test_export_appends_to_journal(self):
        annot_store.add(self.key(), str(self.doc), text_payload())
        out = annot_store.export_markdown(str(self.doc), self.tmp / "journal", dt.date(2026, 11, 14))
        self.assertEqual(out, self.tmp / "journal" / "2026-11-14.md")
        self.assertIn("the quoted sentence", out.read_text())

    def test_export_twice_keeps_both(self):
        annot_store.add(self.key(), str(self.doc), text_payload(note="pass one"))
        annot_store.export_markdown(str(self.doc), self.tmp / "journal", dt.date(2026, 11, 14))
        annot_store.add(self.key(), str(self.doc), text_payload(note="pass two"))
        out = annot_store.export_markdown(str(self.doc), self.tmp / "journal", dt.date(2026, 11, 14))
        body = out.read_text()
        self.assertIn("pass one", body)
        self.assertIn("pass two", body)

    def test_export_with_no_marks_writes_nothing(self):
        out = annot_store.export_markdown(str(self.doc), self.tmp / "journal", dt.date(2026, 11, 14))
        self.assertFalse(out.exists())


class LoadAllTest(StoreCase):
    def test_load_all_groups_by_key(self):
        d2 = self.tmp / "other.md"
        d2.write_text("x")
        annot_store.add(self.key(), str(self.doc), text_payload())
        annot_store.add(annot_store.key_for(d2), str(d2), text_payload(exact="second doc"))
        data = annot_store.load_all()
        self.assertEqual(len(data), 2)
        self.assertEqual(sum(len(v) for v in data.values()), 2)

    def test_load_all_skips_empty_files(self):
        annot_store._ensure_dir()
        (annot_store.ANN_DIR / "deadbeefdeadbeef.jsonl").write_text("")
        self.assertEqual(annot_store.load_all(), {})


if __name__ == "__main__":
    unittest.main()
