"""
server.py - tiny Flask backend for the logic editor.

    pip install flask numpy
    python server.py          ->  http://127.0.0.1:5000

Endpoints
    POST /api/compile  {components, wires}  -> compile circuit, return all signal values
    POST /api/set      {changes: {id: 0|1}, t} -> flip inputs, return only the signals that changed.
                       With propagation delays (stats.timed) the reply is a list of timestamped
                       events instead: {timed: true, events: [[t_ms, id, value], ...], resume}
    POST /api/truth    {components, wires}  -> full truth table (bit-parallel)
"""

import os
import threading
import time
from collections import OrderedDict

from flask import Flask, jsonify, request, send_from_directory

from chips import catalog
from engine import CircuitError, Engine

HERE = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(HERE, "static"), static_url_path="/static")

MAX_SESSIONS = 32
sessions = OrderedDict()   # browser tab id -> (document id, Engine)


def engine_for(data):
    """One live circuit per tab. A new document id starts from a clean state."""
    sid, doc = str(data.get("session", "")), str(data.get("doc", ""))
    entry = sessions.get(sid)
    if entry is None or entry[0] != doc:
        entry = sessions[sid] = (doc, Engine())
    sessions.move_to_end(sid)
    while len(sessions) > MAX_SESSIONS:
        sessions.popitem(last=False)
    return entry[1]

lock = threading.Lock()


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


def _payload():
    data = request.get_json(force=True, silent=True) or {}
    return data.get("components", []), data.get("wires", []), data


@app.get("/api/chips")
def chips():
    return jsonify(catalog())


@app.post("/api/compile")
def compile_circuit():
    comps, wires, data = _payload()
    with lock:
        engine = engine_for(data)
        stats = engine.compile(comps, wires)
        return jsonify(
            values={str(k): v for k, v in engine.values().items()},
            oscillating=engine.oscillating,
            stats=stats,
        )


@app.post("/api/set")
def set_inputs():
    _, _, data = _payload()
    changes = data.get("changes", {})
    with lock:
        entry = sessions.get(str(data.get("session", "")))
        engine = entry[1] if entry and entry[0] == str(data.get("doc", "")) else None
        if engine is None or not engine.compiled:
            return jsonify(error="circuit not compiled yet"), 409
        t0 = time.perf_counter()
        if engine.timed:
            try:
                t_ms = float(data.get("t"))
            except (TypeError, ValueError):
                t_ms = engine.now / 1000.0
            events, osc, resume = engine.timed_set(changes, t_ms)
            ms = (time.perf_counter() - t0) * 1000
            return jsonify(timed=True, events=events, resume=resume, oscillating=osc, eval_ms=round(ms, 4))
        changed, osc = engine.set_inputs(changes)
        ms = (time.perf_counter() - t0) * 1000
    return jsonify(changed=changed, oscillating=osc, eval_ms=round(ms, 4))


@app.post("/api/truth")
def truth():
    comps, wires, _ = _payload()
    engine = Engine()      # separate engine: the live circuit is not touched
    engine.compile(comps, wires)
    ins, outs, rows = engine.truth_table()
    return jsonify(inputs=ins, outputs=outs, rows=rows)


@app.errorhandler(CircuitError)
def circuit_error(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(Exception)
def other_error(e):
    code = getattr(e, "code", 500)
    return jsonify(error=f"{type(e).__name__}: {e}"), code if isinstance(code, int) else 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
