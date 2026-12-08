"""Matplotlib visualisation for checking runs and producing thesis figures.

Plot texts are in Polish because the figures are used in the thesis.
(The interactive web interface is a separate component.)
"""
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import animation
from matplotlib.lines import Line2D

from .building import EXIT, OBSTACLE, WALL
from .parameters import ACTIVE_STATES, INCAPACITATED, PROFILES
from .toxicity import SMOKE_LEVELS

FLOOR_COLOR = np.array([0.97, 0.97, 0.95])
WALL_COLOR = np.array([0.15, 0.15, 0.15])
FURNITURE_COLOR = np.array([0.75, 0.66, 0.55])
EXIT_COLOR = np.array([0.10, 0.70, 0.25])
FIRE_COLOR = np.array([1.00, 0.35, 0.00])
SMOKE_COLOR = np.array([0.30, 0.30, 0.33])
TRAPPED_COLOR = "#d97706"
DETECTOR_COLOR = "#2563eb"
DETECTOR_ON_COLOR = "#dc2626"
SMOKE_LIMITS = np.array([row[1] for row in SMOKE_LEVELS])
SMOKE_OPACITY = np.array([0.0, 0.15, 0.35, 0.6, 0.75, 0.85])


def background_image(model):
    """RGB image of the floor plan with smoke (opacity from visibility) and fire."""
    g = model.building.grid
    rgb = np.empty(g.shape + (3,))
    rgb[:] = FLOOR_COLOR
    rgb[g == OBSTACLE] = FURNITURE_COLOR
    rgb[g == EXIT] = EXIT_COLOR
    # opacity grows with the smoke level (toxicity.SMOKE_LEVELS)
    alpha = SMOKE_OPACITY[np.digitize(model.extinction, SMOKE_LIMITS) - 1][..., None]
    rgb = rgb * (1 - alpha) + SMOKE_COLOR * alpha
    rgb[model.fire.burning] = FIRE_COLOR
    rgb[g == WALL] = WALL_COLOR
    return rgb


def _legend(ax):
    handles = [Line2D([], [], marker="o", ls="", color=p.color, label=p.label) for p in PROFILES.values()]
    handles += [
        Line2D([], [], marker="x", ls="", color="black", label="ofiara (dawka ≥ próg)"),
        Line2D([], [], marker="s", ls="", markerfacecolor="none", markeredgecolor=TRAPPED_COLOR,
               label="uwięziony (brak drogi do wyjścia)"),
        Line2D([], [], color="black", lw=1.5, label="pomoc"),
        Line2D([], [], marker="s", ls="", color=FIRE_COLOR, label="ogień"),
        Line2D([], [], marker="s", ls="", color=SMOKE_COLOR, label="dym"),
        Line2D([], [], marker="s", ls="", color=EXIT_COLOR, label="wyjście"),
        Line2D([], [], marker="*", ls="", color=DETECTOR_COLOR, alpha=0.6, label="czujka dymu"),
        Line2D([], [], marker="*", ls="", color=DETECTOR_ON_COLOR, alpha=0.75, label="czujka – wykryła dym"),
    ]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8, frameon=False)


def draw_state(model, ax):
    ax.clear()
    ax.imshow(background_image(model), interpolation="nearest")
    active = [a for a in model.people if a.state in ACTIVE_STATES]
    for group, profile in PROFILES.items():
        pts = [a.pos for a in active if a.group == group]
        if pts:
            xs, ys = zip(*pts)
            ax.scatter(xs, ys, s=14, c=profile.color, edgecolors="white", linewidths=0.4, zorder=3)
    for a in active:
        if a.helpee is not None:
            (x1, y1), (x2, y2) = a.pos, a.helpee.pos
            ax.plot([x1, x2], [y1, y2], color="black", lw=1.2, zorder=2)
    trapped = [a.pos for a in active if model.is_trapped(a)]
    if trapped:
        xs, ys = zip(*trapped)
        ax.scatter(xs, ys, s=60, marker="s", facecolors="none", edgecolors=TRAPPED_COLOR, linewidths=1.2, zorder=4)
    if model.p["alarm_mode"] == "detector":
        on = model.detector_on
        for mask, color, alpha in ((~on, DETECTOR_COLOR, 0.6), (on, DETECTOR_ON_COLOR, 0.75)):
            if mask.any():
                ax.scatter(model.detector_x[mask], model.detector_y[mask], s=70, marker="*",
                           c=color, alpha=alpha, linewidths=0, zorder=2)
    dead = [a.pos for a in model.people if a.state == INCAPACITATED]
    if dead:
        xs, ys = zip(*dead)
        ax.scatter(xs, ys, s=18, marker="x", c="black", zorder=4)
    s = model.stats()
    alarm = "tak" if s["alarm"] else "nie"
    ax.set_title(f"t = {s['time_s']:.0f} s   |   w budynku: {s['remaining']}   ewakuowani: {s['evacuated']}   "
                 f"ofiary: {s['deaths']}   uwięzieni: {s['trapped']}   |   alarm: {alarm}   pożar: {s['fire_area_m2']:.1f} m²", fontsize=9)
    ax.set_xticks([])
    ax.set_yticks([])
    _legend(ax)


def _figure(model):
    """Figure sized to the plan: wide plans (e.g. 100 x 40 cells) vs. compact ones (75 x 65)."""
    ratio = model.building.height / model.building.width
    fig, ax = plt.subplots(figsize=(12, 5.6) if ratio < 0.6 else (11, 8.5))
    fig.subplots_adjust(left=0.01, right=0.80, top=0.93, bottom=0.02)
    return fig, ax


def show_live(model, delay=0.01, steps_per_frame=4):
    """Runs the simulation and shows it in a window as it goes (4 steps = 1 s per frame)."""
    plt.ion()
    fig, ax = _figure(model)
    draw_state(model, ax)
    while model.running and plt.fignum_exists(fig.number):
        for _ in range(steps_per_frame):
            if model.running:
                model.step()
        draw_state(model, ax)
        plt.pause(delay)
    plt.ioff()
    plt.show()


def save_animation(model, path, steps_per_frame=8, fps=10):
    """Runs the simulation to the end and saves it as a GIF (default: 2 s of simulation per frame)."""
    fig, ax = _figure(model)

    def frames():
        yield 0
        while model.running:
            for _ in range(steps_per_frame):
                if model.running:
                    model.step()
            yield model.step_index

    anim = animation.FuncAnimation(fig, lambda _: draw_state(model, ax) or [], frames=frames,
                                   cache_frame_data=False, blit=False)
    anim.save(path, writer=animation.PillowWriter(fps=fps))
    plt.close(fig)


def save_frame(model, path):
    fig, ax = _figure(model)
    draw_state(model, ax)
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_progress(model, path=None):
    """Number of people inside, evacuated and incapacitated over time, with the alarm time."""
    df = model.history_df()
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(df["time_s"], df["in_building"], label="w budynku", color="#555555")
    ax.plot(df["time_s"], df["evacuated"], label="ewakuowani", color=EXIT_COLOR)
    ax.plot(df["time_s"], df["incapacitated"], label="ofiary", color="#d62728")
    if df["trapped"].max() > 0:
        ax.plot(df["time_s"], df["trapped"], label="uwięzieni", color=TRAPPED_COLOR)
    if model.alarm_time is not None:
        ax.axvline(model.alarm_time, color="black", ls=":", lw=1, label="alarm")
    ax.set_xlabel("czas [s]")
    ax.set_ylabel("liczba osób")
    ax.set_title("Przebieg ewakuacji")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=200)
        plt.close(fig)
    return fig


def plot_hazards(model, path=None):
    """Burning area and conditions at the occupants' positions over time."""
    df = model.history_df()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    ax1.plot(df["time_s"], df["fire_area_m2"], color=FIRE_COLOR)
    ax1.set_ylabel("powierzchnia pożaru [m²]")
    ax1.grid(alpha=0.3)
    ax1.set_title("Rozwój pożaru i warunki w miejscu przebywania ludzi")
    ax2.plot(df["time_s"], df["mean_extinction_at_agents"], color=SMOKE_COLOR, label="śr. współczynnik ekstynkcji K [1/m]")
    ax2.plot(df["time_s"], df["mean_fed_active"], color="#d62728", label="śr. dawka / próg")
    ax2.set_xlabel("czas [s]")
    ax2.grid(alpha=0.3)
    ax2.legend(fontsize=8)
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=200)
        plt.close(fig)
    return fig
