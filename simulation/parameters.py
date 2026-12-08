"""Model parameters: scales, physical constants, population profiles and default settings.

Every value that is not a pure modelling choice is annotated with its source. Full references
are listed in docs/ODD.md (section "References"). Values marked [assumption] are modelling
choices that should be examined in the sensitivity analysis.

Spatial and temporal scale
--------------------------
1 cell = 0.4 m x 0.4 m. This is the standard cell size of pedestrian cellular automata
(Burstedde et al. 2001; Kirchner & Schadschneider 2002): it corresponds to the space occupied
by one person in a dense crowd, so the maximum density is 6.25 persons/m^2.
1 step = 0.25 s. With at most one cell per step the maximum representable speed is
0.4 / 0.25 = 1.6 m/s, above the free walking speed of all modelled groups.
"""
from dataclasses import dataclass

CELL_SIZE_M = 0.4
TIME_STEP_S = 0.25
MAX_SPEED_MS = CELL_SIZE_M / TIME_STEP_S          # 1.6 m/s

# ----------------------------------------------------------------------------- agent states
WAITING = "waiting"            # not yet aware of the fire or still in the pre-movement phase
MOVING = "moving"              # evacuating
EVACUATED = "evacuated"
INCAPACITATED = "incapacitated"  # injury dose reached the group threshold – counted as a fatality

ACTIVE_STATES = (WAITING, MOVING)


# ----------------------------------------------------------------------------- population
@dataclass(frozen=True)
class GroupProfile:
    """Characteristics of one population group.

    speed_*      unimpeded horizontal walking speed, normal distribution truncated to
                 [speed_min, speed_max] [m/s]
    premove_*    pre-movement time after the cue (alarm or warning), log-normal distribution
                 given by its median [s] and the standard deviation of ln(t)
    fed_threshold  injury dose at which the person is incapacitated (1.0 for an average healthy
                 adult, 0.3 to protect most of the susceptible population; dose method as
                 described in the FDS+Evac guide, Korhonen 2017)
    """
    label: str                  # Polish label used in thesis figures
    speed_mean: float
    speed_sd: float
    speed_min: float
    speed_max: float
    premove_median_s: float
    premove_sigma: float
    fed_threshold: float
    knows_all_exits: float      # probability that the person knows every exit (familiarity)
    can_help: bool              # may assist others
    needs_help: bool            # may request / receive assistance
    assisted_speed: float       # walking speed while being assisted [m/s]
    color: str


PROFILES = {
    # Adults: Weidmann (1993) meta-analysis, mean free speed 1.34 m/s (sd ~0.26).
    # Pre-movement: PD 7974-6:2019, awake occupants familiar with the building (offices,
    # public buildings with good alarm) – most occupants start within 0.5–2 min [assumption
    # for the exact median / spread].
    "adult": GroupProfile("dorośli", 1.30, 0.20, 0.80, 1.60, 60.0, 0.45, 1.0, 0.70,
                          True, False, 1.30, "#1f77b4"),
    # Children (school age): Larusdottir & Dederichs (2012) – unimpeded speeds of children
    # around 1.0–1.5 m/s with large variance; children depend on adults for decisions.
    # Dose threshold 0.5: higher breathing rate per body mass [assumption between 0.3 and 1.0].
    "child": GroupProfile("dzieci", 1.10, 0.25, 0.60, 1.60, 45.0, 0.50, 0.5, 0.20,
                          False, True, 1.10, "#2ca02c"),
    # Elderly: reduced free walking speed of older adults ~0.9–1.1 m/s (Fruin 1971;
    # Knoblauch et al. 1996). Longer pre-movement. Dose threshold 0.3 = value commonly used
    # for susceptible people.
    "elderly": GroupProfile("osoby starsze", 0.95, 0.20, 0.40, 1.40, 90.0, 0.50, 0.3, 0.50,
                            False, True, 1.00, "#9467bd"),
    # People with mobility impairment: Boyce, Shields & Silcock (1999) – mean 0.80 m/s with a
    # very wide spread (walking frame 0.57, stick 0.81, electric wheelchair 0.89 m/s);
    # assisted wheelchair users ~1.3 m/s; supported walking assumed 1.0 m/s.
    "disabled": GroupProfile("osoby z niepełnosprawnością", 0.80, 0.30, 0.30, 1.40, 120.0, 0.50,
                             0.5, 0.60, False, True, 1.00, "#ff7f0e"),
}

POPULATION_KEYS = {"adult": "n_adults", "child": "n_children",
                   "elderly": "n_elderly", "disabled": "n_disabled"}


# ----------------------------------------------------------------------------- defaults
DEFAULT_PARAMETERS = {
    # --- geometry and population ---
    "layout": "ring_corridor",      # name of a file in simulation/layouts/ (without .txt)
    "closed_exits": (),              # names of exits that are locked/unavailable, e.g. ("east",)
    "n_adults": 90,
    "n_children": 30,
    "n_elderly": 20,
    "n_disabled": 10,
    "max_time_s": 600.0,             # simulated time limit (10 min)

    # --- fire: probabilistic spread (no heat release rate) ---
    "fire_enabled": True,
    "fire_origin": None,             # (x, y) cell or None = random cell inside a room
    "fire_spread_floor": 0.005,      # 1/s, chance that floor next to the flames catches fire
    "fire_spread_furniture": 0.025,  # 1/s, the same for furniture (5x floor: more fuel, easier ignition)
                                     #   both calibrated so that the median burning area follows a medium
                                     #   t-squared fire of PD 7974-1 / NFPA 72 (see tests) [calibrated]
    "fire_speed": 1.0,               # multiplier of both chances: 1 = medium, 2 = fast t-squared fire
    "fire_max_area_m2": 20.0,        # the fire stops growing at this burning area (ventilation / fuel
                                     #   limit; 20 m^2 x 250 kW/m^2 = 5 MW) [assumption]
    "furniture_intensity": 2.0,      # burning furniture releases 2x the smoke of burning floor
                                     #   (more fuel per m^2: upholstery, plastics, wood) [assumption]
    # smoke released by one burning floor cell (0.16 m^2) per second into its own air column (3 m
    # high); corresponds to 250 kW/m^2 (EN 1991-1-2, offices), a soot yield of 0.05 and 8.7 m^2/g
    # specific extinction of soot (Mulholland & Croarkin 2000)
    "fire_smoke_k_s": 1.8,           # 1/m per second (extinction coefficient K)

    # --- smoke spreading (simple exchange rule, see hazards.py) ---
    "smoke_exchange": 0.2,           # share of the difference exchanged with each neighbour
    "smoke_exchanges_per_s": 20,     #   this many times per second [assumption, chosen so that the
                                     #   smoke front advances ~0.3–1 m/s like a ceiling jet]
    "leakage_rate": 0.002,           # share of smoke lost per second through leaks [assumption]
    "exit_vent_rate": 0.5,           # share of smoke removed per second in open exits [assumption]
    "hazard_interval": 4,            # hazards are updated every N steps (4 = every 1 s)

    # --- injury (survival times are in toxicity.SMOKE_LEVELS and toxicity.FLAME_ZONES) ---
    "smoke_survival_factor": 1.0,    # multiplies the survival times in smoke (sensitivity analysis)
    "flame_survival_factor": 1.0,    # multiplies the survival times near the flames (sensitivity analysis)

    # --- perception (effects of smoke levels are in toxicity.SMOKE_LEVELS) ---
    "smoke_cue_extinction": 0.1,     # 1/m, smoke noticeable to occupants (start of level "lekki")

    # --- alarm ---
    "alarm_mode": "detector",        # "detector" = smoke detectors, "time" = fixed time, "none" = no alarm
    "alarm_time_s": 60.0,            # used when alarm_mode == "time"
    "detector_extinction": 0.1,      # 1/m, a detector responds to smoke of level "lekki" [assumption;
                                     #   optical detectors respond at ~0.02–0.05 1/m, so this is cautious]
    "detector_confirm_s": 30.0,      # s, a detector responds only after sensing that smoke for this long
                                     #   without a break [assumption]
    "alarm_delay_s": 10.0,           # signal processing / verification delay [assumption]

    # --- movement ---
    "floor_field_sensitivity": 10.0, # k_S, Kirchner & Schadschneider (2002) floor field model
                                     #   (high value = ordered, goal-directed motion)
    "jam_restart_delay": True,       # standing person needs one step to start moving again
    "friction_mu": 0.85,             # friction in conflicts, Kirchner et al. (2003); calibrated so that
                                     #   the specific door flow is ~1.9 P/(m s), as measured in laboratory
                                     #   bottleneck experiments (Seyfried et al. 2009) – see validation.py
    "fire_avoidance_m": 2.0,         # people keep this distance from flames when choosing a route
    "fire_route_penalty": 5.0,       # extra cost factor of cells within that distance [assumption]
    "smoke_route_penalty": 2.0,      # extra metres of route per metre walked at K = 1 1/m [assumption]
    "exit_switch_margin": 0.2,       # a new exit must be 20% better to change the choice (hysteresis)
    "exit_flow_capacity": 1.3,       # persons/(m*s), specific flow through a door (SFPE Handbook)
    "navigation_interval_s": 2.0,    # how often distance maps are recomputed

    # --- communication and assistance ---
    "communication_radius_m": 4.0,   # voice range for warnings / sharing exit knowledge [assumption]
    "warned_premove_factor": 0.5,    # pre-movement reduction after a personal warning [assumption]
    "direct_cue_premove_s": 10.0,    # max remaining pre-movement after seeing fire/smoke [assumption]
    "helping_propensity": 0.5,       # share of adults willing to help [assumption, key experiment variable]
    "help_search_radius_m": 4.0,
    "help_max_extinction": 1.0,      # 1/m, a person does not start helping in denser smoke [assumption]
    "help_abandon_fed": 0.3,         # helper abandons when own dose exceeds this fraction of threshold
    "flee_dose_rate": 1e-4,          # 1/s, dose/threshold increase per second at which a trapped person
                                     #   notices it is being injured and moves away from the fire [assumption]
    "flee_smoke_weight": 2.0,        # m of distance from fire traded for 1/m of smoke extinction when a
                                     #   trapped person looks for a safer place [assumption]
    "help_wait_timeout_s": 30.0,     # a dependent stops waiting for a helper after this time
}
