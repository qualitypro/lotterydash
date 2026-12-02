from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, timezone

import pytest

from lotterydash.persistence.historical_models import (
    BonusState,
    BonusStatus,
    HistoricalDraw,
    HistoricalDrawKey,
    HistoricalDrawPage,
    HistoricalDrawQuery,
    HistoricalDrawRecord,
    HistoricalNumberPool,
    HistoricalResult,
    HistoricalRevision,
    NumberRole,
    PublicationStatus,
    VerificationStatus,
)

from lotterydash.persistence.historical_contracts import (
    HistoricalDrawReader,
    HistoricalResultsRepository,
)


KEY = HistoricalDrawKey(
    "US-FL", "pick3", date(2026, 11, 26), "evening"
)

MAIN = HistoricalNumberPool(
    "main", NumberRole.MAIN, (0, 0, 7)
)

BONUS = HistoricalNumberPool(
    "fireball", NumberRole.BONUS, (0,)
)

RESULT = HistoricalResult(
    KEY, (MAIN,), BonusState.UNKNOWN
)

NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)

DRAW = HistoricalDraw(
    1, 2, KEY, 1, "America/New_York"
)

REVISION = HistoricalRevision(
    revision_id=1,
    draw_id=1,
    game_id=2,
    revision_number=1,
    result=RESULT,
    result_checksum="a" * 64,
    verification_status=VerificationStatus.RECONCILED,
    bonus_status=BonusStatus.UNKNOWN,
    publication_status=PublicationStatus.DRAFT,
    created_at=NOW,
)

RECORD = HistoricalDrawRecord(DRAW, REVISION)


def test_leading_zero():
    assert MAIN.digit_text() == "007"


def test_duplicate_digits():
    assert MAIN.values == (0, 0, 7)


def test_order_preserved():
    assert replace(MAIN, values=(7, 0, 0)).digit_text() == "700"


def test_zero_bonus():
    result = HistoricalResult(
        KEY, (MAIN, BONUS), BonusState.PRESENT
    )
    assert result.pool("fireball").values == (0,)


def test_immutable_pool():
    with pytest.raises(FrozenInstanceError):
        MAIN.code = "changed"


@pytest.mark.parametrize("values", [
    (), (-1,), (32768,), (True,), (1.0,),
    ("7",), [0, 0, 7], None,
])
def test_invalid_values(values):
    with pytest.raises(ValueError):
        replace(MAIN, values=values)


@pytest.mark.parametrize("code", ["", " ", "\x00", None])
def test_invalid_pool_code(code):
    with pytest.raises(ValueError):
        replace(MAIN, code=code)


def test_invalid_role():
    with pytest.raises(ValueError):
        replace(MAIN, role="main")


def test_generic_number_pool():
    pool = HistoricalNumberPool(
        "main", NumberRole.MAIN, (1, 12, 23, 34, 69)
    )
    assert pool.values[-1] == 69
    with pytest.raises(ValueError):
        pool.digit_text()


def test_empty_result():
    with pytest.raises(ValueError):
        replace(RESULT, pools=())


def test_missing_main():
    with pytest.raises(ValueError):
        HistoricalResult(
            KEY, (BONUS,), BonusState.PRESENT
        )


def test_duplicate_pool():
    with pytest.raises(ValueError):
        replace(RESULT, pools=(MAIN, MAIN))


@pytest.mark.parametrize("state", [
    BonusState.UNKNOWN, BonusState.NOT_APPLICABLE,
])
def test_unexpected_bonus(state):
    with pytest.raises(ValueError):
        HistoricalResult(KEY, (MAIN, BONUS), state)


def test_missing_bonus():
    with pytest.raises(ValueError):
        replace(RESULT, bonus_state=BonusState.PRESENT)


def test_unknown_pool():
    with pytest.raises(KeyError):
        RESULT.pool("missing")


def test_canonical_document():
    assert RESULT.canonical_document() == {
        "jurisdiction": "US-FL",
        "game": "pick3",
        "draw_date": "2026-11-26",
        "draw_period": "evening",
        "bonus_state": "unknown",
        "pools": [{
            "code": "main",
            "role": "main",
            "values": [0, 0, 7],
        }],
    }


def test_canonical_pool_order():
    first = HistoricalResult(
        KEY, (MAIN, BONUS), BonusState.PRESENT
    )
    second = replace(first, pools=(BONUS, MAIN))
    assert first.canonical_document() == second.canonical_document()


def test_document_is_detached():
    document = RESULT.canonical_document()
    document["pools"][0]["values"][0] = 9
    assert MAIN.values == (0, 0, 7)


@pytest.mark.parametrize("field,value", [
    ("jurisdiction", ""),
    ("game", " "),
    ("draw_period", ""),
    ("draw_date", "2026-11-26"),
])
def test_invalid_draw_key(field, value):
    with pytest.raises(ValueError):
        replace(KEY, **{field: value})


@pytest.mark.parametrize("field,value", [
    ("draw_id", 0),
    ("game_id", -1),
    ("period_order", -1),
    ("period_order", 32768),
    ("period_order", True),
    ("drawn_at", datetime(2026, 1, 1)),
])
def test_invalid_draw(field, value):
    with pytest.raises(ValueError):
        replace(DRAW, **{field: value})


@pytest.mark.parametrize("status,state", [
    (BonusStatus.UNKNOWN, BonusState.UNKNOWN),
    (BonusStatus.NOT_APPLICABLE, BonusState.NOT_APPLICABLE),
    (BonusStatus.OFFICIAL, BonusState.PRESENT),
    (BonusStatus.RECONCILED, BonusState.PRESENT),
])
def test_bonus_status_mapping(status, state):
    assert status.canonical_state is state


@pytest.mark.parametrize("field,value", [
    ("revision_id", 0),
    ("draw_id", -1),
    ("game_id", True),
    ("revision_number", 0),
    ("result_checksum", "invalid"),
    ("result_checksum", "A" * 64),
    ("bonus_status", BonusStatus.OFFICIAL),
    ("draw_session_id", 1),
    ("historical_profile_id", 0),
    ("created_at", datetime(2026, 1, 1)),
    ("publication_status", PublicationStatus.PUBLISHED),
    ("published_at", NOW),
])
def test_invalid_revision(field, value):
    with pytest.raises(ValueError):
        replace(REVISION, **{field: value})


def test_conflicting_validation_basis():
    with pytest.raises(ValueError):
        replace(
            REVISION,
            historical_profile_id=1,
            rule_version_id=1,
        )


def test_published_profile_revision():
    revision = replace(
        REVISION,
        historical_profile_id=1,
        publication_status=PublicationStatus.PUBLISHED,
        published_at=NOW,
    )
    assert revision.historical_profile_id == 1


def test_published_rule_revision():
    revision = replace(
        REVISION,
        rule_version_id=1,
        draw_session_id=1,
        publication_status=PublicationStatus.PUBLISHED,
        published_at=NOW,
    )
    assert revision.rule_version_id == 1


def test_publication_requires_basis():
    with pytest.raises(ValueError):
        replace(
            REVISION,
            publication_status=PublicationStatus.PUBLISHED,
            published_at=NOW,
        )


def test_default_query_excludes_disputed():
    query = HistoricalDrawQuery(game_id=2)
    assert VerificationStatus.DISPUTED not in query.verification_statuses
    assert VerificationStatus.UNVERIFIED not in query.verification_statuses


def test_calendar_anniversary_query():
    query = HistoricalDrawQuery(
        game_id=2, month=11, day=26,
        draw_periods=("midday", "evening"),
    )
    assert query.month == 11
    assert query.day == 26


def test_leap_day_query():
    assert HistoricalDrawQuery(
        game_id=2, month=2, day=29
    ).day == 29


@pytest.mark.parametrize("kwargs", [
    {"month": 0},
    {"month": 13},
    {"day": 0},
    {"day": 32},
    {"month": 2, "day": 30},
    {"month": 4, "day": 31},
    {"limit": 0},
    {"limit": 1001},
    {"offset": -1},
    {"limit": True},
    {"draw_periods": ("",)},
    {"draw_periods": ("midday", "midday")},
    {"draw_periods": ["midday"]},
    {"verification_statuses": ()},
    {"verification_statuses": ("official",)},
    {
        "date_from": date(2026, 2, 1),
        "date_until": date(2026, 1, 1),
    },
])
def test_invalid_query(kwargs):
    with pytest.raises(ValueError):
        HistoricalDrawQuery(game_id=2, **kwargs)


def test_record_identity():
    with pytest.raises(ValueError):
        HistoricalDrawRecord(
            replace(DRAW, draw_id=2), REVISION
        )


def test_record_game_identity():
    with pytest.raises(ValueError):
        HistoricalDrawRecord(
            replace(DRAW, game_id=3), REVISION
        )


def test_page_has_more():
    page = HistoricalDrawPage((RECORD,), 2, 1, 0)
    assert page.has_more


def test_final_page():
    page = HistoricalDrawPage((RECORD,), 1, 100, 0)
    assert not page.has_more


def test_empty_page():
    page = HistoricalDrawPage((), 0, 100, 0)
    assert not page.has_more


def test_page_beyond_end():
    page = HistoricalDrawPage((), 5, 100, 10)
    assert not page.has_more


def test_invalid_page_total():
    with pytest.raises(ValueError):
        HistoricalDrawPage((RECORD,), 0, 100, 0)


def test_duplicate_page_records():
    with pytest.raises(ValueError):
        HistoricalDrawPage(
            (RECORD, RECORD), 2, 100, 0
        )


def test_repository_contract_structure():
    assert hasattr(HistoricalDrawReader, "find_draw")
    assert hasattr(
        HistoricalResultsRepository, "create_draft_revision"
    )
    assert hasattr(
        HistoricalResultsRepository, "publish_revision"
    )


def test_incomplete_repository_rejected():
    assert not isinstance(object(), HistoricalResultsRepository)
