"""test_fixes.py - state across edits, tab isolation, gate count.   python test_fixes.py"""
from server import app

c = app.test_client()
tff = {"components": [{"id": 1, "type": "INPUT"}, {"id": 2, "type": "INPUT", "state": 1},
                      {"id": 3, "type": "CHIP", "chip": "TFF"}],
       "wires": [{"from": 2, "to": 3, "pin": 0}, {"from": 1, "to": 3, "pin": 1}], "session": "a", "doc": "1"}


def post(path, body):
    return c.post(path, json=body).get_json()


def toggle(changes, **ids):
    return post("/api/set", {"changes": changes, "session": "a", "doc": "1", **ids})


def q(body):
    return post("/api/compile", body)["values"]["3.0"]


assert q(tff) == 0
toggle({"1": 1}); toggle({"1": 0})
tff["components"][0]["state"] = 0
assert q(tff) == 1, "state lost on recompile"
post("/api/compile", {"components": [], "wires": [], "session": "b", "doc": "9"})
assert toggle({"1": 1})["changed"], "second tab interfered"
assert q(dict(tff, doc="2")) == 0, "new document must start clean"
r = c.post("/api/set", json={"changes": {}, "session": "zz"})
assert r.status_code == 409
ha = {"components": [{"id": 1, "type": "CHIP", "chip": "HALF_ADDER"}], "wires": []}
assert post("/api/compile", ha)["stats"]["gates"] == 2
print("ok fixes")
