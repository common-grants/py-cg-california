from __future__ import annotations

import json
import unittest
from pathlib import Path

from cg_california.plugin import ca_grants

FIXTURE = Path(__file__).parents[1] / "fixtures" / "public-sanitized.json"


class CaliforniaPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_sdk_round_trip_is_exact(self):
        opportunity = ca_grants.schemas.Opportunity
        for row in self.rows:
            with self.subTest(portal_id=row["PortalID"]):
                forward = opportunity.to_common(row)
                self.assertEqual(forward.errors, [])
                reverse = opportunity.from_common(forward.result)
                self.assertEqual(reverse.errors, [])
                self.assertEqual(reverse.result.model_dump(by_alias=True, exclude_none=False), row)

    def test_custom_fields_are_declared(self):
        declared = set(ca_grants.schemas.Opportunity.custom_fields)
        self.assertEqual(declared, {"ca_portal_id", "ca_source_record", "agency", "ca_categories"})

    def test_package_root_exports_plugin_and_is_typed(self):
        import cg_california

        self.assertIs(cg_california.ca_grants, ca_grants)
        self.assertTrue((Path(cg_california.__file__).parent / "py.typed").is_file())


if __name__ == "__main__":
    unittest.main()
