"""test_chips.py - checks every pre-designed block.   python test_chips.py"""
import itertools
from engine import Engine
from chips import CHIPS


def build(chip, extra_inputs=None):
    spec = CHIPS[chip]
    comps = [{"id": 100, "type": "CHIP", "chip": chip, "n": len(spec["inputs"])}]
    wires = []
    for j, nm in enumerate(spec["inputs"]):
        comps.append({"id": j + 1, "type": "INPUT", "label": nm})
        wires.append({"from": j + 1, "to": 100, "pin": j, "fp": 0})
    for k, (nm, _) in enumerate(spec["outputs"]):
        comps.append({"id": 50 + k, "type": "OUTPUT", "label": nm})
        wires.append({"from": 100, "fp": k, "to": 50 + k, "pin": 0})
    e = Engine(); e.compile(comps, wires)
    return e, spec


def setv(e, spec, **kw):
    e.set_inputs({i + 1: kw[nm] for i, nm in enumerate(spec["inputs"]) if nm in kw})


def out(e, spec):
    v = e.values()
    return [v[50 + k] for k in range(len(spec["outputs"]))]


def comb(chip, fn):
    e, spec = build(chip)
    n = len(spec["inputs"])
    for bits in itertools.product((0, 1), repeat=n):
        setv(e, spec, **dict(zip(spec["inputs"], bits)))
        assert out(e, spec) == fn(*bits), (chip, bits, out(e, spec), fn(*bits))
    print("ok", chip)


comb("HALF_ADDER", lambda a, b: [a ^ b, a & b])
comb("FULL_ADDER", lambda a, b, c: [(a + b + c) & 1, (a + b + c) >> 1])
comb("MUX2", lambda d0, d1, s: [d1 if s else d0])
comb("MUX4", lambda d0, d1, d2, d3, s0, s1: [[d0, d1, d2, d3][s1 * 2 + s0]])
comb("DECODER24", lambda a0, a1, en: [int(en and (a1 * 2 + a0) == k) for k in range(4)])

# 4-bit adder: all 512 input combinations
e, spec = build("ADDER4")
for A in range(16):
    for B in range(16):
        for cin in (0, 1):
            kw = {f"A{i}": (A >> i) & 1 for i in range(4)}
            kw.update({f"B{i}": (B >> i) & 1 for i in range(4)}); kw["CIN"] = cin
            setv(e, spec, **kw)
            o = out(e, spec); total = sum(o[i] << i for i in range(4)) + (o[4] << 4)
            assert total == A + B + cin, (A, B, cin, o)
print("ok ADDER4 (512 cases)")

# SR latch
e, spec = build("SR_LATCH")
assert out(e, spec) == [0, 1]
setv(e, spec, S=1); setv(e, spec, S=0); assert out(e, spec) == [1, 0]
setv(e, spec, R=1); setv(e, spec, R=0); assert out(e, spec) == [0, 1]
print("ok SR_LATCH")

# D latch: transparent while EN=1, holds while EN=0
e, spec = build("D_LATCH")
assert out(e, spec) == [0, 1]
setv(e, spec, D=1); assert out(e, spec) == [0, 1]           # EN=0: holds
setv(e, spec, EN=1); assert out(e, spec) == [1, 0]          # transparent
setv(e, spec, D=0); assert out(e, spec) == [0, 1]
setv(e, spec, D=1); setv(e, spec, EN=0); setv(e, spec, D=0); assert out(e, spec) == [1, 0]
print("ok D_LATCH")

def clock(e, spec):
    setv(e, spec, CLK=1); setv(e, spec, CLK=0)

# D flip-flop: rising-edge only
e, spec = build("DFF")
assert out(e, spec) == [0, 1]
setv(e, spec, D=1); assert out(e, spec) == [0, 1]           # no edge yet
setv(e, spec, CLK=1); assert out(e, spec) == [1, 0]         # rising edge
setv(e, spec, D=0); assert out(e, spec) == [1, 0]           # D changes while CLK=1: ignored
setv(e, spec, CLK=0); assert out(e, spec) == [1, 0]         # falling edge: ignored
setv(e, spec, CLK=1); assert out(e, spec) == [0, 1]
print("ok DFF")

# T flip-flop: toggles when T=1
e, spec = build("TFF")
setv(e, spec, T=1)
seq = []
for _ in range(4):
    clock(e, spec); seq.append(out(e, spec)[0])
assert seq == [1, 0, 1, 0], seq
setv(e, spec, T=0); clock(e, spec); assert out(e, spec)[0] == 0
print("ok TFF")

# JK flip-flop: 00 hold, 01 reset, 10 set, 11 toggle
e, spec = build("JKFF")
setv(e, spec, J=1, K=0); clock(e, spec); assert out(e, spec)[0] == 1
setv(e, spec, J=0, K=0); clock(e, spec); assert out(e, spec)[0] == 1
setv(e, spec, J=0, K=1); clock(e, spec); assert out(e, spec)[0] == 0
setv(e, spec, J=1, K=1)
seq = []
for _ in range(4):
    clock(e, spec); seq.append(out(e, spec)[0])
assert seq == [1, 0, 1, 0], seq
assert not e.oscillating
print("ok JKFF")

# truth table of a block works too
e, spec = build("FULL_ADDER")
ins, outs, rows = e.truth_table()
assert rows[7] == [1, 1, 1, 1, 1] and rows[3] == [0, 1, 1, 0, 1]
print("ok truth table through a block")

# 3-bit counter from 3 T flip-flops (ripple), a chip-in-circuit test
comps, wires = [], []
comps.append({"id": 1, "type": "INPUT", "label": "CLK"})
for k in range(3):
    comps.append({"id": 10 + k, "type": "CHIP", "chip": "TFF"})
    comps.append({"id": 20 + k, "type": "OUTPUT"})
    wires.append({"from": 10 + k, "fp": 0, "to": 20 + k, "pin": 0})
comps.append({"id": 2, "type": "INPUT", "state": 1, "label": "T"})
for k in range(3):
    wires.append({"from": 2, "to": 10 + k, "pin": 0})
wires.append({"from": 1, "to": 10, "pin": 1})
wires.append({"from": 10, "fp": 1, "to": 11, "pin": 1})   # QN of stage k clocks stage k+1
wires.append({"from": 11, "fp": 1, "to": 12, "pin": 1})
e = Engine(); e.compile(comps, wires)
vals = []
for _ in range(8):
    e.set_inputs({1: 1}); e.set_inputs({1: 0})
    v = e.values(); vals.append(v[20] + 2 * v[21] + 4 * v[22])
assert vals == [1, 2, 3, 4, 5, 6, 7, 0], vals
print("ok 3-bit ripple counter built from blocks:", vals)


# ------------------------------------------------------------ new blocks
comb("DEMUX12", lambda d, s: [int(d and s == 0), int(d and s == 1)])
comb("DEMUX14", lambda d, s0, s1: [int(d and (s1 * 2 + s0) == k) for k in range(4)])
comb("ENCODER42", lambda d0, d1, d2, d3: (lambda hi: [hi >> 1, hi & 1, int(any((d0, d1, d2, d3)))])(max([i for i, d in enumerate((d0, d1, d2, d3)) if d] or [0])))


def enc83(*d):
    hi = max([i for i, x in enumerate(d) if x] or [0])
    return [(hi >> 2) & 1, (hi >> 1) & 1, hi & 1, int(any(d))]


comb("ENCODER83", enc83)
comb("DECODER38", lambda a0, a1, a2, en: [int(en and (a2 * 4 + a1 * 2 + a0) == k) for k in range(8)])
comb("MUX8", lambda *a: [a[:8][a[10] * 4 + a[9] * 2 + a[8]]])

# SR flip-flop (rising edge)
e, spec = build("SRFF")
setv(e, spec, S=1, R=0); clock(e, spec); assert out(e, spec)[0] == 1
setv(e, spec, S=0, R=0); clock(e, spec); assert out(e, spec)[0] == 1
setv(e, spec, S=0, R=1); clock(e, spec); assert out(e, spec)[0] == 0
setv(e, spec, S=1, R=1); clock(e, spec); assert out(e, spec)[0] == 1          # S has priority
print("ok SRFF")

# every block appears exactly once in the menu catalog, with a section and a group
from chips import catalog
cat = catalog()
assert len(cat) == len(CHIPS) and all(c["section"] and c["group"] for c in cat)
print("ok catalog:", [(c["section"][:4], c["group"]) for c in cat][::3])
