"""``logic/signals.py`` against its recorded cases (``golden/README.md``)."""

import pytest
from _recorded_cases import case_id, check_case, load_golden
from stringer.logic import signals as S

TABLE = {
    "MOVES": S.MOVES,
    "COMMISSION_FIELDS": S.COMMISSION_FIELDS,
    "canMove": S.can_move,
    "canTriage": S.can_triage,
    "isoDate": S.iso_date,
    "today": S.today,
    "validateAdd": S.validate_add,
    "validateEdit": S.validate_edit,
    "validateTriage": S.validate_triage,
    "validateMove": S.validate_move,
    "validateCommission": S.validate_commission,
    "fold": S.fold,
    "overdue": S.overdue,
    "due": S.due,
    "marked": S.marked,
    "group": S.group,
    "against": S.against,
}
CASES = load_golden("signals")


def test_every_export_is_covered():
    assert {c["fn"] for c in CASES} == set(TABLE)


@pytest.mark.parametrize("case", CASES, ids=[case_id(i, c) for i, c in enumerate(CASES)])
def test_matches_the_javascript(case):
    check_case(case, TABLE)
