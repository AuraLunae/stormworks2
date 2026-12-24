"""Microcontrollers written in Lua, wrapped automatically in the game's node graph.

Numbers arrive in input.getNumber(1..n), on/off signals in input.getBool(1..m), in the order they are declared.
A composite input keeps its own channels; declared numbers and bools then start at `first_number` / `first_bool`.
"""
from __future__ import annotations
import math
from xml.sax.saxutils import quoteattr
from .vehicle import LINK, Part, IDENTITY

IO = {("bool", 1): 0, ("bool", 0): 1, ("number", 1): 2, ("number", 0): 3, ("composite", 1): 4, ("composite", 0): 5, ("video", 1): 6, ("video", 0): 7, ("audio", 1): 8, ("audio", 0): 9}


def micro(name, inputs: dict, outputs: dict, lua: str, pos=(0, 0, 0), r=IDENTITY, first_number=1, first_bool=1, width=None, note="", taps=None, out_first=None, overlay=None, **kw) -> Part:
    """inputs/outputs: {label: type}. Outputs are numbered per type in declaration order.

    taps: {composite input: [channels]} copies chosen channels of further composite inputs behind the declared numbers."""
    # overlay: a second script that draws over the picture; the video inputs are switched by on/off channels 1..n of the first script, none on = black
    taps = taps or {}      # out_first: {"number": n, "bool": m} moves the first single output to channel n / m of the script
    assert len(lua) <= 8192, f"{name}: script is {len(lua)} characters (limit 8192)"
    n = len({**inputs, **{k: 0 for k in taps or {}}}) + len(outputs); w = width or math.ceil(math.sqrt(n)); l = math.ceil(n / w); assert w <= 6 and l <= 6, (name, n)
    ids = iter(range(1, 1000)); nodes, bridge, comps, table = [], [], [], {}; at = 0
    LUA = next(ids); got = {k: [] for k in ("number", "bool", "composite", "video")}; pos_ = lambda x, y: f'<pos x="{x}" y="{y}"/>'

    def node(label, typ, is_in, body):
        nonlocal at
        i = next(ids); x, z = at % w, at // w; at += 1; table[label] = ((x, 0, z), LINK[typ], bool(is_in))
        p = "".join(f' {a}="{v}"' for a, v in (("x", x), ("z", z)) if v); t = f' type="{LINK[typ]}"' if LINK[typ] else ""; m = ' mode="1"' if is_in else ""
        nodes.append(f'<n id="{len(nodes) + 1}" component_id="{i}"><node label={quoteattr(label)}{m}{t} description=""><position{p}/></node></n>')
        c = IO[(typ, int(is_in))]; bridge.append(f'<c{f" type=%s" % quoteattr(str(c)) if c else ""}><object id="{i}">{pos_(-6 if is_in else 8, -at)}{body(i) if body else ""}</object></c>'); return i

    for label, typ in inputs.items():
        if label not in taps: got[typ].append(node(label, typ, True, None))
    for label, channels in taps.items():
        c = node(label, "composite", True, None)
        for ch in channels:
            i = next(ids); got["number"].append(i); comps.append(f'<c type="31"><object id="{i}"' + (f' i="{ch - 1}"' if ch > 1 else "") + f'>{pos_(-5, -i)}<in1 component_id="{c}"/></object></c>')
    base = f'<inc component_id="{got["composite"][0]}"/>' if got["composite"] else ""; src = got["composite"][0] if got["composite"] else None
    for kind, code, first in (("number", 40, first_number), ("bool", 41, first_bool)):
        if not got[kind]: continue
        i = next(ids); off = f' offset="{first - 1}"' if first > 1 else ""; ins = "".join(f'<in{k} component_id="{c}"/>' for k, c in enumerate(got[kind], 1))
        inc = f'<inc component_id="{src}"/>' if src else ""
        comps.append(f'<c type="{code}"><object id="{i}" count="{len(got[kind])}"{off}>{pos_(-3, -i)}{inc}{ins}</object></c>'); src = i
    comps.append(f'<c type="56"><object id="{LUA}" script={quoteattr(lua)}>{pos_(1, 0)}' + (f'<in1 component_id="{src}"/>' if src else "") + '</object></c>')
    LUA2 = LUA
    if overlay:
        prev = None
        for k, cam in enumerate(got["video"]):
            r_, sw = next(ids), next(ids); comps.append(f'<c type="29"><object id="{r_}"' + (f' i="{k}"' if k else "") + f'>{pos_(3, -r_)}<in1 component_id="{LUA}"/></object></c><c type="57"><object id="{sw}">{pos_(4, -sw)}<in1 component_id="{cam}"/>' + (f'<in2 component_id="{prev}"/>' if prev else "") + f'<in3 component_id="{r_}"/></object></c>'); prev = sw
        LUA2 = next(ids); assert len(overlay) <= 8192, f"{name}: overlay is {len(overlay)} characters"
        comps.append(f'<c type="56"><object id="{LUA2}" script={quoteattr(overlay)}>{pos_(6, 0)}<in1 component_id="{LUA}"/><in2 component_id="{prev}"/></object></c>')
    count = {k: (out_first or {}).get(k, 1) - 1 for k in ("number", "bool")}
    for label, typ in outputs.items():
        if typ in count:
            i = next(ids); k = count[typ]; count[typ] += 1
            comps.append(f'<c type="{31 if typ == "number" else 29}"><object id="{i}"{f" i=%s" % quoteattr(str(k)) if k else ""}>{pos_(4, -i)}<in1 component_id="{LUA}"/></object></c>')
        else: i = LUA2 if typ == "video" else LUA
        node(label, typ, False, lambda _, i=i, typ=typ: f'<in1 component_id="{i}"' + (' node_index="1"/>' if typ == "video" else "/>"))
    top = next(ids)
    xml = (f'<microprocessor_definition name={quoteattr(name)} description={quoteattr(note)} width="{w}" length="{l}" id_counter="{top}" id_counter_node="{len(nodes)}"><nodes>{"".join(nodes)}</nodes>'
           f'<group><data><inputs/><outputs/></data><components>{"".join(comps)}</components><components_bridge>{"".join(bridge)}</components_bridge><groups/></group></microprocessor_definition>')
    return Part("microprocessor", tuple(pos), r, before=xml, nodes=table, voxels=[(x, 0, z) for x in range(w) for z in range(l)], **kw)


def sheet(cell, u, v, w, l, color=None) -> Part:
    """Blank microcontroller used as one smooth w x l plate from `cell` along directions u and v (cost 100, mass 1)."""
    from .vehicle import rot
    y = next(s + a for a in "xyz" if a not in u + v for s in "+-" if rot(x=u, z=v)[1]["xyz".index(a)] == (1 if s == "+" else -1))
    xml = (f'<microprocessor_definition name="Plate" description="" width="{w}" length="{l}" id_counter="0" id_counter_node="0"><nodes/><group><data><inputs/><outputs/></data><components/><components_bridge/><groups/></group></microprocessor_definition>')
    return Part("microprocessor", tuple(cell), rot(x=u, y=y), before=xml, nodes={}, voxels=[(a, 0, b) for a in range(w) for b in range(l)], color=color)
