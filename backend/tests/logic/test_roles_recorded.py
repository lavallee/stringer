"""``logic/roles.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_cases import case_id, check_case, load_golden
from stringer.logic import roles as R

TABLE = {
    "FLIP_MIN": R.FLIP_MIN,
    "ROLES": R.ROLES,
    "STARTER_CONFIG": R.STARTER_CONFIG,
    "roleById": R.role_by_id,
    "parseVersion": R.parse_version,
    "versionAtLeast": R.version_at_least,
    "parseConfigShow": R.parse_config_show,
}
CASES = load_golden("roles")


def test_every_export_is_covered():
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_matches_the_javascript(case):
    check_case(case, TABLE)
