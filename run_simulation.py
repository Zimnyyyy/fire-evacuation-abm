"""Single run of the evacuation simulation.

Run in PyCharm: right-click the file -> Run 'run_simulation'.
Results are written to the wyniki/ folder.
"""
from pathlib import Path

from simulation import EvacuationModel
from simulation.visualization import (plot_hazards, plot_progress, save_animation, save_frame,
                                      show_live)

# ----------------------------------------------------------------------------- settings
SEED = 1                 # random seed – the same number always gives the same run
MODE = "live"            # "live" – animated window, "gif" – save animation, "fast" – no graphics
PARAMS = {               # any parameter from simulation/parameters.py, e.g.
    # "fire_speed": 2.0,             # fast fire
    # "alarm_mode": "none",          # no fire alarm
    # "fire_origin": (37, 58),       # fire in the lobby next to the main exit
}
# -----------------------------------------------------------------------------

RESULTS = Path(__file__).resolve().parent / "wyniki"


def main():
    for sub in ("dane", "wykresy", "animacje"):
        (RESULTS / sub).mkdir(parents=True, exist_ok=True)
    model = EvacuationModel(seed=SEED, **PARAMS)
    print(f"Fire origin: {model.fire.origin}, people: {len(model.people)}, exits: {model.building.exit_names}")
    save_frame(model, RESULTS / "wykresy" / f"initial_state_seed{SEED}.png")

    if MODE == "live":
        show_live(model)
    elif MODE == "gif":
        print("Saving the animation (this may take a minute)...")
        save_animation(model, RESULTS / "animacje" / f"run_seed{SEED}.gif")
    model.run()   # finishes the run if the window was closed early

    model.history_df().to_csv(RESULTS / "dane" / f"history_seed{SEED}.csv", index=False)
    model.agents_df().to_csv(RESULTS / "dane" / f"agents_seed{SEED}.csv", index=False)
    plot_progress(model, RESULTS / "wykresy" / f"progress_seed{SEED}.png")
    plot_hazards(model, RESULTS / "wykresy" / f"hazards_seed{SEED}.png")
    save_frame(model, RESULTS / "wykresy" / f"final_state_seed{SEED}.png")

    print("\nSummary:")
    for k, v in model.summary().items():
        print(f"  {k:28s} {v:.3f}" if isinstance(v, float) else f"  {k:28s} {v}")
    print(f"\nFiles saved to: {RESULTS}")


if __name__ == "__main__":
    main()
