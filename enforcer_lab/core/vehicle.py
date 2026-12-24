"""Vehicle model and vehicle.xml writer. Units are voxels (0.25 m). +x starboard, +y up, +z bow."""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field
from xml.sax.saxutils import quoteattr
from .parts import part

IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
LINK = dict(bool=0, number=1, rps=2, fluid=3, electric=4, composite=5, video=6, audio=7, rope=8)


def det(r):
    a, b, c = r
    return (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0]))


def rot(x=None, y=None, z=None):
    """Rotation given where two of the part's own axes should point, e.g. rot(y='-z', x='+x')."""
    def u(s):
        v = [0, 0, 0]; v["xyz".index(s[-1])] = -1 if s[0] == "-" else 1; return tuple(v)
    cross = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    X, Y, Z = (u(s) if s else None for s in (x, y, z))
    if X is None: X = cross(Y, Z)
    if Y is None: Y = cross(Z, X)
    if Z is None: Z = cross(X, Y)
    r = (X, Y, Z); assert det(r) == 1, r
    return r


@dataclass
class Part:
    name: str
    pos: tuple
    r: tuple = IDENTITY
    flip: int = 0                       # mirror bits: 1=x 2=y 4=z
    color: str | None = None
    attrs: dict = field(default_factory=dict)
    inner: str = ""                     # extra child XML
    before: str = ""                    # child XML that must precede <vp>
    nodes: dict | None = None           # overrides the catalogue (microcontrollers)
    voxels: list | None = None

    def world(self, v):
        v = [-c if self.flip >> i & 1 else c for i, c in enumerate(v)]
        return tuple(self.pos[i] + sum(v[k] * self.r[k][i] for k in range(3)) for i in range(3))

    def cells(self):
        return [self.world(v) for v in (self.voxels if self.voxels is not None else part(self.name).voxels)]

    def node(self, label):
        table = self.nodes if self.nodes is not None else part(self.name).nodes
        if label not in table: raise KeyError(f"{self.name} has no node {label!r}; it has {list(table)}")
        return self.world(table[label][0]), table[label][1], table[label][2]

    def xml(self, paint):
        d = "" if self.name == "01_block" else f' d="{self.name}"'
        t = f' t="{self.flip}"' if self.flip else ""
        r = "" if self.name == "01_block" and self.r == IDENTITY else ' r="%s"' % ",".join(str(c) for row in self.r for c in row)
        c = self.color or paint
        glow = self.attrs.get("glow", c)    # colour of a lamp when it is lit
        extra = "".join(f" {k}={quoteattr(str(v))}" for k, v in self.attrs.items() if k != "glow")
        p = "".join(f' {a}="{v}"' for a, v in zip("xyz", self.pos) if v)
        n = part(self.name)
        slots, faces = (len(self.nodes), 0) if self.name == "microprocessor" else (n.slots, n.surfaces)
        if not faces: a, b = (max(v[i] for v in self.voxels) + 1 for i in (0, 2)); faces = 2 * (a * b + a + b)
        slots = f"<logic_slots>{'<slot/>' * slots}</logic_slots>" if slots else ""
        return f'<c{d}{t}><o{r} bc="{c}" ac="{glow}" sc="{faces}"{extra}>{self.before}<vp{p}/>{slots}{self.inner}</o></c>'


class Vehicle:
    def __init__(self, paint="4A5058"):
        self.bodies: list[list[Part]] = [[]]
        self.links: list[tuple] = []
        self.paint = paint
        self.taken: dict[tuple, Part] = {}
        self.raw_bodies: list[str] = []      # bodies imported verbatim from other vehicles
        self.raw_parts: list[str] = []       # imported parts that join the main body
        self.raw_stats = Counter()
        self.raw_in: dict[int, list[str]] = {}   # imported parts that join another body

    def body(self) -> int:
        self.bodies.append([]); return len(self.bodies) - 1

    def add(self, name, pos=None, r=IDENTITY, body=0, overlap=False, **kw) -> Part:
        p = name if isinstance(name, Part) else Part(name, tuple(pos), r, **kw)
        for c in p.cells():
            if c in self.taken and not overlap:
                q = self.taken[c]; raise ValueError(f"{p.name}@{p.pos} overlaps {q.name}@{q.pos} at {c}")
            self.taken[c] = p
        self.bodies[body].append(p); return p

    def link(self, src: Part, out: str, dst: Part, inp: str):
        (a, ta, _), (b, tb, _) = src.node(out), dst.node(inp)
        assert ta == tb, f"type mismatch {src.name}.{out} -> {dst.name}.{inp}"
        self.links.append((ta, a, b))

    def power(self, *parts, label="Electric"):
        """Join parts to one electric net."""
        find = lambda p: next(k for k, v in (p.nodes or part(p.name).nodes).items() if v[1] == LINK["electric"])
        pts = [p.node(find(p))[0] for p in parts]
        self.links += [(LINK["electric"], a, b) for a, b in zip(pts, pts[1:])]

    def stats(self):
        n = Counter(p.name for b in self.bodies for p in b)
        n.update(self.raw_stats)
        plates = sum(len(p.voxels) - 1 for b in self.bodies for p in b if p.name == "microprocessor")       # measured: a microcontroller weighs 1 per voxel
        return dict(parts=sum(n.values()), cost=sum(part(k).cost * v for k, v in n.items()),
                    mass=sum(part(k).mass * v for k, v in n.items()) + plates, names=n)

    def xml(self):
        xyz = lambda v: "".join(f' {a}="{c}"' for a, c in zip("xyz", v) if c)
        out = ['<?xml version="1.0" encoding="UTF-8"?><vehicle data_version="3" bodies_id="%d"><authors/><bodies>' % (len(self.bodies) + len(self.raw_bodies) + 1)]
        for i, b in enumerate(self.bodies, 1):
            out.append(f'<body unique_id="{i}"><components>')
            out += [p.xml(self.paint) for p in b]
            if i == 1: out += self.raw_parts
            out += self.raw_in.get(i - 1, [])
            out.append("</components></body>")
        for j, raw in enumerate(self.raw_bodies, len(self.bodies) + 1):
            out.append(f'<body unique_id="{j}"><components>{raw}</components></body>')
        out.append("</bodies><logic_node_links>")
        out += [f'<logic_node_link{f" type=%s" % quoteattr(str(t)) if t else ""}><voxel_pos_0{xyz(a)}/><voxel_pos_1{xyz(b)}/></logic_node_link>' for t, a, b in self.links]
        out.append("</logic_node_links></vehicle>")
        return "".join(out)
