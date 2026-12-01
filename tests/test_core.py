from __future__ import annotations

import json
import unittest
from pathlib import Path

from cg_california.core import from_common_dict, portal_id_to_uuid, to_common_dict

FIXTURE = Path(__file__).parents[1] / "fixtures" / "public-sanitized.json"


class CaliforniaCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_all_public_records_round_trip_without_loss(self):
        self.assertGreaterEqual(len(self.rows), 8)
        for row in self.rows:
            with self.subTest(portal_id=row["PortalID"]):
                common = to_common_dict(row)
                self.assertEqual(from_common_dict(common), row)

    def test_ids_are_deterministic_and_distinct(self):
        ids = [portal_id_to_uuid(row["PortalID"]) for row in self.rows]
        self.assertEqual(ids, [portal_id_to_uuid(row["PortalID"]) for row in self.rows])
        self.assertEqual(len(ids), len(set(ids)))

    def test_common_core_fields_are_populated(self):
        for row in self.rows:
            common = to_common_dict(row)
            self.assertTrue(common["id"])
            self.assertTrue(common["title"])
            self.assertTrue(common["createdAt"].endswith("Z"))
            self.assertEqual(common["createdAt"], common["lastModifiedAt"])
            self.assertIn(common["status"]["value"], {"open", "closed", "forecasted", "custom"})
            self.assertEqual(
                common["customFields"]["caSourceRecord"]["value"], row
            )

    def test_missing_identity_or_timestamp_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "PortalID"):
            to_common_dict({"LastUpdated": "2026-01-01"})
        with self.assertRaisesRegex(ValueError, "LastUpdated"):
            to_common_dict({"PortalID": 1, "LastUpdated": "not-a-date"})

    def test_reverse_requires_lossless_source_record(self):
        with self.assertRaisesRegex(ValueError, "caSourceRecord"):
            from_common_dict({"customFields": {}})


if __name__ == "__main__":
    unittest.main()
