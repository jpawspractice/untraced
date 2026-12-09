import tempfile
import unittest
from pathlib import Path

from untraced.reqparse import (
    ReqParseError, parse_requirement_file, parse_requirements)

VALID = """# Project requirements

## SG-F-01
```qtc-req
id: SG-F-01
level: software
title: Server accepts a reading and replies with an ack
status: approved
verifies_via: T-01, T-02
```
The server shall accept a sensor reading and reply with an ack.

## SG-T-01
```qtc-req
id: SG-T-01
level: software
title: Round trip within the deadline
status: approved
asil: B
parent: SG-F-01
verifies_via:
- T-05
```
The client shall complete a round trip within 50 ms.
"""


class ReqParseTests(unittest.TestCase):
    def _write(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        path = root / "reqs.md"
        path.write_text(text, encoding="utf-8")
        return root, path

    def test_valid_file(self):
        root, path = self._write(VALID)
        reqs = parse_requirement_file(path, root)
        self.assertEqual([r.id for r in reqs], ["SG-F-01", "SG-T-01"])
        self.assertEqual(reqs[0].verifies_via, ["T-01", "T-02"])
        self.assertEqual(reqs[1].verifies_via, ["T-05"])  # list form
        self.assertEqual(reqs[1].asil, "B")
        self.assertEqual(reqs[1].parent, "SG-F-01")
        self.assertTrue(reqs[0].content_hash)

    def test_content_hash_stable_and_sensitive(self):
        root, path = self._write(VALID)
        first = parse_requirement_file(path, root)[0].content_hash
        again = parse_requirement_file(path, root)[0].content_hash
        self.assertEqual(first, again)
        path.write_text(VALID.replace("reply with an ack.",
                                       "reply with an ack!"),
                        encoding="utf-8")
        # Title is in the header, so hash changes via a body change too:
        path.write_text(VALID.replace("shall accept a sensor reading",
                                      "shall accept any sensor reading"),
                        encoding="utf-8")
        changed = parse_requirement_file(path, root)[0].content_hash
        self.assertNotEqual(first, changed)

    def test_unknown_key_is_hard_error_with_line(self):
        root, path = self._write(VALID.replace("status: approved",
                                               "bogus: 1\nstatus: approved", 1))
        with self.assertRaises(ReqParseError) as ctx:
            parse_requirement_file(path, root)
        self.assertIn("bogus", str(ctx.exception))
        self.assertGreater(ctx.exception.line, 1)

    def test_bad_enum_is_hard_error(self):
        root, path = self._write(VALID.replace("level: software",
                                               "level: cosmic", 1))
        with self.assertRaises(ReqParseError):
            parse_requirement_file(path, root)

    def test_indented_line_is_hard_error(self):
        root, path = self._write(VALID.replace("status: approved",
                                               "  status: approved", 1))
        with self.assertRaises(ReqParseError):
            parse_requirement_file(path, root)

    def test_id_mismatch_is_hard_error(self):
        root, path = self._write(VALID.replace("id: SG-T-01", "id: SG-T-99"))
        with self.assertRaises(ReqParseError):
            parse_requirement_file(path, root)

    def test_missing_fence_is_hard_error(self):
        root, path = self._write("## SG-F-01\n\nNo fence here.\n")
        with self.assertRaises(ReqParseError):
            parse_requirement_file(path, root)

    def test_duplicate_ids_become_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req_dir = root / "requirements"
            req_dir.mkdir()
            (req_dir / "a.md").write_text(VALID, encoding="utf-8")
            (req_dir / "b.md").write_text(VALID, encoding="utf-8")
            reqs, findings = parse_requirements(req_dir, root)
            self.assertEqual(len(reqs), 2)  # first definitions kept
            dups = [f for f in findings if f.code == "DUPLICATE_ID"]
            self.assertEqual(len(dups), 2)
            self.assertTrue(all(f.severity == "ERROR" for f in dups))


if __name__ == "__main__":
    unittest.main()
