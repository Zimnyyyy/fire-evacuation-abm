"""Spatial analysis of repeated runs: raster and zonal maps for the thesis (chapter 7).

Run in PyCharm: right-click the file -> Run 'spatial_maps'.
Run with the argument --replot to redraw the maps from the saved results without running the
simulations again.

Every mapped scenario is run REPETITIONS times with the same seeds as experiments.py (common
random numbers). Two kinds of results are produced.

Cell rasters (0.4 m x 0.4 m, the model grid), accumulated during the runs:
* occupancy   person-seconds spent in each cell by people who are already evacuating
              (routes and queues; people waiting at their starting position are not counted),
* dose        injury dose (as a fraction of the person's threshold) received in each cell,
* burning     share of runs in which the cell was burning at the end,
* end_lost    number of people (per run) who ended in the cell incapacitated or cut off by fire.

Zonal statistics. People are placed at random, so one run covers only part of the floor and a
value per cell would rest on one or two people. Results that depend on where a person started
are therefore aggregated over zones that follow the building: every room and seven parts of the
circulation (lobby, two vestibules, four arms of the ring corridor). Zones never cross a wall,
unlike square blocks. For every zone and scenario:
* n          number of people who started in the zone (all runs),
* evac_time  mean time to leave the building of those who were evacuated [s],
* lost       share of people who were incapacitated or cut off by fire,
* exit_*     share of the evacuated who used each exit.

Outputs:
* wyniki/dane/rastry/<scenario>_<raster>.asc  ESRI ASCII grids (readable in QGIS / ArcGIS):
  cell rasters and zone rasters (zone value painted on its cells); local coordinate system in
  metres, origin in the south-west corner of the plan, north = top row of the plan file,
* wyniki/dane/rastry/zones.asc                 zone identifiers (see zones.csv),
* wyniki/dane/strefy.csv                       zonal statistics of all scenarios,
* wyniki/wykresy/mapa_*.png                    map figures (Polish labels, scale bar, north arrow).
"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch, Rectangle

import figure_style

from simulation import EvacuationModel
from simulation.building import Building, DOOR, EXIT, FLOOR, OBSTACLE, WALL
from simulation.parameters import CELL_SIZE_M, EVACUATED, INCAPACITATED, MOVING, TIME_STEP_S
from simulation.scenarios import SCENARIOS as ALL_SCENARIOS, scenario_params

figure_style.apply()

REPETITIONS = 30
# scenarios mapped in the thesis (definitions shared with experiments.py: simulation/scenarios.py)
MAPPED = ["baseline", "no_alarm", "side_exits_closed", "fast_fire", "lobby_fire", "worst_case"]
SCENARIOS = {name: scenario_params(name) for name in MAPPED}
LABELS = {name: ALL_SCENARIOS[name]["label"] for name in MAPPED}
EXIT_LABELS = {"south": "południowe", "west": "zachodnie", "east": "wschodnie"}
EXIT_COLORS = {"south": "#257de0", "west": "#f47230", "east": "#6a4ce2"}
FURNITURE_GREY = (0.72, 0.72, 0.72)
MIN_ZONE_SAMPLES = 20               # zones with fewer starting people are shown as "no data"

RESULTS = Path(__file__).resolve().parent / "wyniki"
RASTERS = RESULTS / "dane" / "rastry"


# ----------------------------------------------------------------------------- zones
def zone_map(building):
    """Zone identifier of every cell (-1 = wall, door, exit or furniture) and zone names.

    Rooms are the areas separated by walls and doorways (Building.rooms). The circulation area
    (the room that touches the exits) is split into the lobby, the two vestibules and the four
    arms of the ring corridor, using the edges of the central room R1.
    """
    g = building.grid
    zones = np.full(g.shape, -1, dtype=int)
    names = {}
    corridor = [k for k in range(len(building.rooms)) if building.is_corridor(k)]
    rooms = [k for k in range(len(building.rooms)) if k not in corridor]
    for k in rooms:
        for x, y in building.rooms[k]:
            zones[y, x] = k
        area = len(building.rooms[k]) * CELL_SIZE_M ** 2
        names[k] = f"pomieszczenie {k} ({area:.0f} m² wolnej podłogi)"
    # the central room: the room whose cells are surrounded by the corridor on all sides
    cells = np.array([c for k in corridor for c in building.rooms[k]])
    cx = np.array(cells[:, 0])
    cy = np.array(cells[:, 1])
    central = max(rooms, key=lambda k: -abs(np.mean([c[0] for c in building.rooms[k]]) - g.shape[1] / 2)
                  - abs(np.mean([c[1] for c in building.rooms[k]]) - g.shape[0] / 2))
    rx = [c[0] for c in building.rooms[central]]
    ry = [c[1] for c in building.rooms[central]]
    x0, x1, y0, y1 = min(rx) - 1, max(rx) + 1, min(ry) - 1, max(ry) + 1   # walls of the central room
    lobby_y = max(ry) + 1 + 7      # the south arm is as wide as the other arms (6 cells)
    base = 100
    parts = {base + 0: "hol", base + 1: "przedsionek zachodni", base + 2: "przedsionek wschodni",
             base + 3: "korytarz północny", base + 4: "korytarz południowy",
             base + 5: "korytarz zachodni", base + 6: "korytarz wschodni"}
    width = x0 - min(cx)           # width of the side arms in cells
    for x, y in zip(cx.tolist(), cy.tolist()):
        if y >= lobby_y:
            z = base + 0
        elif x < x0 - 6:
            z = base + 1
        elif x > x1 + 6:
            z = base + 2
        elif y < y0:
            z = base + 3
        elif y > y1:
            z = base + 4
        elif x < x0:
            z = base + 5
        else:
            z = base + 6
        zones[y, x] = z
    names.update(parts)
    zones[g != FLOOR] = -1
    return zones, names


# ----------------------------------------------------------------------------- one run
def run_one(job):
    """Runs one simulation; returns cell rasters and one record per person."""
    name, params, seed = job
    m = EvacuationModel(seed=seed, **params)
    shape = m.building.grid.shape
    occupancy = np.zeros(shape)
    dose = np.zeros(shape)
    start = {a.unique_id: a.pos for a in m.people}
    last = {a.unique_id: a.fed / a.profile.fed_threshold for a in m.people}
    while m.running:
        m.step()
        for a in m.people:
            if a.state == MOVING:
                x, y = a.pos
                occupancy[y, x] += TIME_STEP_S
        if m.step_index % m.p["hazard_interval"] == 0:          # doses change once per second
            for a in m.people:
                if a.state != EVACUATED:
                    now = a.fed / a.profile.fed_threshold
                    if now > last[a.unique_id]:
                        x, y = a.pos
                        dose[y, x] += now - last[a.unique_id]
                    last[a.unique_id] = now
    end_lost = np.zeros(shape)
    records = []
    for a in m.people:
        if a.state == EVACUATED:
            outcome = "evacuated"
        elif a.state == INCAPACITATED:
            outcome = "incapacitated"
        elif m.is_trapped(a):
            outcome = "trapped"
        else:
            outcome = "remaining"
        if outcome in ("incapacitated", "trapped"):
            x, y = a.pos
            end_lost[y, x] += 1
        sx, sy = start[a.unique_id]
        records.append((sx, sy, outcome, a.evacuation_time if a.state == EVACUATED else np.nan,
                        a.exit_used))
    return name, occupancy, dose, m.fire.burning.astype(float), end_lost, records


def run_scenarios(scenarios, repetitions):
    jobs = [(n, p, s) for n, p in scenarios.items() for s in range(repetitions)]
    workers = max(1, (os.cpu_count() or 2) - 1)
    print(f"{len(jobs)} runs on {workers} processes...")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_one, jobs, chunksize=2))


# ----------------------------------------------------------------------------- aggregation
def aggregate(results, shape, zones, exit_names):
    rasters, people = {}, []
    for name, occupancy, dose, burning, end_lost, records in results:
        r = rasters.setdefault(name, {"runs": 0, "occupancy": np.zeros(shape), "dose": np.zeros(shape),
                                      "burning": np.zeros(shape), "end_lost": np.zeros(shape)})
        r["runs"] += 1
        for key, value in (("occupancy", occupancy), ("dose", dose), ("burning", burning),
                           ("end_lost", end_lost)):
            r[key] += value
        for sx, sy, outcome, t, ex in records:
            people.append((name, int(zones[sy, sx]), outcome, t, ex))
    for r in rasters.values():
        for key in ("occupancy", "dose", "burning", "end_lost"):
            r[key] /= r["runs"]
    df = pd.DataFrame(people, columns=["scenario", "zone", "outcome", "evac_time", "exit"])
    return rasters, zonal_table(df, exit_names)


def zonal_table(df, exit_names):
    rows = []
    for (scenario, zone), part in df.groupby(["scenario", "zone"]):
        if zone < 0:
            continue
        done = part[part.outcome == "evacuated"]
        row = {"scenario": scenario, "zone": zone, "n": len(part),
               "evac_time": done.evac_time.mean() if len(done) else np.nan,
               "lost": part.outcome.isin(["incapacitated", "trapped"]).mean()}
        for e in exit_names:
            row[f"exit_{e}"] = (done.exit == e).mean() if len(done) else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def paint(zones, table, scenario, column):
    """Raster with the value of `column` painted on the cells of each zone."""
    out = np.full(zones.shape, np.nan)
    part = table[(table.scenario == scenario) & (table.n >= MIN_ZONE_SAMPLES)]
    for zone, value in zip(part.zone, part[column]):
        out[zones == zone] = value
    return out


# ----------------------------------------------------------------------------- export
def write_ascii_grid(path, data, cell_size, nodata=-9999.0):
    """ESRI ASCII grid; row 0 of `data` is the northern edge of the plan."""
    arr = np.where(np.isnan(data), nodata, data)
    with open(path, "w", encoding="ascii") as f:
        f.write(f"ncols {arr.shape[1]}\nnrows {arr.shape[0]}\n")
        f.write(f"xllcorner 0.0\nyllcorner 0.0\ncellsize {cell_size}\nNODATA_value {nodata}\n")
        for row in arr:
            f.write(" ".join(f"{v:.4g}" for v in row) + "\n")


def read_ascii_grid(path):
    """Reads an ESRI ASCII grid written by write_ascii_grid (NODATA -> NaN)."""
    with open(path, encoding="ascii") as f:
        header = dict(next(f).split() for _ in range(6))
        data = np.loadtxt(f)
    data[data == float(header["NODATA_value"])] = np.nan
    return data


# ----------------------------------------------------------------------------- maps
def plan_rgb(grid):
    rgb = np.ones(grid.shape + (3,)) * 0.97
    rgb[grid == OBSTACLE] = FURNITURE_GREY      # people cannot stand on furniture
    rgb[grid == DOOR] = (0.90, 0.90, 0.86)
    rgb[grid == EXIT] = (0.10, 0.62, 0.25)
    rgb[grid == WALL] = (0.15, 0.15, 0.15)
    return rgb


def decorate(ax, shape, scale_m=5.0):
    """Scale bar, north arrow, no axes. Extent of the image is in cells."""
    h, w = shape
    n = scale_m / CELL_SIZE_M
    x0, y0 = 1.5, h + 2.5
    ax.add_patch(Rectangle((x0, y0), n / 2, 0.8, color="black", clip_on=False))
    ax.add_patch(Rectangle((x0 + n / 2, y0), n / 2, 0.8, facecolor="white", edgecolor="black",
                           lw=0.6, clip_on=False))
    ax.text(x0, y0 + 2.6, "0", ha="center", va="center", fontsize=7)
    ax.text(x0 + n, y0 + 2.6, f"{scale_m:g} m", ha="center", va="center", fontsize=7)
    # north = top of the plan (row 0); the y axis of the image points down
    ax.annotate("", xy=(w - 2.5, -6.0), xytext=(w - 2.5, -1.5), annotation_clip=False,
                arrowprops=dict(arrowstyle="-|>", color="black", lw=1.0))
    ax.text(w - 2.5, -8.0, "N", ha="center", va="center", fontsize=8, fontweight="bold")
    ax.set_xlim(-0.5, w - 0.5)
    ax.set_ylim(h + 5, -10)
    ax.set_axis_off()


def overlay(ax, grid, values, cmap, vmin, vmax):
    ax.imshow(plan_rgb(grid), interpolation="nearest")
    # walls, doors and furniture carry no values: the plan shows through
    shown = np.ma.masked_where(np.isnan(values) | (grid != FLOOR) & (grid != EXIT), values)
    im = ax.imshow(shown, cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest", alpha=0.9)
    walls = np.ma.masked_where(grid != WALL, np.ones(grid.shape))
    ax.imshow(walls, cmap=ListedColormap([(0.15, 0.15, 0.15)]), interpolation="nearest")
    return im


def label_zones(ax, zones, values, fmt):
    """Writes the zone value in the middle of each zone (only zones with data)."""
    for z in np.unique(zones[zones >= 0]):
        ys, xs = np.nonzero(zones == z)
        v = values[ys[0], xs[0]]
        if np.isnan(v) or len(xs) < 40:
            continue
        ax.text(xs.mean(), ys.mean(), fmt(v), ha="center", va="center", fontsize=7,
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))


def mark_fire(ax, params):
    origin = params.get("fire_origin")
    if origin is not None:
        ax.plot(origin[0], origin[1], marker="*", color="red", markersize=11, markeredgecolor="black", lw=0)


def two_panel(path, panels, grid, label, cmap, vmin, vmax, zones=None, fmt=None, legend=None):
    fig, axes = plt.subplots(1, len(panels), figsize=(5.2 * len(panels), 5.4), squeeze=False)
    im = None
    for ax, (scenario, values) in zip(axes.flat, panels):
        im = overlay(ax, grid, values, cmap, vmin, vmax)
        if zones is not None and fmt is not None:
            label_zones(ax, zones, values, fmt)
        mark_fire(ax, SCENARIOS[scenario])
        ax.set_title(f"Scenariusz: {LABELS[scenario]}", fontsize=10)
        decorate(ax, grid.shape)
    if legend is None:
        cbar = fig.colorbar(im, ax=axes.ravel().tolist(), shrink=0.75, pad=0.02)
        cbar.set_label(label)
    else:
        fig.legend(handles=legend, loc="lower center", ncol=len(legend), frameon=False, fontsize=9)
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def draw_maps(rasters, table, grid, zones, exit_names):
    out = RESULTS / "wykresy"
    out.mkdir(parents=True, exist_ok=True)

    # 1. exits: where people queue with all exits and with the side exits closed
    occ = [rasters[s]["occupancy"] for s in ("baseline", "side_exits_closed")]
    occ_max = max(np.nanpercentile(o[o > 0], 99) for o in occ)
    two_panel(out / "mapa_zatloczenie.png",
              [("baseline", occ[0]), ("side_exits_closed", occ[1])], grid,
              "osobosekundy na komórkę 0,4 m × 0,4 m (średnio na przebieg)", "YlOrRd", 0, occ_max)

    # 2. alarm: mean evacuation time by starting zone
    t = [paint(zones, table, s, "evac_time") for s in ("baseline", "no_alarm")]
    two_panel(out / "mapa_czas_ewakuacji.png",
              [("baseline", t[0]), ("no_alarm", t[1])], grid, "czas [s]", "viridis", 0,
              np.nanmax([np.nanmax(v) for v in t]), zones=zones, fmt=lambda v: f"{v:.0f} s")

    # 3. location of the fire: exit used most often by people starting in each zone
    colors = [EXIT_COLORS.get(e, "#888888") for e in exit_names]
    panels = []
    for s in ("fast_fire", "lobby_fire"):
        shares = np.stack([paint(zones, table, s, f"exit_{e}") for e in exit_names])
        dominant = np.where(np.isnan(shares).all(axis=0), np.nan,
                            np.nanargmax(np.nan_to_num(shares, nan=-1), axis=0).astype(float))
        top = np.nanmax(shares, axis=0)
        panels.append((s, dominant, top))
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 5.6))
    for ax, (s, dominant, top) in zip(axes, panels):
        overlay(ax, grid, dominant, ListedColormap(colors), -0.5, len(exit_names) - 0.5)
        label_zones(ax, zones, top * 100, lambda v: f"{v:.0f}%")
        mark_fire(ax, SCENARIOS[s])
        ax.set_title(f"Scenariusz: {LABELS[s]}", fontsize=10)
        decorate(ax, grid.shape)
    handles = [Patch(color=c, label=f"wyjście {EXIT_LABELS.get(e, e)}") for e, c in zip(exit_names, colors)]
    handles += [Patch(color=FURNITURE_GREY, label="wyposażenie")]
    fig.legend(handles=handles, loc="lower center", ncol=len(handles), frameon=False, fontsize=9)
    fig.savefig(out / "mapa_wybor_wyjscia.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 4. worst case: who is lost (by starting zone) and where they end
    lost = paint(zones, table, "worst_case", "lost") * 100
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 5.6), gridspec_kw={"wspace": 0.35})
    im = overlay(axes[0], grid, lost, "Reds", 0, max(50.0, float(np.nanmax(lost))))
    label_zones(axes[0], zones, lost, lambda v: f"{v:.0f}%")
    mark_fire(axes[0], SCENARIOS["worst_case"])
    axes[0].set_title("Odsetek osób, które nie opuściły budynku,\nwedług strefy początkowej", fontsize=10)
    decorate(axes[0], grid.shape)
    # colour bar in an inset, so that both maps keep the same size and their titles line up
    cbar = fig.colorbar(im, cax=axes[0].inset_axes([1.03, 0.1, 0.035, 0.8]))
    cbar.set_label("[%]")
    burning = rasters["worst_case"]["burning"]
    overlay(axes[1], grid, np.where(burning > 0.02, burning, np.nan), "Oranges", 0, 1)
    ys, xs = np.nonzero(rasters["worst_case"]["end_lost"] > 0)
    sizes = rasters["worst_case"]["end_lost"][ys, xs]
    axes[1].scatter(xs, ys, s=8 + 60 * sizes / max(sizes.max(), 1e-9), facecolor="none",
                    edgecolor="black", linewidths=0.7, zorder=3)
    mark_fire(axes[1], SCENARIOS["worst_case"])
    axes[1].set_title("Miejsca zatrzymania tych osób\n(tło: częstość spalenia komórki)", fontsize=10)
    decorate(axes[1], grid.shape)
    handles = [Patch(color=plt.get_cmap("Oranges")(0.6), label="obszar objęty ogniem (częstość)"),
               plt.Line2D([], [], marker="o", ls="", markerfacecolor="none", markeredgecolor="black",
                          label="miejsce zatrzymania (wielkość ~ liczba osób)")]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=False, fontsize=9)
    fig.savefig(out / "mapa_najgorszy.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


# ----------------------------------------------------------------------------- main
def main():
    for folder in (RASTERS, RESULTS / "wykresy"):
        folder.mkdir(parents=True, exist_ok=True)
    building = Building(EvacuationModel(seed=0).p["layout"])
    grid = building.grid
    exit_names = list(building.exit_names)
    zones, names = zone_map(building)
    if "--replot" in sys.argv:
        rasters = {s: {key: read_ascii_grid(RASTERS / f"{s}_{key}.asc")
                       for key in ("occupancy", "dose", "burning", "end_lost")} for s in MAPPED}
        table = pd.read_csv(RESULTS / "dane" / "strefy.csv")
        draw_maps(rasters, table, grid, zones, exit_names)
        return
    results = run_scenarios(SCENARIOS, REPETITIONS)
    rasters, table = aggregate(results, grid.shape, zones, exit_names)
    table.insert(2, "zone_name", table.zone.map(names))
    table.to_csv(RESULTS / "dane" / "strefy.csv", index=False)
    write_ascii_grid(RASTERS / "zones.asc", np.where(zones < 0, np.nan, zones.astype(float)), CELL_SIZE_M)
    pd.DataFrame(sorted(names.items()), columns=["zone", "name"]).to_csv(RASTERS / "zones.csv", index=False)
    for s, r in rasters.items():
        for key in ("occupancy", "dose", "burning", "end_lost"):
            write_ascii_grid(RASTERS / f"{s}_{key}.asc", r[key], CELL_SIZE_M)
        for key in ("evac_time", "lost"):
            write_ascii_grid(RASTERS / f"{s}_zone_{key}.asc", paint(zones, table, s, key), CELL_SIZE_M)
    draw_maps(rasters, table, grid, zones, exit_names)
    print("\nRuns per scenario:", {s: r["runs"] for s, r in rasters.items()})
    pd.set_option("display.width", 200)
    print(table.round(3).to_string(index=False))
    print(f"Rasters: {RASTERS}\nMaps: {RESULTS / 'wykresy'}")


if __name__ == "__main__":
    main()
