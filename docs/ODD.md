# Model description (ODD protocol)

Description of the fire evacuation model following the ODD protocol (Overview, Design concepts,
Details; Grimm et al. 2006, 2020). Parameter values and their sources are listed in
`simulation/parameters.py`.

## 1. Purpose and patterns

The model estimates how the composition of the population (adults, children, elderly people,
people with disabilities), the fire scenario, the alarm system and mutual assistance affect the
outcome of the evacuation of one building floor: evacuation time, number of survivors and number
of casualties. It is meant for comparing scenarios, not for certifying a real building.

Patterns the model must reproduce (see section 7):
* free walking speed in a corridor (RiMEA test 1) and around corners (RiMEA test 6),
* specific flow through doors comparable with laboratory data,
* evacuation time roughly proportional to the inverse of the total exit width (RiMEA test 9),
* evacuation time dominated by the pre-movement phase, as reported in the evacuation literature.

## 2. Entities, state variables and scales

| Entity | State variables |
|---|---|
| Cell (0.4 m × 0.4 m) | type (floor, wall, door, furniture, exit), smoke detector (yes/no), burning, smoke (extinction coefficient K [1/m]), distance to the nearest flames [m] |
| Fire | set of burning cells (burning area [m²]) |
| Evacuee (agent) | group, position, state (waiting, moving, evacuated, incapacitated), free walking speed, pre-movement time, awareness and cue, known / blocked exits, target exit, injury dose from smoke and from flames, helper / helpee links |
| Smoke detector | position, responded to smoke (yes/no) |
| Model | time, alarm time, floor fields (distance to every exit), exit queues |

Scales: 1 cell = 0.4 m (maximum density 6.25 persons/m², standard for pedestrian cellular
automata), 1 step = 0.25 s (maximum speed 1.6 m/s). Hazards, perception and decisions are
updated every 1 s; movement every step.

### 2.1 Default building (`ring_corridor`)

A single storey of a public building, 30.0 m × 26.0 m (75 × 65 cells), without assigned room
functions. Walls are one cell (0.4 m) thick. The plan is `simulation/layouts/ring_corridor.txt`
(legend in `simulation/building.py`); it is generated and checked by
`simulation/layouts/make_ring_corridor.py`.

* **Circulation:** a 2.4 m wide ring corridor around the central room R1, two side vestibules
  (2.4 m) leading to the west and east exits, and a lobby (11.6 m × 4.8 m) open to the corridor
  and leading to the main exit. Every room door opens onto the ring, so two directions of escape
  are available from every door.
* **Rooms (net interior):** R1 11.6 × 6.4 m (74 m², centre, 2 doors 1.2 m placed diagonally);
  R2 19.6 × 7.6 m (149 m², north, one double-leaf door 2.4 m); R3 9.2 × 7.6 m (70 m², north-east,
  door 1.2 m); R4–R7 5.6 × 4.4 m (25 m² each, side bands, doors 0.8 m); R8 and R9 8.4 × 4.8 m
  (40 m², south corners, doors 1.2 m).
* **Exits:** south (main, through the lobby, 2.0 m), west (1.6 m), east (1.2 m).
* **Furniture** (rectangular, grid-aligned, impassable): rows of tables with a central aisle in
  R2; table groups and cabinets in R1 and R3; desks, cabinets and small tables in R4–R7 (different
  arrangement in each); shelving in R8; a counter and a row of cubicles in R9; a counter and a
  bench in the lobby. Chairs are not modelled (assumed to be pushed aside by occupants).
  Furniture is also fuel: it ignites more easily and burns more intensely than floor (6.1).
* **Smoke detectors:** 27 on the ceiling, marked `C` in the plan (6.4).
* The generator checks the plan: no walls inside rooms, closed outline except exits, every free
  cell connected to an exit, no doorway blocked by furniture, no point of a room farther than
  4.5 m from a detector.

## 3. Process overview and scheduling

Every step (0.25 s):
1. Every 1 s:
   1. the fire spreads to neighbouring cells, burning cells release smoke, smoke spreads to
      neighbouring cells, the distance to the flames is spread from the burning cells;
   2. floor fields are recomputed every 2 s (burning cells are impassable, smoke and flames
      increase the route cost);
   3. exit queues and exits blocked by fire are updated; smoke detectors and the alarm are evaluated;
   4. every person accumulates injury dose and may be incapacitated;
   5. in random order (Mesa `AgentSet.shuffle_do`), every person perceives, communicates,
      decides about assistance and chooses an exit.
2. Movement, parallel update (Mesa `shuffle_do("step")` + conflict resolution):
   1. every person counts down pre-movement or chooses a target cell using the occupancy at the
      beginning of the step;
   2. conflicts (several people wanting the same cell) are resolved with friction; winners move;
      an assisted person follows the helper into the vacated cell.
3. Data are collected every 1 s (Mesa `DataCollector`). The run ends when nobody is left inside
   or after the time limit (600 s).

## 4. Design concepts

* **Basic principles.** Pedestrian movement: floor-field cellular automaton (Burstedde et al.
  2001; Kirchner & Schadschneider 2002) with friction (Kirchner et al. 2003). Fire: probabilistic
  cellular automaton calibrated to the t-squared design fires. Smoke: exchange between neighbouring
  cells. Effects of smoke and flames: tables (smoke levels, flame zones) read off published
  relations – visibility (Jin), walking speed in smoke (Frantzich & Nilsson, Fridolf et al.) and the
  dose method described in the FDS+Evac guide; no standards behind a paywall are needed.
* **No "panic".** Studies of human behaviour in fire show that irrational flight is rare; delays,
  information seeking and helping dominate (Fahy, Proulx & Aiman 2012). These are represented
  explicitly; there is no random "panic" movement.
* **Emergence.** Queues at doors, use of exits, evacuation curves and casualties emerge from
  individual rules.
* **Adaptation.** People re-evaluate the exit every second (walking time vs. queue), avoid smoke
  and flames, abandon blocked exits, and change their route when exits are cut off.
* **Objectives.** Reach any exit quickly; own survival has priority over helping others.
* **Sensing.** Line of sight (walls block it); range limited by the visibility of the smoke level
  at the own position (separately for illuminated exit signs and for objects/flames). Smoke of
  level "lekki" or denser at the own position is noticed. Smoke detectors sense the smoke in their
  cell.
* **Interaction.** Voice communication within 4 m and in line of sight: warning others (only by
  people already leaving or who saw the danger) and sharing knowledge of exits and blocked exits;
  assistance of dependent people by adults; competition for space (exclusion, conflicts).
* **Stochasticity.** Initial positions, fire origin (if not fixed), individual speeds and
  pre-movement times, altruism, spread direction of the fire, ignition of furniture, movement
  choices and conflict resolution. All random numbers come from one seed, so every run is
  reproducible.
* **Observation.** Time series (people inside, evacuated, incapacitated, trapped, burning area, conditions
  at the occupants) and per-person records (times, dose, exit, help received/given). People still
  inside are split into *trapped* (alive, fire cuts them off from every exit) and *remaining*
  (a route exists but they have not left yet). The survival rate counts evacuated people only, so
  trapped people are not counted as survivors.

## 5. Initialisation

The plan is read from `simulation/layouts/<name>.txt`. The fire starts in a random cell of a
room (not in the corridor or lobby) unless `fire_origin` is given. People are placed at random on
free floor cells at least 2 m from the fire origin. Each person draws a free walking speed
(truncated normal) and a pre-movement time (log-normal) from the group profile, knowledge of all
exits with a group-specific probability (otherwise only the main entrance is known) and, for
adults, willingness to help.

Scenario presets (one definition for the web page, `experiments.py` and `spatial_maps.py`) are in
`simulation/scenarios.py`. The worst case combines a fast fire (`fire_speed` = 2) starting in the
lobby in front of the main exit, locked side exits (west and east) and no alarm system.

## 6. Submodels

### 6.1 Fire
The fire is a probabilistic cellular automaton; the heat release rate is not computed. Every
second, each cell touching a burning cell (4-neighbourhood; walls do not burn) catches fire with
probability 0.5% if it is floor and 2.5% if it is furniture (`fire_spread_floor`,
`fire_spread_furniture`), multiplied by `fire_speed` (1 = medium, 2 = fast fire). Burning cells keep
burning until the end of the run (10 min is shorter than the burn-out time of a typical fuel
load), and the fire stops growing at 20 m² (`fire_max_area_m2`, ventilation / fuel limit).

The burning area of a randomly spreading front grows with the square of time, as in the
t-squared design fires of fire engineering. The two probabilities were calibrated so that the
median burning area follows the medium t-squared fire (α = 0.0117 kW/s², expressed as the number
of 250 kW/m² floor cells; e.g. 5 vs 4.2 cells after 2 min, 36 vs 38 cells after 6 min), and with
`fire_speed` = 2 the fast one (α = 0.0469 kW/s²). A test keeps the model within a factor of 2 of
both curves.

### 6.2 Smoke
Smoke is stored directly as its extinction coefficient K [1/m]. Three rules are applied every
second:

1. **Release.** Every burning cell adds 1.8 1/m of smoke to its own cell; burning furniture adds
   twice as much (`furniture_intensity`). This corresponds to a floor cell (0.16 m²) burning at
   250 kW/m² (EN 1991-1-2) into a 3 m high air column, with a soot yield of 0.05 and a specific
   extinction of soot of 8.7 m²/g (Mulholland & Croarkin 2000).
2. **Spreading.** 20 times a second each cell exchanges 20% of the difference with every open
   neighbour, so smoke flows from fuller to emptier cells; walls stop it. The smoke front advances
   at about 0.3–1 m/s, like a ceiling jet.
3. **Losses.** Every second 0.2% of the smoke leaks away and 50% of the smoke in open exit cells
   escapes outside.

Each cell is one well-mixed air column (no upper smoke layer – conservative for occupants). Tests
check that, without losses, the smoke in the building equals the smoke released. Heat is not
modelled as a separate quantity: in a fire of up to 20 m² hot gases are dangerous only a few
metres from the flames, which the flame zones (6.3) represent.

### 6.3 Effects of smoke and flames
**Smoke levels.** The effects of smoke are read from one table (`toxicity.SMOKE_LEVELS`):

| Smoke level | K [1/m] | Exit sign seen up to | Object seen up to | Walking speed | Survival time |
|---|---|---|---|---|---|
| brak | < 0.1 | 30 m | 30 m | 100% | no injury |
| lekki | 0.1–0.5 | 30 m | 10 m | 100% | no injury |
| średni | 0.5–2 | 8 m | 3 m | 90% | 240 min |
| gęsty | 2–5 | 2.5 m | 1 m | 75% | 90 min |
| bardzo gęsty | 5–10 | 1 m | 0.5 m | 40% | 30 min |
| skrajny | ≥ 10 | 0.5 m | 0.3 m | 20% | 15 min |

The values were read off published relations at a representative K of each level: visibility of
signs 8/K and of objects 3/K (Jin 1978), walking speed in smoke (Frantzich & Nilsson 2003; Fridolf
et al. 2014, as used in FDS+Evac), survival time from the dose method described in the FDS+Evac
guide (Korhonen 2017) for smoke whose toxic gases are a fixed share of the soot. They are model
assumptions and the smoke release rate is varied in the sensitivity analysis.

**Flame zones.** The distance to the nearest burning cell is spread from the burning cells to their
neighbours (a side step adds 0.4 m, a diagonal step 0.56 m; walls stop it, so there is no harm
behind a wall). The survival time by distance is: up to 0.8 m – 15 s, up to 2 m – 30 s, up to
3 m – 1 min; farther away the flames do no harm.

**Injury dose.** Every second a person receives (1 s / survival time) for the smoke and for the
flames; the person is incapacitated when the sum reaches the threshold of their group: adults 1.0,
children 0.5, people with disabilities 0.5, elderly 0.3 (0.3 is the value commonly used for
susceptible people). Incapacitated people are counted as casualties ("deaths" in the statistics).

### 6.4 Smoke detectors and alarm
The detectors are part of the plan: 27 ceiling detectors marked with `C` in
`simulation/layouts/ring_corridor.txt` (placed by `make_ring_corridor.py`). In every room and in
the ring corridor the smallest number of detectors was chosen so that no point of the room is
farther than 4.5 m from a detector (about one detector per 6 m × 6 m): 4 in the north hall, 3 in
the north-east room, 1 in each 25 m² side room, 2 in R1, 2 in each south corner room and 10 in the
corridor, vestibules and lobby. The generator checks this rule. Plans without `C` get one detector
in the centre of each room.

A detector responds when it has sensed smoke of level "lekki" or denser (K ≥ 0.1 1/m) in its cell
for 30 s without a break (`detector_confirm_s`; a short puff of smoke does not set it off; real
optical detectors respond earlier, at about 0.02–0.05 1/m and within seconds, so this is cautious)
and then stays on. The alarm sounds 10 s after the first detector responds. Alternatives: alarm
at a fixed time, or no alarm (`alarm_mode = "none"`, a building without a detection system).

### 6.5 Perception, awareness and pre-movement
A person becomes aware through the alarm, a warning from a neighbour, seeing flames or noticing
smoke. After a warning the remaining pre-movement time is halved; after a direct cue it is at most
10 s; a person approached by a helper starts at once.

### 6.6 Exit choice
Among known, not blocked, reachable exits the person picks the one with the smallest estimated
time max(d / v, n_ahead / (1.3 P/(m s) · width)), where d is the smoke- and fire-weighted route
length and n_ahead the number of people already heading to the exit and closer to it (as in
FDS+Evac). A new exit is chosen only if it is 20% better (hysteresis). When no exit can be
reached (burning cells cut off every route) the person is reported as trapped; it checks the
routes again every second and resumes the evacuation if one reopens. A trapped person stays where
it is until it starts to be injured (its injury dose grows by more than 10⁻⁴ of its threshold per second,
`flee_dose_rate`); from then on it moves away from the hazard: at every move it steps to the free
neighbouring cell with the highest safety s = d_fire − 2 m · K (walking distance from the nearest
burning cell, walls respected, minus a smoke penalty; `flee_smoke_weight`), and stops where no
neighbouring cell is safer – usually at the far end of a room or corridor.

### 6.7 Movement
A person accumulates v · Δt of walking; when one cell length is available, a free neighbouring
cell that brings it closer to the exit is chosen with probability ∝ exp(k_S · r_j), where r_j is
the distance gained per distance walked (k_S = 10). Diagonal moves cost √2. Targets are chosen
from the occupancy at the beginning of the step (parallel update). In conflicts, with probability
μ = 0.85 nobody moves (friction), otherwise one random winner moves. A person blocked in a jam
restarts from zero accumulated movement. Passing through an exit door takes one cell of walking.
μ was calibrated so that the specific flow through a 1.2 m door is about 1.9 P/(m s).

### 6.8 Assistance
An adult who is moving, is willing to help (probability `helping_propensity`), is in smoke with
K ≤ 1.0 1/m and whose own injury dose is at most 15% of its threshold looks for the nearest aware child,
elderly person or person with a disability within 4 m and in line of sight who has no helper and
can be reached (people it failed to reach before are skipped). The helper walks to the person
(around furniture), then the pair moves together at min(helper speed, max(own, assisted speed))
with the assisted person following the helper. The helper only takes steps after which the
assisted person can follow without cutting a corner; if the assisted person blocks the only way
forward (e.g. in a one-cell passage), the two change places; if no such step exists, the
assisted person first steps into a free cell next to the helper that is closer to the exit. The
helper abandons the person when its own injury dose exceeds 30% of its threshold, or gives up after 30 s
if it cannot reach them; the assisted person waits at most 30 s for an approaching helper.

## 7. Verification and validation

* `tests/` – conservation of people and smoke, reproducibility, no overlap, no walking
  through walls, symmetric help links, sub-model reference values, calibration of the fire spread
  against the medium and fast t-squared fires, the furniture rules, the smoke-level table, flame
  zones through neighbouring cells, smoke detectors (30 s confirmation) and the alarm, trapped
  people. Last complete run on the author's machine: 01.12.2026, Python 3.12, Mesa 3.5.2 – 45
  passed.
* `validation.py` – RiMEA-based tests T1, T6, T7, T9 and the door-flow check (all passed on
  01.12.2026: T1 31.75 s, T9 ratio 1.66, door flow 1.93 P/(m s)); these tests run without fire
  and are not affected by the fire model.
* `experiments.py` – 8 scenarios × 30 runs with common random numbers, plus a one-at-a-time
  sensitivity analysis (×0.5 / ×2, 30 runs each) done twice: on the baseline scenario (evacuation
  time; smoke_exchanges_per_s, communication_radius_m, floor_field_sensitivity,
  smoke_route_penalty, fire_smoke_k_s, detector_extinction, detector_confirm_s, help_abandon_fed,
  fire_spread_floor, fire_spread_furniture, furniture_intensity) and on the worst case (casualties
  and trapped people; the same without the detector parameters, plus smoke_survival_factor and
  flame_survival_factor, which scale the survival times of the smoke-level table and the flame
  zones).
* `spatial_maps.py` – raster maps averaged over runs (occupancy of moving people, injury dose,
  burning frequency, where people who did not leave ended) and zonal statistics by start zone
  (every room, plus the lobby, two vestibules and four arms of the ring corridor; zones never cross
  a wall): evacuation time, share lost, exit choice. Six scenarios × 30 runs,
  exported as ESRI ASCII grids and map figures.

## 8. Main limitations

* single floor, no stairs; smoke is not stratified (conservative for occupants);
* the exchange rule is an approximation of buoyant smoke transport (its rate is uncertain and is
  included in the sensitivity analysis);
* the effects of smoke are read from a table of six levels, so they change in steps; smoke
  toxicity is tied to smoke density (no separate CO and CO2);
* heat is represented only by the flame zones (up to 3 m); a large fire in a closed room that
  heats the whole room is not represented;
* the fire is a probabilistic spread calibrated to design fires, not a combustion model: the heat
  release rate, burn-out and material-specific behaviour are not represented (furniture differs
  from floor only by a 5× higher ignition chance and 2× more smoke);
* incapacitated people are not rescued; group behaviour (families) is limited to helper pairs;
* door and exit widths are quantised to multiples of the 0.4 m cell (e.g. 0.9 m doors cannot be
  represented; 0.8 m or 1.2 m is used instead); door leaves are not modelled;
* behavioural parameters marked [assumption] in `parameters.py` should be varied in the
  sensitivity analysis.

## 9. References

* Boyce K.E., Shields T.J., Silcock G.W.H. (1999) Toward the characterization of building
  occupancies for fire safety engineering: capabilities of disabled people moving horizontally
  and on an incline. Fire Technology 35(1).
* Burstedde C., Klauck K., Schadschneider A., Zittartz J. (2001) Simulation of pedestrian
  dynamics using a two-dimensional cellular automaton. Physica A 295.
* EN 1991-1-2 (Eurocode 1) Actions on structures exposed to fire, Annex E.
* Fahy R.F., Proulx G., Aiman L. (2012) Panic or not in fire: clarifying the misconception.
  Fire and Materials 36.
* Frantzich H., Nilsson D. (2003) Utrymning genom tät rök: beteende och förflyttning. Report 3126,
  Lunds tekniska högskola (English summary: Evacuation experiments in a smoke filled tunnel, 2004).
* Fridolf K., Andrée K., Nilsson D., Frantzich H. (2014) The impact of smoke on walking speed.
  Fire and Materials 38(7), 744–759.
* Fruin J.J. (1971) Pedestrian Planning and Design. Metropolitan Association of Urban Designers
  and Environmental Planners, New York.
* Grimm V. et al. (2020) The ODD protocol for describing agent-based and other simulation models:
  a second update. JASSS 23(2).
* Jin T. (1978) Visibility through fire smoke. J. Fire & Flammability 9.
* Kirchner A., Schadschneider A. (2002) Simulation of evacuation processes using a bionics-inspired
  cellular automaton model for pedestrian dynamics. Physica A 312.
* Kirchner A., Nishinari K., Schadschneider A. (2003) Friction effects and clogging in a cellular
  automaton model for pedestrian dynamics. Phys. Rev. E 67.
* Knoblauch R.L., Pietrucha M.T., Nitzburg M. (1996) Field studies of pedestrian walking speed and
  start-up time. Transportation Research Record 1538, 27–38.
* Korhonen T. (2017) FDS+Evac Technical Reference and User's Guide (FDS 6.5.3, Evac 2.5.2). VTT.
* Larusdottir A.R., Dederichs A.S. (2012) Evacuation of children: movement on stairs and on
  horizontal plane. Fire Technology 48.
* Mulholland G.W., Croarkin C. (2000) Specific extinction coefficient of flame generated smoke.
  Fire and Materials 24.
* PD 7974-6:2019 Human factors: life safety strategies – occupant evacuation, behaviour and condition.
* Purser D.A., McAllister J.L. (2016) Assessment of hazards to occupants from smoke, toxic gases,
  and heat. SFPE Handbook of Fire Protection Engineering, 5th ed.
* RiMEA e.V. Guideline for Microscopic Evacuation Analysis (test cases).
* Ronchi E. et al. (2013) Representation of the impact of smoke on agent walking speeds in
  evacuation models. Fire Technology 49(2).
* Seyfried A. et al. (2009) New insights into pedestrian flow through bottlenecks. Transportation
  Science 43(3).
* Weidmann U. (1993) Transporttechnik der Fussgänger. ETH Zürich.
