"""Read-only ticket purchase cost estimates.

No database, printing, persistence or Qt dependencies.

Pick 3 pricing follows the installed game-rule definitions.
Unverified option combinations fail closed.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import permutations

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
WAGERS = (Decimal("0.50"), Decimal("1.00"))

PLAY_TYPES = frozenset({
    "straight",
    "box",
    "straight_box",
    "combo",
    "front_pair",
    "back_pair",
})

DRAW_COUNTS = {
    "midday": 1,
    "evening": 1,
    "both": 2,
}


@dataclass(frozen=True)
class PanelSelection:
    letter: str
    active: bool = False
    mode: str = "manual"
    digits: str = ""
    play_type: str = "straight"
    amount: str = "1.00"
    draw: str = "evening"
    fireball: bool = False


@dataclass(frozen=True)
class TicketOptions:
    days: int = 1
    fireball: bool = False
    quick_picks: str = "none"


@dataclass(frozen=True)
class CostLine:
    label: str
    minimum: Decimal | None
    maximum: Decimal | None
    note: str = ""
    provisional: bool = False
    invalid: bool = False

    @property
    def available(self):
        return (
            self.minimum is not None
            and self.maximum is not None
            and not self.invalid
        )

    @property
    def exact(self):
        return (
            self.available
            and self.minimum == self.maximum
            and not self.provisional
        )


@dataclass(frozen=True)
class TicketCost:
    game: str
    lines: tuple[CostLine, ...]

    @property
    def available(self):
        return all(line.available for line in self.lines)

    @property
    def minimum(self):
        if not self.available:
            return None
        return sum(
            (line.minimum for line in self.lines),
            ZERO,
        ).quantize(CENT)

    @property
    def maximum(self):
        if not self.available:
            return None
        return sum(
            (line.maximum for line in self.lines),
            ZERO,
        ).quantize(CENT)

    @property
    def exact(self):
        return (
            self.available
            and all(line.exact for line in self.lines)
        )

    @property
    def total(self):
        return self.minimum if self.exact else None

    @property
    def display(self):
        if not self.available:
            return "Pricing unavailable"

        low = self.minimum
        high = self.maximum

        if low != high:
            return f"Est. ${low:.2f} - ${high:.2f}"

        if not self.exact:
            return f"Est. ${low:.2f}"

        return f"${low:.2f}"

    @property
    def notes(self):
        return tuple(
            f"{line.label}: {line.note}"
            for line in self.lines
            if line.note
        )


def unavailable(label, note, *, invalid=False):
    return CostLine(
        label,
        None,
        None,
        note,
        invalid=invalid,
    )


def unique_permutations(digits):
    if (
        not isinstance(digits, str)
        or len(digits) != 3
        or not digits.isascii()
        or not digits.isdigit()
    ):
        raise ValueError(
            "Expected three ASCII digits"
        )

    return len(set(permutations(digits)))


def price_panel(panel, options):
    label = f"Panel {panel.letter}"

    if not panel.active:
        return CostLine(label, ZERO, ZERO, "Unused")

    if panel.mode == "void":
        return CostLine(label, ZERO, ZERO, "VOID")

    if panel.mode not in ("manual", "qp"):
        return unavailable(
            label, "Unknown selection mode", invalid=True
        )

    if panel.play_type not in PLAY_TYPES:
        return unavailable(
            label, "Unsupported play type"
        )

    if panel.draw not in DRAW_COUNTS:
        return unavailable(
            label, "Unsupported draw selection"
        )

    try:
        amount = Decimal(str(panel.amount))
    except (InvalidOperation, ValueError):
        return unavailable(
            label, "Invalid wager", invalid=True
        )

    if not amount.is_finite() or amount not in WAGERS:
        return unavailable(
            label, "Unsupported wager", invalid=True
        )

    if (
        panel.play_type == "straight_box"
        and amount != Decimal("1.00")
    ):
        return unavailable(
            label,
            "Straight/Box requires a $1.00 wager",
            invalid=True,
        )

    multiplier = (
        DRAW_COUNTS[panel.draw] * options.days
    )

    # FIREBALL is applied once, even if legacy panel
    # data and the global selection are both enabled.
    if options.fireball or panel.fireball:
        multiplier *= 2

    low = high = amount
    provisional = False
    note = ""

    if panel.mode == "qp":
        if panel.digits:
            return unavailable(
                label,
                "Quick Pick contains hidden manual digits",
                invalid=True,
            )

        if panel.play_type == "combo":
            return unavailable(
                label,
                "Quick Pick Combo pricing requires "
                "terminal-selected digits",
            )

        if panel.play_type in ("box", "straight_box"):
            provisional = True
            note = "Quick Pick number eligibility pending"

    else:
        digits = panel.digits

        if (
            not isinstance(digits, str)
            or len(digits) > 3
            or any(d not in "0123456789" for d in digits)
        ):
            return unavailable(
                label, "Invalid digits", invalid=True
            )

        complete = len(digits) == 3

        if not complete:
            provisional = True
            note = "Incomplete manual selection"

        if panel.play_type == "combo":
            if not complete:
                return unavailable(
                    label,
                    "Complete Combo digits to determine cost",
                )

            count = unique_permutations(digits)

            if count == 1:
                return unavailable(
                    label,
                    "Identical-digit Combo eligibility "
                    "requires verification",
                )

            low = high = amount * count
            note = f"{count} distinct combinations"

        elif panel.play_type in ("box", "straight_box"):
            if complete and len(set(digits)) == 1:
                return unavailable(
                    label,
                    "Box requires distinct digit arrangements",
                    invalid=True,
                )

    return CostLine(
        label,
        (low * multiplier).quantize(CENT),
        (high * multiplier).quantize(CENT),
        note,
        provisional=provisional,
    )


def price_ticket(game, panels=(), options=None):
    """Calculate from immutable selections, without side effects."""

    if game != "pick3":
        return TicketCost(
            game,
            (unavailable(
                "Game", "Pricing not implemented"
            ),),
        )

    if options is None:
        options = TicketOptions()

    if (
        type(options.days) is not int
        or not 1 <= options.days <= 14
    ):
        return TicketCost(
            game,
            (unavailable(
                "Advance play",
                "Invalid number of days",
                invalid=True,
            ),),
        )

    panels = tuple(panels)
    letters = tuple(panel.letter for panel in panels)

    if (
        len(set(letters)) != len(letters)
        or any(letter not in "ABCDE" or len(letter) != 1
               for letter in letters)
    ):
        return TicketCost(
            game,
            (unavailable(
                "Panels",
                "Invalid panel inventory",
                invalid=True,
            ),),
        )

    lines = [
        price_panel(panel, options)
        for panel in panels
    ]

    active = {
        panel.letter
        for panel in panels
        if panel.active
    }

    if active:
        last = max(active)
        required = {
            letter for letter in "ABCDE"
            if letter <= last
        }

        if active != required:
            lines.append(unavailable(
                "Panels",
                "Nonconsecutive active panels",
                invalid=True,
            ))

    qp = str(options.quick_picks)

    if qp in ("5", "10"):
        if (
            options.days != 1
            or options.fireball
            or any(
                p.active
                and p.mode != "void"
                and p.fireball
                for p in panels
            )
        ):
            lines.append(unavailable(
                "Quick Picks",
                "Bundle interaction with FIREBALL "
                "or advance play requires verification",
            ))
        else:
            value = Decimal(qp).quantize(CENT)

            lines.append(CostLine(
                "Quick Picks",
                value,
                value,
                "Next-drawing bundle",
            ))

    elif qp != "none":
        lines.append(unavailable(
            "Quick Picks", "Unknown bundle amount"
        ))

    return TicketCost(game, tuple(lines))
