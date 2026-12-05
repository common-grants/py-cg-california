from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from common_grants_sdk.schemas.pydantic.models import ApplicantTypeOptions

from cg_california.core import parse_amount_range, parse_financial, to_common_dict
from cg_california.plugin import ca_grants

FIXTURE = Path(__file__).parents[1] / "fixtures" / "public-sanitized.json"
OPP = ca_grants.schemas.Opportunity


def money(amount: str) -> dict[str, str]:
    return {"amount": amount, "currency": "USD"}


class ParsingTests(unittest.TestCase):
    def test_financial_amounts(self):
        self.assertEqual(parse_financial("$500,000"), money("500000.00"))
        self.assertEqual(parse_financial("$2 million"), money("2000000.00"))
        self.assertEqual(parse_financial("500k"), money("500000.00"))
        self.assertIsNone(parse_financial("Varies"))
        self.assertIsNone(parse_financial("$1.000001 k"))

    def test_award_ranges(self):
        self.assertEqual(
            parse_amount_range("Between $50 and $75"), (money("50.00"), money("75.00"))
        )
        self.assertEqual(parse_amount_range("Up to $500"), (None, money("500.00")))
        self.assertEqual(parse_amount_range("At least $500"), (money("500.00"), None))
        self.assertEqual(parse_amount_range("$75 to $50"), (None, None))
        self.assertEqual(parse_amount_range("Dependent on submissions"), (None, None))


class MappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def row(self, **changes):
        return {**copy.deepcopy(self.rows[0]), **changes}

    def test_funding_dates_and_applicants_are_mapped(self):
        common = to_common_dict(
            self.row(
                EstAvailFunds="$1,000,000",
                EstAmounts="Between $50 and $75",
                OpenDate="2026-01-02 08:30:00",
                ApplicationDeadline="2026-03-04",
                AwardPeriod="Six months",
                ExpAwardDate="November 2026",
                ApplicantType="Individual; Tribal Government; Nonprofit",
            )
        )
        self.assertEqual(common["funding"]["totalAmountAvailable"], money("1000000.00"))
        self.assertEqual(common["funding"]["minAwardAmount"], money("50.00"))
        self.assertEqual(common["funding"]["maxAwardAmount"], money("75.00"))
        dates = common["keyDates"]
        self.assertEqual(dates["postDate"]["date"], "2026-01-02")
        self.assertEqual(dates["postDate"]["time"], "08:30:00")
        self.assertIsNone(dates["closeDate"]["time"])
        self.assertEqual(dates["otherDates"]["awardPeriod"]["details"], "Six months")
        self.assertEqual(
            [t["value"] for t in common["acceptedApplicantTypes"]],
            ["individual", "government_tribal", "custom"],
        )
        self.assertEqual(common["acceptedApplicantTypes"][2]["customValue"], "Nonprofit")

    def test_unparseable_funding_is_omitted(self):
        common = to_common_dict(self.row(EstAvailFunds="Varies", EstAmounts="TBD"))
        self.assertIsNone(common["funding"])

    def convert(self, **changes):
        row = self.row(**changes)
        forward = OPP.to_common(row)
        self.assertEqual(forward.errors, [])
        return row, forward.result

    def reverse(self, common):
        out = OPP.from_common(common)
        return out

    def test_edited_funding_dates_and_applicants_write_back(self):
        row, common = self.convert(
            EstAmounts="Between $50 and $75",
            OpenDate="2026-01-02 08:30:00",
            ApplicantType="Individual",
        )
        common.funding.min_award_amount.amount = "55.00"
        common.key_dates.post_date.date = common.key_dates.post_date.date.replace(day=3)
        common.accepted_applicant_types[0].value = ApplicantTypeOptions.government_tribal
        common.custom_fields.agency.value.name = "Department of Food and Agriculture"
        common.custom_fields.ca_categories.value = ["Agriculture", "Environment & Water"]
        common.last_modified_at = common.last_modified_at.replace(
            year=2026, month=4, day=5, hour=6, minute=7, second=8, microsecond=0
        )
        out = self.reverse(common)
        self.assertEqual(out.errors, [])
        result = out.result.model_dump(by_alias=True, exclude_none=False)
        self.assertEqual(result["EstAmounts"], "$55.00 to $75.00")
        self.assertEqual(result["OpenDate"], "2026-01-03 08:30:00")
        self.assertEqual(result["ApplicantType"], "Tribal Government")
        self.assertEqual(result["AgencyDept"], "Department of Food and Agriculture")
        self.assertEqual(result["Categories"], "Agriculture; Environment & Water")
        self.assertEqual(result["LastUpdated"], "2026-04-05T06:07:08")
        edited = {
            "EstAmounts",
            "OpenDate",
            "ApplicantType",
            "AgencyDept",
            "Categories",
            "LastUpdated",
        }
        for key in row:
            if key not in edited:
                self.assertEqual(result[key], row[key], key)

    def test_unrepresentable_edit_is_returned_as_error(self):
        _, common = self.convert(EstAmounts="Between $50 and $75")
        common.funding.min_award_amount.currency = "EUR"
        out = self.reverse(common)
        self.assertEqual(len(out.errors), 1)
        self.assertIn("lossless", str(out.errors[0]))

    def test_invalid_source_is_returned_as_error(self):
        out = OPP.to_common({**self.rows[0], "LastUpdated": "not-a-date"})
        self.assertEqual(len(out.errors), 1)
        missing = OPP.to_common({k: v for k, v in self.rows[0].items() if k != "PortalID"})
        self.assertEqual(len(missing.errors), 1)


if __name__ == "__main__":
    unittest.main()
