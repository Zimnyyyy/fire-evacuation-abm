"""Verification tests (pytest). Run: python -m pytest tests

Fast checks of conservation laws, invariants and the sub-models. The slower RiMEA-based
validation is in validation.py.
"""
import json
import math

import numpy as np
import pytest

from simulation import EvacuationModel, PROFILES
from simulation import toxicity as tox
from simulation.building import WALL, Building
from simulation.parameters import ACTIVE_STATES, EVACUATED, INCAPACITATED, MAX_SPEED_MS

SMALL = {"n_adults": 30, "n_children": 10, "n_elderly": 6, "n_disabled": 4, "max_time_s": 200.0}


@pytest.fixture(scope="module")
def finished_model():
    return EvacuationModel(seed=3, **SMALL).run()


# ------------------------------------------------------------------ whole model
def test_same_seed_gives_same_result():
    a = EvacuationModel(seed=5, **SMALL).run().summary()
    b = EvacuationModel(seed=5, **SMALL).run().summary()
    assert a == b


def test_every_person_is_accounted_for(finished_model):
    s = finished_model.summary()
    assert s["evacuated"] + s["deaths"] + s["remaining"] == s["n_agents"] == 50


def test_invariants_during_the_run():
    m = EvacuationModel(seed=2, **SMALL)
    n = len(m.people)
    while m.running:
        m.step()
        active = [a for a in m.people if a.state in ACTIVE_STATES]
        positions = [a.pos for a in active]
        assert len(positions) == len(set(positions)), "two people in one cell"
        assert all(m.building.walkable[y, x] for x, y in positions), "person inside a wall"
        assert all(m.occupant(a.pos) is a for a in active)
        assert m.count(EVACUATED) + m.count(INCAPACITATED) + len(active) == n
        assert (m.occ >= 0).sum() == len(active)


def test_helper_links_are_symmetric():
    m = EvacuationModel(seed=4, helping_propensity=1.0, **SMALL)
    for _ in range(600):
        if not m.running:
            break
        m.step()
        for a in m.people:
            if a.helpee is not None:
                assert a.helpee.helper is a
            if a.helper is not None:
                assert a.helper.helpee is a


def test_no_help_when_propensity_is_zero():
    assert EvacuationModel(seed=0, helping_propensity=0.0, **SMALL).run().summary()["help_acts"] == 0


def test_snapshot_is_json_serialisable(finished_model):
    json.dumps(finished_model.snapshot())
    json.dumps(finished_model.layout())


def test_unknown_parameter_is_rejected():
    with pytest.raises(ValueError):
        EvacuationModel(seed=0, not_a_parameter=1)


def test_closed_exit_is_not_used():
    m = EvacuationModel(seed=1, closed_exits=("west",), **SMALL).run()
    assert "west" not in m.building.exit_names
    assert "west" not in set(m.agents_df()["exit"].dropna())


# ------------------------------------------------------------------ fire and effluents
def _fire_only(seed, **params):
    """A model with one person, used to look at the fire alone."""
    return EvacuationModel(seed=seed, n_adults=0, n_children=0, n_elderly=0, n_disabled=1, **params)


def _cell_next_to_furniture(building):
    """A floor cell inside a room that touches furniture (for a fire starting at a table)."""
    from simulation.building import FLOOR, OBSTACLE
    g = building.grid
    for y in range(1, building.height - 1):
        for x in range(1, building.width - 1):
            if g[y, x] == FLOOR and not building.is_corridor(building.room_of_cell[y, x]) and \
                    any(g[y + dy, x + dx] == OBSTACLE for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                return x, y
    raise AssertionError("no floor cell next to furniture")


@pytest.mark.parametrize("speed, alpha", [(1.0, 0.0117), (2.0, 0.0469)])
def test_fire_growth_matches_t_squared_design_fires(speed, alpha):
    """Calibration: the median burning area of the probabilistic fire stays within a factor of 2
    of the t-squared design fire (medium for fire_speed = 1, fast for fire_speed = 2), measured as
    the number of 250 kW/m^2 floor cells needed to release alpha * t^2."""
    times = (120, 240)
    counts = {t: [] for t in times}
    for seed in range(24):
        m = _fire_only(seed)
        m.p["fire_speed"] = speed
        for t in range(1, max(times) + 1):
            m.fire._spread(1.0)                        # spread only, smoke transport not needed
            if t in counts:
                counts[t].append(int(m.fire.burning.sum()))
    for t in times:
        design_cells = alpha * t ** 2 / (250.0 * 0.16)
        median = float(np.median(counts[t]))
        assert design_cells / 2 <= median <= design_cells * 2, (t, median, design_cells)


def test_fire_spreads_only_to_neighbouring_cells_and_never_into_walls():
    m = _fire_only(2, fire_speed=20.0)                  # very fast, to see many ignitions
    f = m.fire
    for _ in range(30):
        before = f.burning.copy()
        f.step(1.0)
        new = f.burning & ~before
        neighbours = np.zeros_like(before)
        neighbours[1:, :] |= before[:-1, :]
        neighbours[:-1, :] |= before[1:, :]
        neighbours[:, 1:] |= before[:, :-1]
        neighbours[:, :-1] |= before[:, 1:]
        assert not (new & ~neighbours).any()
    assert not (f.burning & (m.building.grid == WALL)).any()


def test_furniture_makes_the_fire_faster_and_smokier():
    """With the furniture rules switched off (furniture behaves like floor) a fire starting next to
    furniture is smaller and produces less smoke."""
    origin = _cell_next_to_furniture(_fire_only(1).building)
    cells = {True: 0, False: 0}
    soot = {True: 0.0, False: 0.0}
    for seed in range(8):
        for furniture in (True, False):
            extra = {} if furniture else {"fire_spread_furniture": 0.005, "furniture_intensity": 1.0}
            m = _fire_only(seed, fire_origin=origin, **extra)
            for _ in range(240):
                m.fire._spread(1.0)                    # spread and emission, no transport needed
                m.fire._emit(1.0)
            cells[furniture] += int(m.fire.burning.sum())
            soot[furniture] += float(m.fire.smoke.sum())
    assert cells[True] > 1.3 * cells[False]
    assert soot[True] > 1.5 * soot[False]


def test_fire_speed_doubles_the_growth():
    small = sum(int(_run_fire(seed, 1.0).sum()) for seed in range(10))
    large = sum(int(_run_fire(seed, 2.0).sum()) for seed in range(10))
    assert large > 2 * small


def _run_fire(seed, speed, seconds=180):
    m = _fire_only(seed, fire_speed=speed)
    for _ in range(seconds):
        m.fire._spread(1.0)
    return m.fire.burning


def test_fire_stops_growing_at_the_maximum_area():
    m = _fire_only(3, fire_speed=50.0, fire_max_area_m2=4.0)
    for _ in range(120):
        m.fire._spread(1.0)
    # growth stops once 25 cells (4 m^2) burn; one last step may add a few cells
    assert 4.0 <= m.fire.area_m2() <= 4.0 + 8 * 0.16


def test_emitted_smoke_matches_the_burning_cells_without_losses():
    """With no leakage and no venting the smoke in the building equals what the burning cells
    released (furniture releases furniture_intensity times more than floor)."""
    m = _fire_only(1, leakage_rate=0.0, exit_vent_rate=0.0, fire_speed=4.0)
    f, p = m.fire, m.p
    expected = 0.0
    for _ in range(90):
        f.step(1.0)
        expected += f.intensity[f.burning].sum() * p["fire_smoke_k_s"] * 1.0
    assert f.smoke.sum() == pytest.approx(expected, rel=1e-9)
    assert np.all(f.smoke[~m.building.open] == 0.0)


def test_smoke_exchange_conserves_smoke_and_stays_positive():
    m = EvacuationModel(seed=1, n_adults=0, n_children=0, n_elderly=0, n_disabled=1, fire_enabled=False,
                        leakage_rate=0.0, exit_vent_rate=0.0)
    f = m.fire
    f.smoke[23, 30] = 100.0   # corridor cell
    before = f.smoke.sum()
    for _ in range(30):
        f.step(1.0)
    assert f.smoke.sum() == pytest.approx(before, rel=1e-9)
    assert f.smoke.min() >= 0.0


def test_fire_disabled_produces_nothing():
    m = EvacuationModel(seed=1, fire_enabled=False, **SMALL)
    for _ in range(200):
        m.step()
    assert not m.fire.burning.any() and m.fire.smoke.max() == 0.0


# ------------------------------------------------------------------ smoke levels and flames
def test_smoke_levels_get_worse_with_denser_smoke():
    rows = tox.SMOKE_LEVELS
    for lower, upper in zip(rows, rows[1:]):
        assert upper[1] > lower[1]                       # K limits increase
        assert upper[2] <= lower[2] and upper[3] <= lower[3]   # one sees less
        assert upper[4] <= lower[4]                      # one walks slower
        assert upper[5] <= lower[5]                      # one survives shorter
    assert rows[0][1] == 0.0 and rows[0][5] == math.inf


def test_smoke_level_lookup():
    assert tox.smoke_level(0.0) == 0
    assert tox.smoke_level(0.1) == 1
    assert tox.smoke_level(0.49) == 1
    assert tox.smoke_level(3.0) == 3
    assert tox.smoke_level(100.0) == len(tox.SMOKE_LEVELS) - 1
    assert tox.smoke_dose_rate(0.0) == 0.0
    assert tox.sign_visibility(0.0) == 30.0
    assert tox.smoke_speed_factor(0.0) == 1.0


def test_flames_hurt_only_up_close():
    assert tox.flame_dose_rate(0.4) > tox.flame_dose_rate(1.5) > tox.flame_dose_rate(2.8) > 0.0
    assert tox.flame_dose_rate(3.5) == 0.0
    assert tox.flame_dose_rate(math.inf) == 0.0


def test_flame_distance_spreads_through_neighbours_and_stops_at_walls():
    rows = ["#########",
            "#...#...#",
            "#...#...#",
            "#.......E",
            "#########"]
    m = EvacuationModel(seed=0, plan=rows, fire_enabled=False, n_adults=0, n_children=0, n_elderly=0,
                        n_disabled=0)
    f = m.fire
    f.burning[1, 3] = True                               # next to the wall at x = 4
    f._update_flame_distance()
    assert f.flame_distance[1, 3] == 0.0
    assert f.flame_distance[1, 1] == pytest.approx(0.8)  # two cells to the side
    # behind the wall the heat has to go round it (through row 3): farther than in a straight line
    assert f.flame_distance[1, 5] == pytest.approx(1.92)  # 1 + 1.4 + 1.4 + 1 cells instead of 2
    assert f.flame_distance[1, 7] > 1.6 + 1e-9


# ------------------------------------------------------------------ smoke detectors and alarm
def test_detectors_come_from_the_plan():
    m = EvacuationModel(seed=0, fire_enabled=False, **SMALL)
    assert len(m.building.detectors) == 27
    assert all(m.building.grid[y, x] == 0 for x, y in m.building.detectors)   # on floor
    assert m.layout()["detectors"] == [list(c) for c in m.building.detectors]


def test_plan_without_detectors_gets_one_per_room():
    rows = ["#########",
            "#...D...#",
            "#...#...#",
            "#...#...E",
            "#########"]
    b = Building(rows)
    assert len(b.detectors) == len(b.rooms)


def test_detector_responds_after_30_s_of_smoke_and_sounds_the_alarm():
    m = EvacuationModel(seed=0, fire_enabled=False, **SMALL)
    x, y = m.building.detectors[0]
    m.extinction = m.fire.extinction()
    m.extinction[y, x] = 5.0
    for _ in range(int(m.p["detector_confirm_s"] / m.hazard_dt) - 1):
        m._update_alarm()
    assert not m.detector_on.any() and m.alarm_time is None     # not yet 30 s of smoke
    m._update_alarm()
    assert m.detector_on[0] and not m.detector_on[1:].any()
    assert m.alarm_time == pytest.approx(m.time_s + m.p["alarm_delay_s"])
    assert m.snapshot()["detectors_on"][0] is True
    assert EvacuationModel(seed=0, fire_enabled=False, alarm_mode="none", **SMALL).snapshot()["detectors_on"] is None


def test_short_puff_of_smoke_does_not_trigger_a_detector():
    m = EvacuationModel(seed=0, fire_enabled=False, **SMALL)
    x, y = m.building.detectors[0]
    m.extinction = m.fire.extinction()
    for t in range(60):
        m.extinction[y, x] = 5.0 if t % 20 < 10 else 0.0    # 10 s of smoke, 10 s clean air, ...
        m._update_alarm()
    assert not m.detector_on.any()


# ------------------------------------------------------------------ population and geometry
@pytest.mark.parametrize("group", list(PROFILES))
def test_sampled_speeds_respect_group_limits(group):
    m = EvacuationModel(seed=0, fire_enabled=False, n_adults=60, n_children=60, n_elderly=60, n_disabled=60)
    prof = PROFILES[group]
    v = [a.speed for a in m.people if a.group == group]
    assert min(v) >= prof.speed_min and max(v) <= prof.speed_max
    # the automaton moves at most one cell per step, so no group may be faster than that
    assert prof.speed_max <= MAX_SPEED_MS


def test_building_layout_is_valid():
    b = Building("ring_corridor")
    assert len(b.exits) == 3 and b.main_exit == b.exit_names.index("south")
    assert (b.grid[0, :] != 0).all() and (b.grid[-1, :] != 0).all()   # closed outline
    assert b.grid[b.grid == WALL].size > 0


def test_ring_corridor_rooms_and_exits():
    b = Building("ring_corridor")
    assert (b.width, b.height) == (75, 65)
    assert sorted(b.exit_names) == ["east", "south", "west"]
    widths = {n: len(c) for n, c in zip(b.exit_names, b.exits)}
    assert widths == {"west": 4, "east": 3, "south": 5}        # 1.6 m, 1.2 m, 2.0 m
    corridors = [k for k in range(len(b.rooms)) if b.is_corridor(k)]
    assert len(corridors) == 1                                   # ring + vestibules + lobby
    assert len(b.rooms) - len(corridors) == 9                    # rooms R1–R9
    assert b.grid[58, 37] == 0 and b.grid[10, 60] == 0           # cells used by scenarios/tests


@pytest.mark.parametrize("seed, params", [
    # helper and assisted person in a one-cell passage, assisted person in front
    (1, {"closed_exits": ("west", "east"), "helping_propensity": 1.0}),
    # pair standing diagonally next to furniture (no corner cutting for the follower)
    (4, {"fire_origin": (37, 58), "fire_speed": 2.0, "helping_propensity": 1.0}),
])
def test_helper_pairs_do_not_deadlock(seed, params):
    """Regression test: helper pairs used to block each other forever on the ring_corridor plan."""
    s = EvacuationModel(seed=seed, **params).run().summary()
    assert s["remaining"] == 0


def test_people_cut_off_by_fire_are_counted_as_trapped():
    """A wall of fire between a room and its only exit: the people inside are 'trapped'
    (alive, no route) and are reported separately from the other people still inside."""
    rows = ["#############",
            "#...........#",
            "#...........#",
            "#...........#",
            "######E######"]
    m = EvacuationModel(seed=0, plan=rows, fire_enabled=False, alarm_mode="time", alarm_time_s=0.0,
                        n_adults=4, n_children=0, n_elderly=0, n_disabled=0, max_time_s=10.0)
    for x in range(1, 12):                      # row 3, right in front of the exit, is on fire
        m.fire.burning[3, x] = True
    for a in m.people:                          # nobody stands in the fire row
        if a.pos[1] == 3:
            m.move_agent(a, next((x, 1) for x in range(1, 12) if m.occupant((x, 1)) is None))
    m.run()
    s = m.summary()
    # nobody gets out; everyone still alive is trapped (the room is so small that the flames
    # would kill everybody within 15 s, so the run is stopped after 10 s)
    assert s["evacuated"] == 0 and s["trapped"] >= 1
    assert s["trapped"] == s["remaining"] and s["trapped"] + s["deaths"] == 4
    assert set(m.agents_df()["final_state"]) <= {"trapped", "incapacitated"}
    assert m.stats()["trapped"] == s["trapped"] == m.history_df()["trapped"].iloc[-1]
    assert all(a["trapped"] for a in m.snapshot()["agents"] if a["state"] != "incapacitated")


def test_nobody_is_trapped_without_fire():
    m = EvacuationModel(seed=1, fire_enabled=False, n_adults=20, n_children=5, n_elderly=5,
                        n_disabled=5, max_time_s=30.0).run()
    assert m.summary()["trapped"] == 0
    assert "trapped" not in set(m.agents_df()["final_state"])


def test_trapped_people_move_away_from_the_fire_when_injured():
    """Fire burns between a long room and its only exit. People next to the flames are trapped,
    start to receive heat and smoke dose and walk away to the far end of the room."""
    width = 40
    rows = ["#" * width] + ["#" + "." * (width - 2) + "#" for _ in range(5)] + ["#" * width]
    rows[3] = "E" + rows[3][1:]                                   # exit in the west wall
    m = EvacuationModel(seed=0, plan=rows, fire_enabled=False, alarm_mode="time", alarm_time_s=0.0,
                        n_adults=3, n_children=0, n_elderly=0, n_disabled=0, max_time_s=60.0)
    for y in range(1, 6):                                         # a wall of fire at x = 3..4
        m.fire.burning[y, 3] = m.fire.burning[y, 4] = True
    m.walkable = m.building.walkable & ~m.fire.burning            # routes know about the fire at once
    m._update_navigation()
    m.fire.smoke[1:6, 5:9] = 1.0                                  # smoke next to the fire
    start = []
    for a, y in zip(m.people, (2, 3, 4)):
        m.occ[a.pos[1], a.pos[0]] = -1
        m.move_agent(a, (6, y))
        a.aware, a.premove_left = True, 0.0
        start.append(a.pos[0])
    m.run()
    alive = [a for a in m.people if a.state != "incapacitated"]
    assert alive, "at least one person should survive by moving away"
    assert all(a.fleeing for a in alive)
    assert all(a.pos[0] > 15 for a in alive)                      # far from the fire wall
    assert m.summary()["trapped"] == len(alive)


def test_trapped_people_without_injury_stay_in_place():
    width = 40
    rows = ["#" * width] + ["#" + "." * (width - 2) + "#" for _ in range(5)] + ["#" * width]
    rows[3] = "E" + rows[3][1:]
    m = EvacuationModel(seed=0, plan=rows, fire_enabled=False, alarm_mode="time", alarm_time_s=0.0,
                        n_adults=1, n_children=0, n_elderly=0, n_disabled=0, max_time_s=20.0)
    for y in range(1, 6):
        m.fire.burning[y, 3] = True
    m.walkable = m.building.walkable & ~m.fire.burning
    m._update_navigation()
    a = m.people[0]
    m.occ[a.pos[1], a.pos[0]] = -1
    m.move_agent(a, (30, 3))
    a.aware, a.premove_left = True, 0.0
    m.run()
    assert not a.fleeing and a.pos == (30, 3)


def test_person_whose_own_cell_lost_its_route_steps_to_a_neighbour_with_one():
    """Regression (sensitivity run of the worst case): the own cell had an infinite distance to the
    exit while a neighbour had a finite one, which made the move weights infinite."""
    m = EvacuationModel(seed=0, fire_enabled=False, n_adults=1, n_children=0, n_elderly=0, n_disabled=0)
    a = m.people[0]
    a._choose_exit()
    x, y = a.pos
    m.distance_maps[a.target] = m.distance_maps[a.target].copy()
    m.distance_maps[a.target][y, x] = math.inf
    new, length = a._choose_cell()
    assert math.isfinite(m.distance_maps[a.target][new[1], new[0]])
