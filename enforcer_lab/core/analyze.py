"""Takes any vehicle.xml apart: every part, wire, pipe, shaft, joint, microcontroller and the hull form."""
from __future__ import annotations
import csv, html, re, sys
from collections import Counter, defaultdict, deque
from pathlib import Path
import xml.etree.ElementTree as ET
from .parts import attr, definitions_dir, part, vec
from .vehicle import IDENTITY, Part, Vehicle
from .xmlio import load

TYPES = {0: "on/off", 1: "number", 2: "torque", 3: "fluid", 4: "electric", 5: "composite", 6: "video", 7: "audio", 8: "rope"}
HULL = re.compile(r"^\d\d_|^window|^sign|^railing|^stair|^door_panel|^door_frame")
DIR = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
SKIP = {"r", "bc", "bc2", "bc3", "ac", "sc", "custom_name", "gc"}
_text = {}


def deftext(n):
    if n not in _text: _text[n] = (definitions_dir() / f"{n}.xml").read_text(encoding="utf-8", errors="ignore")
    return _text[n]


def pipes(n):
    """Open pipe ends of a part: [(voxel, outward direction, kind)] kind 1=shaft/fluid pipe, 2=fluid only..."""
    t = deftext(n); b = re.search(r"<surfaces>(.*?)</surfaces>", t, re.S)
    return [(vec(p), DIR[int(attr(h, "orientation"))], int(attr(h, "trans_type"))) for h, p in re.findall(r"<surface([^>]*)>\s*<position([^>]*)/>", b[1]) if attr(h, "trans_type") != "0"] if b else []


class Item:
    def __init__(self, el, body, idx):
        o = el.find("o"); self.d = el.get("d", "01_block"); self.body, self.idx, self.o = body, idx, o
        v = o.find("vp"); pos = tuple(int(v.get(a, 0)) for a in "xyz") if v is not None else (0, 0, 0)
        r = [int(float(c or 0)) for c in o.get("r", "0,0,1,-1,0,0,0,-1,0").split(",")]; r = tuple(tuple(r[i:i + 3]) for i in (0, 3, 6))      # the game's default when r is missing
        self.mc = o.find("microprocessor_definition"); self.name = o.get("custom_name", "") or (self.mc.get("name", "") if self.mc is not None else "")
        self.p = Part(self.d, pos, r, int(el.get("t", 0)), color=o.get("bc", "FFFFFF"))
        self.conf = {k: v for k, v in o.attrib.items() if k not in SKIP}
        for c in o:
            if c.tag in ("vp", "logic_slots", "microprocessor_definition") or "position" in c.tag: continue
            if c.get("value") not in (None, "0") or c.get("text") not in (None, "0", ""): self.conf[c.tag] = c.get("value") or c.get("text")
            if c.tag.startswith("display_"): self.conf[c.tag] = f'{c.get("name", "")} [ch{int(c.get("channel", 0)) + 1}, type {c.get("type")}]'
        self.nodes = {}
        if self.mc is not None:
            for n in self.mc.iter("n"):
                nd = n.find("node")
                if nd is None: continue
                q = nd.find("position"); lab = nd.get("label", "?")
                while lab in self.nodes: lab += "'"
                self.nodes[lab] = ((int(q.get("x", 0)), 0, int(q.get("z", 0))) if q is not None else (0, 0, 0), int(nd.get("type", 0)), nd.get("mode") == "1", nd.get("description", ""), n.get("component_id"))
        else: self.nodes = {k: (*v, "", None) for k, v in part(self.d).nodes.items()}

    @property
    def tag(self): return f"{self.d}{' “' + self.name + '”' if self.name else ''} @{self.p.pos[0]},{self.p.pos[1]},{self.p.pos[2]}"


class Ship:
    def __init__(self, path):
        root = load(path); self.items = []; self.joints = []
        for b in root.find("bodies"):
            for el in b.find("components"): self.items.append(Item(el, int(b.get("unique_id") or 0), len(self.items)))
        self.at = {}; self.node = defaultdict(list)
        for it in self.items:
            for c in it.p.cells(): self.at.setdefault(c, it)  # every part's cells, hull included
            for lab, n in it.nodes.items(): self.node[it.p.world(n[0])].append((it, lab, n[1], n[2]))
        self.wires = []
        for l in root.iter("logic_node_link"):
            t = int(l.get("type", 0)); a, b = (tuple(int((l.find(f"voxel_pos_{i}") if l.find(f"voxel_pos_{i}") is not None else {}).get(k, 0)) for k in "xyz") for i in (0, 1))
            pick = lambda p, want: next(((i, n) for i, n, ty, inp in self.node.get(p, []) if ty == t and (want is None or inp == want)), next(((i, n) for i, n, ty, inp in self.node.get(p, []) if ty == t), None))
            A, B = (pick(a, None), pick(b, None)) if t in (4, 8) else (pick(a, False), pick(b, True))
            if t not in (4, 8) and (A is None or B is None): A, B = pick(a, None), pick(b, None)
            self.wires.append((t, a, b, A, B))
        self.out, self.inp = defaultdict(list), defaultdict(list)
        for t, a, b, A, B in self.wires:
            if A and B: self.out[A[0].idx, A[1]].append((t, B)); self.inp[B[0].idx, B[1]].append((t, A))

    # -- networks ---------------------------------------------------------------------------------------------
    def networks(self):
        """Pipe and shaft runs: groups of parts joined end to end by transmission surfaces."""
        ends = defaultdict(list)
        for it in self.items:
            for v, d, k in pipes(it.d):
                w = it.p.world(v); f = [-c if it.p.flip >> i & 1 else c for i, c in enumerate(d)]
                dw = tuple(sum(f[q] * it.p.r[q][i] for q in range(3)) for i in range(3))
                n = max(abs(c) for c in dw) or 1; ends[w, tuple(c // n if n else 0 for c in dw)].append((it, k, v))
        adj = defaultdict(set)
        for (w, d), L in ends.items():
            for it, k, v in L:
                reach = max(abs(c) for row in it.p.r for c in row) or 1                 # pipes with a scaled matrix span several voxels
                for q in range(1, min(reach, 40) + 1):
                    hit = [j for j in ends.get((tuple(a + q * b for a, b in zip(w, d)), tuple(-c for c in d)), []) if j[0] is not it]
                    for jt, _, _ in hit: adj[it.idx].add(jt.idx); adj[jt.idx].add(it.idx)
                    if hit: break
        seen, nets = set(), []
        ispipe = lambda i: re.match(r"trans_|modular_engine_(manifold|exhaust_manifold|coolant)", self.items[i].d) is not None
        for s in adj:
            if s in seen or not ispipe(s): continue
            q, net = deque([s]), {s}; seen.add(s)
            while q:
                i = q.popleft()
                for j in adj[i]:
                    if j in net: continue
                    net.add(j)
                    if ispipe(j): seen.add(j); q.append(j)
            nets.append((sum(ispipe(i) for i in net), [self.items[i] for i in net if not ispipe(i)]))
        direct = [(self.items[i], self.items[j]) for i in adj for j in adj[i] if i < j and not ispipe(i) and not ispipe(j)]
        return sorted(nets, key=lambda n: -len(n[1])), direct


# -- microcontroller internals ------------------------------------------------------------------------------------
GATE = {0: "NOT", 1: "AND", 2: "OR", 3: "XOR", 4: "NAND", 5: "NOR", 6: "ADD", 7: "SUB", 8: "MUL", 9: "DIV", 10: "FUNC3", 11: "CLAMP", 12: "THRESHOLD", 13: "MEMORY", 14: "ABS", 15: "CONST", 16: "CONST ON", 17: "GREATER", 18: "LESS", 19: "PROP SLIDER", 20: "PROP DROPDOWN", 21: "NUM JUNCTION", 22: "NUM SWITCH", 23: "PID", 24: "SR LATCH", 25: "JK FLIPFLOP", 26: "CAPACITOR", 27: "BLINKER", 28: "PUSH TO TOGGLE", 29: "READ BOOL", 30: "WRITE BOOL?", 31: "READ NUM", 32: "WRITE NUM?", 33: "PROP TOGGLE", 34: "PROP NUMBER", 35: "DELTA", 36: "FUNC8", 37: "UP/DOWN COUNTER", 38: "MODULO", 39: "PID ADV", 40: "WRITE NUMS", 41: "WRITE BOOLS", 42: "EQUAL", 43: "TOOLTIP NUM", 44: "TOOLTIP BOOL", 45: "FUNC1", 46: "BOOL FUNC4", 47: "BOOL FUNC8", 48: "PULSE", 49: "TIMER TON", 50: "TIMER TOF", 51: "TIMER RTO", 52: "TIMER RTF", 53: "COMPOSITE SWITCH", 54: "NUM TO COMPOSITE", 55: "COMPOSITE TO NUM", 56: "LUA", 57: "VIDEO SWITCH", 58: "PROP TEXT", 59: "PROP LABEL"}


def logic(it):
    """Readable listing of one microcontroller and its scripts."""
    m = it.mc; names = {n[4]: l for l, n in it.nodes.items()}; out, scripts = [], []
    g = m.find("group"); bridge = g.find("components_bridge")
    for sec in (g.find("components"), bridge):
        for c in ([] if sec is None else sec):
            o = c.find("object"); t = int(c.get("type", 0)); i = o.get("id")
            ins = ", ".join(f"{q.tag}={names.get(q.get('component_id'), '#' + q.get('component_id', '?'))}" for q in o if q.get("component_id"))
            val = ", ".join(f"{q.tag}={q.get('text')}" for q in o if q.get("text") is not None)
            conf = ", ".join(f"{k}={v}" for k, v in o.attrib.items() if k not in ("id", "script"))
            if o.get("script"): scripts.append((i, o.get("script")))
            for item in o.iter("i"):
                if item.get("l"): val += f" [{item.get('l')}={item.find('v').get('text') if item.find('v') is not None else ''}]"
            if sec is bridge:
                if ins: out.append(f"OUT {names.get(i, i)} <- {ins}")
            else: out.append(f"#{i} {GATE.get(t, t)} {conf} {val} {ins}".replace("  ", " "))
    return out, scripts


def report(path, dest):
    import numpy as np  # only the written report needs it; Ship/bench do not
    s = Ship(path); d = Path(dest); (d / "scripts").mkdir(parents=True, exist_ok=True)
    cnt = Counter(i.d for i in s.items); T = lambda n: attr(deftext(n), "short_description", "") or attr(deftext(n), "name", "")
    # 1. every part
    with open(d / "parts_all.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow("id body part name x y z mass cost settings".split())
        for i in s.items: w.writerow([i.idx, i.body, i.d, i.name, *i.p.pos, part(i.d).mass, part(i.d).cost, "; ".join(f"{k}={v}" for k, v in i.conf.items())])
    with open(d / "part_types.md", "w", encoding="utf-8") as f:
        f.write("| 部品 | 数 | 費用計 | 質量計 | 範囲 x / y / z | ゲーム内の説明 |\n|---|---|---|---|---|---|\n")
        for n, k in sorted(cnt.items(), key=lambda a: -a[1] * part(a[0]).cost):
            P = np.array([i.p.pos for i in s.items if i.d == n]); r = " / ".join(f"{a}..{b}" for a, b in zip(P.min(0), P.max(0)))
            f.write(f"| {n} | {k} | {k * part(n).cost:g} | {k * part(n).mass:g} | {r} | {html.unescape(T(n))} |\n")
    # 2. functional parts with every connection
    nets, direct = s.networks(); netof = defaultdict(list)
    for k, (np_, mem) in enumerate(nets):
        for m in mem: netof[m.idx].append(k)
    touch = defaultdict(list)
    for a, b in direct: touch[a.idx].append(b); touch[b.idx].append(a)
    with open(d / "connections.md", "w", encoding="utf-8") as f:
        for i in sorted((i for i in s.items if not HULL.match(i.d) and not i.d.startswith("trans_")), key=lambda i: (i.d, i.p.pos)):
            L = []
            for lab, n in i.nodes.items():
                if n[1] == 4: continue
                for t, (j, l2) in s.inp.get((i.idx, lab), []): L.append(f"  - {lab} ⇐ {j.tag} [{l2}]")
                for t, (j, l2) in s.out.get((i.idx, lab), []): L.append(f"  - {lab} ⇒ {j.tag} [{l2}]")
            for k in netof.get(i.idx, []): L.append(f"  - 配管/軸 net{k}: " + ", ".join(m.tag for m in nets[k][1] if m is not i)[:600])
            for j in touch.get(i.idx, []): L.append(f"  - 直結: {j.tag}")
            c = "; ".join(f"{k}={v}" for k, v in i.conf.items())
            if L or c or i.name: f.write(f"- **{i.tag}** body{i.body} {('{' + c + '}') if c else ''}\n" + "\n".join(L) + ("\n" if L else ""))
    # 3. microcontrollers
    with open(d / "circuits.md", "w", encoding="utf-8") as f:
        for i in (i for i in s.items if i.mc is not None):
            L, sc = logic(i); f.write(f"\n### {i.tag}\n{i.mc.get('description', '')}\n")
            for lab, n in i.nodes.items():
                ends = [f"{j.tag}[{l2}]" for t, (j, l2) in (s.inp if n[2] else s.out).get((i.idx, lab), [])]
                f.write(f"- {'入' if n[2] else '出'} {lab} ({TYPES.get(n[1])}) {'⇐' if n[2] else '⇒'} {'; '.join(ends) or '(未接続)'}\n")
            f.write("```\n" + "\n".join(L) + "\n```\n")
            for k, code in sc:
                fn = re.sub(r"\W+", "_", i.mc.get("name", "mc"))[:40] + f"_{i.idx}_{k}.lua"; (d / "scripts" / fn).write_text(code, encoding="utf-8"); f.write(f"Lua #{k}: scripts/{fn} ({len(code)} 文字)\n")
    # 4. networks and bodies
    with open(d / "networks.md", "w", encoding="utf-8") as f:
        for k, (n, mem) in enumerate(nets):
            if mem: f.write(f"- net{k} (管{n}本): " + ", ".join(m.tag for m in mem) + "\n")
        f.write("\n## 管を使わず直結している部品\n" + "\n".join(f"- {a.tag} — {b.tag}" for a, b in direct) + "\n")
    B = defaultdict(list)
    for i in s.items: B[i.body].append(i)
    with open(d / "bodies.md", "w", encoding="utf-8") as f:
        for b, L in sorted(B.items(), key=lambda a: -len(a[1])):
            P = np.array([i.p.pos for i in L]); j = [i.tag for i in L if re.search(r"multibody|linear|connector|rope_hook$|wheel|winch", i.d)]
            f.write(f"- body{b}: 部品{len(L)} 質量{sum(part(i.d).mass for i in L):g} 範囲 " + " ".join(f"{a}..{c}" for a, c in zip(P.min(0), P.max(0))) + f" 主な部品 {dict(Counter(i.d for i in L).most_common(6))}" + (f" 可動/連結 {j[:12]}" if b != s.items[0].body else "") + "\n")
    return s


def as_vehicle(s):
    """Only what can be seen from outside, for drawing."""
    import numpy as np
    from .hullform import grid, outside
    g, lo = grid(s); o = outside(g); v = Vehicle(); keep = []
    for i in s.items:
        for c in i.p.cells():
            j = np.array(c) - lo
            if (j < 1).any() or (j >= np.array(g.shape) - 1).any() or any(o[tuple(j + d)] for d in np.array(DIR)): keep.append(i.p); break
    v.bodies = [keep]; return v


if __name__ == "__main__":
    for a in sys.argv[2:]:
        n = Path(a).stem; s = report(a, Path(sys.argv[1]) / n); print(n, "items", len(s.items), "wires", len(s.wires), "unresolved", sum(1 for w in s.wires if not (w[3] and w[4])))
