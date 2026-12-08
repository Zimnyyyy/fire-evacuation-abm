# Building fire evacuation – agent-based model (ABM)

Engineering thesis project: a multi-agent simulation (Python + Mesa) of the evacuation of a
building floor during a fire. Agents represent adults, children, elderly people and people with
disabilities. They perceive smoke and flames, communicate, help each other (own survival first)
and head for the exits. The fire spreads from cell to cell with a fixed chance per second (calibrated to the t-squared
design fires); smoke spreads to neighbouring cells by a simple exchange rule; its effects
(visibility, walking speed, injury) are read from a table of smoke levels, and the flames injure
people within 3 m. Smoke detectors are marked in the plan and sound the alarm.

The full model description (ODD protocol, equations, sources) is in `docs/ODD.md`.

## Folder structure

```
ewakuacja_abm/
├── simulation/            # model source code
│   ├── parameters.py      # scales, population profiles, default parameters with sources
│   ├── building.py        # floor plan loader, exits, rooms
│   ├── layouts/           # floor plan ring_corridor.txt + make_ring_corridor.py (generates and checks it)
│   ├── scenarios.py       # scenario presets (one definition for the page, experiments and maps)
│   ├── hazards.py         # probabilistic fire spread, smoke spreading, distance to the flames
│   ├── toxicity.py        # tables: smoke levels and flame zones (visibility, speed, injury dose)
│   ├── navigation.py      # floor fields (Dijkstra)
│   ├── agents.py          # Evacuee: perception, communication, assistance, exit choice, movement
│   ├── model.py           # EvacuationModel (mesa.Model), DataCollector, statistics, snapshot()
│   ├── webapi.py          # requests of the web page (used by server.py and by the browser worker)
│   └── visualization.py   # frames, animation and plots (Polish labels for the thesis)
├── server.py              # local web server: step-by-step animation at http://localhost:8000
├── build_static.py        # builds dist/: the page with the model running in the browser (Pyodide)
├── web/                   # web interface (HTML, CSS, JavaScript; worker.js = model in the browser)
├── run_simulation.py      # single run (live window / GIF / no graphics)
├── experiments.py         # scenarios x repetitions -> CSV + plots for the thesis (+ sensitivity analysis)
├── spatial_maps.py        # raster maps of the results (ESRI ASCII grids + map figures)
├── thesis_figures.py      # thesis figures drawn from the saved CSV tables (no simulation)
├── tornado_wrazliwosc.py  # tornado chart of the sensitivity analysis, from the saved CSV tables
├── figure_style.py        # common style of the figures
├── validation.py          # RiMEA-based verification and validation tests
├── uruchom_*.bat          # Windows shortcuts that run the calculations and write logs to wyniki/
├── tests/                 # unit tests (pytest)
├── docs/                  # ODD.md (model documentation), floor plan and diagrams
├── requirements.txt       # pinned package versions
└── wyniki/dane/           # result tables (CSV); plots, rasters and animations are created by the scripts
```

## Installation

Python 3.12 is required. All commands are run in the main folder of the repository.

With conda:

```
conda create -n ewakuacja python=3.12
conda activate ewakuacja
pip install -r requirements.txt
```

With pip only (Windows; on Linux and macOS activate with `source .venv/bin/activate`):

```
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Running

| Command | What it does |
|---|---|
| `python server.py` | web interface at http://localhost:8000: Start, Pause, Step, Reset, speed, scenario selection, live statistics (keys: space, right arrow, R); stop with Ctrl+C |
| `python run_simulation.py` | single run without the browser (settings at the top of the file) |
| `python -m pytest tests` | unit tests (about 1 min) |
| `python validation.py` | RiMEA-based validation (about 1 min) |
| `python experiments.py` | 8 scenarios × 30 runs and both sensitivity analyses, on all CPU cores but one (over an hour) |
| `python experiments.py sensitivity worst_case` | only one sensitivity analysis (`baseline` or `worst_case`) |
| `python spatial_maps.py` | raster and zonal maps, 6 scenarios × 30 runs (about 10 min) |
| `python spatial_maps.py --replot` | redraws the maps from the rasters saved by an earlier full run |
| `python thesis_figures.py` | figures from the CSV tables, without running the simulation |

On Windows `uruchom_obliczenia.bat` runs the tests, validation, experiments and maps one after
another. The `.bat` files expect Miniconda in the user's home folder and the environment `ewakuacja`.

The scripts overwrite the tables in `wyniki/dane/`.

## Reproducing the results of the thesis

Every scenario is run 30 times with the seeds 0–29, the same in all scenarios (common random
numbers). One seed determines the whole run, so the same seed, parameters and package versions
give the same result. Tables are in `wyniki/dane/`, figures are written to `wyniki/wykresy/`.

| Thesis | Script | File |
|---|---|---|
| Table 4.2 (smoke levels) | – | `simulation/toxicity.py` |
| Tables 4.3 and A.1 (parameters) | – | `simulation/parameters.py` |
| Table 5.1 (scenarios) | – | `simulation/scenarios.py` |
| Table 6.1 (validation) | `validation.py` | `validation.csv` |
| Table 7.2 (results of the scenarios) | `experiments.py` | `experiments_overview.csv` |
| Table 7.3 (sensitivity, baseline) | `experiments.py` | `sensitivity.csv` |
| Table 7.4 (sensitivity, worst case) | `experiments.py` | `sensitivity_worst_case.csv` |
| Fig. 7.1 (components of the exit time) | `thesis_figures.py` | `time_components.png` |
| Fig. 7.2 (exit time by group, assistance) | `thesis_figures.py` | `fig_help_by_group.png` |
| Fig. 7.3 (evacuation curves, alarm) | `thesis_figures.py` | `fig_alarm_curves.png` |
| Fig. 7.4 (map of the exit time) | `spatial_maps.py` | `mapa_czas_ewakuacji.png` |
| Fig. 7.5 (map of the occupancy) | `spatial_maps.py` | `mapa_zatloczenie.png` |
| Fig. 7.6 (map of the exit choice) | `spatial_maps.py` | `mapa_wybor_wyjscia.png` |
| Fig. 7.7 (worst case by group) | `thesis_figures.py` | `fig_worst_case.png` |
| Fig. 7.8 (maps of the worst case) | `spatial_maps.py` | `mapa_najgorszy.png` |

Other tables: `experiments_summary.csv` (one row per run), `experiments_agents.csv` (one row per
person), `strefy.csv` (statistics by start zone, used in the maps).

## Publishing the page (link for other devices)

The page can run the model in the visitor's browser with Pyodide (Python compiled to WebAssembly),
so it can be hosted as plain static files, without a Python server:

1. Run `build_static.py` – it writes the folder `dist/` (page + model sources).
2. Drag the `dist` folder onto https://app.netlify.com/drop and copy the `…netlify.app` link.
   Sign in (free account) to keep the site – sites published without an account are removed.
3. After every change of the model or of the page run `build_static.py` again and drag the new
   `dist` folder onto the site's *Deploys* page.

The page detects the mode itself: with `server.py` running it uses local Python (faster), otherwise
it starts Pyodide (first load downloads tens of MB). Browser mode can be tested locally at
http://localhost:8000/?mode=browser. Versions are pinned in `web/worker.js` (Pyodide 314.0.3,
Mesa 3.5.4).

## Using the model from code

```python
from simulation import EvacuationModel

model = EvacuationModel(seed=1, fire_speed=2.0, alarm_mode="none")  # fast fire, no alarm
while model.running:
    model.step()            # 0.25 s
    state = model.snapshot()  # JSON-ready state for the web interface
print(model.summary())      # evacuation time, survivors, deaths, remaining, survival rate
```

`model.layout()` returns the static floor plan, `model.stats()` the live statistics
(time, evacuated, deaths, remaining, survival rate) for the Start/Pause/Reset/Statistics interface.

## Third-party files

The Fira Sans fonts in `web/fonts/` are distributed under the SIL Open Font License (`web/fonts/OFL.txt`).
