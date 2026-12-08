"""Evacuation model (Mesa): building, fire environment, population and data collection."""
import inspect
import math
from functools import lru_cache

import mesa
import numpy as np
import pandas as pd

from .agents import Evacuee, chebyshev
from .building import EXIT, WALL, Building
from .hazards import FireEnvironment
from .navigation import distance_map
from .parameters import (ACTIVE_STATES, CELL_SIZE_M, DEFAULT_PARAMETERS, EVACUATED,
                         INCAPACITATED, MOVING, POPULATION_KEYS, PROFILES, TIME_STEP_S, WAITING)

_MODEL_ACCEPTS_RNG = "rng" in inspect.signature(mesa.Model.__init__).parameters

EXIT_FIRE_RADIUS_M = 2.0      # an exit with fire this close is perceived as blocked


class EvacuationModel(mesa.Model):
    """Fire evacuation of one building floor.

    Example:
        model = EvacuationModel(seed=1, helping_propensity=0.8)
        model.run()
        print(model.summary())
    """

    def __init__(self, seed=None, plan=None, **params):
        unknown = set(params) - set(DEFAULT_PARAMETERS)
        if unknown:
            raise ValueError(f"Unknown parameters: {sorted(unknown)}")
        if seed is None:
            seed = int(np.random.SeedSequence().entropy % (2 ** 31))
        # Mesa >= 3.x accepts `rng` and deprecates `seed`; older 3.x releases only know `seed`
        if _MODEL_ACCEPTS_RNG:
            super().__init__(rng=seed)
        else:
            super().__init__(seed=seed)
        self.run_seed = seed
        self.p = {**DEFAULT_PARAMETERS, **params}
        self.p_cell_size = CELL_SIZE_M
        self.np_rng = np.random.default_rng(seed)

        self.building = Building(plan if plan is not None else self.p["layout"],
                                 closed_exits=self.p["closed_exits"])
        self.fire = FireEnvironment(self.building, self.np_rng, self.p, CELL_SIZE_M)
        self._static = _static_data(tuple(self.building.rows))

        self.step_index = 0
        self.time_s = 0.0
        self.hazard_dt = self.p["hazard_interval"] * TIME_STEP_S
        self.help_count = 0
        self.abandon_count = 0
        self.alarm_time = None            # when the alarm sounds [s]
        self.alarm_trigger_time = None    # when the first detector responded [s]
        # smoke detectors from the plan ('C' cells) and whether each has responded to smoke
        self.detector_x = np.array([x for x, _ in self.building.detectors], dtype=int)
        self.detector_y = np.array([y for _, y in self.building.detectors], dtype=int)
        self.detector_on = np.zeros(len(self.building.detectors), dtype=bool)
        self.detector_smoke_s = np.zeros(len(self.building.detectors))   # how long each has sensed smoke
        self.occ = np.full(self.building.grid.shape, -1, dtype=np.int32)
        self.people = []

        if self.p["fire_enabled"]:
            self.fire.ignite(*self._choose_fire_origin())
        self.extinction = self.fire.extinction()
        self.walkable = self.building.walkable.copy()
        self._place_population()
        self.exit_capacity = [self.p["exit_flow_capacity"] * self.building.exit_width_m(e, CELL_SIZE_M)
                              for e in range(len(self.building.exits))]
        self.exit_queue = [np.empty(0) for _ in self.building.exits]
        self.exit_blocked_by_fire = [False] * len(self.building.exits)
        self.refuge_field = None
        self._update_navigation()

        self.datacollector = mesa.DataCollector(model_reporters={
            "time_s": lambda m: m.time_s,
            "in_building": lambda m: m.count(WAITING) + m.count(MOVING),
            "waiting": lambda m: m.count(WAITING),
            "moving": lambda m: m.count(MOVING),
            "evacuated": lambda m: m.count(EVACUATED),
            "incapacitated": lambda m: m.count(INCAPACITATED),
            "trapped": lambda m: m.count_trapped(),
            "aware": lambda m: sum(1 for a in m.people if a.active and a.aware),
            "fire_area_m2": lambda m: m.fire.area_m2(),
            "burning_cells": lambda m: int(m.fire.burning.sum()),
            "mean_extinction_at_agents": lambda m: m._mean_at_agents(m.extinction),
            "mean_fed_active": lambda m: float(np.mean([a.fed / a.profile.fed_threshold for a in m.active_people()]))
            if m.active_people() else 0.0,
            "help_pairs": lambda m: sum(1 for a in m.people if a.helpee is not None),
            **{f"evacuated_{g}": (lambda m, g=g: m.count(EVACUATED, g)) for g in PROFILES},
            **{f"incapacitated_{g}": (lambda m, g=g: m.count(INCAPACITATED, g)) for g in PROFILES},
            **{f"trapped_{g}": (lambda m, g=g: m.count_trapped(g)) for g in PROFILES},
        })
        self.running = True
        self.datacollector.collect(self)

    # ================================================================ initialisation
    def _choose_fire_origin(self):
        if self.p["fire_origin"] is not None:
            x, y = (int(v) for v in self.p["fire_origin"])
            b = self.building
            if not b.in_bounds(x, y) or b.grid[y, x] in (WALL, EXIT):
                raise ValueError(f"Fire origin {(x, y)} must be a floor, doorway or furniture cell "
                                 f"inside the building")
            return x, y
        b = self.building
        rooms = [k for k in range(len(b.rooms)) if not b.is_corridor(k)]
        cells = [c for k in rooms for c in b.rooms[k]]
        return self.random.choice(cells)

    def _place_population(self):
        origin = self.fire.origin
        min_dist = int(round(2.0 / CELL_SIZE_M))
        free = [c for c in self.building.floor_cells()
                if origin is None or chebyshev(c, origin) > min_dist]
        counts = {g: self.p[k] for g, k in POPULATION_KEYS.items()}
        total = sum(counts.values())
        if total > len(free):
            raise ValueError(f"Too many people ({total}) for {len(free)} free cells")
        cells = self.random.sample(free, total)
        i = 0
        for group, n in counts.items():
            for _ in range(n):
                agent = Evacuee(self, group, cells[i])
                agent.idx = len(self.people)
                self.people.append(agent)
                self.occ[cells[i][1], cells[i][0]] = agent.idx
                i += 1

    # ================================================================ grid services
    def occupant(self, pos):
        i = self.occ[pos[1], pos[0]]
        return None if i < 0 else self.people[i]

    def move_agent(self, agent, new):
        x, y = agent.pos
        if self.occ[y, x] == agent.idx:
            self.occ[y, x] = -1
        agent.pos = new
        self.occ[new[1], new[0]] = agent.idx

    def swap_agents(self, a, b):
        """Two agents exchange cells (used by a helper and the person it assists)."""
        a.pos, b.pos = b.pos, a.pos
        self.occ[a.pos[1], a.pos[0]] = a.idx
        self.occ[b.pos[1], b.pos[0]] = b.idx

    def remove_from_grid(self, agent):
        x, y = agent.pos
        if self.occ[y, x] == agent.idx:
            self.occ[y, x] = -1

    def is_exit(self, pos):
        return pos in self.building.exit_of_cell

    def active_people(self):
        return [a for a in self.people if a.state in ACTIVE_STATES]

    def neighbours(self, agent, radius_m):
        """Active agents within radius_m that are in line of sight (can hear / see the agent)."""
        r = int(radius_m / CELL_SIZE_M)
        x, y = agent.pos
        y0, x0 = max(0, y - r), max(0, x - r)
        window = self.occ[y0:y + r + 1, x0:x + r + 1]
        found = []
        for i in window[window >= 0].tolist():
            other = self.people[i]
            if other is not agent and self.line_of_sight(x, y, *other.pos):
                found.append(other)
        return found

    def line_of_sight(self, x0, y0, x1, y1):
        return self._static.line_of_sight(x0, y0, x1, y1)

    def exit_visible(self, e, x, y, range_m):
        cx, cy = self._static.exit_centres[e]
        return (self._static.exit_masks[e][y, x]
                and math.hypot(x - cx, y - cy) * CELL_SIZE_M <= range_m)

    def fire_near(self, x, y, radius_m):
        r = int(radius_m / CELL_SIZE_M)
        return bool(self.fire.burning[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].any())

    def fire_visible(self, x, y, range_m):
        r = int(range_m / CELL_SIZE_M)
        y0, x0 = max(0, y - r), max(0, x - r)
        ys, xs = np.nonzero(self.fire.burning[y0:y + r + 1, x0:x + r + 1])
        if len(xs) == 0:
            return False
        order = np.argsort((xs + x0 - x) ** 2 + (ys + y0 - y) ** 2)[:10]
        return any(self.line_of_sight(x, y, int(xs[i]) + x0, int(ys[i]) + y0) for i in order)

    # ================================================================ hazards and navigation
    def _update_navigation(self):
        penalty = self.p["smoke_route_penalty"] * np.minimum(self.extinction, 10.0)
        if self.fire.burning.any():
            r = int(round(self.p["fire_avoidance_m"] / CELL_SIZE_M))
            near = dilate(self.fire.burning, r)
            penalty = penalty + self.p["fire_route_penalty"] * near
        self.distance_maps = [distance_map(self.walkable, cells, CELL_SIZE_M, penalty)
                              for cells in self.building.exits]
        self._update_refuge_field()

    def _update_refuge_field(self):
        """Walking distance [m] from the fire, used by trapped people to move away from it.
        Computed only while someone is trapped (no route to any exit)."""
        trapped = any(a.state == MOVING and a.target is None for a in self.people)
        if not (trapped and self.fire.burning.any()):
            self.refuge_field = None
            return
        mask = self.walkable | self.fire.burning
        self.refuge_field = distance_map(mask, self.fire.burning_cells(), CELL_SIZE_M)

    def safety(self, x, y):
        """Safety of a cell for a trapped person: distance from the fire minus a smoke penalty."""
        d = self.refuge_field[y, x]
        if math.isinf(d):
            d = 1000.0                     # not connected to the fire at all
        return d - self.p["flee_smoke_weight"] * self.extinction[y, x]

    def _update_exit_status(self):
        # for every exit: sorted route lengths of the people already heading to it
        self.exit_queue = []
        for e, d in enumerate(self.distance_maps):
            heading = [a for a in self.people if a.state == MOVING and a.target == e]
            dist = np.sort([d[a.pos[1], a.pos[0]] for a in heading]) if heading else np.empty(0)
            self.exit_queue.append(dist)
        self.exit_blocked_by_fire = [
            any(self.fire_near(x, y, EXIT_FIRE_RADIUS_M) for x, y in cells) for cells in self.building.exits
        ]

    def _update_alarm(self):
        p = self.p
        if p["alarm_mode"] == "detector":
            # a detector responds only after sensing smoke without a break for detector_confirm_s
            # (filters out short puffs); once it has responded it stays on
            smoky = self.extinction[self.detector_y, self.detector_x] >= p["detector_extinction"]
            self.detector_smoke_s = np.where(smoky, self.detector_smoke_s + self.hazard_dt, 0.0)
            self.detector_on |= self.detector_smoke_s >= p["detector_confirm_s"]
        if self.alarm_time is None:
            if p["alarm_mode"] == "time":
                self.alarm_time = p["alarm_time_s"]
            elif p["alarm_mode"] == "detector" and self.detector_on.any():
                self.alarm_trigger_time = self.time_s
                self.alarm_time = self.time_s + p["alarm_delay_s"]
        if self.alarm_time is not None and self.time_s >= self.alarm_time:
            for a in self.active_people():
                if not a.aware:
                    a.become_aware("alarm")

    def _mean_at_agents(self, field):
        active = self.active_people()
        if not active:
            return 0.0
        return float(np.mean([field[a.pos[1], a.pos[0]] for a in active]))

    # ================================================================ step
    def step(self):
        self.step_index += 1
        self.time_s = self.step_index * TIME_STEP_S
        tick = self.step_index % self.p["hazard_interval"] == 0
        if tick:
            self.fire.step(self.hazard_dt)
            self.extinction = self.fire.extinction()
            self.walkable = self.building.walkable & ~self.fire.burning
            nav_every = max(1, int(round(self.p["navigation_interval_s"] / TIME_STEP_S)))
            if self.step_index % nav_every == 0:
                self._update_navigation()
            self._update_exit_status()
            self._update_alarm()
            for a in self.active_people():
                a.expose(self.hazard_dt)
            self.agents.shuffle_do("decide")
        self.agents.shuffle_do("step")      # phase 1: every agent chooses its next cell
        self._resolve_moves()                # phase 2: conflicts are resolved, moves executed
        if tick:
            self.datacollector.collect(self)
        if not self.active_people() or self.time_s >= self.p["max_time_s"]:
            self.running = False
            if not tick:
                self.datacollector.collect(self)

    def _resolve_moves(self):
        """Parallel update with conflict resolution and friction (Kirchner et al. 2003).

        Targets were chosen from the occupancy at the beginning of the step, so a cell vacated
        in this step is only available in the next one. If several agents want the same cell,
        with probability mu (friction) none of them moves, otherwise one random winner moves.
        """
        wanted = {}
        for a in self.people:
            if a.intent is not None:
                wanted.setdefault(a.intent[0], []).append(a)
        mu = self.p["friction_mu"]
        for contenders in wanted.values():
            if len(contenders) > 1:
                if self.random.random() < mu:
                    for a in contenders:
                        a.blocked()
                    continue
                winner = self.random.choice(contenders)
                for a in contenders:
                    if a is not winner:
                        a.blocked()
            else:
                winner = contenders[0]
            winner.execute_move(*winner.intent)

    def run(self, max_time_s=None):
        limit = max_time_s or self.p["max_time_s"]
        while self.running and self.time_s < limit:
            self.step()
        return self

    # ================================================================ results
    def count(self, state, group=None):
        return sum(1 for a in self.people if a.state == state and (group is None or a.group == group))

    def history_df(self):
        return self.datacollector.get_model_vars_dataframe().reset_index(drop=True)

    def is_trapped(self, agent):
        """An occupant still inside, alive, with no route to any exit (cut off by fire)."""
        if agent.state not in ACTIVE_STATES:
            return False
        x, y = agent.pos
        return all(math.isinf(d[y, x]) for d in self.distance_maps)

    def count_trapped(self, group=None):
        return sum(1 for a in self.people if (group is None or a.group == group) and self.is_trapped(a))

    def agents_df(self):
        """Per-person results. People still inside at the end are 'trapped' when fire cuts them off
        from every exit, otherwise 'remaining' (inside, a route exists, time limit reached)."""
        df = pd.DataFrame([a.report() for a in self.people])
        inside = [a.state in ACTIVE_STATES for a in self.people]
        trapped = [self.is_trapped(a) for a in self.people]
        df.loc[inside, "final_state"] = "remaining"
        df.loc[trapped, "final_state"] = "trapped"
        return df

    def summary(self):
        """Run statistics. `deaths` = persons incapacitated (FED >= group threshold)."""
        n = len(self.people)
        times = [a.evacuation_time for a in self.people if a.state == EVACUATED]
        result = {
            "seed": self.run_seed,
            "n_agents": n,
            "evacuated": len(times),
            "deaths": self.count(INCAPACITATED),
            "remaining": n - len(times) - self.count(INCAPACITATED),
            "trapped": self.count_trapped(),          # part of `remaining`: no route to any exit
            "survival_rate": len(times) / n if n else math.nan,
            "total_evacuation_time_s": max(times) if times else math.nan,
            "mean_evacuation_time_s": float(np.mean(times)) if times else math.nan,
            "p95_evacuation_time_s": float(np.percentile(times, 95)) if times else math.nan,
            "alarm_time_s": self.alarm_time if self.alarm_time is not None else math.nan,
            "help_acts": self.help_count,
            "abandonments": self.abandon_count,
            "simulated_time_s": self.time_s,
            "peak_fire_area_m2": float(self.history_df()["fire_area_m2"].max()),
        }
        for g in PROFILES:
            ng = sum(1 for a in self.people if a.group == g)
            result[f"survival_{g}"] = self.count(EVACUATED, g) / ng if ng else math.nan
        return result

    def stats(self):
        """Live statistics for the user interface."""
        n = len(self.people)
        evac = self.count(EVACUATED)
        times = [a.evacuation_time for a in self.people if a.state == EVACUATED]
        return {
            "time_s": self.time_s,
            "total": n,
            "evacuated": evac,
            "deaths": self.count(INCAPACITATED),
            "remaining": self.count(WAITING) + self.count(MOVING),
            "trapped": self.count_trapped(),
            "waiting": self.count(WAITING),
            "moving": self.count(MOVING),
            "survival_rate": evac / n if n else 0.0,
            "evacuation_time_s": max(times) if times else None,
            "mean_evacuation_time_s": float(np.mean(times)) if times else None,
            "alarm": self.alarm_time is not None and self.time_s >= self.alarm_time,
            "alarm_time_s": self.alarm_time,
            "fire_area_m2": self.fire.area_m2(),
            "help_pairs": sum(1 for a in self.people if a.helpee is not None),
            "help_acts": self.help_count,
            "abandonments": self.abandon_count,
            "running": self.running,
            "groups": {g: {"total": sum(1 for a in self.people if a.group == g),
                           "evacuated": self.count(EVACUATED, g),
                           "deaths": self.count(INCAPACITATED, g),
                           "trapped": self.count_trapped(g)} for g in PROFILES},
        }

    def snapshot(self, smoke_resolution=2):
        """JSON-serialisable state for the web front end (agents, fire, visibility field)."""
        k = self.extinction
        if smoke_resolution > 1:
            h, w = k.shape
            hh, ww = h // smoke_resolution, w // smoke_resolution
            k = k[:hh * smoke_resolution, :ww * smoke_resolution] \
                .reshape(hh, smoke_resolution, ww, smoke_resolution).mean(axis=(1, 3))
        return {
            "stats": self.stats(),
            "agents": [{"id": a.unique_id, "x": a.pos[0], "y": a.pos[1], "group": a.group,
                        "state": a.state, "aware": a.aware,
                        "helping": a.helpee.unique_id if a.helpee else None,
                        "helped_by": a.helper.unique_id if a.helper else None,
                        "fed": round(a.fed / a.profile.fed_threshold, 3),
                        "trapped": self.is_trapped(a),
                        "fleeing": a.fleeing,
                        "speed": round(a.speed, 2),
                        "target": self.building.exit_names[a.target] if a.target is not None else None}
                       for a in self.people if a.state != EVACUATED],
            "fire": [list(c) for c in self.fire.burning_cells()],
            "smoke_extinction": np.round(k, 2).tolist(),
            "smoke_resolution": smoke_resolution,
            # None when the building has no detection system in this scenario
            "detectors_on": self.detector_on.tolist() if self.p["alarm_mode"] == "detector" else None,
        }

    def layout(self):
        return self.building.to_dict(CELL_SIZE_M)


def dilate(mask, r):
    """Cells within Chebyshev distance r of a True cell."""
    out = mask.copy()
    h, w = mask.shape
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx == 0 and dy == 0:
                continue
            out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] |= \
                mask[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


# ==================================================================== static, cached per plan
class _StaticData:
    """Geometry-only data (line of sight, exit visibility) – computed once per floor plan."""

    def __init__(self, rows):
        self.building = Building(list(rows))
        self.wall = (self.building.grid == WALL).tolist()
        self.line_of_sight = lru_cache(maxsize=500_000)(self._los)
        self.exit_centres = []
        self.exit_masks = []
        b = self.building
        for cells in b.exits:
            cx = sum(c[0] for c in cells) / len(cells)
            cy = sum(c[1] for c in cells) / len(cells)
            self.exit_centres.append((cx, cy))
            mask = np.zeros(b.grid.shape, dtype=bool)
            for x, y in zip(*np.nonzero(b.walkable)[::-1]):
                mask[y, x] = any(self._los(int(x), int(y), ex, ey) for ex, ey in cells)
            self.exit_masks.append(mask)

    def _los(self, x0, y0, x1, y1):
        """Bresenham line between cell centres; walls on the way block the view."""
        if x0 == x1 and y0 == y1:
            return True
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        x, y = x0, y0
        wall = self.wall
        while True:
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy
            if x == x1 and y == y1:
                return True
            if wall[y][x]:
                return False


@lru_cache(maxsize=16)
def _static_data(rows):
    return _StaticData(rows)
