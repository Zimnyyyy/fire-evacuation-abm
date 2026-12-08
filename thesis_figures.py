"""Figures for chapter 7 of the thesis, drawn from the saved results of experiments.py.

Run after experiments.py (no simulation is run here):
    python thesis_figures.py
Reads wyniki/dane/experiments_agents.csv and experiments_overview.csv and writes
wyniki/wykresy/fig_*.png (Polish labels, as required for the thesis).

* fig_alarm_curves.png    share of people evacuated over time: baseline vs no alarm,
* fig_help_by_group.png   mean exit time by group: no help / baseline / full help,
* fig_worst_case.png      outcome by group in the worst case (evacuated / incapacitated / trapped),
* time_components.png     mean time until movement starts + walking time, per scenario.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import figure_style

figure_style.apply()

RESULTS = Path(__file__).resolve().parent / "wyniki"
DATA = RESULTS / "dane"
OUT = RESULTS / "wykresy"

BLUE, ORANGE, VIOLET, GREY = "#257de0", "#f47230", "#6a4ce2", "#9aa0a6"
GROUPS = ["adult", "child", "elderly", "disabled"]
GROUP_LABELS = {"adult": "dorośli", "child": "dzieci", "elderly": "osoby starsze",
                "disabled": "osoby z niepełno-\nsprawnościami"}
PEOPLE = 150
RUNS = 30


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax.set_axisbelow(True)


def evacuation_curve(agents, scenario, t):
    """Mean share of people evacuated by time t (over all runs of the scenario)."""
    part = agents[agents.scenario == scenario]
    times = part.loc[part.final_state == "evacuated", "evacuation_time_s"].to_numpy()
    runs = part.seed.nunique()
    return np.array([(times <= x).sum() for x in t]) / (runs * PEOPLE) * 100


def alarm_curves(agents, overview):
    t = np.arange(0, 601, 1.0)
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for name, label, color in (("baseline", "bazowy (czujki dymu i alarm)", BLUE),
                               ("no_alarm", "brak alarmu", ORANGE)):
        ax.plot(t, evacuation_curve(agents, name, t), color=color, lw=2, label=label)
    alarm = overview.set_index("scenario").loc["baseline", "alarm_time_s_mean"]
    ax.axvline(alarm, color=GREY, lw=1, ls="--")
    ax.text(alarm + 6, 8, f"średnia chwila alarmu\n({alarm:.0f} s)".replace(".", ","), color="#555555",
            fontsize=9)
    ax.set_xlim(0, 500)
    ax.set_ylim(0, 102)
    ax.set_xlabel("czas od zapłonu [s]")
    ax.set_ylabel("osoby ewakuowane [%]")
    ax.legend(frameon=False, loc="lower right")
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig_alarm_curves.png", dpi=200)
    plt.close(fig)


def help_by_group(agents):
    scenarios = [("no_help", "bez pomocy", ORANGE), ("baseline", "bazowy", BLUE),
                 ("full_help", "pełna pomoc", VIOLET)]
    evacuated = agents[agents.final_state == "evacuated"]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    width = 0.26
    x = np.arange(len(GROUPS))
    for i, (name, label, color) in enumerate(scenarios):
        means = [evacuated[(evacuated.scenario == name) & (evacuated.group == g)].evacuation_time_s.mean()
                 for g in GROUPS]
        bars = ax.bar(x + (i - 1) * width, means, width - 0.03, color=color, label=label)
        for b, v in zip(bars, means):
            ax.text(b.get_x() + b.get_width() / 2, v + 2, f"{v:.0f}", ha="center", fontsize=8.5,
                    color="#333333")
    ax.set_xticks(x, [GROUP_LABELS[g] for g in GROUPS])
    ax.set_ylabel("średni czas wyjścia z budynku [s]")
    ax.legend(frameon=False, ncol=3, loc="upper left")
    ax.set_ylim(0, 175)
    style(ax)
    fig.tight_layout()
    fig.savefig(OUT / "fig_help_by_group.png", dpi=200)
    plt.close(fig)


def worst_case(agents):
    part = agents[agents.scenario == "worst_case"]
    outcomes = [("evacuated", "ewakuowani", BLUE), ("incapacitated", "niezdolni do ewakuacji (ofiary)", ORANGE),
                ("trapped", "uwięzieni przez ogień", VIOLET)]
    shares = {o: [(part[part.group == g].final_state == o).mean() * 100 for g in GROUPS] for o, _, _ in outcomes}
    fig, ax = plt.subplots(figsize=(8, 3.6))
    y = np.arange(len(GROUPS))[::-1]
    left = np.zeros(len(GROUPS))
    for o, label, color in outcomes:
        vals = np.array(shares[o])
        ax.barh(y, vals, left=left, color=color, label=label, height=0.6, edgecolor="white", lw=1.5)
        for yi, l, v in zip(y, left, vals):
            if v >= 4:
                ax.text(l + v / 2, yi, f"{v:.0f}%", ha="center", va="center", color="white", fontsize=9)
        left += vals
    ax.set_yticks(y, [GROUP_LABELS[g].replace("-\n", "") for g in GROUPS])
    ax.set_xlim(0, 100)
    ax.set_xlabel("odsetek osób z danej grupy [%]")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.25), fontsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "fig_worst_case.png", dpi=200)
    plt.close(fig)


# scenario order and Polish names on the figure (same as simulation/scenarios.py; repeated here so
# that this script runs without the simulation package)
TIME_ORDER = ["baseline", "no_alarm", "fast_fire", "lobby_fire", "side_exits_closed", "no_help",
              "full_help", "worst_case"]
TIME_LABELS = {"baseline": "bazowy", "no_alarm": "brak alarmu", "fast_fire": "szybki pożar",
               "lobby_fire": "pożar w holu", "side_exits_closed": "zamknięte wyjścia boczne",
               "no_help": "bez pomocy", "full_help": "pełna pomoc", "worst_case": "najgorszy przypadek"}


def plot_time_components(agents, order, labels, path):
    """Horizontal stacked bars: mean time until movement starts + mean walking time = mean
    evacuation time of evacuated persons, one bar per scenario (no title: the thesis caption is it)."""
    ink, quiet = "#1f1f1f", "#6b6b6b"
    done = agents[agents.evacuation_time_s.notna() & agents.start_time_s.notna()]
    rows = []
    for s in order:
        part = done[done.scenario == s]
        rows.append((labels[s], part.start_time_s.mean(),
                     (part.evacuation_time_s - part.start_time_s).mean()))
    rows = rows[::-1]                                      # first scenario on top
    fig, ax = plt.subplots(figsize=(9, 4.4))
    y = np.arange(len(rows))
    starts = np.array([r[1] for r in rows])
    walks = np.array([r[2] for r in rows])
    gap = 0.6                                              # white gap between segments [s]
    ax.barh(y, starts - gap / 2, height=0.62, color=BLUE,
            label="czas do rozpoczęcia ruchu (świadomość zagrożenia + faza przedruchowa)")
    ax.barh(y, walks - gap / 2, left=starts + gap / 2, height=0.62, color=ORANGE,
            label="czas przemieszczania do wyjścia")
    for yi, s0, w0 in zip(y, starts, walks):
        ax.text(s0 / 2, yi, f"{s0:.0f} s", ha="center", va="center", color="white", fontsize=9)
        ax.text(s0 + w0 + 1.5, yi, f"+ {w0:.0f} s = {s0 + w0:.0f} s", ha="left", va="center",
                color=ink, fontsize=9)
    ax.set_yticks(y, [r[0] for r in rows])
    ax.set_xlabel("średni czas osób ewakuowanych [s]", color=quiet)
    ax.set_xlim(0, float((starts + walks).max()) * 1.25)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color="#e5e5e5", lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", bbox_to_anchor=(0.45, -0.14), ncol=1, frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    agents = pd.read_csv(DATA / "experiments_agents.csv")
    overview = pd.read_csv(DATA / "experiments_overview.csv")
    alarm_curves(agents, overview)
    help_by_group(agents)
    worst_case(agents)
    plot_time_components(agents, TIME_ORDER, TIME_LABELS, OUT / "time_components.png")
    print(f"Figures: {OUT}")


if __name__ == "__main__":
    main()
