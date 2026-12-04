"""Descriptive Fireball statistics shared by Florida Pick games."""
from collections import Counter
from datetime import date
from math import fsum, isfinite

def replacement_outcomes(digits, fireball):
    """Distinct ordered outcomes obtained by replacing exactly one position."""
    if not isinstance(digits, str) or len(digits) not in (2, 3, 4, 5) or any(d not in "0123456789" for d in digits):
        raise ValueError("Expected a Pick 2–5 digit string")
    if type(fireball) is not int or not 0 <= fireball <= 9:
        raise ValueError("Invalid Fireball digit")
    return tuple(sorted({digits[:i] + str(fireball) + digits[i+1:] for i in range(len(digits))}))

def calendar_distance(day, target):
    a = date(2000, day.month, day.day)
    b = date(2000, target.month, target.day)
    distance = abs((a-b).days)
    return min(distance, 366-distance)

def summarize(rows, cutoff, half_life=10.0, target=None, proximity_half_life=7.0):
    if not isfinite(proximity_half_life) or proximity_half_life <= 0:
        raise ValueError("Invalid calendar half-life")
    if not isfinite(half_life) or half_life <= 0:
        raise ValueError("Half-life must be positive and finite")
    counts = Counter()
    weights = {i: [] for i in range(10)}
    seen = set()
    for day, session, digit in rows:
        if day > cutoff or session not in ("midday", "evening") or type(digit) is not int or not 0 <= digit <= 9:
            raise ValueError("Invalid Fireball observation")
        if (day, session) in seen:
            raise ValueError("Duplicate Fireball session")
        seen.add((day, session))
        counts[digit] += 1
        weights[digit].append(2 ** (-(cutoff-day).days / 365.2425 / half_life) * (2 ** (-calendar_distance(day, target)/proximity_half_life) if target else 1.0))
    totals = {i: fsum(weights[i]) for i in range(10)}
    total = fsum(totals.values())
    return tuple((i, counts[i], totals[i], totals[i]/total if total else 0.0) for i in range(10))

class FireballRepository:
    def __init__(self, database=None):
        if database is None:
            from .persistence.connection import Database
            database = Database()
        self.database = database

    def load(self, target, session="both", start=date(1988,1,1), cutoff=None, radius=30):
        if not 0 <= radius <= 183:
            raise ValueError("Invalid calendar radius")
        cutoff = min(cutoff or date.today(), date.today())
        if session not in ("both", "midday", "evening") or start > cutoff:
            raise ValueError("Invalid research filters")
        sessions = ["midday", "evening"] if session == "both" else [session]
        with self.database.transaction() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            rows = conn.execute("""
                SELECT draw_date, draw_period, digit, status
                FROM lottery.fireball_results
                WHERE draw_date BETWEEN %s AND %s
                  AND draw_period = ANY(%s::text[])
                ORDER BY draw_date, draw_period
            """, (start, cutoff, sessions)).fetchall()
        values = [tuple(r[k] for k in ("draw_date","draw_period","digit","status")) if isinstance(r, dict) else tuple(r) for r in rows]
        values = [r for r in values if calendar_distance(r[0], target) <= radius]
        return tuple(r[:3] for r in values if r[3] == "available"), sum(r[3] != "available" for r in values)
