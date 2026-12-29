# California CommonGrants plugin (Python)

Python adapter for public California Grants Portal records under
HHS/simpler-grants-protocol issue #1369.

The plugin targets Python 3.11+ and the current CommonGrants Python SDK 0.9.x.
It maps stable core fields and preserves the complete public source record in
`caSourceRecord`, so source → CommonGrants → source conversion is lossless,
including null/empty distinctions and fields added by the portal later.

## Development

```bash
python -m unittest discover -s tests -v
python -m compileall -q cg_california tests
```

With development dependencies installed:

```bash
pytest
ruff check .
pyright
```

## Install

Until the package is on PyPI, install it from GitHub:

```bash
pip install git+https://github.com/common-grants/py-cg-california.git
```

## Usage

Run from a clone to convert the first sample record:

```python
import json
from pathlib import Path

from cg_california import ca_grants

records = json.loads(Path("fixtures/public-sanitized.json").read_text(encoding="utf-8"))
result = ca_grants.schemas.Opportunity.to_common(records[0])
assert not result.errors
print(result.result.model_dump(by_alias=True, mode="json", exclude_unset=True))
```

## Mapping and gaps

- `PortalID` becomes a deterministic CommonGrants UUID and `caPortalId`.
- `Title`, `Description`/`Purpose`, `Status`, `GrantURL`, and `LastUpdated`
  populate CommonGrants core fields.
- `EstAvailFunds` maps to `funding.totalAmountAvailable` and `EstAmounts` to
  `funding.minAwardAmount` / `maxAwardAmount`. Only complete, unambiguous USD
  amounts are parsed (`$2 million`, `Between $50 and $75`, `Up to $500`);
  anything else (`Varies`) is left unparsed and kept in `caSourceRecord`.
- `OpenDate` / `ApplicationDeadline` map to `keyDates.postDate` / `closeDate`;
  `AwardPeriod` and `ExpAwardDate` map to `keyDates.otherDates`.
- `ApplicantType` (semicolon-delimited) maps to `acceptedApplicantTypes`:
  `Individual` and `Tribal Government` use standard values, everything else is
  `custom` with the original label preserved.
- `AgencyDept` and `Categories` populate typed custom fields.
- Every remaining California field is retained in `caSourceRecord`; none is
  silently dropped. Matching-funds, funding method/source, applicant notes,
  geography, contact string, and statistics do not yet have CommonGrants
  mappings in this package.
- `to_common` / `from_common` return failures as `TransformError` entries in
  `errors` rather than raising. On reverse conversion, a value is written back
  to its source column only if a consumer changed it; edits that California's
  format cannot encode (for example a non-USD amount) are returned as errors.
- California's search service is outside this package; typed `agency`,
  `categories`, and `applicantType` filters are declared for integrations that
  expose equivalent search parameters.

The fixture is a sanitized public-record sample inherited from the merged
TypeScript implementation. It contains no credentials or personal data.
