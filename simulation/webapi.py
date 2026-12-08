"""Interface between the simulation and the web page.

The same code serves two front-end modes:
* local mode – `server.py` runs it in CPython and answers HTTP requests;
* browser mode – `web/worker.js` runs it in Pyodide (Python compiled to WebAssembly) inside the
  visitor's browser, so the page can be hosted as plain static files.

Requests are identified by a path ("/api/config", "/api/reset", "/api/step", ...) and a JSON body;
`handle()` returns a JSON-serialisable answer.
"""
import json
import math
import threading
from pathlib import Path

from .model import EvacuationModel
from .parameters import CELL_SIZE_M, DEFAULT_PARAMETERS, PROFILES, TIME_STEP_S
from .scenarios import SCENARIOS as _SCENARIOS

PACKAGE_DIR = Path(__file__).resolve().parent

# scenario presets offered in the interface (descriptions in Polish – shown to the user)
SCENARIOS = {key: {"label": sc["description"], "params": sc["params"]} for key, sc in _SCENARIOS.items()}

# parameters that can be edited in the interface
EDITABLE = ["n_adults", "n_children", "n_elderly", "n_disabled", "helping_propensity"]
MAX_STEPS_PER_REQUEST = 400
GROUP_KEYS = ["n_adults", "n_children", "n_elderly", "n_disabled"]
MAX_PER_GROUP = 100                   # largest number of people in one group that the page accepts


def clean(value):
    """Makes values JSON-safe (NaN -> null, numpy numbers -> Python numbers, tuples -> lists)."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def config():
    """Static information for the page: groups, scenario presets and editable defaults."""
    return {
        "groups": {g: {"label": p.label, "color": p.color} for g, p in PROFILES.items()},
        "scenarios": {k: {"label": v["label"], "params": v["params"]} for k, v in SCENARIOS.items()},
        "defaults": {k: DEFAULT_PARAMETERS[k] for k in EDITABLE},
        "max_per_group": MAX_PER_GROUP,
        "time_step_s": TIME_STEP_S,
        "cell_size_m": CELL_SIZE_M,
    }


class Simulation:
    """One model instance with the operations used by the page."""

    def __init__(self):
        self.lock = threading.Lock()
        self.model = None
        self.settings = {}
        self.reset({"scenario": "baseline", "params": {}})

    def reset(self, body):
        seed = body.get("seed")
        seed = int(seed) if seed is not None else None       # None -> random seed
        scenario = body.get("scenario", "baseline")
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario: {scenario}")
        params = {**SCENARIOS[scenario]["params"], **(body.get("params") or {})}
        unknown = set(params) - set(DEFAULT_PARAMETERS)
        if unknown:
            raise ValueError(f"Unknown parameters: {sorted(unknown)}")
        for key in GROUP_KEYS:
            if key in params:
                params[key] = int(params[key])
                if not 0 <= params[key] <= MAX_PER_GROUP:
                    raise ValueError(f"Liczba osób w każdej grupie musi wynosić od 0 do {MAX_PER_GROUP}.")
        model = EvacuationModel(seed=seed, **params)
        seed = model.run_seed
        print(f"New run: scenario={scenario}, seed={seed}")
        with self.lock:
            self.model = model
            self.settings = {"seed": seed, "scenario": scenario, "params": params}
        return {"layout": self.layout(), "state": self.state(), "settings": self.settings}

    def step(self, body):
        steps = max(1, min(int(body.get("steps", 1)), MAX_STEPS_PER_REQUEST))
        with self.lock:
            for _ in range(steps):
                if not self.model.running:
                    break
                self.model.step()
            return self.model.snapshot(smoke_resolution=1)

    def state(self):
        with self.lock:
            return self.model.snapshot(smoke_resolution=1)

    def layout(self):
        m = self.model
        info = m.layout()
        info["fire_origin"] = list(m.fire.origin) if m.fire.origin else None
        info["main_exit"] = m.building.exit_names[m.building.main_exit]
        return info

    def handle(self, path, body=None):
        """Answers one request of the page. Raises ValueError for invalid input."""
        body = body or {}
        routes = {
            "/api/config": lambda: config(),
            "/api/reset": lambda: self.reset(body),
            "/api/step": lambda: self.step(body),
        }
        if path not in routes:
            raise KeyError(f"Unknown request: {path}")
        return clean(routes[path]())

    def handle_json(self, path, body_json="{}"):
        """JSON in, JSON out – used by the browser (Pyodide) worker."""
        try:
            return json.dumps({"data": self.handle(path, json.loads(body_json or "{}"))})
        except (ValueError, TypeError, KeyError) as exc:
            return json.dumps({"error": str(exc)})


def bundle_sources():
    """Source files the browser needs to run the model (sent to Pyodide as one JSON file).

    visualization.py is left out: matplotlib figures are only produced on the desktop.
    """
    files = {}
    for path in sorted(PACKAGE_DIR.glob("*.py")):
        if path.name != "visualization.py":
            files[f"simulation/{path.name}"] = path.read_text(encoding="utf-8")
    for path in sorted((PACKAGE_DIR / "layouts").glob("*.txt")):
        files[f"simulation/layouts/{path.name}"] = path.read_text(encoding="utf-8")
    return files
