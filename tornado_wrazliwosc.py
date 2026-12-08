"""Reads wyniki/dane/sensitivity.csv and sensitivity_worst_case.csv and writes
wyniki/wykresy/tornado_wrazliwosc.png.
Panel a: change of mean P95 evacuation time in the baseline scenario.
Panel b: change of mean survival rate in the worst case [percentage points].
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "wyniki" / "dane"
OUT = ROOT / "wyniki" / "wykresy" / "tornado_wrazliwosc.png"

LABELS = {
    "communication_radius_m": "zasięg komunikacji (4 m)",
    "detector_confirm_s": "czas potwierdzenia czujki (30 s)",
    "fire_smoke_k_s": "ilość dymu z ognia",
    "detector_extinction": "próg zadziałania czujki",
    "fire_spread_floor": "tempo rozprzestrzeniania ognia",
    "flame_survival_factor": "odporność na płomienie",
    "smoke_exchanges_per_s": "tempo rozchodzenia się dymu",
}
LIGHT, DARK = "#9FD6CA", "#1F7A6B"  # WGiK faculty teal (light / dark)
INK, GRID, TITLE = "#1E2526", "#E3ECEA", "#17423B"


def deltas(df, metric):
    """Change of `metric` for x0.5 and x2 of each parameter, sorted by the span."""
    ref = df.loc[df.scenario == "reference", metric].iloc[0]
    d = df[df.scenario != "reference"].copy()
    d["param"] = d.scenario.str.rsplit(" ", n=1).str[0]
    d["factor"] = d.scenario.str.rsplit(" ", n=1).str[1]
    p = d.pivot(index="param", columns="factor", values=metric) - ref
    p["span"] = (p["x0.5"] - p["x2.0"]).abs()
    return p.sort_values("span", ascending=False)


def main():
    plt.rcParams.update({"font.family": "sans-serif",
                         "font.sans-serif": ["Arial", "Liberation Sans", "DejaVu Sans"],
                         "font.size": 18, "axes.titlesize": 20, "axes.labelsize": 20,
                         "xtick.labelsize": 18, "legend.fontsize": 18,
                         "axes.spines.top": False, "axes.spines.right": False})
    specs = [
        (pd.read_csv(DATA / "sensitivity.csv"), "p95_evacuation_time_s_mean", 1,
         "zmiana czasu P95 [s]", "Scenariusz bazowy: czas ewakuacji"),
        (pd.read_csv(DATA / "sensitivity_worst_case.csv"), "survival_rate_mean", 100,
         "zmiana przeżywalności [p.p.]", "Najgorszy przypadek: przeżywalność"),
    ]
    step, h = 1.8, 0.32
    fig, axs = plt.subplots(1, 2, figsize=(12.3, 5.8), gridspec_kw=dict(wspace=0.14))
    fig.subplots_adjust(left=0.02, right=0.98, top=0.89, bottom=0.25)
    for ax, (df, metric, k, xlabel, title) in zip(axs, specs):
        p = (deltas(df, metric) * k).head(5)
        lim = np.ceil(np.abs(p[["x0.5", "x2.0"]].values).max() / 10) * 10 + 2
        for x in np.arange(-30, 31, 10):
            if x:
                ax.axvline(x, color=GRID, lw=1, zorder=0)
        for i, (name, row) in enumerate(p.iterrows()):
            y0 = -i * step
            ax.text(-lim + 0.3, y0 + h / 2 + 0.1, LABELS.get(name, name), va="bottom", ha="left",
                    color=INK, zorder=6, bbox=dict(fc="white", ec="none", pad=1.5))
            ax.barh(y0, row["x0.5"], h, color=LIGHT, zorder=3)
            ax.barh(y0 - h - 0.05, row["x2.0"], h, color=DARK, zorder=3)
        ax.axvline(0, color=INK, lw=1.2, zorder=4)
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-4 * step - h - 0.4, 1.05)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color("#9AA5A3")
        ax.tick_params(axis="x", colors="#3B4446")
        ax.set_xlabel(xlabel, color=INK)
        ax.set_title(title, loc="left", pad=14, color=TITLE, fontweight="bold")
    fig.legend([Patch(color=LIGHT), Patch(color=DARK)],
               ["parametr zmniejszony o połowę (×0,5)", "parametr podwojony (×2)"],
               loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(0.5, 0.0),
               handlelength=1.4, columnspacing=2.5)
    fig.savefig(OUT, dpi=200)
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
