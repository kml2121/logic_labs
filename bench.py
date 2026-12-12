"""bench.py - correctness checks + speed benchmark.   python bench.py"""

import random
import time

from engine import Engine


def comp(i, t, n=2, state=0, label=None):
    return {"id": i, "type": t, "n": n, "state": state, "label": label}


def wire(a, b, pin):
    return {"from": a, "to": b, "pin": pin}


def val(e, cid):
    return e.values()[cid]


def tests():
    # half adder
    e = Engine()
    e.compile(
        [comp(1, "INPUT", 0), comp(2, "INPUT", 0), comp(3, "XOR"), comp(4, "AND"),
         comp(5, "OUTPUT", 1), comp(6, "OUTPUT", 1)],
        [wire(1, 3, 0), wire(2, 3, 1), wire(1, 4, 0), wire(2, 4, 1), wire(3, 5, 0), wire(4, 6, 0)],
    )
    for a in (0, 1):
        for b in (0, 1):
            e.set_inputs({1: a, 2: b})
            assert (val(e, 5), val(e, 6)) == (a ^ b, a & b), (a, b)
    ins, outs, rows = e.truth_table()
    assert rows == [[0, 0, 0, 0], [0, 1, 1, 0], [1, 0, 1, 0], [1, 1, 0, 1]], rows

    # SR latch from two NOR gates (feedback): Q = NOR(R, Qb), Qb = NOR(S, Q)
    e = Engine()
    e.compile(
        [comp(1, "INPUT", 0, label="R"), comp(2, "INPUT", 0, label="S"),
         comp(3, "NOR"), comp(4, "NOR"), comp(5, "OUTPUT", 1), comp(6, "OUTPUT", 1)],
        [wire(1, 3, 0), wire(4, 3, 1), wire(2, 4, 0), wire(3, 4, 1), wire(3, 5, 0), wire(4, 6, 0)],
    )
    assert e.feedback
    e.set_inputs({2: 1}); e.set_inputs({2: 0})        # set, then hold
    assert (val(e, 5), val(e, 6)) == (1, 0)
    e.set_inputs({1: 1}); e.set_inputs({1: 0})        # reset, then hold
    assert (val(e, 5), val(e, 6)) == (0, 1)
    e.set_inputs({2: 1}); e.set_inputs({2: 0})
    assert (val(e, 5), val(e, 6)) == (1, 0)           # state is remembered

    # ring oscillator: odd number of NOTs
    e = Engine()
    e.compile([comp(1, "NOT", 1), comp(2, "NOT", 1), comp(3, "NOT", 1)],
              [wire(1, 2, 0), wire(2, 3, 0), wire(3, 1, 0)])
    assert e.oscillating
    print("correctness tests passed")


def big_circuit(width, layers, seed=1):
    rnd = random.Random(seed)
    comps, wires, prev = [], [], []
    cid = 0
    for _ in range(width):
        cid += 1
        comps.append(comp(cid, "INPUT", 0))
        prev.append(cid)
    kinds = ["AND", "OR", "NAND", "NOR", "XOR", "XNOR"]
    for _ in range(layers):
        cur = []
        for _ in range(width):
            cid += 1
            comps.append(comp(cid, rnd.choice(kinds)))
            wires.append(wire(rnd.choice(prev), cid, 0))
            wires.append(wire(rnd.choice(prev), cid, 1))
            cur.append(cid)
        prev = cur
    return comps, wires, cid


def chain(length):
    """Worst case for vectorization: one gate per level (deep ripple chain)."""
    comps = [comp(1, "INPUT", 0)]
    wires = []
    for i in range(2, length + 2):
        comps.append(comp(i, "NOT", 1))
        wires.append(wire(i - 1, i, 0))
    return comps, wires


def bench():
    for width, layers in ((100, 10), (1000, 20), (1000, 100), (2000, 250)):
        comps, wires, n = big_circuit(width, layers)
        e = Engine()
        t = time.perf_counter(); e.compile(comps, wires); tc = time.perf_counter() - t
        runs = 200
        t = time.perf_counter()
        for k in range(runs):
            e.set_inputs({1 + (k % width): (k // width + 1) & 1})
        ti = (time.perf_counter() - t) / runs
        t = time.perf_counter()
        e.set_inputs({i: 1 for i in range(1, width + 1)})     # flip every input at once
        tall = time.perf_counter() - t
        print(f"{n - width:>8,} gates | compile+full eval {tc*1000:8.1f} ms | "
              f"toggle 1 input {ti*1000:7.3f} ms | toggle all inputs {tall*1000:7.1f} ms")

    comps, wires = chain(20000)
    e = Engine()
    t = time.perf_counter(); e.compile(comps, wires); tc = time.perf_counter() - t
    t = time.perf_counter(); e.set_inputs({1: 1}); ti = time.perf_counter() - t
    print(f"{20000:>8,} gates | deep 20,000-level chain: compile {tc*1000:.1f} ms, toggle {ti*1000:.1f} ms")

    # truth table of a 12-input / ~5000-gate circuit (4096 rows, bit-parallel)
    comps, wires, n = big_circuit(12, 400)
    comps += [comp(n + 1 + j, "OUTPUT", 1) for j in range(3)]
    wires += [wire(n - j, n + 1 + j, 0) for j in range(3)]
    e = Engine(); e.compile(comps, wires)
    t = time.perf_counter(); _, _, rows = e.truth_table(); tt = time.perf_counter() - t
    print(f"truth table: 12 inputs x {n - 12:,} gates -> {len(rows)} rows in {tt*1000:.1f} ms")


if __name__ == "__main__":
    tests()
    bench()
