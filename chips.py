"""
chips.py - pre-designed circuit blocks ("chips").

In the editor a chip is ONE block that shows only its input and output pin
names.  Inside, each chip is a normal gate-level circuit described below.
Before simulation, `expand()` replaces every chip by its gates, so the engine
only ever sees plain gates (and the speed optimizations all still apply).

To add your own chip: write a small function that uses Builder, then add it
to CHIPS at the bottom.
"""

from engine import CircuitError


class Builder:
    """Collects gates and links. Sources are chip input names or gate names."""

    def __init__(self, inputs):
        self.inputs = list(inputs)
        self.gates = []        # (name, type, number_of_inputs)
        self.links = []        # (source, gate_name, pin)

    def gate(self, name, typ, *srcs):
        n = 1 if typ == "NOT" else max(2, len(srcs))
        self.gates.append((name, typ, n))
        for pin, src in enumerate(srcs):
            self.links.append((src, name, pin))
        return name

    def spec(self, title, desc, outputs):
        """outputs: list of (pin name, source gate)."""
        return {"title": title, "desc": desc, "inputs": self.inputs,
                "outputs": outputs, "gates": self.gates, "links": self.links}


# ---------------------------------------------------------------- arithmetic
def half_adder():
    b = Builder(["A", "B"])
    b.gate("x", "XOR", "A", "B")
    b.gate("a", "AND", "A", "B")
    return b.spec("HALF ADDER", "Adds two bits: SUM = A xor B, CARRY = A and B.",
                  [("SUM", "x"), ("CARRY", "a")])


def _full_adder(b, p, a, bb, cin):
    b.gate(p + "x1", "XOR", a, bb)
    b.gate(p + "s", "XOR", p + "x1", cin)
    b.gate(p + "a1", "AND", a, bb)
    b.gate(p + "a2", "AND", p + "x1", cin)
    b.gate(p + "c", "OR", p + "a1", p + "a2")
    return p + "s", p + "c"


def full_adder():
    b = Builder(["A", "B", "CIN"])
    s, c = _full_adder(b, "f", "A", "B", "CIN")
    return b.spec("FULL ADDER", "Adds three bits (A, B and carry-in).", [("SUM", s), ("COUT", c)])


def adder4():
    b = Builder(["A0", "A1", "A2", "A3", "B0", "B1", "B2", "B3", "CIN"])
    carry, outs = "CIN", []
    for i in range(4):
        s, carry = _full_adder(b, f"f{i}", f"A{i}", f"B{i}", carry)
        outs.append((f"S{i}", s))
    outs.append(("COUT", carry))
    return b.spec("4-BIT ADDER", "Ripple-carry adder: A (4 bits) + B (4 bits) + CIN.", outs)


# -------------------------------------------------------------- multiplexers
def mux2():
    b = Builder(["D0", "D1", "SEL"])
    b.gate("ns", "NOT", "SEL")
    b.gate("t0", "AND", "D0", "ns")
    b.gate("t1", "AND", "D1", "SEL")
    b.gate("y", "OR", "t0", "t1")
    return b.spec("2:1 MUX", "Y = D0 when SEL = 0, D1 when SEL = 1.", [("Y", "y")])


def mux4():
    b = Builder(["D0", "D1", "D2", "D3", "S0", "S1"])
    b.gate("n0", "NOT", "S0")
    b.gate("n1", "NOT", "S1")
    b.gate("t0", "AND", "D0", "n1", "n0")
    b.gate("t1", "AND", "D1", "n1", "S0")
    b.gate("t2", "AND", "D2", "S1", "n0")
    b.gate("t3", "AND", "D3", "S1", "S0")
    b.gate("y", "OR", "t0", "t1", "t2", "t3")
    return b.spec("4:1 MUX", "Y = D[S1 S0]. S0 is the low select bit.", [("Y", "y")])


def decoder24():
    b = Builder(["A0", "A1", "EN"])
    b.gate("n0", "NOT", "A0")
    b.gate("n1", "NOT", "A1")
    outs = []
    for k, (p1, p0) in enumerate([("n1", "n0"), ("n1", "A0"), ("A1", "n0"), ("A1", "A0")]):
        outs.append((f"Y{k}", b.gate(f"y{k}", "AND", p1, p0, "EN")))
    return b.spec("2:4 DECODER", "Exactly one of Y0..Y3 is 1 (the one numbered A1 A0) while EN = 1.", outs)


# ------------------------------------------------ more combinational blocks
def mux8():
    b = Builder(["D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7", "S0", "S1", "S2"])
    for i in range(3):
        b.gate(f"n{i}", "NOT", f"S{i}")
    terms = []
    for k in range(8):
        lits = [f"S{i}" if (k >> i) & 1 else f"n{i}" for i in (2, 1, 0)]
        terms.append(b.gate(f"t{k}", "AND", f"D{k}", *lits))
    b.gate("y", "OR", *terms)
    return b.spec("8:1 MUX", "Y = D[S2 S1 S0]. S0 is the low select bit.", [("Y", "y")])


def demux12():
    b = Builder(["D", "SEL"])
    b.gate("ns", "NOT", "SEL")
    b.gate("y0", "AND", "D", "ns")
    b.gate("y1", "AND", "D", "SEL")
    return b.spec("1:2 DEMUX", "Sends D to Y0 (SEL = 0) or Y1 (SEL = 1). The other output stays 0.",
                  [("Y0", "y0"), ("Y1", "y1")])


def demux14():
    b = Builder(["D", "S0", "S1"])
    b.gate("n0", "NOT", "S0")
    b.gate("n1", "NOT", "S1")
    outs = []
    for k in range(4):
        l1 = "S1" if (k >> 1) & 1 else "n1"
        l0 = "S0" if k & 1 else "n0"
        outs.append((f"Y{k}", b.gate(f"y{k}", "AND", "D", l1, l0)))
    return b.spec("1:4 DEMUX", "Sends D to the output numbered S1 S0. The others stay 0.", outs)


def encoder42():
    b = Builder(["D0", "D1", "D2", "D3"])
    b.gate("nd2", "NOT", "D2")
    b.gate("t", "AND", "D1", "nd2")
    b.gate("a1", "OR", "D3", "D2")
    b.gate("a0", "OR", "D3", "t")
    b.gate("v", "OR", "D0", "D1", "D2", "D3")
    return b.spec("4:2 ENCODER", "Priority encoder: A1 A0 = number of the highest input that is 1. V = 1 when any input is 1.",
                  [("A1", "a1"), ("A0", "a0"), ("V", "v")])


def encoder83():
    b = Builder(["D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7"])
    for i in (2, 4, 5, 6):
        b.gate(f"n{i}", "NOT", f"D{i}")
    b.gate("a2", "OR", "D4", "D5", "D6", "D7")
    b.gate("d32", "OR", "D3", "D2")
    b.gate("t1", "AND", "n5", "n4", "d32")
    b.gate("a1", "OR", "D7", "D6", "t1")
    b.gate("u5", "AND", "D5", "n6")
    b.gate("u3", "AND", "D3", "n6", "n4")
    b.gate("u1", "AND", "D1", "n6", "n4", "n2")
    b.gate("a0", "OR", "D7", "u5", "u3", "u1")
    b.gate("v", "OR", *[f"D{i}" for i in range(8)])
    return b.spec("8:3 ENCODER", "Priority encoder: A2 A1 A0 = number of the highest input that is 1. V = 1 when any input is 1.",
                  [("A2", "a2"), ("A1", "a1"), ("A0", "a0"), ("V", "v")])


def decoder38():
    b = Builder(["A0", "A1", "A2", "EN"])
    for i in range(3):
        b.gate(f"n{i}", "NOT", f"A{i}")
    outs = []
    for k in range(8):
        lits = [f"A{i}" if (k >> i) & 1 else f"n{i}" for i in (2, 1, 0)]
        outs.append((f"Y{k}", b.gate(f"y{k}", "AND", *lits, "EN")))
    return b.spec("3:8 DECODER", "Exactly one of Y0..Y7 is 1 (the one numbered A2 A1 A0) while EN = 1.", outs)


# ------------------------------------------------- latches and flip-flops
def sr_latch():
    b = Builder(["S", "R"])
    b.gate("qb", "NOR", "S", "q")        # qb first so the latch powers up with Q = 0
    b.gate("q", "NOR", "R", "qb")
    return b.spec("SR LATCH", "S = 1 sets Q to 1, R = 1 resets Q to 0, 0/0 holds. Avoid S = R = 1.",
                  [("Q", "q"), ("QN", "qb")])


def _dff_gates(b, d, clk, p=""):
    """Master-slave D flip-flop (rising edge). Returns (q, qn) gate names."""
    n = lambda s: p + s
    b.gate(n("nclk"), "NOT", clk)
    b.gate(n("nd"), "NOT", d)
    b.gate(n("ms"), "NAND", d, n("nclk"))
    b.gate(n("mr"), "NAND", n("nd"), n("nclk"))
    b.gate(n("mqb"), "NAND", n("mr"), n("mq"))
    b.gate(n("mq"), "NAND", n("ms"), n("mqb"))
    b.gate(n("sd"), "NOT", n("mq"))
    b.gate(n("ss"), "NAND", n("mq"), clk)
    b.gate(n("sr"), "NAND", n("sd"), clk)
    b.gate(n("sqb"), "NAND", n("sr"), n("sq"))
    b.gate(n("sq"), "NAND", n("ss"), n("sqb"))
    return n("sq"), n("sqb")


def d_latch():
    b = Builder(["D", "EN"])
    b.gate("nd", "NOT", "D")
    b.gate("s", "NAND", "D", "EN")
    b.gate("r", "NAND", "nd", "EN")
    b.gate("qb", "NAND", "r", "q")
    b.gate("q", "NAND", "s", "qb")
    return b.spec("D LATCH", "While EN = 1, Q follows D. While EN = 0, Q holds.", [("Q", "q"), ("QN", "qb")])


def dff():
    b = Builder(["D", "CLK"])
    q, qn = _dff_gates(b, "D", "CLK")
    return b.spec("D FLIP-FLOP", "Copies D to Q on the rising edge of CLK (0 to 1), then holds.", [("Q", q), ("QN", qn)])


def jkff():
    b = Builder(["J", "K", "CLK"])
    b.gate("nk", "NOT", "K")
    b.gate("t1", "AND", "J", "sqb")
    b.gate("t2", "AND", "nk", "sq")
    b.gate("d", "OR", "t1", "t2")
    q, qn = _dff_gates(b, "d", "CLK")
    return b.spec("JK FLIP-FLOP", "On the rising edge: 00 hold, 01 reset, 10 set, 11 toggle.", [("Q", q), ("QN", qn)])


def tff():
    b = Builder(["T", "CLK"])
    b.gate("d", "XOR", "T", "sq")
    q, qn = _dff_gates(b, "d", "CLK")
    return b.spec("T FLIP-FLOP", "On the rising edge: T = 1 toggles Q, T = 0 holds.", [("Q", q), ("QN", qn)])


def srff():
    b = Builder(["S", "R", "CLK"])
    b.gate("nr", "NOT", "R")
    b.gate("t", "AND", "nr", "sq")
    b.gate("d", "OR", "S", "t")
    q, qn = _dff_gates(b, "d", "CLK")
    return b.spec("SR FLIP-FLOP", "On the rising edge: S = 1 sets, R = 1 resets, 0/0 holds. If S = R = 1, S wins.", [("Q", q), ("QN", qn)])


CHIPS = {
    "HALF_ADDER": half_adder(),
    "FULL_ADDER": full_adder(),
    "ADDER4": adder4(),
    "MUX2": mux2(),
    "MUX4": mux4(),
    "MUX8": mux8(),
    "DEMUX12": demux12(),
    "DEMUX14": demux14(),
    "ENCODER42": encoder42(),
    "ENCODER83": encoder83(),
    "DECODER24": decoder24(),
    "DECODER38": decoder38(),
    "SR_LATCH": sr_latch(),
    "D_LATCH": d_latch(),
    "DFF": dff(),
    "JKFF": jkff(),
    "TFF": tff(),
    "SRFF": srff(),
}

# How the blocks are organised in the editor's menu: section -> groups -> blocks
SECTIONS = [
    ("Combinational blocks", [
        ("Adders", ["HALF_ADDER", "FULL_ADDER", "ADDER4"]),
        ("Multiplexers (MUX)", ["MUX2", "MUX4", "MUX8"]),
        ("Demultiplexers (DEMUX)", ["DEMUX12", "DEMUX14"]),
        ("Encoders", ["ENCODER42", "ENCODER83"]),
        ("Decoders", ["DECODER24", "DECODER38"]),
    ]),
    ("Sequential blocks", [
        ("Latches", ["SR_LATCH", "D_LATCH"]),
        ("Flip-flops", ["DFF", "JKFF", "TFF", "SRFF"]),
    ]),
]
assert sorted(n for _, gs in SECTIONS for _, ns in gs for n in ns) == sorted(CHIPS), "every block needs a place in SECTIONS"


def catalog():
    """What the browser needs to draw the blocks (no gate details), in menu order."""
    out = []
    for section, groups in SECTIONS:
        for group, names in groups:
            for k in names:
                v = CHIPS[k]
                out.append({"name": k, "title": v["title"], "desc": v["desc"], "section": section, "group": group,
                            "inputs": v["inputs"], "outputs": [o[0] for o in v["outputs"]]})
    return out


def expand(components, wires):
    """Replace every CHIP component by its gates. Returns (components, wires)."""
    if not any(c.get("type") == "CHIP" for c in components):
        return components, wires

    out_c, out_w = [], []
    in_buf, out_buf = {}, {}
    chip_ids = set()
    for c in components:
        if c.get("type") != "CHIP":
            out_c.append(c)
            continue
        spec = CHIPS.get(c.get("chip"))
        if spec is None:
            raise CircuitError(f"unknown chip '{c.get('chip')}'")
        cid = c["id"]
        chip_ids.add(cid)
        names = {}
        for j, nm in enumerate(spec["inputs"]):                       # input buffers (hidden)
            bid = f"{cid}:in{j}"
            out_c.append({"id": bid, "type": "BUF", "hidden": True})
            in_buf[(cid, j)] = bid
            names[nm] = bid
        for gname, typ, n in spec["gates"]:                           # internal gates (hidden)
            gid = f"{cid}:{gname}"
            out_c.append({"id": gid, "type": typ, "n": n, "hidden": True})
            names[gname] = gid
        for src, dst, pin in spec["links"]:
            out_w.append({"from": names[src], "to": names[dst], "pin": pin})
        for k, (_, gname) in enumerate(spec["outputs"]):              # output buffers (reported)
            oid = f"{cid}.{k}"
            out_c.append({"id": oid, "type": "BUF", "delay": c.get("delay", 0)})   # a block's delay sits on its outputs
            out_buf[(cid, k)] = oid
            out_w.append({"from": names[gname], "to": oid, "pin": 0})

    for w in wires:
        src, dst, pin = w["from"], w["to"], int(w["pin"])
        if src in chip_ids:
            src = out_buf.get((src, int(w.get("fp", 0) or 0)))
        if dst in chip_ids:
            dst, pin = in_buf.get((dst, pin)), 0
        if src is None or dst is None:
            continue
        out_w.append({"from": src, "to": dst, "pin": pin})
    return out_c, out_w
