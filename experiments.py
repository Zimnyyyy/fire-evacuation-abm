"""Experiments: repeated runs of several scenarios -> CSV tables and plots for the thesis.

Run in PyCharm: right-click the file -> Run 'experiments'.
Runs are executed in parallel on all CPU cores. Each scenario uses the same seeds (common random
numbers), so differences between scenarios are not caused by different initial positions.
"""
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import figure_style
from thesis_figures import plot_time_components

from simulation import PROFILES, EvacuationModel
from simulation.scenarios import SCENARIOS as ALL_SCENARIOS, scenario_params

figure_style.apply()

REPETITIONS = 30
# scenario definitions are shared with the web page and spatial_maps.py (simulation/scenarios.py)
SCENARIOS = {name: scenario_params(name) for name in ALL_SCENARIOS}
# scenario names on the plots (Polish – figures go into the thesis)
LABELS = {name: sc["label"] for name, sc in ALL_SCENARIOS.items()}

# one-at-a-time sensitivity analysis of uncertain parameters (factor x0.5 and x2), done twice:
# * on the baseline scenario – what changes the evacuation time (nearly nobody dies there),
# * on the worst case – what changes the number of casualties and trapped people
#   (no alarm there, so the detector parameters are left out)
RUN_SENSITIVITY = True
SENSITIVITY = {
    "baseline": ["smoke_exchanges_per_s", "communication_radius_m", "floor_field_sensitivity",
                 "smoke_route_penalty", "fire_smoke_k_s", "detector_extinction", "detector_confirm_s",
                 "help_abandon_fed", "fire_spread_floor", "fire_spread_furniture", "furniture_intensity"],
    "worst_case": ["smoke_exchanges_per_s", "communication_radius_m", "floor_field_sensitivity",
                   "smoke_route_penalty", "fire_smoke_k_s", "smoke_survival_factor", "flame_survival_factor",
                   "help_abandon_fed", "fire_spread_floor", "fire_spread_furniture", "furniture_intensity"],
}
# output file per scenario
SENSITIVITY_FILES = {"baseline": "sensitivity.csv", "worst_case": "sensitivity_worst_case.csv"}

RESULTS = Path(__file__).resolve().parent / "wyniki"


def run_one(job):
    name, params, seed = job
    m = EvacuationModel(seed=seed, **params).run()
    s = m.summary()
    s["scenario"] = name
    a = m.agents_df()
    a["scenario"], a["seed"] = name, seed
    h = m.history_df()[["time_s", "in_building", "evacuated", "incapacitated"]]
    h["scenario"], h["seed"] = name, seed
    return s, a, h


def run_jobs(scenarios, repetitions):
    jobs = [(name, params, seed) for name, params in scenarios.items() for seed in range(repetitions)]
    workers = max(1, (os.cpu_count() or 2) - 1)
    print(f"{len(jobs)} runs on {workers} processes...")
    summaries, agents, histories = [], [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (s, a, h) in enumerate(pool.map(run_one, jobs, chunksize=2), 1):
            summaries.append(s)
            agents.append(a)
            histories.append(h)
            if i % 10 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)} done")
    return pd.DataFrame(summaries), pd.concat(agents, ignore_index=True), pd.concat(histories, ignore_index=True)


def mean_ci(x):
    """Mean and half-width of the 95% confidence interval (normal approximation)."""
    x = pd.Series(x).dropna()
    if len(x) < 2:
        return x.mean(), math.nan
    return x.mean(), 1.96 * x.std(ddof=1) / math.sqrt(len(x))


def overview_table(summary):
    rows = []
    metrics = ["survival_rate", "deaths", "trapped", "total_evacuation_time_s", "mean_evacuation_time_s",
               "p95_evacuation_time_s", "alarm_time_s", "help_acts", "abandonments"]
    for name in summary["scenario"].unique():
        part = summary[summary.scenario == name]
        row = {"scenario": name, "runs": len(part)}
        for metric in metrics:
            mean, ci = mean_ci(part[metric])
            row[f"{metric}_mean"] = mean
            row[f"{metric}_ci95"] = ci
        rows.append(row)
    return pd.DataFrame(rows)


def make_plots(summary, agents, histories):
    order = [s for s in SCENARIOS if s in set(summary.scenario)]
    labels = [LABELS[s] for s in order]
    groups = list(PROFILES)
    out = RESULTS / "wykresy"

    # 1. casualty rate by group and scenario (survival is close to 100%, so casualties are
    #    shown directly – they are easier to compare)
    table = agents.assign(survived=agents["final_state"] == "evacuated") \
        .groupby(["scenario", "group"])["survived"].mean().unstack().reindex(index=order, columns=groups)
    casualties = (1.0 - table) * 100
    fig, ax = plt.subplots(figsize=(10, 4.8))
    width = 0.8 / len(groups)
    x = np.arange(len(order))
    for i, g in enumerate(groups):
        ax.bar(x + i * width - 0.4 + width / 2, casualties[g], width, label=PROFILES[g].label,
               color=PROFILES[g].color)
    ax.set_xticks(x, labels, rotation=15)
    ax.set_ylabel("odsetek ofiar [%]")
    ax.set_ylim(0, max(1.0, float(np.nanmax(casualties.values)) * 1.2))
    ax.set_title(f"Odsetek ofiar według grupy ({REPETITIONS} powtórzeń na scenariusz)")
    ax.legend(fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "casualties_by_group.png", dpi=200)
    plt.close(fig)

    # 2. total evacuation time per scenario
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.boxplot([summary.loc[summary.scenario == s, "total_evacuation_time_s"].dropna() for s in order],
               tick_labels=labels)
    ax.tick_params(axis="x", rotation=15)
    ax.set_ylabel("całkowity czas ewakuacji [s]")
    ax.set_title("Rozkład całkowitego czasu ewakuacji")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "evacuation_time.png", dpi=200)
    plt.close(fig)

    # 3. individual evacuation time by group (baseline)
    b = agents[(agents.scenario == "baseline") & agents.evacuation_time_s.notna()]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.boxplot([b.loc[b.group == g, "evacuation_time_s"] for g in groups],
               tick_labels=[PROFILES[g].label for g in groups])
    ax.set_ylabel("czas wyjścia z budynku [s]")
    ax.set_title("Czas ewakuacji według grupy (scenariusz bazowy)")
    ax.tick_params(axis="x", labelsize=8)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "time_by_group.png", dpi=200)
    plt.close(fig)

    # 4. mean evacuation curves
    fig, ax = plt.subplots(figsize=(9, 4.8))
    for s in order:
        h = histories[histories.scenario == s].copy()
        h["t"] = h["time_s"].round()
        curve = h.pivot_table(index="t", columns="seed", values="evacuated").ffill()
        ax.plot(curve.index, curve.mean(axis=1), label=LABELS[s])
    ax.set_xlabel("czas [s]")
    ax.set_ylabel("liczba ewakuowanych (średnia)")
    ax.set_title("Krzywe ewakuacji")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "evacuation_curves.png", dpi=200)
    plt.close(fig)

    # 5. components of the mean evacuation time per scenario: time until a person starts moving
    #    (awareness + pre-movement) and walking time to the exit
    plot_time_components(agents, order, LABELS, out / "time_components.png")
    return table


def sensitivity(base_name):
    from simulation import DEFAULT_PARAMETERS
    base = scenario_params(base_name)
    scen = {"reference": dict(base)}
    for name in SENSITIVITY[base_name]:
        value = base.get(name, DEFAULT_PARAMETERS[name])
        for f in (0.5, 2.0):
            scen[f"{name} x{f}"] = {**base, name: value * f}
    print(f"\nSensitivity analysis on scenario '{base_name}':")
    summary, _, _ = run_jobs(scen, REPETITIONS)
    table = overview_table(summary)
    table.to_csv(RESULTS / "dane" / SENSITIVITY_FILES[base_name], index=False)
    pd.set_option("display.width", 200)
    print(table[["scenario", "survival_rate_mean", "deaths_mean", "trapped_mean",
                 "total_evacuation_time_s_mean", "mean_evacuation_time_s_mean"]].round(3).to_string(index=False))


def main():
    for sub in ("dane", "wykresy"):
        (RESULTS / sub).mkdir(parents=True, exist_ok=True)
    summary, agents, histories = run_jobs(SCENARIOS, REPETITIONS)
    summary.to_csv(RESULTS / "dane" / "experiments_summary.csv", index=False)
    agents.to_csv(RESULTS / "dane" / "experiments_agents.csv", index=False)
    overview = overview_table(summary)
    overview.to_csv(RESULTS / "dane" / "experiments_overview.csv", index=False)
    table = make_plots(summary, agents, histories)
    pd.set_option("display.width", 200)
    print("\nScenario overview (mean ± 95% CI):")
    print(overview[["scenario", "survival_rate_mean", "survival_rate_ci95", "deaths_mean", "trapped_mean",
                    "total_evacuation_time_s_mean", "total_evacuation_time_s_ci95",
                    "mean_evacuation_time_s_mean", "help_acts_mean"]].round(3).to_string(index=False))
    print("\nSurvival rate by group [%]:\n", (table * 100).round(1))
    if RUN_SENSITIVITY:
        for base_name in SENSITIVITY:
            sensitivity(base_name)


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "sensitivity":
        # only one sensitivity analysis, e.g.: python experiments.py sensitivity worst_case
        (RESULTS / "dane").mkdir(parents=True, exist_ok=True)
        sensitivity(sys.argv[2])
    else:
        main()
