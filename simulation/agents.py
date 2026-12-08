"""Evacuee agent.

Two time scales are used:
* every step (0.25 s) – `step()`: pre-movement countdown and movement on the grid;
* every hazard tick (1 s) – `expose()` and `decide()`: dose accumulation, perception,
  communication, assistance and exit choice. Human decisions do not need a finer resolution
  and this keeps the model fast enough for many repetitions.

Behavioural assumptions (see docs/ODD.md, "Design concepts"):
* No "panic". Research on human behaviour in fire (Fahy, Proulx & Aiman 2012; Drury et al.)
  shows that non-adaptive, irrational flight is rare; delays, information seeking and helping
  are the dominant behaviours. They are represented by the pre-movement time, communication
  and assistance.
* Self-preservation first: a helper abandons the person they assist when their own dose
  approaches a dangerous level.
"""
import math

import mesa
import numpy as np

from . import toxicity
from .navigation import MOVES, can_move, local_distance
from .parameters import (EVACUATED, INCAPACITATED, MOVING, PROFILES, TIME_STEP_S, WAITING)


def chebyshev(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


class Evacuee(mesa.Agent):
    def __init__(self, model, group, pos):
        super().__init__(model)
        p = model.p
        r = model.random
        self.group = group
        self.profile = prof = PROFILES[group]
        self.pos = pos
        self.state = WAITING

        # individual characteristics sampled from the group distributions
        speed = r.gauss(prof.speed_mean, prof.speed_sd)
        self.speed = min(max(speed, prof.speed_min), prof.speed_max)
        self.premove_s = prof.premove_median_s * math.exp(prof.premove_sigma * r.gauss(0.0, 1.0))
        self.premove_left = self.premove_s
        self.altruist = prof.can_help and r.random() < p["helping_propensity"]

        all_exits = set(range(len(model.building.exits)))
        self.known_exits = set(all_exits) if r.random() < prof.knows_all_exits \
            else {model.building.main_exit}
        self.blocked_exits = set()
        self.target = None

        self.aware = False
        self.aware_time = None
        self.cue = None                  # "alarm", "warning", "fire", "smoke", "helper"
        self.dose_smoke = 0.0            # injury dose from smoke
        self.dose_fire = 0.0             # injury dose from the heat of nearby flames
        self.budget = 0.0                # accumulated movement in cells
        self.stuck = 0                   # consecutive steps without moving
        self.distance_m = 0.0
        self.start_time = None
        self.evacuation_time = None
        self.incapacitation_time = None
        self.exit_used = None

        self.helper = None
        self.helpee = None
        self.help_wait = 0.0
        self.help_approach = 0.0
        self.received_help = False
        self.gave_help = False
        self.abandoned = False
        self.declined = set()            # people this helper failed to reach (not tried again)
        self.approach_field = None
        self.intent = None               # (cell, length) chosen in the current step
        self.dose_rate = 0.0             # increase of FED / threshold per second in the last tick
        self.fleeing = False             # trapped and injured: moving away from the fire

    # ================================================================ helpers
    @property
    def active(self):
        return self.state in (WAITING, MOVING)

    @property
    def fed(self):
        """Total injury dose (see toxicity.py)."""
        return self.dose_smoke + self.dose_fire

    def fed_fraction(self):
        return self.fed / self.profile.fed_threshold

    def local_extinction(self):
        x, y = self.pos
        return self.model.extinction[y, x]

    def free_speed(self):
        """Walking speed [m/s] after the effect of smoke (smoke level table)."""
        v = self.speed
        if self.helpee is not None:
            v = min(v, max(self.helpee.speed, self.helpee.profile.assisted_speed))
        return v * toxicity.smoke_speed_factor(self.local_extinction())

    # ================================================================ 1 s tick
    def expose(self, dt):
        """Adds the injury dose from smoke and from nearby flames (tables in toxicity.py)."""
        m = self.model
        x, y = self.pos
        before = self.fed_fraction()
        # the survival times of the tables can be scaled (sensitivity analysis); 1 = as in the tables
        self.dose_smoke += dt * toxicity.smoke_dose_rate(m.extinction[y, x]) / m.p["smoke_survival_factor"]
        self.dose_fire += dt * toxicity.flame_dose_rate(m.fire.flame_distance[y, x]) / m.p["flame_survival_factor"]
        self.dose_rate = (self.fed_fraction() - before) / dt
        if self.fed >= self.profile.fed_threshold:
            self._incapacitate()

    def decide(self):
        if not self.active:
            return
        self._perceive()
        if not self.aware:
            return
        self._communicate()
        self._update_help()
        self._choose_exit()

    # ---------------------------------------------------------------- perception
    def _perceive(self):
        m = self.model
        p = m.p
        x, y = self.pos
        k = self.local_extinction()
        if not self.aware or self.premove_left > p["direct_cue_premove_s"]:
            if k >= p["smoke_cue_extinction"]:
                self.become_aware("smoke")
            else:
                v_obj = toxicity.object_visibility(k)
                if m.fire_visible(x, y, v_obj):
                    self.become_aware("fire")
        # exit signs are illuminated and seen farther than ordinary objects
        v_sign = toxicity.sign_visibility(k)
        for e in range(len(m.building.exits)):
            if m.exit_visible(e, x, y, v_sign):
                self.known_exits.add(e)
                if m.exit_blocked_by_fire[e]:
                    self.blocked_exits.add(e)
        for e in list(self.known_exits):
            if math.isinf(m.distance_maps[e][y, x]):
                self.blocked_exits.add(e)

    def become_aware(self, cue):
        """The agent receives a cue. Direct cues and warnings shorten the pre-movement time."""
        p = self.model.p
        if not self.aware:
            self.aware = True
            self.aware_time = self.model.time_s
            self.cue = cue
            if cue == "warning":
                self.premove_left *= p["warned_premove_factor"]
        if cue in ("fire", "smoke", "helper"):
            self.premove_left = min(self.premove_left, p["direct_cue_premove_s"])
            if cue == "helper":
                self.premove_left = 0.0

    # ---------------------------------------------------------------- communication
    def _communicate(self):
        m = self.model
        # only people who are already leaving or saw the danger themselves alert others;
        # someone who has merely been told keeps finishing their pre-movement activities
        alerts = self.state == MOVING or self.cue in ("fire", "smoke")
        for other in m.neighbours(self, m.p["communication_radius_m"]):
            if alerts and not other.aware:
                other.become_aware("warning")
            known = self.known_exits | other.known_exits
            blocked = self.blocked_exits | other.blocked_exits
            self.known_exits, other.known_exits = set(known), set(known)
            self.blocked_exits, other.blocked_exits = set(blocked), set(blocked)

    # ---------------------------------------------------------------- assistance
    def _update_help(self):
        m = self.model
        p = m.p
        # the dependent waits for an approaching helper only for a limited time
        if self.helper is not None and chebyshev(self.pos, self.helper.pos) > 1:
            self.help_wait += 1.0
            if self.help_wait > p["help_wait_timeout_s"]:
                self.helper.declined.add(self.unique_id)
                self.helper.release_help()
            return
        if self.helpee is None:
            if self.altruist and self.state == MOVING:
                self._offer_help()
            return
        # self-preservation: abandon when own dose becomes dangerous
        if self.fed_fraction() > p["help_abandon_fed"]:
            self.abandoned = True
            m.abandon_count += 1
            self.release_help()
        elif chebyshev(self.pos, self.helpee.pos) > 1:
            self.help_approach += 1.0
            if self.help_approach > p["help_wait_timeout_s"]:
                self.declined.add(self.helpee.unique_id)
                self.release_help()
            else:
                radius = int(2 * p["help_search_radius_m"] / m.p_cell_size)
                self.approach_field = local_distance(m.walkable, self.helpee.pos, radius)

    def _offer_help(self):
        m = self.model
        p = m.p
        if self.fed_fraction() > p["help_abandon_fed"] / 2 or self.local_extinction() > p["help_max_extinction"]:
            return
        candidates = [a for a in m.neighbours(self, p["help_search_radius_m"])
                      if a.profile.needs_help and a.helper is None and a.aware
                      and a.unique_id not in self.declined]
        if not candidates:
            return
        helpee = min(candidates, key=lambda a: chebyshev(self.pos, a.pos))
        radius = int(2 * p["help_search_radius_m"] / m.p_cell_size)
        field, x0, y0 = local_distance(m.walkable, helpee.pos, radius)
        x, y = self.pos
        if not (0 <= x - x0 < field.shape[1] and 0 <= y - y0 < field.shape[0]) \
                or math.isinf(field[y - y0, x - x0]):
            self.declined.add(helpee.unique_id)
            return
        self.approach_field = (field, x0, y0)
        self.helpee, helpee.helper = helpee, self
        self.help_approach = 0.0
        helpee.help_wait = 0.0
        helpee.received_help = True
        helpee.become_aware("helper")
        self.gave_help = True
        m.help_count += 1

    def release_help(self):
        if self.helpee is not None:
            self.helpee.helper = None
            self.helpee = None
        if self.helper is not None:
            self.helper.helpee = None
            self.helper = None

    # ---------------------------------------------------------------- exit choice
    def _choose_exit(self):
        m = self.model
        x, y = self.pos
        if self.helper is not None:
            self.known_exits |= self.helper.known_exits
            self.blocked_exits |= self.helper.blocked_exits
            if self.helper.target is not None:
                self.target = self.helper.target
                return
        v = max(self.free_speed(), 0.1)

        def estimated_time(e):
            # FDS+Evac-style estimate: walking time or the time until everybody already heading
            # to this exit and closer to it has passed the door, whichever is longer
            d = m.distance_maps[e][y, x]
            ahead = int(np.searchsorted(m.exit_queue[e], d))
            return max(d / v, ahead / m.exit_capacity[e])

        for options in (self.known_exits - self.blocked_exits, self.known_exits,
                        set(range(len(m.building.exits)))):
            reachable = [e for e in options if not math.isinf(m.distance_maps[e][y, x])]
            if reachable:
                best = min(reachable, key=estimated_time)
                if (self.target not in reachable or estimated_time(best)
                        < (1.0 - m.p["exit_switch_margin"]) * estimated_time(self.target)):
                    self.target = best
                return
        self.target = None                 # no route – trapped
        # a trapped person who starts to be injured moves away from the fire (see _plan_flee)
        if self.dose_rate > m.p["flee_dose_rate"]:
            self.fleeing = True

    def _incapacitate(self):
        m = self.model
        self.state = INCAPACITATED
        self.incapacitation_time = m.time_s
        self.release_help()
        m.remove_from_grid(self)

    # ================================================================ every step
    def step(self):
        self.intent = None
        if not self.active:
            return
        if self.state == WAITING:
            if self.helper is not None or (self.aware and self.premove_left <= 0.0):
                self.state = MOVING
                self.start_time = self.model.time_s
            elif self.aware:
                self.premove_left -= TIME_STEP_S
                return
            else:
                return
        if self.helper is not None:
            return                          # moved together with the helper
        if self.target is None:
            self._choose_exit()
        if self.target is None:            # trapped: no route to any exit
            self.intent = self._plan_flee() if self.fleeing else None
            return
        self.fleeing = False               # a route has reopened – back to the evacuation
        self.intent = self._plan_move()

    def _plan_flee(self):
        """Trapped and injured: step to the neighbouring cell that is safer – farther from the fire
        (walking distance, walls respected) and with less smoke. The person stops where no
        neighbouring cell is safer, e.g. at the far end of a room."""
        m = self.model
        self.budget += self.free_speed() * TIME_STEP_S / m.p_cell_size
        if self.budget < 1.0 or m.refuge_field is None:
            return None
        x, y = self.pos
        here = m.safety(x, y)
        best = None
        for dx, dy, length in MOVES:
            new = (x + dx, y + dy)
            if not can_move(m.walkable, x, y, dx, dy) or m.occupant(new) is not None:
                continue
            score = m.safety(*new)
            if score > here + 1e-6 and (best is None or score > best[0]):
                best = (score, new, length)
        if best is None:
            self.budget = min(self.budget, 1.0)
            return None
        return best[1], best[2]

    def _plan_move(self):
        """Phase 1 of the parallel update: choose a target cell using the occupancy at the
        beginning of the step. The model resolves conflicts and executes the moves."""
        m = self.model
        cell = m.p_cell_size
        if self.helpee is not None and chebyshev(self.pos, self.helpee.pos) > 1:
            self.budget = min(self.budget + self.speed * TIME_STEP_S / cell, 1.0)
            return self._approach_cell(self.helpee.pos)
        self.budget += self.free_speed() * TIME_STEP_S / cell
        if self.budget < 1.0:
            return None
        if m.is_exit(self.pos):
            # passing through the doorway takes one cell of walking; then the person is outside
            self._evacuate(self.pos)
            return None
        move = self._choose_cell()
        if move is None:
            self.blocked()
        return move

    def blocked(self):
        """Could not move although ready (jam or lost conflict). A person standing in a jam
        needs the time of one step to move into space that becomes free (start-up delay)."""
        self.stuck += 1
        self.budget = 0.0 if self.model.p["jam_restart_delay"] else min(self.budget, 1.0)

    def execute_move(self, new, length, mode=None):
        """Phase 2 of the parallel update: the move granted by the model."""
        self.stuck = 0
        self.budget -= length
        if mode == "regroup":
            # the helper spends the step guiding the assisted person behind itself
            helpee = self.helpee
            self.model.move_agent(helpee, new)
            helpee.distance_m += length * self.model.p_cell_size
            return
        self._go(new, length)

    def _choose_cell(self):
        """Floor-field rule (Kirchner & Schadschneider 2002): among free neighbouring cells that
        bring the agent closer to the exit choose j with probability ~ exp(k_S * rate_j), where
        rate_j is the distance gained per distance walked (1 for a step straight to the exit).
        Normalising by the step length prevents zig-zag diagonal walking in wide corridors."""
        m = self.model
        x, y = self.pos
        field = m.distance_maps[self.target]
        here = field[y, x]
        # the own cell can have no route left (e.g. the fire has just reached it) while a neighbour
        # still has one: then every step to such a neighbour counts as a straight step to the exit
        cut_off = math.isinf(here)
        better, sideways, swap = [], [], None
        for dx, dy, length in MOVES:
            if not can_move(m.walkable, x, y, dx, dy):
                continue
            new = (x + dx, y + dy)
            if cut_off:
                if math.isinf(field[new[1], new[0]]):
                    continue
                gain = length * m.p_cell_size
            else:
                gain = here - field[new[1], new[0]]
            occupant = m.occupant(new)
            if occupant is not None:
                # the assisted person stands in front of the helper (e.g. in a narrow passage)
                if occupant is self.helpee and gain > 1e-9:
                    swap = (new, length)
                continue
            if gain > 1e-9:
                # rate of approach: metres gained per metre walked (1 = straight towards the exit)
                better.append((gain / (length * m.p_cell_size), new, length))
            elif gain > -0.5 * m.p_cell_size:
                sideways.append((gain, new, length))
        if self.helpee is not None:
            # a helper only takes steps after which the assisted person can still follow
            better = [c for c in better if self._pair_can_follow(c[1])]
            sideways = [c for c in sideways if self._pair_can_follow(c[1])]
            if not better:
                if swap is not None:
                    return swap            # helper and assisted person change places
                regroup = self._regroup_cell()
                if regroup is not None:
                    return regroup         # the assisted person first steps behind the helper
        if better:
            ks = m.p["floor_field_sensitivity"]
            top = max(g for g, _, _ in better)
            weights = [math.exp(ks * (g - top)) for g, _, _ in better]
            _, new, length = m.random.choices(better, weights)[0]
            return new, length
        # blocked by others: after a while try to step around the jam
        if sideways and self.stuck >= 4 and m.random.random() < 0.5:
            _, new, length = m.random.choice(sideways)
            return new, length
        return None

    def _pair_can_follow(self, new):
        """After the helper moves to `new`, can the assisted person keep up with it?"""
        m = self.model
        hx, hy = self.helpee.pos
        if chebyshev((hx, hy), new) <= 1:
            return True
        x, y = self.pos
        return chebyshev((hx, hy), (x, y)) <= 1 and can_move(m.walkable, hx, hy, x - hx, y - hy)

    def _regroup_cell(self):
        """A free cell next to the helper into which the assisted person can step and which is
        closer to the exit than its current cell (e.g. around the corner of a piece of furniture)."""
        m = self.model
        field = m.distance_maps[self.target]
        hx, hy = self.helpee.pos
        best = None
        for dx, dy, length in MOVES:
            c = (hx + dx, hy + dy)
            if (c == self.pos or chebyshev(c, self.pos) > 1 or m.occupant(c) is not None
                    or not can_move(m.walkable, hx, hy, dx, dy)):
                continue
            if field[c[1], c[0]] < field[hy, hx] and (best is None or field[c[1], c[0]] < best[0]):
                best = (field[c[1], c[0]], c, length)
        return None if best is None else (best[1], best[2], "regroup")

    def _approach_cell(self, goal):
        """The helper walks around obstacles towards the person it is going to assist."""
        m = self.model
        if self.budget < 1.0 or self.approach_field is None:
            return None
        field, x0, y0 = self.approach_field
        hh, ww = field.shape

        def value(c):
            cx, cy = c[0] - x0, c[1] - y0
            return field[cy, cx] if 0 <= cx < ww and 0 <= cy < hh else math.inf

        x, y = self.pos
        here = value(self.pos)
        options = []
        for dx, dy, length in MOVES:
            new = (x + dx, y + dy)
            if new != goal and can_move(m.walkable, x, y, dx, dy) and m.occupant(new) is None:
                v = value(new)
                if v < here:
                    options.append((v, new, length))
        if not options:
            return None
        _, new, length = min(options)
        return new, length

    def _go(self, new, length):
        """Moves to `new`; an assisted person follows into the vacated cell."""
        m = self.model
        old = self.pos
        helpee = self.helpee
        if helpee is not None and m.occupant(new) is helpee:
            # the pair changes places: the helper takes the lead, the assisted person steps back
            m.swap_agents(self, helpee)
            self.distance_m += length * m.p_cell_size
            helpee.distance_m += length * m.p_cell_size
            return
        m.move_agent(self, new)
        self.distance_m += length * m.p_cell_size
        if helpee is not None and chebyshev(helpee.pos, old) <= 1 and chebyshev(helpee.pos, new) > 0:
            if m.occupant(old) is None and can_move(m.walkable, *helpee.pos, old[0] - helpee.pos[0], old[1] - helpee.pos[1]):
                step_len = math.dist(helpee.pos, old)
                m.move_agent(helpee, old)
                helpee.distance_m += step_len * m.p_cell_size
                if helpee.start_time is None:
                    helpee.start_time = m.time_s
                    helpee.state = MOVING

    def _evacuate(self, cell):
        m = self.model
        self.state = EVACUATED
        self.evacuation_time = m.time_s
        self.exit_used = m.building.exit_names[m.building.exit_of_cell[cell]]
        helpee = self.helpee
        self.release_help()
        m.remove_from_grid(self)
        # the assisted person is right behind the helper and steps into the doorway
        if helpee is not None and helpee.active and chebyshev(helpee.pos, cell) <= 1 and m.occupant(cell) is None:
            step_len = math.dist(helpee.pos, cell)
            m.move_agent(helpee, cell)
            helpee.distance_m += step_len * m.p_cell_size
            helpee.state = MOVING

    # ================================================================ output
    def report(self):
        return {
            "id": self.unique_id,
            "group": self.group,
            "final_state": self.state,
            "speed_ms": round(self.speed, 3),
            "premovement_s": round(self.premove_s, 1),
            "aware_time_s": self.aware_time,
            "cue": self.cue,
            "start_time_s": self.start_time,
            "evacuation_time_s": self.evacuation_time,
            "incapacitation_time_s": self.incapacitation_time,
            "dose_smoke": round(self.dose_smoke, 4),
            "dose_fire": round(self.dose_fire, 4),
            "fled_from_fire": self.fleeing,
            "received_help": self.received_help,
            "gave_help": self.gave_help,
            "abandoned_helpee": self.abandoned,
            "exit": self.exit_used,
            "distance_m": round(self.distance_m, 1),
        }
