"""
engine.py - fast logic simulation engine.

How it stays fast
-----------------
1. The editor's circuit (rich objects) is compiled once into flat integer
   arrays: every component gets an index, every signal is one byte in a
   shared `bytearray`.  No objects or dicts are touched in the hot loop.
2. Gates are levelized (Kahn's algorithm): level 0 = inputs, level 1 = gates
   fed only by inputs, ... Each gate is therefore evaluated exactly once,
   and always sees final input values.
3. Full evaluation is VECTORIZED with NumPy: all gates of the same type in
   the same level are computed with one array operation.  The NumPy array
   and the Python bytearray share the same memory (zero copy).
4. After the first full evaluation, toggling an input only re-evaluates the
   gates in its fan-out cone, and propagation stops wherever an output does
   not change (event-driven, level-ordered).
5. Gates that sit inside (or downstream of) feedback loops - latches,
   flip-flops - cannot be levelized.  They are settled with a FIFO event
   queue, state persists between calls, and a step cap detects oscillation.
6. Truth tables use bit-parallel evaluation: every signal is a row of 2^k
   values, so all input combinations are computed in a single pass.
7. PROPAGATION DELAY (optional).  A gate (or a block, at its outputs) may carry a
   delay in milliseconds.  If NO component has a delay, none of the code marked
   "timed" below is ever used and the engine behaves exactly as before.  With
   delays, signal changes become timestamped events in a priority queue.  A delayed
   gate uses INERTIAL delay (a pulse shorter than the delay is swallowed, like a real
   gate).  Zero-delay gates are still evaluated in level order, so they stay
   glitch-free.  All times are integer microseconds, so equal times are exactly equal.
"""

from __future__ import annotations

import heapq
import time
from collections import deque

import numpy as np

AND, OR, NOT, NAND, NOR, XOR, XNOR, BUF, INPUT = range(9)

TYPE_CODES = {
    "AND": AND, "OR": OR, "NOT": NOT, "NAND": NAND, "NOR": NOR,
    "XOR": XOR, "XNOR": XNOR, "BUF": BUF, "OUTPUT": BUF, "INPUT": INPUT,
}

VECTOR_MIN = 48          # groups smaller than this use plain Python loops
MAX_FANIN = 64
MAX_DELAY_MS = 5000      # longest delay a single gate may have
LOOKAHEAD_US = 1_500_000 # timed mode: how far ahead (simulated) each reply previews the future
PREVIEW_LIMIT = 60_000   # timed mode: most events one reply may contain
NEG = -(10 ** 18)


class CircuitError(ValueError):
    """Raised for malformed circuits."""


def eval_gate(t, ins, vb):
    """Scalar evaluation of one gate. `ins` = signal indices, `vb` = bytearray."""
    if t == AND:
        for s in ins:
            if not vb[s]:
                return 0
        return 1
    if t == NAND:
        for s in ins:
            if not vb[s]:
                return 1
        return 0
    if t == OR:
        for s in ins:
            if vb[s]:
                return 1
        return 0
    if t == NOR:
        for s in ins:
            if vb[s]:
                return 0
        return 1
    if t == XOR:
        p = 0
        for s in ins:
            p ^= vb[s]
        return p
    if t == XNOR:
        p = 1
        for s in ins:
            p ^= vb[s]
        return p
    if t == NOT:
        return vb[ins[0]] ^ 1
    return vb[ins[0]]  # BUF / OUTPUT


def _reduce(t, vals):
    """Vectorized gate function. `vals` has shape (gates, fanin[, M])."""
    if t == AND:
        return vals.min(axis=1)
    if t == NAND:
        return vals.min(axis=1) ^ 1
    if t == OR:
        return vals.max(axis=1)
    if t == NOR:
        return vals.max(axis=1) ^ 1
    if t == XOR:
        return np.bitwise_xor.reduce(vals, axis=1)
    if t == XNOR:
        return np.bitwise_xor.reduce(vals, axis=1) ^ 1
    if t == NOT:
        return vals[:, 0] ^ 1
    return vals[:, 0]


class Engine:
    def __init__(self):
        self.n = 0
        self.compiled = False
        self.timed = False
        self.oscillating = False

    # ------------------------------------------------------------------ compile
    def compile(self, components, wires, keep_state=True):
        t0 = time.perf_counter()
        from chips import expand            # lazy import (chips imports CircuitError from here)
        components, wires = expand(components, wires)
        n = len(components)
        ids, index, types, names, labels, arity, hidden, delays = [], {}, [], [], [], [], [], []
        for i, c in enumerate(components):
            cid = c["id"]
            if cid in index:
                raise CircuitError(f"duplicate component id {cid}")
            name = str(c["type"]).upper()
            if name not in TYPE_CODES:
                raise CircuitError(f"unknown component type '{c['type']}'")
            t = TYPE_CODES[name]
            if t == INPUT:
                a = 0
            elif t in (NOT, BUF):
                a = 1
            else:
                a = max(2, min(int(c.get("n", 2)), MAX_FANIN))
            index[cid] = i
            ids.append(cid)
            types.append(t)
            names.append(name)
            labels.append(c.get("label") or str(cid))
            hidden.append(bool(c.get("hidden")))
            arity.append(a)
            try:                                   # propagation delay in ms -> whole microseconds (inputs / outputs have none)
                dl = float(c.get("delay") or 0)
                dl = 0 if (dl != dl or t == INPUT or name == "OUTPUT") else min(max(dl, 0), MAX_DELAY_MS)
            except (TypeError, ValueError):
                dl = 0
            delays.append(int(round(dl * 1000)))

        ZERO, ONE = n, n + 1                      # constant signal slots
        ins = [[ZERO] * a for a in arity]         # floating pins read 0
        for w in wires:
            s = index.get(w["from"])
            d = index.get(w["to"])
            pin = int(w["pin"])
            if s is None or d is None or not (0 <= pin < arity[d]):
                continue
            if names[s] == "OUTPUT":              # outputs have no output pin
                continue
            ins[d][pin] = s

        fanout = [[] for _ in range(n)]
        indeg = [0] * n
        for d in range(n):
            srcs = {s for s in ins[d] if s < n}
            indeg[d] = len(srcs)
            for s in srcs:
                fanout[s].append(d)

        # ---- levelize (Kahn). Anything left over is inside/after a feedback loop
        level = [-1] * n
        stack = [i for i in range(n) if indeg[i] == 0]
        for i in stack:
            level[i] = 0
        head = 0
        while head < len(stack):
            u = stack[head]
            head += 1
            lu = level[u] + 1
            for v in fanout[u]:
                if lu > level[v]:
                    level[v] = lu
                indeg[v] -= 1
                if indeg[v] == 0:
                    stack.append(v)
        feedback = [i for i in range(n) if indeg[i] > 0]
        for i in feedback:
            level[i] = -1

        # ---- group gates by (level, type)
        by_level = {}
        for g in range(n):
            if types[g] == INPUT or level[g] < 0:
                continue
            by_level.setdefault(level[g], {}).setdefault(types[g], []).append(g)

        # remember feedback signals so latches / flip-flops survive an edit
        old = {}
        if keep_state and self.compiled:
            old = {self.ids[i]: (self.types[i], self.vb[i]) for i in range(self.n)}

        self.n, self.ids, self.index = n, ids, index
        self.types, self.names, self.labels, self.hidden = types, names, labels, hidden
        self.ins, self.fanout, self.level, self.feedback = ins, fanout, level, feedback
        self.vb = bytearray(n + 2)
        self.vb[ONE] = 1
        self.nv = np.frombuffer(self.vb, dtype=np.uint8)   # shared memory view
        self.inq = bytearray(n)
        self.ZERO, self.ONE = ZERO, ONE

        self.levels = []
        for L in sorted(by_level):
            groups = []
            for t, gates in by_level[L].items():
                if len(gates) >= VECTOR_MIN:
                    idx, mat = self._matrix(t, gates)
                    groups.append((t, gates, idx, mat))
                else:
                    groups.append((t, gates, None, None))
            self.levels.append(groups)

        for i, c in enumerate(components):
            if types[i] == INPUT and c.get("state"):
                self.vb[i] = 1

        for i in feedback:
            prev = old.get(ids[i])
            if prev and prev[0] == types[i]:
                self.vb[i] = prev[1]

        self._full_eval()
        self.compiled = True
        self.oscillating = self._settle_feedback_all()
        # ---- timed mode state (only used when some component has a delay)
        self.delay = delays
        self.timed = any(delays)
        self.tg = bytearray(self.vb)              # value each gate is heading for (= its value when nothing is pending)
        self.ps = [0] * n                         # id of the pending event of each gate (0 = none)
        self.heap, self.seqc = [], 0
        self.now, self.emitted, self._undo = 0, NEG, None
        self.fresh = self.timed                   # first timed call re-anchors the start-up events to the browser's clock
        if self.timed:                            # power-up: a gate that is not at its fixed point starts moving (e.g. a ring oscillator)
            for g in range(n):
                if types[g] != INPUT:
                    self._sched(g, eval_gate(types[g], self.ins[g], self.vb), 0, None)
        self.stats = {
            "gates": sum(1 for t in types if t not in (INPUT, BUF)),   # no pin buffers / outputs
            "components": n,
            "levels": len(self.levels),
            "feedback_gates": sum(1 for i in feedback if types[i] != BUF),
            "compile_ms": round((time.perf_counter() - t0) * 1000, 3),
            "timed": self.timed,
            "delayed": sum(1 for d in delays if d),
            "pending": bool(self.heap),           # something is already moving at power-up: the browser should start the clock
        }
        return self.stats

    def _matrix(self, t, gates):
        ins = self.ins
        pad = self.ONE if t in (AND, NAND) else self.ZERO
        k = max(len(ins[g]) for g in gates)
        if all(len(ins[g]) == k for g in gates):
            mat = np.array([ins[g] for g in gates], dtype=np.intp)
        else:
            mat = np.full((len(gates), k), pad, dtype=np.intp)
            for r, g in enumerate(gates):
                row = ins[g]
                mat[r, :len(row)] = row
        return np.array(gates, dtype=np.intp), mat

    # ----------------------------------------------------------------- evaluate
    def _full_eval(self):
        vb, nv, ins = self.vb, self.nv, self.ins
        for groups in self.levels:
            for t, gates, idx, mat in groups:
                if mat is None:
                    for g in gates:
                        vb[g] = eval_gate(t, ins[g], vb)
                else:
                    nv[idx] = _reduce(t, nv[mat])

    def _settle(self, dq, changed):
        """Settle feedback gates with a FIFO event queue. Returns True if it oscillates."""
        vb, ins, types, fanout, inq = self.vb, self.ins, self.types, self.fanout, self.inq
        limit = 200 * len(self.feedback) + 1000
        steps = 0
        while dq:
            g = dq.popleft()
            inq[g] = 0
            nvl = eval_gate(types[g], ins[g], vb)
            if nvl != vb[g]:
                vb[g] = nvl
                changed.append(g)
                for h in fanout[g]:
                    if not inq[h]:
                        inq[h] = 1
                        dq.append(h)
            steps += 1
            if steps > limit:
                for h in dq:
                    inq[h] = 0
                dq.clear()
                return True
        return False

    def _settle_feedback_all(self):
        if not self.feedback:
            return False
        dq = deque(self.feedback)
        for g in self.feedback:
            self.inq[g] = 1
        return self._settle(dq, [])

    def set_inputs(self, changes):
        """Apply {component_id: 0/1}; returns ([(id, value), ...], oscillating)."""
        vb, level, fanout, inq = self.vb, self.level, self.fanout, self.inq
        ins, types = self.ins, self.types
        heap, buckets, dq = [], {}, deque()
        changed = []

        def push(h):
            if inq[h]:
                return
            inq[h] = 1
            lv = level[h]
            if lv < 0:
                dq.append(h)
            else:
                b = buckets.get(lv)
                if b is None:
                    buckets[lv] = [h]
                    heapq.heappush(heap, lv)
                else:
                    b.append(h)

        for cid, v in changes.items():
            i = self.index.get(int(cid))
            if i is None or types[i] != INPUT:
                continue
            v = 1 if v else 0
            if vb[i] != v:
                vb[i] = v
                changed.append(i)
                for h in fanout[i]:
                    push(h)

        while heap:
            lv = heapq.heappop(heap)
            for g in buckets.pop(lv):
                inq[g] = 0
                nvl = eval_gate(types[g], ins[g], vb)
                if nvl != vb[g]:
                    vb[g] = nvl
                    changed.append(g)
                    for h in fanout[g]:
                        push(h)

        osc = self._settle(dq, changed) if dq else False
        self.oscillating = osc
        out = {}
        hidden = self.hidden
        for g in changed:
            if not hidden[g]:
                out[self.ids[g]] = vb[g]
        return list(out.items()), osc


    # ------------------------------------------------------- timed mode (delays)
    def _rewind(self):
        """Undo the look-ahead of the previous call: the future is recomputed each time."""
        if self._undo is None:
            return
        log, heap, seqc = self._undo
        vb, tg, ps = self.vb, self.tg, self.ps
        for g, v0, t0, p0 in reversed(log):
            vb[g] = v0
            tg[g] = t0
            ps[g] = p0
        self.heap, self.seqc, self._undo = heap, seqc, None

    def _sched(self, g, v, T, log):
        """Gate g now wants output v. Inertial delay: heading for v already -> nothing;
        v equals the current output -> the pending change was a pulse shorter than the delay, drop it."""
        tg, vb, ps = self.tg, self.vb, self.ps
        if v == tg[g]:
            return
        if log is not None:
            log.append((g, vb[g], tg[g], ps[g]))
        tg[g] = v
        if v == vb[g]:
            ps[g] = 0
            return
        self.seqc += 1
        ps[g] = self.seqc
        heapq.heappush(self.heap, (T + self.delay[g], self.seqc, g, v))

    def _round(self, T, seeds, log, out, emit_after):
        """Everything that happens at the instant T after the signals in `seeds` changed.
        Zero-delay gates settle right now in level order (no glitches); delayed gates schedule."""
        vb, tg, ps, ins, types = self.vb, self.tg, self.ps, self.ins, self.types
        fanout, level, inq, delay, hidden, ids = self.fanout, self.level, self.inq, self.delay, self.hidden, self.ids
        heap, buckets, dq = [], {}, deque()

        def push(h):
            if inq[h]:
                return
            inq[h] = 1
            lv = level[h]
            if lv < 0:
                dq.append(h)
            else:
                b = buckets.get(lv)
                if b is None:
                    buckets[lv] = [h]
                    heapq.heappush(heap, lv)
                else:
                    b.append(h)

        def step(g):
            nv = eval_gate(types[g], ins[g], vb)
            if delay[g] == 0:
                if nv != vb[g]:
                    if log is not None:
                        log.append((g, vb[g], tg[g], ps[g]))
                    vb[g] = nv
                    tg[g] = nv
                    ps[g] = 0
                    if out is not None and T > emit_after and not hidden[g]:
                        out.append((T, ids[g], nv))
                    for h in fanout[g]:
                        push(h)
            else:
                self._sched(g, nv, T, log)

        start = len(out) if out is not None else 0
        for s in seeds:
            for h in fanout[s]:
                push(h)
        while heap:
            for g in buckets.pop(heapq.heappop(heap)):
                inq[g] = 0
                step(g)
        limit, steps, osc = 200 * len(self.feedback) + 1000, 0, False
        while dq:
            g = dq.popleft()
            inq[g] = 0
            step(g)
            steps += 1
            if steps > limit:                      # zero-delay loop that never settles
                for h in dq:
                    inq[h] = 0
                dq.clear()
                osc = True
                break
        if out is not None and len(out) - start > 1:
            self._coalesce(out, start)
        return osc

    @staticmethod
    def _coalesce(out, start):
        """A zero-delay loop can flip a signal back and forth within one instant (zero-width spikes that no
        real circuit shows). Keep only the net change of each signal at that instant."""
        cnt = {}
        for k in range(start, len(out)):
            cnt[out[k][1]] = cnt.get(out[k][1], 0) + 1
        if len(cnt) == len(out) - start:
            return
        keep, seen = [], {}
        for k in range(len(out) - 1, start - 1, -1):                 # walk backwards: the last event of a signal is the one to keep
            i = out[k][1]
            if cnt[i] > 1 and cnt[i] % 2 == 0:
                continue                                              # an even number of flips = no net change
            if i in seen:
                continue
            seen[i] = 1
            keep.append(out[k])
        keep.reverse()
        out[start:] = keep

    def _advance(self, until, log, out, emit_after, limit):
        """Run every scheduled change with time <= until. Returns (zero_delay_oscillation, stopped_at or None)."""
        heap, ps, vb, tg, hidden, ids = self.heap, self.ps, self.vb, self.tg, self.hidden, self.ids
        osc, steps = False, 0
        while heap and heap[0][0] <= until:
            T = heap[0][0]
            seeds = []
            while heap and heap[0][0] == T:        # all changes of this instant are applied together
                _, seq, g, v = heapq.heappop(heap)
                if ps[g] != seq:
                    continue                       # was cancelled (a pulse shorter than the gate delay)
                if log is not None:
                    log.append((g, vb[g], tg[g], ps[g]))
                ps[g] = 0
                vb[g] = v
                if out is not None and T > emit_after and not hidden[g]:
                    out.append((T, ids[g], v))
                seeds.append(g)
            if seeds:
                osc |= self._round(T, seeds, log, out, emit_after)
                steps += len(seeds)
                if steps > limit:
                    return osc, T
        return osc, None

    def timed_set(self, changes, t_ms):
        """Apply input changes at time t_ms (the browser's clock).  Returns every signal change that
        is news to the browser: those that happened since the last call, and the predicted ones
        up to `upto`.  The prediction is thrown away on the next call, so a later input can still
        cancel or alter it exactly as in a real circuit."""
        self._rewind()
        t = max(int(round(float(t_ms) * 1000)), self.now)
        if self.fresh:
            self.heap = [(T + t, q, g, v) for T, q, g, v in self.heap]      # same shift for all: still a valid heap
            self.fresh = False
        out, vb, tg = [], self.vb, self.tg
        osc, _ = self._advance(t, None, out, self.emitted, 1 << 60)          # make the past permanent
        self.now = t
        seeds = []
        for cid, v in changes.items():
            try:
                i = self.index.get(int(cid))
            except (TypeError, ValueError):
                i = None
            if i is None or self.types[i] != INPUT:
                continue
            v = 1 if v else 0
            if vb[i] != v:
                vb[i] = v
                tg[i] = v
                seeds.append(i)
                if not self.hidden[i]:
                    out.append((t, self.ids[i], v))
        if seeds:
            osc |= self._round(t, seeds, None, out, NEG)
        log, saved = [], (list(self.heap), self.seqc)
        pv = []
        o2, stopped = self._advance(t + LOOKAHEAD_US, log, pv, NEG, PREVIEW_LIMIT)
        osc |= o2
        out.extend(pv)
        upto = stopped if stopped is not None else t + LOOKAHEAD_US
        heap, ps = self.heap, self.ps
        while heap and ps[heap[0][2]] != heap[0][1]:                          # drop cancelled entries
            heapq.heappop(heap)
        more = bool(heap)
        self._undo = (log, saved[0], saved[1])
        self.emitted = max(self.emitted, upto)
        resume = max(upto - 300_000, t + 50_000) if more else None
        self.oscillating = osc
        events = [[T / 1000.0, i, v] for T, i, v in out]
        return events, osc, (resume / 1000.0 if resume is not None else None)

    def values(self):
        vb, ids = self.vb, self.ids
        hidden = self.hidden
        return {ids[i]: vb[i] for i in range(self.n) if not hidden[i]}

    # --------------------------------------------------------------- truth table
    def truth_table(self, max_inputs=12):
        if self.feedback:
            raise CircuitError("Truth table needs a circuit without feedback loops.")
        n = self.n
        inputs = [i for i in range(n) if self.types[i] == INPUT]
        outputs = [i for i in range(n) if self.names[i] == "OUTPUT"]
        k = len(inputs)
        if k == 0 or not outputs:
            raise CircuitError("Add at least one input and one output.")
        if k > max_inputs:
            raise CircuitError(f"Too many inputs ({k}); the limit is {max_inputs}.")
        M = 1 << k
        V = np.zeros((n + 2, M), dtype=np.uint8)
        V[self.ONE] = 1
        r = np.arange(M, dtype=np.uint32)
        for j, i in enumerate(inputs):
            V[i] = (r >> (k - 1 - j)) & 1
        for groups in self.levels:
            for t, gates, idx, mat in groups:
                if mat is None:
                    idx, mat = self._matrix(t, gates)
                step = max(1, (1 << 24) // (mat.shape[1] * M))   # cap memory
                for a in range(0, len(gates), step):
                    V[idx[a:a + step]] = _reduce(t, V[mat[a:a + step]])
        cols_in = np.array(inputs, dtype=np.intp)
        cols_out = np.array(outputs, dtype=np.intp)
        rows = np.concatenate([V[cols_in].T, V[cols_out].T], axis=1)
        return (
            [self.labels[i] for i in inputs],
            [self.labels[i] for i in outputs],
            rows.tolist(),
        )
