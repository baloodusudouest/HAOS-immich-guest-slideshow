"""Deux séjours dans la même chambre ne se mélangent pas (2.5.3).

Panne du 07/12/2026 : un invité du lundi au mardi (case 1) et un autre du
jeudi au vendredi (case 2) étaient montrés ensemble — noms, photos, cadres,
porte, attribut ``invites`` lu par Sillage et Gazette — parce que tous les
helpers renseignés étaient pris, sans regarder leurs dates.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime

from homeassistant.util import dt as dt_util

from custom_components.immich_guest_slideshow.slideshow import (
    SlideshowEngine,
    guest_arrival,
)
from custom_components.immich_guest_slideshow.stay import (
    PLANNED,
    StayStatus,
    stay_status,
)

from .test_fallback import FakeApi, FakeHass

# Lundi 7 → mardi 8 déc. (fin exclusive le 9), jeudi 10 → vendredi 11 (fin le 12).
EVENTS = [
    ("2026-12-07", "2026-12-09", "Alice Test"),
    ("2026-12-10", "2026-12-12", "Bruno Test"),
]
HELPERS = {
    "input_text.h1": "Alice Test (2026-12-07 → 2026-12-08)",
    "input_text.h2": "Bruno Test (2026-12-10 → 2026-12-11)",
}


def _at(day: int, hour: int) -> datetime:
    return datetime(2026, 12, day, hour, 0, tzinfo=dt_util.get_default_time_zone())


def _engine(helpers: dict[str, str], status: StayStatus | None) -> SlideshowEngine:
    engine = SlideshowEngine(
        FakeHass(helpers),  # type: ignore[arg-type]
        FakeApi({}),  # type: ignore[arg-type]
        room_id="chambre_test",
        room_name="Chambre test",
        helpers=list(helpers),
        permanents=[],
        cache_size=10,
    )
    engine.set_stay_source(lambda: status)
    return engine


def test_guest_arrival_read_from_helper() -> None:
    assert guest_arrival("Alice Test (2026-12-07 → 2026-12-08)") == date(2026, 12, 7)
    assert guest_arrival("Alice Test (2026-12-07 -> 2026-12-08)") == date(2026, 12, 7)
    assert guest_arrival("Alice Test") is None


def test_stay_lists_its_arrival_days() -> None:
    monday = stay_status(EVENTS, _at(7, 12), 9)
    assert monday.active and monday.arrivals == frozenset({date(2026, 12, 7)})
    wednesday = stay_status(EVENTS, _at(9, 12), 9)
    assert wednesday.state == PLANNED
    assert wednesday.arrivals == frozenset({date(2026, 12, 10)})


def test_monday_shows_only_the_monday_guest() -> None:
    engine = _engine(HELPERS, stay_status(EVENTS, _at(7, 12), 9))
    assert engine.get_guests() == ["Alice Test"]
    assert engine.get_guests_by_bed() == ["Alice Test", None]


def test_between_stays_the_next_guest_is_announced() -> None:
    engine = _engine(HELPERS, stay_status(EVENTS, _at(9, 12), 9))
    assert engine.get_guests() == ["Bruno Test"]


def test_overlapping_stays_join_only_while_both_are_there() -> None:
    events = [
        ("2026-12-07", "2026-12-10", "Alice Test"),  # lun. → mer.
        ("2026-12-08", "2026-12-10", "Bruno Test"),  # mar. → mer.
    ]
    helpers = {
        "input_text.h1": "Alice Test (2026-12-07 → 2026-12-09)",
        "input_text.h2": "Bruno Test (2026-12-08 → 2026-12-09)",
    }
    assert _engine(helpers, stay_status(events, _at(7, 12), 9)).get_guests() == [
        "Alice Test"
    ]
    assert _engine(helpers, stay_status(events, _at(8, 12), 9)).get_guests() == [
        "Alice Test",
        "Bruno Test",
    ]


def test_same_stay_couple_still_shown_together() -> None:
    events = [
        ("2026-12-07", "2026-12-09", "Alice Test"),
        ("2026-12-07", "2026-12-09", "Bruno Test"),
    ]
    helpers = {
        "input_text.h1": "Alice Test (2026-12-07 → 2026-12-08)",
        "input_text.h2": "Bruno Test (2026-12-07 → 2026-12-08)",
    }
    engine = _engine(helpers, stay_status(events, _at(7, 12), 9))
    assert engine.get_guests() == ["Alice Test", "Bruno Test"]


def test_without_dates_or_without_stay_nothing_is_filtered() -> None:
    plain = {"input_text.h1": "Alice Test", "input_text.h2": "Bruno Test"}
    status = stay_status(EVENTS, _at(7, 12), 9)
    assert _engine(plain, status).get_guests() == ["Alice Test", "Bruno Test"]
    # Statut pas encore connu (démarrage) ou pas de calendrier : comme avant.
    assert _engine(HELPERS, None).get_guests() == ["Alice Test", "Bruno Test"]
    assert _engine(HELPERS, StayStatus(active=True, restricted=False)).get_guests() == [
        "Alice Test",
        "Bruno Test",
    ]


def test_rebuild_uses_only_the_guests_of_the_stay() -> None:
    api = FakeApi({frozenset(["Alice Test"]): 3, frozenset(["Bruno Test"]): 5})
    engine = SlideshowEngine(
        FakeHass(HELPERS),  # type: ignore[arg-type]
        api,  # type: ignore[arg-type]
        room_id="chambre_test",
        room_name="Chambre test",
        helpers=list(HELPERS),
        permanents=[],
        cache_size=10,
    )
    engine.set_stay_source(lambda: stay_status(EVENTS, _at(7, 12), 9))
    asyncio.run(engine.async_rebuild())
    assert all("Bruno" not in "-".join(call) for call in api.search_calls)
    assert engine.photo_count == 3
