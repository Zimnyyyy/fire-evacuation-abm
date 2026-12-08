"""Fire and smoke: rules on neighbouring cells, no equations.

Fire (probabilistic spread, no heat release rate)
-------------------------------------------------
Every second, each cell that touches a burning cell (4-neighbourhood; walls do not burn) catches
fire with a fixed chance: 0.5% for floor and 2.5% for furniture, multiplied by `fire_speed`
(2 = fast fire). Burning cells stay burning for the whole simulation (10 min is much shorter than
the burn-out time of a typical fuel load). The fire stops growing at `fire_max_area_m2`
(ventilation / fuel limit).

Because the burning area of a randomly spreading front grows with the square of time, this rule
reproduces the t-squared design fires of fire engineering: the chances were chosen so that the
median burning area matches a medium t-squared fire (fire_speed = 1) and a fast one
(fire_speed = 2) – see tests/test_model.py.

Smoke
-----
Smoke is stored directly as its extinction coefficient K [1/m] (what people see). Three rules,
applied every second:

1. Release – every burning cell adds `fire_smoke_k_s` to its own cell (burning furniture adds
   `furniture_intensity` times as much).
2. Spreading – 20 times a second each cell exchanges `smoke_exchange` (20%) of the difference with
   every open neighbour, so smoke flows from fuller to emptier cells; walls stop it. The smoke
   front advances at roughly 0.3–1 m/s, like a ceiling jet.
3. Losses – every second a fixed share disappears: `leakage_rate` everywhere and `exit_vent_rate`
   in open exits.

Every cell is treated as one well-mixed air column of the ceiling height (conservative for
occupants: the smoke does not form an upper layer above their heads).

Distance to the flames
----------------------
Radiant heat is felt only close to the flames. The distance from every cell to the nearest burning
cell is spread from the burning cells to their neighbours, step by step, up to 3 m: a step to a
side neighbour adds one cell length, a diagonal step 1.4 cell lengths, and walls stop it (so there
is no harm behind a wall).
"""
import math

import numpy as np

from .building import EXIT, OBSTACLE, WALL
from .toxicity import FLAME_RANGE_M

# the 8 neighbours with the length of the step in cell lengths
_STEPS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
          (1, 1, 1.4), (1, -1, 1.4), (-1, 1, 1.4), (-1, -1, 1.4)]


class FireEnvironment:
    def __init__(self, building, rng, p, cell_size):
        self.b = building
        self.rng = rng
        self.p = p
        self.cell_size = cell_size
        self.cell_area = cell_size ** 2
        shape = building.grid.shape
        self.time_s = 0.0
        self.burning = np.zeros(shape, dtype=bool)
        self.smoke = np.zeros(shape)                    # extinction coefficient K [1/m]
        self.flame_distance = np.full(shape, math.inf)  # m to the nearest burning cell (up to 3 m)
        self.flammable = building.grid != WALL
        self.furniture = building.grid == OBSTACLE
        # chance per second that a cell next to the flames catches fire
        self.spread_chance = np.where(self.furniture, p["fire_spread_furniture"], p["fire_spread_floor"])
        # burning furniture releases more smoke than burning floor
        self.intensity = np.where(self.furniture, p["furniture_intensity"], 1.0)
        self.max_cells = int(round(p["fire_max_area_m2"] / self.cell_area))
        self.origin = None
        open_ = building.open
        self._open = open_
        self._open_x = (open_[:, 1:] & open_[:, :-1]).astype(float)
        self._open_y = (open_[1:, :] & open_[:-1, :]).astype(float)
        self._exit_mask = building.grid == EXIT
        self._wall_mask = ~open_

    # ------------------------------------------------------------------ fire
    def ignite(self, x, y):
        self.origin = (x, y)
        self.burning[y, x] = True

    def area_m2(self):
        """Burning floor area [m^2]."""
        return round(float(self.burning.sum()) * self.cell_area, 2)

    def burning_cells(self):
        ys, xs = np.nonzero(self.burning)
        return list(zip(xs.tolist(), ys.tolist()))

    def _edge(self):
        """Cells that can catch fire now: flammable, not burning, next to a burning cell."""
        candidates = np.zeros(self.burning.shape, dtype=bool)
        b = self.burning
        candidates[1:, :] |= b[:-1, :]
        candidates[:-1, :] |= b[1:, :]
        candidates[:, 1:] |= b[:, :-1]
        candidates[:, :-1] |= b[:, 1:]
        return candidates & self.flammable & ~self.burning

    def _spread(self, dt):
        """Each cell next to the flames catches fire with its chance per second."""
        if self.burning.sum() >= self.max_cells:
            return
        chance = self.spread_chance * self.p["fire_speed"] * dt
        self.burning |= self._edge() & (self.rng.random(self.burning.shape) < chance)

    # ------------------------------------------------------------------ smoke
    def _emit(self, dt):
        """Rule 1: every burning cell adds smoke to its own cell."""
        self.smoke[self.burning] += self.intensity[self.burning] * self.p["fire_smoke_k_s"] * dt

    def _spread_smoke(self, dt):
        """Rule 2: each cell exchanges a share of the difference with every open neighbour."""
        share = self.p["smoke_exchange"]
        f = self.smoke
        for _ in range(max(1, round(self.p["smoke_exchanges_per_s"] * dt))):
            fx = (f[:, 1:] - f[:, :-1]) * self._open_x
            fy = (f[1:, :] - f[:-1, :]) * self._open_y
            change = np.zeros_like(f)
            change[:, :-1] += fx
            change[:, 1:] -= fx
            change[:-1, :] += fy
            change[1:, :] -= fy
            f += share * change

    def _losses(self, dt):
        """Rule 3: a fixed share of the smoke disappears every second."""
        p = self.p
        self.smoke *= 1.0 - p["leakage_rate"] * dt
        self.smoke[self._exit_mask] *= max(0.0, 1.0 - p["exit_vent_rate"] * dt)
        self.smoke[self._wall_mask] = 0.0

    def _update_flame_distance(self):
        """Distance from every cell to the nearest burning cell, spread through neighbours."""
        d = np.where(self.burning, 0.0, math.inf)
        if self.burning.any():
            h, w = d.shape
            for _ in range(int(FLAME_RANGE_M / self.cell_size) + 1):
                new = d.copy()
                for dx, dy, length in _STEPS:
                    shifted = np.full_like(d, math.inf)
                    shifted[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = \
                        d[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)] + length * self.cell_size
                    np.minimum(new, shifted, out=new)
                new[~self._open] = math.inf
                new[self.burning] = 0.0
                d = new
            d[d > FLAME_RANGE_M] = math.inf
        self.flame_distance = d

    def step(self, dt):
        self.time_s += dt
        if self.p["fire_enabled"]:
            self._spread(dt)
            self._emit(dt)
        self._spread_smoke(dt)
        self._losses(dt)
        self._update_flame_distance()

    # ------------------------------------------------------------------ queries
    def extinction(self):
        """Extinction coefficient field K [1/m]."""
        return self.smoke.copy()
