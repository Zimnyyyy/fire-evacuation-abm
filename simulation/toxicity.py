"""Effects of smoke and flames on people, given as tables (no equations).

Smoke levels
------------
Smoke in a cell is described by its extinction coefficient K [1/m] (how much light it absorbs per
metre). Its effects on people are read from SMOKE_LEVELS: the level is the last row whose lower
limit K is not above the K of the cell. For each level the table gives

* how far an illuminated exit sign and an ordinary object (e.g. flames, a door) can be seen,
* the share of the free walking speed a person keeps,
* the survival time: how long a person could stay in such smoke before being incapacitated.

The values were read off published relations at a representative K of each level: visibility from
Jin (1978) (signs 8/K, objects 3/K), walking speed from Frantzich & Nilsson (2003) / Fridolf et al.
(2014) as used in FDS+Evac, survival time from the dose method described in the FDS+Evac guide
(Korhonen 2017, freely available from VTT) for smoke whose toxic gases are a fixed share of the soot.
They are model assumptions and are varied in the sensitivity analysis.

Flames
------
Radiant heat of the flames is read from FLAME_ZONES by the distance to the nearest burning cell,
counted through neighbouring cells (walls stop it, see hazards.py).

Injury dose
-----------
Every second a person receives (1 s / survival time) for the smoke and for the flames; the person
is incapacitated when the sum reaches the threshold of their group (1.0 for an adult, lower for
susceptible people).
"""
import math

INF = math.inf

# (name, lowest K [1/m], exit sign seen up to [m], object seen up to [m], walking speed [share],
#  survival time [min])
SMOKE_LEVELS = [
    ("brak",         0.0,  30.0, 30.0, 1.00, INF),
    ("lekki",        0.1,  30.0, 10.0, 1.00, INF),
    ("średni",       0.5,   8.0,  3.0, 0.90, 240.0),
    ("gęsty",        2.0,   2.5,  1.0, 0.75, 90.0),
    ("bardzo gęsty", 5.0,   1.0,  0.5, 0.40, 30.0),
    ("skrajny",     10.0,   0.5,  0.3, 0.20, 15.0),
]
LEVEL_NAMES = [row[0] for row in SMOKE_LEVELS]

# (farthest distance from the flames [m], survival time [min]); farther away the flames do no harm
FLAME_ZONES = [(0.8, 0.25), (2.0, 0.5), (3.0, 1.0)]
FLAME_RANGE_M = FLAME_ZONES[-1][0]


def smoke_level(k):
    """Index of the smoke level (row of SMOKE_LEVELS) for extinction coefficient K [1/m]."""
    level = 0
    for i, row in enumerate(SMOKE_LEVELS):
        if k >= row[1]:
            level = i
    return level


def sign_visibility(k):
    """How far [m] an illuminated exit sign can be seen in smoke K."""
    return SMOKE_LEVELS[smoke_level(k)][2]


def object_visibility(k):
    """How far [m] an ordinary object (flames, a door) can be seen in smoke K."""
    return SMOKE_LEVELS[smoke_level(k)][3]


def smoke_speed_factor(k):
    """Share of the free walking speed kept in smoke K."""
    return SMOKE_LEVELS[smoke_level(k)][4]


def smoke_dose_rate(k):
    """Injury dose per second [1/s] in smoke K."""
    return 1.0 / (SMOKE_LEVELS[smoke_level(k)][5] * 60.0)


def flame_survival_min(distance_m):
    """Survival time [min] at the given distance from the nearest flames (inf if out of reach)."""
    for farthest, minutes in FLAME_ZONES:
        if distance_m <= farthest:
            return minutes
    return INF


def flame_dose_rate(distance_m):
    """Injury dose per second [1/s] from the flames at the given distance."""
    return 1.0 / (flame_survival_min(distance_m) * 60.0)
