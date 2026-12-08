"""Verification and validation of the movement model with test cases based on the RiMEA guideline
(Richtlinie für Mikroskopische Entfluchtungsanalysen, RiMEA e.V.) and on empirical door flow data.

Run in PyCharm: right-click the file -> Run 'validation'. Results: wyniki/dane/validation.csv.

Implemented checks
  T1  speed in a 40 m corridor: 1.33 m/s must give 26–34 s (RiMEA test 1)
  T6  movement around a corner: all 20 persons arrive without passing through walls (RiMEA test 6)
  T7  demographics: sampled speeds follow the group distributions (RiMEA test 7)
  T9  exit capacity: closing 2 of 4 exits of a room with 1000 persons should roughly double the
      evacuation time (RiMEA test 9; expected ratio about 2)
  F   specific flow through a 1.2 m door in steady state, compared with the design value
      1.3 P/(m s) (SFPE Handbook) and the empirical range 1.0–2.0 P/(m s) (e.g. Seyfried et al. 2009)
"""
from pathlib import Path

import numpy as np
import pandas as pd

from simulation import EvacuationModel, PROFILES
from simulation.parameters import CELL_SIZE_M, EVACUATED

RESULTS = Path(__file__).resolve().parent / "wyniki"
NO_FIRE = {"fire_enabled": False, "alarm_mode": "time", "alarm_time_s": 0.0}
ZERO_POP = {"n_adults": 0, "n_children": 0, "n_elderly": 0, "n_disabled": 0}


def rect_plan(width, height, exits):
    """Closed room width x height cells (including walls); exits = list of (x, y) wall cells."""
    rows = [["#"] * width] + [["#"] + ["."] * (width - 2) + ["#"] for _ in range(height - 2)] + [["#"] * width]
    for x, y in exits:
        rows[y][x] = "E"
    return ["".join(r) for r in rows]


def start_immediately(model):
    for a in model.people:
        a.aware, a.premove_left, a.aware_time = True, 0.0, 0.0


# --------------------------------------------------------------------------- T1
def test_corridor(seed=0):
    length = int(round(40 / CELL_SIZE_M))           # 100 cells = 40 m
    plan = rect_plan(length + 2, 7, [(length + 1, y) for y in range(1, 6)])
    m = EvacuationModel(seed=seed, plan=plan, **NO_FIRE, **{**ZERO_POP, "n_adults": 1})
    a = m.people[0]
    m.move_agent(a, (1, 3))
    a.speed = 1.33
    start_immediately(m)
    m.run()
    # the agent walks from the first cell to the exit cell: 100 cells = 40 m
    t = a.evacuation_time
    return {"test": "T1 corridor 40 m", "value": t, "unit": "s", "expected": "26–34", "passed": 26 <= t <= 34}


# --------------------------------------------------------------------------- T6
def corner_plan():
    # L-shaped corridor 2 m wide: 12 m east, then 12 m north to the exit
    w, h = 36, 36
    rows = [["#"] * w for _ in range(h)]
    for y in range(h - 6, h - 1):
        for x in range(1, w - 6):
            rows[y][x] = "."
    for y in range(1, h - 1):
        for x in range(w - 6, w - 1):
            rows[y][x] = "."
    for x in range(w - 6, w - 1):
        rows[0][x] = "E"
    return ["".join(r) for r in rows]


def test_corner(seed=0):
    m = EvacuationModel(seed=seed, plan=corner_plan(), **NO_FIRE, **{**ZERO_POP, "n_adults": 20})
    # place everybody in the first 6 m of the horizontal leg
    free = [(x, y) for y in range(30, 35) for x in range(1, 16)]
    for a, c in zip(m.people, m.random.sample(free, 20)):
        m.occ[a.pos[1], a.pos[0]] = -1
        m.move_agent(a, c)
    start_immediately(m)
    walls_ok = True
    while m.running:
        m.step()
        walls_ok &= all(m.building.walkable[a.pos[1], a.pos[0]] for a in m.people if a.state != EVACUATED)
    arrived = m.count(EVACUATED)
    return {"test": "T6 corner", "value": arrived, "unit": "persons", "expected": "20 arrive, no wall crossing",
            "passed": arrived == 20 and walls_ok}


# --------------------------------------------------------------------------- T7
def test_demographics(seed=0, n=400):
    plan = rect_plan(62, 62, [(61, 30)])
    pop = {k: n for k in ZERO_POP}
    m = EvacuationModel(seed=seed, plan=plan, **NO_FIRE, **pop)
    rows = []
    for g, prof in PROFILES.items():
        v = np.array([a.speed for a in m.people if a.group == g])
        ok = (abs(v.mean() - prof.speed_mean) < 0.1 and v.min() >= prof.speed_min - 1e-9
              and v.max() <= prof.speed_max + 1e-9)
        rows.append({"test": f"T7 speeds {g}", "value": round(v.mean(), 3), "unit": "m/s",
                     "expected": f"mean≈{prof.speed_mean}, range {prof.speed_min}–{prof.speed_max}",
                     "passed": bool(ok)})
    return rows


# --------------------------------------------------------------------------- T9
def room_with_exits(n_exits):
    # 30 m x 20 m room (75 x 50 cells), 1.2 m exits (3 cells) in the corners of the long walls
    w, h = 77, 52
    exits = [(x, 0) for x in (3, 4, 5)] + [(x, 0) for x in (71, 72, 73)]
    if n_exits == 4:
        exits += [(x, h - 1) for x in (3, 4, 5)] + [(x, h - 1) for x in (71, 72, 73)]
    return rect_plan(w, h, exits)


def test_exit_capacity(seed=0, n=1000):
    times = {}
    for k in (4, 2):
        m = EvacuationModel(seed=seed, plan=room_with_exits(k), **NO_FIRE, **{**ZERO_POP, "n_adults": n})
        start_immediately(m)
        for a in m.people:
            a.known_exits = set(range(len(m.building.exits)))
        m.run()
        times[k] = m.summary()["total_evacuation_time_s"]
    ratio = times[2] / times[4]
    return {"test": "T9 4 vs 2 exits", "value": round(ratio, 2), "unit": "time ratio",
            "expected": "≈2 (1.6–2.4)", "passed": 1.6 <= ratio <= 2.4,
            "details": f"4 exits: {times[4]:.1f} s, 2 exits: {times[2]:.1f} s"}


# --------------------------------------------------------------------------- flow
def test_door_flow(seed=0, n=300):
    plan = rect_plan(52, 42, [(51, y) for y in (19, 20, 21)])      # one 1.2 m door
    m = EvacuationModel(seed=seed, plan=plan, **NO_FIRE, **{**ZERO_POP, "n_adults": n})
    start_immediately(m)
    m.run()
    t = np.sort([a.evacuation_time for a in m.people if a.evacuation_time is not None])
    # steady state: between 10% and 90% of the people
    lo, hi = int(0.1 * len(t)), int(0.9 * len(t))
    flow = (hi - lo) / (t[hi] - t[lo]) / (3 * CELL_SIZE_M)
    return {"test": "F specific flow 1.2 m door", "value": round(flow, 2), "unit": "P/(m s)",
            "expected": "1.0–2.0 (design 1.3)", "passed": 1.0 <= flow <= 2.0}


def main():
    rows = [test_corridor(), test_corner(), *test_demographics(), test_exit_capacity(), test_door_flow()]
    df = pd.DataFrame(rows)
    (RESULTS / "dane").mkdir(parents=True, exist_ok=True)
    df.to_csv(RESULTS / "dane" / "validation.csv", index=False)
    pd.set_option("display.width", 200)
    print(df.to_string(index=False))
    print(f"\n{df.passed.sum()}/{len(df)} checks passed")


if __name__ == "__main__":
    main()
