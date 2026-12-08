// Browser mode: runs the Python model with Pyodide (CPython compiled to WebAssembly) in a Web
// Worker, so the page stays responsive while the model computes. Used when the page is hosted as
// static files (no Python server). Requests use the same paths as the local server's API and are
// answered by simulation/webapi.py.
//
// The worker is an ES module (created with {type: "module"}): Pyodide is loaded with `import`,
// which fetches in CORS mode. importScripts() was refused in classic workers by the tested browsers.

// Versions are pinned so that every visitor runs exactly the same software (tested together).
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.3/full/pyodide.mjs";

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.3/full/";
const MESA_REQUIREMENT = "mesa==3.5.4";
const APP_DIR = "/home/pyodide/app";

let sim = null;

function progress(text) {
  postMessage({ type: "progress", text });
}

async function boot() {
  progress("Pobieranie środowiska Python (Pyodide)…");
  const pyodide = await loadPyodide({ indexURL: PYODIDE_URL });

  progress("Wczytywanie bibliotek numpy i pandas…");
  await pyodide.loadPackage(["micropip", "numpy", "pandas"]);

  progress("Instalowanie biblioteki Mesa…");
  await pyodide.pyimport("micropip").install(MESA_REQUIREMENT);

  progress("Wczytywanie modelu ewakuacji…");
  const response = await fetch("py_bundle.json", { cache: "no-cache" });
  if (!response.ok) throw new Error("brak pliku py_bundle.json (" + response.status + ")");
  const files = await response.json();
  for (const [path, text] of Object.entries(files)) {
    const dir = APP_DIR + "/" + path.split("/").slice(0, -1).join("/");
    pyodide.FS.mkdirTree(dir);
    pyodide.FS.writeFile(APP_DIR + "/" + path, text);
  }
  pyodide.runPython(`import sys; sys.path.insert(0, "${APP_DIR}")`);
  sim = pyodide.runPython("from simulation.webapi import Simulation\nSimulation()");
}

const ready = boot().then(
  () => postMessage({ type: "ready" }),
  (err) => postMessage({ type: "fatal", text: String(err && err.message || err) }),
);

onmessage = async (event) => {
  const { id, path, body } = event.data;
  await ready;
  if (!sim) {
    postMessage({ id, error: "symulacja nie została uruchomiona" });
    return;
  }
  try {
    const answer = JSON.parse(sim.handle_json(path, JSON.stringify(body || {})));
    postMessage({ id, ...answer });
  } catch (err) {
    postMessage({ id, error: String(err && err.message || err) });
  }
};
