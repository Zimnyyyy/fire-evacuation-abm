"""Scenario presets – one definition used by the web page, experiments.py and spatial_maps.py.

Each scenario changes a few parameters of the baseline (simulation/parameters.py).
`label` is the short Polish name used in thesis figures, `description` the longer Polish text
shown in the web interface.
"""
LOBBY_FIRE = (37, 58)   # lobby of ring_corridor, in front of the main (south) exit
FAST_FIRE = 2.0         # fire_speed of a fire growing like the "fast" t-squared fire (PD 7974-1)

SCENARIOS = {
    "baseline": {
        "params": {},
        "label": "bazowy",
        "description": "Bazowy (pożar średni, czujki dymu)",
    },
    "no_alarm": {
        "params": {"alarm_mode": "none"},
        "label": "brak alarmu",
        "description": "Brak systemu alarmowego",
    },
    "fast_fire": {
        "params": {"fire_speed": FAST_FIRE},
        "label": "szybki pożar",
        "description": "Szybki pożar",
    },
    "lobby_fire": {
        "params": {"fire_origin": LOBBY_FIRE, "fire_speed": FAST_FIRE},
        "label": "pożar w holu",
        "description": "Pożar w holu przy wyjściu głównym",
    },
    "side_exits_closed": {
        "params": {"closed_exits": ("west", "east")},
        "label": "zamknięte wyjścia boczne",
        "description": "Zamknięte wyjścia boczne",
    },
    "no_help": {
        "params": {"helping_propensity": 0.0},
        "label": "bez pomocy",
        "description": "Bez wzajemnej pomocy",
    },
    "full_help": {
        "params": {"helping_propensity": 1.0},
        "label": "pełna pomoc",
        "description": "Wszyscy dorośli pomagają",
    },
    # all unfavourable conditions together: fast fire in the lobby in front of the only open exit,
    # side exits locked and no alarm system
    "worst_case": {
        "params": {"fire_origin": LOBBY_FIRE, "fire_speed": FAST_FIRE,
                   "closed_exits": ("west", "east"), "alarm_mode": "none"},
        "label": "najgorszy przypadek",
        "description": "Najgorszy przypadek (szybki pożar w holu, zamknięte wyjścia boczne, brak alarmu)",
    },
}


def scenario_params(name):
    """Parameters of a scenario (a copy, safe to modify)."""
    return dict(SCENARIOS[name]["params"])
