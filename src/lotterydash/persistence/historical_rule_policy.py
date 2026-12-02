"""Conservative historical rule selection.

Selection establishes rule eligibility only.
It does not establish result compatibility,
bind a revision, or publish a drawing.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class HistoricalRulePolicyError(ValueError):
    """Invalid or ambiguous historical rule evidence."""


class ResolutionKind(StrEnum):
    VERIFIED_RULE = "verified_rule"
    HISTORICAL_PROFILE = "historical_profile"


def positive_id(value, label):
    if (
        type(value) is not int
        or not 1 <= value <= 9223372036854775807
    ):
        raise HistoricalRulePolicyError(
            f"{label} must be a positive bigint"
        )


@dataclass(frozen=True, slots=True)
class HistoricalRuleEvidence:

    rule_version_id: int
    game_id: int

    effective_from: date
    effective_until: date | None

    verified_timestamp_present: bool
    core_rules_verified: bool
    official_rules_verified: bool
    validation_complete: bool
    historical_effective_date_verified: bool

    source_url: str | None

    def __post_init__(self):

        positive_id(
            self.rule_version_id,
            "rule_version_id",
        )

        positive_id(self.game_id, "game_id")

        if type(self.effective_from) is not date:
            raise HistoricalRulePolicyError(
                "Invalid effective start date"
            )

        if self.effective_until is not None:

            if (
                type(self.effective_until) is not date
                or self.effective_until
                   <= self.effective_from
            ):
                raise HistoricalRulePolicyError(
                    "Invalid effective end date"
                )

        for field in (
            "verified_timestamp_present",
            "core_rules_verified",
            "official_rules_verified",
            "validation_complete",
            "historical_effective_date_verified",
        ):

            if type(getattr(self, field)) is not bool:
                raise HistoricalRulePolicyError(
                    f"{field} must be boolean"
                )

        if (
            self.source_url is not None
            and (
                not isinstance(self.source_url, str)
                or not self.source_url.strip()
                or "\x00" in self.source_url
            )
        ):
            raise HistoricalRulePolicyError(
                "Invalid rule evidence reference"
            )

    def applies_on(self, drawing_date):

        if type(drawing_date) is not date:
            raise HistoricalRulePolicyError(
                "Expected a drawing date"
            )

        return (
            self.effective_from <= drawing_date
            and (
                self.effective_until is None
                or drawing_date < self.effective_until
            )
        )

    @property
    def historically_verified(self):

        return (
            self.verified_timestamp_present
            and self.core_rules_verified
            and self.official_rules_verified
            and self.validation_complete
            and self.historical_effective_date_verified
            and self.source_url is not None
        )


@dataclass(frozen=True, slots=True)
class HistoricalRuleSelection:

    kind: ResolutionKind
    rule_version_id: int | None

    def __post_init__(self):

        if not isinstance(self.kind, ResolutionKind):
            raise HistoricalRulePolicyError(
                "Invalid resolution kind"
            )

        if self.kind is ResolutionKind.VERIFIED_RULE:
            positive_id(
                self.rule_version_id,
                "rule_version_id",
            )

        elif self.rule_version_id is not None:
            raise HistoricalRulePolicyError(
                "Profile resolution cannot contain a rule ID"
            )


def select_historical_rule(
    *,
    game_id,
    drawing_date,
    candidates,
):

    """Choose a verified rule or request profile resolution.

    Never interpret rule eligibility as proof that a
    winning result satisfies the selected rule.

    Game activation is intentionally not considered:
    retired games can have valid historical drawings.
    """

    positive_id(game_id, "game_id")

    if type(drawing_date) is not date:
        raise HistoricalRulePolicyError(
            "Expected a drawing date"
        )

    applicable = []
    seen = set()

    for candidate in candidates:

        if not isinstance(
            candidate,
            HistoricalRuleEvidence,
        ):
            raise HistoricalRulePolicyError(
                "Invalid rule evidence"
            )

        if candidate.game_id != game_id:
            raise HistoricalRulePolicyError(
                "Rule belongs to another game"
            )

        if candidate.rule_version_id in seen:
            raise HistoricalRulePolicyError(
                "Duplicate rule evidence"
            )

        seen.add(candidate.rule_version_id)

        if candidate.applies_on(drawing_date):
            applicable.append(candidate)

    # Even if only one overlapping rule is verified,
    # overlapping applicable evidence is inconsistent.
    if len(applicable) > 1:
        raise HistoricalRulePolicyError(
            "Ambiguous applicable historical rules"
        )

    if applicable and applicable[0].historically_verified:

        return HistoricalRuleSelection(
            kind=ResolutionKind.VERIFIED_RULE,
            rule_version_id=applicable[0].rule_version_id,
        )

    return HistoricalRuleSelection(
        kind=ResolutionKind.HISTORICAL_PROFILE,
        rule_version_id=None,
    )
