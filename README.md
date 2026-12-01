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

## Usage

```python
from cg_california.plugin import ca_grants

result = ca_grants.schemas.Opportunity.to_common(california_record)
assert not result.errors
print(result.result.model_dump(by_alias=True, mode="json"))
```

## Mapping and gaps

- `PortalID` becomes a deterministic CommonGrants UUID and `caPortalId`.
- `Title`, `Description`/`Purpose`, `Status`, `GrantURL`, and `LastUpdated`
  populate CommonGrants core fields.
- `AgencyDept` and `Categories` populate typed custom fields.
- Every remaining California field is retained in `caSourceRecord`; none is
  silently dropped. The source's free-form award period, expected award date,
  matching-funds notes, funding method, applicant notes, geography, contact
  string, and statistics do not have fully lossless CommonGrants core slots.
- California's search service is outside this package; typed `agency`,
  `categories`, and `applicantType` filters are declared for integrations that
  expose equivalent search parameters.

The fixture is a sanitized public-record sample inherited from the merged
TypeScript implementation. It contains no credentials or personal data.
