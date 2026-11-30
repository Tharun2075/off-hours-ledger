# Fixtures

Response bodies shaped exactly like the documented schemas of the API pages
listed in `docs/ENDPOINTS.md` (fields, nesting, error codes). They were written
from the published response models because no live key was available when the
tests were first written; once `scripts/record_fixtures.py` runs with a key,
real recorded bodies replace them (same file names).
