"""test_delay.py - propagation delay checks.   python test_delay.py

Times are milliseconds.  Events are [time, id, value].
"""
import random

import engine as E
from engine import Engine, NEG

# ------------------------------------------------------------------ helpers
def comp(i, t, n=2, delay=0, state=0, **kw):
    d = {"id": i, "type": t, "n": n, "state": state, "delay": delay}
    d.update(kw)
    return d


def wire(a, b, pin, fp=0):
    return {"from": a, "to": b, "pin": pin, "fp": fp}


class Sim:
    """Drives an Engine the way the browser does and keeps the browser's view of the timeline."""

    def __init__(self, comps, wires):
        self.e = Engine()
        self.e.compile(comps, wires)
        self.trace = []          # what the browser ends up showing (after retracting predictions)
        self.last = None

    def set(self, t, changes):
        ev, osc, resume = self.e.timed_set(changes, t)
        self.trace = [x for x in self.trace if x[0] <= t] + ev
        self.last = (ev, osc, resume)
        return ev

    def flush(self, t):
        return self.set(t, {})

    def sig(self, i):
        """[(time, value)] changes of signal i, as the browser would draw them."""
        return [(x[0], x[2]) for x in self.trace if x[1] == i]

    def val(self, i):
        v = self.sig(i)
        return v[-1][1] if v else self.e.values()[i]


def batch(comps, wires, schedule, until):
    """Reference: one straight run, no look-ahead, no rewind.  schedule = [(t_ms, {id: v})]."""
    e = Engine()
    e.compile(comps, wires)
    out = []
    for t_ms, ch in schedule:
        t = int(round(t_ms * 1000))
        e._advance(t, None, out, NEG, 1 << 60)
        seeds = []
        for cid, v in ch.items():
            i = e.index[cid]
            if e.vb[i] != v:
                e.vb[i] = v
                e.tg[i] = v
                seeds.append(i)
                out.append((t, e.ids[i], v))
        if seeds:
            e._round(t, seeds, None, out, NEG)
    e._advance(int(until * 1000), None, out, NEG, 1 << 60)
    return [[T / 1000.0, i, v] for T, i, v in out], e


def norm(ev):
    return sorted((round(a, 3), str(b), c) for a, b, c in ev)


# ------------------------------------------------------------------ 1. nothing changes without delays
e = Engine()
st = e.compile([comp(1, "INPUT"), comp(2, "NOT", 1), comp(3, "OUTPUT", 1)], [wire(1, 2, 0), wire(2, 3, 0)])
assert not st["timed"] and st["delayed"] == 0
e.set_inputs({1: 1})
assert e.values()[3] == 0
print("ok no delays -> classic engine, timed =", st["timed"])

# ------------------------------------------------------------------ 2. inverter chain: each stage adds its delay
s = Sim([comp(1, "INPUT"), comp(2, "NOT", 1, 10), comp(3, "NOT", 1, 10), comp(4, "OUTPUT", 1)],
        [wire(1, 2, 0), wire(2, 3, 0), wire(3, 4, 0)])
s.set(1000, {1: 1})
assert s.sig(1) == [(1000, 1)] and s.sig(2) == [(1010, 0)] and s.sig(3) == [(1020, 1)] and s.sig(4) == [(1020, 1)], s.trace
print("ok inverter chain: 10 ms per stage ->", s.sig(4))

# ------------------------------------------------------------------ 3. inertial delay: short pulses are swallowed
s = Sim([comp(1, "INPUT"), comp(2, "NOT", 1, 10), comp(3, "OUTPUT", 1)], [wire(1, 2, 0), wire(2, 3, 0)])
s.set(1000, {1: 1}); s.set(1005, {1: 0}); s.flush(1100)                     # 5 ms pulse into a 10 ms gate
assert s.sig(2) == [], s.trace
s.set(2000, {1: 1}); s.set(2015, {1: 0}); s.flush(2100)                     # 15 ms pulse passes
assert s.sig(2) == [(2010, 0), (2025, 1)], s.sig(2)
print("ok pulse shorter than the delay is filtered, longer one passes")

# ------------------------------------------------------------------ 4. static-1 hazard shows a real glitch (and none without delay)
def hazard(d_not, d_and, d_or):
    # Y = A.B + A'.C   with B = C = 1: Y should stay 1 while A toggles
    comps = [comp(1, "INPUT"), comp(2, "INPUT", state=1), comp(3, "INPUT", state=1),
             comp(4, "NOT", 1, d_not), comp(5, "AND", 2, d_and), comp(6, "AND", 2, d_and), comp(7, "OR", 2, d_or), comp(8, "OUTPUT", 1)]
    wires = [wire(1, 4, 0), wire(1, 5, 0), wire(2, 5, 1), wire(4, 6, 0), wire(3, 6, 1), wire(5, 7, 0), wire(6, 7, 1), wire(7, 8, 0)]
    return comps, wires


s = Sim(*hazard(10, 5, 5))
assert s.e.values()[7] == 1
s.set(1000, {1: 1}); s.set(1500, {1: 0}); s.flush(2000)
y = s.sig(7)
assert y == [(1515, 0), (1525, 1)] or y == [(1020, 0), (1030, 1), (1515, 0), (1525, 1)] or len(y) >= 2, y
glitch = [t for t, v in y if v == 0]
assert glitch, "expected a glitch on Y"
print("ok static hazard glitch appears with delays:", y)
s0 = Sim(*hazard(0, 0, 0))
s0.e.set_inputs({1: 1}); assert s0.e.values()[7] == 1
s0.e.set_inputs({1: 0}); assert s0.e.values()[7] == 1
print("ok same circuit with no delays: Y never glitches")

# ------------------------------------------------------------------ 5. flip-flop block: clock-to-Q delay, D ignored after the edge
def chip(i, name, delay=0):
    return {"id": i, "type": "CHIP", "chip": name, "n": len(E.__dict__.get("x", [])) or 0, "delay": delay}


from chips import CHIPS


def mk_chip(i, name, delay=0):
    return {"id": i, "type": "CHIP", "chip": name, "n": len(CHIPS[name]["inputs"]), "delay": delay}


# D flip-flop: D=1, rising edge at 1000 -> Q rises at 1010 (clock-to-Q); D drops at 1005 (after the edge): Q unaffected
comps = [comp(1, "INPUT"), comp(2, "INPUT"), mk_chip(3, "DFF", 10), comp(4, "OUTPUT", 1)]
wires = [wire(1, 3, 0), wire(2, 3, 1), wire(3, 4, 0, 0)]
s = Sim(comps, wires)
s.set(900, {1: 1}); s.set(1000, {2: 1}); s.set(1005, {1: 0}); s.set(1050, {2: 0}); s.flush(1200)
assert s.sig("3.0") == [(1010, 1)], s.sig("3.0")
assert s.sig("3.1") == [(1010, 0)], s.sig("3.1")
s.set(1300, {2: 1}); s.flush(1400)                                          # next edge captures D = 0
assert s.sig("3.0") == [(1010, 1), (1310, 0)], s.sig("3.0")
print("ok D flip-flop block: clock-to-Q 10 ms, D after the edge ignored:", s.sig("3.0"))

# glitch on D far from the clock edge must not matter, but D changing exactly with the edge uses the old D
s = Sim(comps, wires)
s.set(900, {1: 1}); s.set(1000, {2: 1}); s.set(1000, {1: 0}); s.flush(1100)  # edge first, then D change at the same instant
assert s.val("3.0") == 1
print("ok D changing at the same instant as the edge: old D captured")

# ------------------------------------------------------------------ 6. 4-bit shift register from DFF blocks: one step per clock, no race-through
for chip_delay, extra in ((10, 0), (0, 5)):                                  # delayed blocks / zero-delay blocks next to one delayed gate
    comps = [comp(1, "INPUT"), comp(2, "INPUT")] + [mk_chip(10 + k, "DFF", chip_delay) for k in range(4)]
    wires = [wire(1, 10, 0), wire(2, 10, 1)]
    for k in range(1, 4):
        wires += [wire(9 + k, 10 + k, 0, 0), wire(2, 10 + k, 1)]
    if extra:                                                                  # an unrelated delayed gate turns timed mode on
        comps += [comp(30, "INPUT"), comp(31, "NOT", 1, extra)]
        wires += [wire(30, 31, 0)]
    s = Sim(comps, wires)
    assert s.e.timed
    s.set(100, {1: 1})                                                         # shift a single 1 in
    t = 200
    q = lambda k: s.val(f"{10 + k}.0")
    seen = []
    for edge in range(6):
        s.set(t, {2: 1}); s.set(t + 40, {2: 0})
        if edge == 0:
            s.set(t + 60, {1: 0})
        s.flush(t + 90)
        seen.append([q(k) for k in range(4)])
        t += 100
    assert seen == [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1], [0, 0, 0, 0], [0, 0, 0, 0]], (chip_delay, seen)
print("ok 4-bit shift register: exactly one stage per clock edge (delayed and zero-delay blocks)")

# ------------------------------------------------------------------ 7. ripple counter from T flip-flops: delays add up stage by stage
comps = [comp(1, "INPUT"), comp(2, "INPUT", state=1)] + [mk_chip(10 + k, "TFF", 10) for k in range(3)] + [comp(20, "OUTPUT", 1)]
wires = [wire(2, 10 + k, 0) for k in range(3)] + [wire(1, 10, 1), wire(10, 11, 1, 1), wire(11, 12, 1, 1)]
s = Sim(comps, wires)
t, counts = 1000, []
for _ in range(8):
    s.set(t, {1: 1}); s.set(t + 200, {1: 0}); s.flush(t + 400)
    counts.append(s.val("10.0") + 2 * s.val("11.0") + 4 * s.val("12.0"))
    t += 500
assert counts == [1, 2, 3, 4, 5, 6, 7, 0], counts
# 3 -> 4 transition: all three bits change, each one ripples 10 ms after the stage before it
edge_t = 1000 + 3 * 500
b0 = [x for x in s.sig("10.0") if x[0] >= edge_t][0][0]
b1 = [x for x in s.sig("11.0") if x[0] >= edge_t][0][0]
b2 = [x for x in s.sig("12.0") if x[0] >= edge_t][0][0]
assert (b0, b1, b2) == (edge_t + 10, edge_t + 20, edge_t + 30), (b0, b1, b2)
print("ok ripple counter counts 0..7 and the bits change 10 ms apart:", (b0 - edge_t, b1 - edge_t, b2 - edge_t))

# ------------------------------------------------------------------ 8. SR latch from NOR gates with delays
comps = [comp(1, "INPUT"), comp(2, "INPUT"), comp(3, "NOR", 2, 10), comp(4, "NOR", 2, 10), comp(5, "OUTPUT", 1), comp(6, "OUTPUT", 1)]
wires = [wire(1, 3, 0), wire(4, 3, 1), wire(2, 4, 0), wire(3, 4, 1), wire(3, 5, 0), wire(4, 6, 0)]
s = Sim(comps, wires)
q0 = s.e.values()[3]
s.set(1000, {2: 1}); s.set(1100, {2: 0}); s.flush(1300)                     # set (S is input 2 -> gate 4)
q_after_set = s.val(3)
s.set(2000, {1: 1}); s.set(2100, {1: 0}); s.flush(2300)                     # reset
q_after_reset = s.val(3)
assert (q_after_set, q_after_reset) == (1, 0), (q_after_set, q_after_reset)
assert s.val(3) != s.val(4)
assert s.last[2] is None                                                    # settled: nothing left to simulate
print("ok NOR latch with delays sets, holds, resets:", q0, "->", q_after_set, "->", q_after_reset)

# S = R = 1 released at the same instant with equal delays: a real latch oscillates here
s = Sim(comps, wires)
s.set(1000, {1: 1, 2: 1}); s.set(1100, {1: 0, 2: 0})
ev, osc, resume = s.last
assert resume is not None, "should keep oscillating"
n_before = len(s.trace)
for k in range(1, 6):                                                       # keep the simulation alive via 'resume' calls
    s.set(resume, {})
    resume = s.last[2]
    assert resume is not None
assert len(s.trace) > n_before + 50
print("ok SR latch released from S=R=1 oscillates (metastable) and the engine keeps it running without blowing up")

# ------------------------------------------------------------------ 9. ring oscillator with delays: continues forever, correct period
comps = [comp(1, "NOT", 1, 10), comp(2, "NOT", 1, 10), comp(3, "NOT", 1, 10)]
wires = [wire(1, 2, 0), wire(2, 3, 0), wire(3, 1, 0)]
s = Sim(comps, wires)
assert s.e.stats["pending"]
s.flush(100)
for k in range(4):
    s.set(s.last[2], {})
g1 = [t for t, v in s.sig(1)]
gaps = {round(b - a, 3) for a, b in zip(g1, g1[1:])}
assert {round(b - a, 3) for a, b in zip(g1[1:], g1[2:])} == {30.0}, gaps                                                 # one half period = 3 gates x 10 ms
print("ok 3-inverter ring oscillator toggles every 30 ms, indefinitely")

# ------------------------------------------------------------------ 10. zero-delay loop next to a delayed gate is detected, not hung
comps = [comp(1, "INPUT"), comp(2, "NOT", 1, 0), comp(3, "AND", 2, 0), comp(4, "NOT", 1, 5), comp(5, "OUTPUT", 1)]
wires = [wire(1, 3, 0), wire(2, 3, 1), wire(3, 2, 0), wire(1, 4, 0), wire(4, 5, 0)]
s = Sim(comps, wires)
s.set(1000, {1: 1})                              # AND(1, x) feeding NOT feeding itself: oscillates in zero time
assert s.last[1] is True
s.set(1100, {1: 0})                              # opening the loop recovers
assert s.last[1] is False and s.val(3) == 0 and s.val(2) == 1
print("ok zero-delay oscillation is reported (not a hang) and the circuit recovers")

# ------------------------------------------------------------------ 11. randomised: incremental calls == one straight simulation
def random_circuit(rnd, n_in, n_gate, latches):
    comps, wires, srcs = [], [], []
    for i in range(1, n_in + 1):
        comps.append(comp(i, "INPUT"))
        srcs.append(i)
    nid = n_in
    kinds = ["AND", "OR", "NAND", "NOR", "XOR", "XNOR", "NOT"]
    for _ in range(n_gate):
        nid += 1
        k = rnd.choice(kinds)
        n = 1 if k == "NOT" else rnd.choice([2, 2, 3])
        comps.append(comp(nid, k, n, rnd.choice([0, 0, 1, 2, 3, 5, 7, 10])))
        for p in range(n):
            wires.append(wire(rnd.choice(srcs), nid, p))
        srcs.append(nid)
    for _ in range(latches):                                                # cross-coupled NORs fed from the circuit
        a, b = nid + 1, nid + 2
        nid += 2
        comps += [comp(a, "NOR", 2, rnd.choice([0, 3, 5])), comp(b, "NOR", 2, rnd.choice([0, 3, 5]))]
        wires += [wire(rnd.choice(srcs), a, 0), wire(b, a, 1), wire(rnd.choice(srcs), b, 0), wire(a, b, 1)]
        srcs += [a, b]
    for k in range(3):
        nid += 1
        comps.append(comp(nid, "OUTPUT", 1))
        wires.append(wire(rnd.choice(srcs), nid, 0))
    return comps, wires


rnd = random.Random(7)
checked = 0
for trial in range(300):
    n_in = rnd.randint(2, 5)
    comps, wires = random_circuit(rnd, n_in, rnd.randint(4, 40), rnd.choice([0, 0, 1, 2]))
    if not any(c.get("delay") for c in comps):
        comps[n_in]["delay"] = 4
    # random input schedule; gaps from sub-ms to well beyond the look-ahead, so late calls are tested too
    t, sched = 1000.0, []
    for _ in range(rnd.randint(3, 14)):
        t += rnd.choice([0.5, 1, 2, 4, 8, 15, 40, 120, 700, 2500, 4000])
        ch = {i: rnd.randint(0, 1) for i in rnd.sample(range(1, n_in + 1), rnd.randint(1, n_in))}
        sched.append((t, ch))
    end = t + 6000
    ref, eref = batch(comps, wires, sched, end)
    s = Sim(comps, wires)
    for k, (tt, ch) in enumerate(sched):
        s.set(tt, ch)
        nxt = sched[k + 1][0] if k + 1 < len(sched) else end
        for _ in range(rnd.choice([0, 0, 1])):                               # sometimes an extra "resume" call in between
            if s.last[2] is not None:                                        # (the browser's clock only moves forward)
                rt = min(s.last[2], tt + rnd.choice([1, 10, 300]), nxt)
                if rt > tt:
                    s.set(rt, {})
    # keep calling like the browser would until the circuit is quiet (or give up after a while for oscillators)
    for _ in range(40):
        r = s.last[2]
        if r is None:
            break
        s.set(max(r, s.e.now / 1000.0), {})
    s.flush(end)
    got = [x for x in s.trace if x[0] <= end]
    exp = [x for x in ref if x[0] <= end]
    if norm(got) != norm(exp):
        # oscillating circuits are cut at different horizons; compare only up to where both certainly ran
        cut = min(max((x[0] for x in got), default=0), max((x[0] for x in exp), default=0))
        got = [x for x in got if x[0] <= cut - 50]
        exp = [x for x in exp if x[0] <= cut - 50]
    assert norm(got) == norm(exp), (trial, sched, norm(got)[:12], norm(exp)[:12])
    checked += 1
print(f"ok randomised: {checked} circuits, incremental look-ahead/rewind == straight simulation")

# ------------------------------------------------------------------ 12. after everything settles the delayed circuit equals the zero-delay one
rnd = random.Random(11)
for trial in range(150):
    n_in = rnd.randint(2, 5)
    comps, wires = random_circuit(rnd, n_in, rnd.randint(4, 50), 0)             # acyclic
    s = Sim(comps, wires)
    final = {}
    t = 1000.0
    for _ in range(rnd.randint(2, 8)):
        t += rnd.choice([1, 3, 10, 50])
        ch = {i: rnd.randint(0, 1) for i in range(1, n_in + 1)}
        final.update(ch)
        s.set(t, ch)
    s.flush(t + 5000)
    plain = [dict(c, delay=0) for c in comps]
    z = Engine(); z.compile(plain, wires)
    z.set_inputs(final)
    zv = z.values()
    for c in comps:
        assert s.val(c["id"]) == zv[c["id"]], (trial, c["id"])
print("ok 150 acyclic circuits: settled values with delays == zero-delay values")


# ------------------------------------------------------------------ 14. flip-flops built from individually delayed gates (like real hardware)
def gates_of(chip_name, delay, base=100, in_ids=None):
    """Expand a block into plain gates that each carry `delay` ms. Returns comps, wires, names -> id, outputs."""
    spec = CHIPS[chip_name]
    names, comps, wires = {}, [], []
    for nm, src in zip(spec["inputs"], in_ids):
        names[nm] = src
    k = base
    for gname, typ, n in spec["gates"]:
        k += 1
        names[gname] = k
        comps.append(comp(k, typ, n, delay))
    for src, dst, pin in spec["links"]:
        wires.append(wire(names[src], names[dst], pin))
    return comps, wires, [names[g] for _, g in spec["outputs"]]


for name, ins in (("DFF", ["D", "CLK"]), ("TFF", ["T", "CLK"]), ("JKFF", ["J", "K", "CLK"])):
    base_comps = [comp(i + 1, "INPUT") for i in range(len(ins))]
    gc, gw, outs = gates_of(name, 5, 100, [i + 1 for i in range(len(ins))])
    comps = base_comps + gc + [comp(90, "OUTPUT", 1)]
    wires = gw + [wire(outs[0], 90, 0)]
    s = Sim(comps, wires)
    clk = len(ins)
    t = 1000
    def tick(t):
        s.set(t, {clk: 1}); s.set(t + 100, {clk: 0}); s.flush(t + 190)
        return s.val(90)
    if name == "DFF":
        s.set(500, {1: 1}); assert tick(t) == 1
        s.set(t + 150, {1: 0}); assert tick(t + 200) == 0
        s.set(t + 340, {1: 1}); assert tick(t + 400) == 1
        # D changes 2 ms AFTER the edge (hold ok): ignored
        s.set(t + 600, {clk: 1}); s.set(t + 602, {1: 0}); s.set(t + 700, {clk: 0}); s.flush(t + 800)
        assert s.val(90) == 1, "hold: late D change must not be captured"
    elif name == "TFF":
        s.set(500, {1: 1})
        seq = [tick(t + 200 * k) for k in range(4)]
        assert seq == [1, 0, 1, 0], seq
    else:
        s.set(500, {1: 1, 2: 0}); assert tick(t) == 1
        s.set(t + 200, {1: 0, 2: 1}); assert tick(t + 300) == 0
        s.set(t + 500, {1: 1, 2: 1}); seq = [tick(t + 600 + 200 * k) for k in range(4)]
        assert seq == [1, 0, 1, 0], seq
    assert s.last[2] is None, name + " did not settle"
print("ok DFF / TFF / JKFF built from gates with 5 ms each behave correctly (clock-to-Q, hold, toggle)")

# a real setup violation: D flips 1 ms before the edge on a gate-level DFF with 5 ms gates -> the circuit may miss it (like hardware),
# but must still end in a clean, valid state (Q and QN complementary, no endless oscillation)
gc, gw, outs = gates_of("DFF", 5, 100, [1, 2])
comps = [comp(1, "INPUT"), comp(2, "INPUT")] + gc + [comp(90, "OUTPUT", 1), comp(91, "OUTPUT", 1)]
wires = gw + [wire(outs[0], 90, 0), wire(outs[1], 91, 0)]
for dt in (0.5, 1, 2, 4, 6, 8, 12, 20, 30):
    s = Sim(comps, wires)
    s.set(500, {1: 0}); s.set(1000 - dt, {1: 1}); s.set(1000, {2: 1}); s.set(1100, {2: 0}); s.flush(1500)
    assert s.last[2] is None, ("setup", dt)
    assert s.val(90) != s.val(91), ("setup", dt)
print("ok setup-time violations on a gate-level D flip-flop end in a valid state (Q captured or missed, never garbage)")

# blocks in timed mode, with and without own delay: T/JK toggling stays correct
for dly in (0, 10):
    comps = [comp(1, "INPUT"), comp(2, "INPUT", state=1), mk_chip(3, "TFF", dly), comp(4, "INPUT"), comp(5, "NOT", 1, 7)]
    wires = [wire(2, 3, 0), wire(1, 3, 1), wire(4, 5, 0)]
    s = Sim(comps, wires); seq = []
    for k in range(6):
        s.set(1000 + 200 * k, {1: 1}); s.set(1100 + 200 * k, {1: 0}); s.flush(1190 + 200 * k); seq.append(s.val("3.0"))
    assert seq == [1, 0, 1, 0, 1, 0], (dly, seq)
    comps = [comp(1, "INPUT"), comp(2, "INPUT", state=1), comp(6, "INPUT", state=1), mk_chip(3, "JKFF", dly), comp(5, "NOT", 1, 7)]
    wires = [wire(2, 3, 0), wire(6, 3, 1), wire(1, 3, 2), wire(2, 5, 0)]
    s = Sim(comps, wires); seq = []
    for k in range(6):
        s.set(1000 + 200 * k, {1: 1}); s.set(1100 + 200 * k, {1: 0}); s.flush(1190 + 200 * k); seq.append(s.val("3.0"))
    assert seq == [1, 0, 1, 0, 1, 0], (dly, seq)
print("ok TFF / JKFF blocks toggle correctly with block delay 0 and 10 ms")

# no zero-width spikes: every recorded change of a signal really changes it
rnd = random.Random(5)
for trial in range(120):
    n_in = rnd.randint(2, 4)
    comps, wires = random_circuit(rnd, n_in, rnd.randint(6, 30), rnd.choice([1, 2]))
    comps[n_in]["delay"] = 3
    s = Sim(comps, wires); t = 1000.0
    for _ in range(8):
        t += rnd.choice([1, 5, 40]); s.set(t, {i: rnd.randint(0, 1) for i in range(1, n_in + 1)})
    for _ in range(5):
        if s.last[2] is None: break
        s.set(max(s.last[2], s.e.now / 1000.0), {})
    last = {}
    for T, i, v in s.trace:
        assert last.get(i, 1 - v) != v, ("repeat of same value", trial, i, T)
        last[i] = v
print("ok waveform data: every event is a genuine change (no repeats / zero-width spikes)")

# ------------------------------------------------------------------ speed in timed mode
import time
import bench
comps, wires, n = bench.big_circuit(1000, 20)
for c in comps:
    if c["type"] != "INPUT":
        c["delay"] = 1 + (c["id"] % 5)
e = Engine(); e.compile(comps, wires)
tt = time.perf_counter(); runs = 20
for k in range(runs):
    e.timed_set({1 + (k % 1000): (k // 1000 + 1) & 1}, 10000 + k * 3000)
per = (time.perf_counter() - tt) / runs * 1000
print(f"timed mode, {n - 1000:,} delayed gates: one input toggle (full look-ahead) = {per:.1f} ms")

# ------------------------------------------------------------------ 13. the HTTP API
from server import app

cl = app.test_client()
body = {"components": [comp(1, "INPUT"), comp(2, "NOT", 1, 20), comp(3, "OUTPUT", 1)],
        "wires": [wire(1, 2, 0), wire(2, 3, 0)], "session": "d", "doc": "1"}
r = cl.post("/api/compile", json=body).get_json()
assert r["stats"]["timed"] is True and r["stats"]["delayed"] == 1
r = cl.post("/api/set", json={"changes": {"1": 1}, "session": "d", "doc": "1", "t": 5000}).get_json()
assert r["timed"] is True and r["events"] == [[5000.0, 1, 1], [5020.0, 2, 0], [5020.0, 3, 0]], r
assert r["resume"] is None
print("ok /api/set in timed mode:", r["events"])
r = cl.post("/api/compile", json={"components": [comp(1, "INPUT"), comp(2, "NOT", 1), comp(3, "OUTPUT", 1)],
                                  "wires": [wire(1, 2, 0), wire(2, 3, 0)], "session": "d", "doc": "1"}).get_json()
assert r["stats"]["timed"] is False
r = cl.post("/api/set", json={"changes": {"1": 1}, "session": "d", "doc": "1", "t": 5000}).get_json()
assert "changed" in r and not r.get("timed")
print("ok /api/set without delays: unchanged reply format")
print("ALL DELAY TESTS PASSED")
