"""Tests of the interface between the simulation and the web page (simulation/webapi.py)."""
import json

import pytest

from simulation import webapi


def test_reset_step_and_state_are_json_serialisable():
    sim = webapi.Simulation()
    data = sim.reset({"seed": 3, "scenario": "lobby_fire", "params": {"n_adults": 20}})
    assert data["layout"]["width"] > 0 and data["state"]["stats"]["total"] == 20 + 30 + 20 + 10
    state = sim.step({"steps": 40})
    assert state["stats"]["time_s"] == pytest.approx(10.0)
    json.dumps(webapi.clean(state))
    json.dumps(webapi.clean(data))


def test_every_scenario_preset_is_valid():
    sim = webapi.Simulation()
    for name in webapi.SCENARIOS:
        sim.reset({"seed": 1, "scenario": name, "params": {"n_adults": 5, "n_children": 2,
                                                           "n_elderly": 2, "n_disabled": 1}})


def test_invalid_input_is_rejected():
    sim = webapi.Simulation()
    with pytest.raises(ValueError):
        sim.reset({"scenario": "does_not_exist"})
    with pytest.raises(ValueError):
        sim.reset({"scenario": "baseline", "params": {"bad_parameter": 1}})
    for bad in (webapi.MAX_PER_GROUP + 1, -1):
        with pytest.raises(ValueError):
            sim.reset({"scenario": "baseline", "params": {"n_elderly": bad}})
    sim.reset({"seed": 1, "scenario": "baseline", "params": {"n_adults": webapi.MAX_PER_GROUP}})


def test_fire_origin_can_be_chosen_but_not_in_a_wall():
    sim = webapi.Simulation()
    data = sim.reset({"seed": 1, "scenario": "baseline", "params": {"fire_origin": [60, 10]}})
    assert data["layout"]["fire_origin"] == [60, 10]
    with pytest.raises(ValueError):
        sim.reset({"seed": 1, "scenario": "baseline", "params": {"fire_origin": [0, 0]}})


def test_runs_without_seed_get_different_random_seeds():
    sim = webapi.Simulation()
    seeds = {sim.reset({"scenario": "baseline"})["settings"]["seed"] for _ in range(3)}
    assert len(seeds) == 3


def test_browser_mode_interface_answers_json():
    """simulation/webapi.py is also run by Pyodide in the browser: JSON in, JSON out."""
    sim = webapi.Simulation()
    cfg = json.loads(sim.handle_json("/api/config"))["data"]
    assert set(cfg["groups"]) == {"adult", "child", "elderly", "disabled"}
    state = json.loads(sim.handle_json("/api/step", json.dumps({"steps": 8})))["data"]
    assert state["stats"]["time_s"] == pytest.approx(2.0)
    assert "error" in json.loads(sim.handle_json("/api/reset", json.dumps({"scenario": "nope"})))


def test_browser_bundle_contains_the_model_but_not_matplotlib():
    files = webapi.bundle_sources()
    assert "simulation/model.py" in files and "simulation/webapi.py" in files
    assert "simulation/layouts/ring_corridor.txt" in files
    assert "simulation/visualization.py" not in files
