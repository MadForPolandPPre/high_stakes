from datetime import date

import pytest

from highstakes import scoring
from highstakes.models import Profile
from highstakes.trips import get_trip


def test_estimate_hours_formula():
    trip = get_trip("tivoli-monte-catillo")  # 7.5 km, 450 m
    expected = 7.5 / 4 + 450 / 500
    assert scoring.estimate_hours(trip, "medium") == pytest.approx(expected, abs=0.05)
    assert scoring.estimate_hours(trip, "low") > scoring.estimate_hours(trip, "high")


def test_city_trip_uses_visit_hours():
    assert scoring.estimate_hours(get_trip("orvieto"), "low") == 5


def test_distance_partial_credit():
    trip = get_trip("tivoli-monte-catillo")  # 7.5 km
    assert scoring.score_distance(trip, 0, 10).points == 25
    # 7.5 km vs max 6.82 km is ~10% over: half points
    half = scoring.score_distance(trip, 0, 7.5 / 1.1)
    assert half.points == pytest.approx(12.5, abs=0.5)
    assert scoring.score_distance(trip, 0, 5).points == 0


@pytest.mark.parametrize("experience,grade_ok", [
    ("beginner", False), ("intermediate", False), ("experienced", True), ("expert_alpine", True),
])
def test_terminillo_grade_by_experience(experience, grade_ok):
    ok, _ = scoring.grade_allowed(get_trip("terminillo-summit"), experience)  # EE
    assert ok is grade_ok


def test_beginner_e_trail_limited_by_ascent():
    assert scoring.grade_allowed(get_trip("tivoli-monte-catillo"), "beginner")[0]      # 450 m
    assert not scoring.grade_allowed(get_trip("lucretili-monte-gennaro"), "beginner")[0]  # 700 m


def test_unverified_trip_is_at_least_caution():
    trip = get_trip("castelli-lago-albano-rim")
    a = scoring.assess(trip, Profile(), date(2026, 12, 13), 0, 12, 35, "car")
    assert not trip.verified
    assert a.verdict == "caution"
    assert any("not yet verified" in r for r in a.verdict_reasons)


def test_beginner_on_terminillo_is_not_recommended():
    a = scoring.assess(get_trip("terminillo-summit"), Profile(experience="beginner"),
                       date(2026, 12, 13), 0, 10, 100, "car")
    assert a.verdict == "not_recommended"
    assert any("December is outside the usual season" in w for w in a.warnings)


def test_every_component_has_a_reason():
    a = scoring.assess(get_trip("orvieto"), Profile(), date(2026, 12, 13), 0, 6, 85, "car")
    assert 0 <= a.match_score <= 100
    assert all(c.reason for c in a.components)
