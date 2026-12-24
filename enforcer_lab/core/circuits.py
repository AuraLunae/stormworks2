"""Takes the Lua and the formulas out of a vehicle file and puts edited ones back. Everything not edited stays byte for byte."""
import html, json, re, shutil
from pathlib import Path
from xml.sax.saxutils import escape

DEF = re.compile(r'<microprocessor_definition name="([^"]*)".*?</microprocessor_definition>', re.S)
SCRIPT = re.compile(r"""\bscript=("[^"]*"|'[^']*')"""); FORMULA = re.compile(r"""(?<=\s)e=("[^"]*"|'[^']*')""")
LIMIT = 8192


def read(p):
    with open(p, encoding="utf-8", newline="") as f: return f.read()
def write(p, s):
    with open(p, "w", encoding="utf-8", newline="") as f: f.write(s)


def _each(text):
    for n, m in enumerate(DEF.finditer(text), 1): yield f"{n}_" + re.sub(r"[^A-Za-z0-9]+", "_", m[1]).strip("_"), m


def unpack(vehicle, folder):
    if Path(folder).resolve() in (Path("/").resolve(), Path(vehicle).resolve().parent):
        raise SystemExit(f"refusing to unpack over {folder}")
    text = read(vehicle); shutil.rmtree(folder, ignore_errors=True); folder.mkdir(parents=True); out = []
    for name, m in _each(text):
        L = [html.unescape(x[1][1:-1]) for x in SCRIPT.finditer(m[0])]; F = [html.unescape(x[1][1:-1]) for x in FORMULA.finditer(m[0])]
        for k, s in enumerate(L, 1): write(folder / f"{name}_script{k}.lua", s)
        if F: write(folder / f"{name}_formulas.json", json.dumps(F, indent=1, ensure_ascii=False) + "\n")
        out.append((name, len(L), len(F)))
    return out


def pack(vehicle, folder, target):
    """Returns the list of what differs from `vehicle`."""
    text = read(vehicle); done = []; wrong = []; pieces = []; at = 0
    from .luacheck import compiles
    for name, m in _each(text):
        body = m[0]
        def swap(pattern, get, what):
            nonlocal body
            k = -1
            def one(x):
                nonlocal k
                k += 1; new = get(k)
                if new is None or new.replace("\r\n", "\n") == html.unescape(x[1][1:-1]).replace("\r\n", "\n"): return x[0]
                done.append(f"{name} {what} {k+1}"); return x[0][:x[0].index("=") + 1] + '"' + escape(new.replace("\r\n", "\n"), {'"': "&quot;"}) + '"'
            body = pattern.sub(one, body)
        def lua(k):
            p = folder / f"{name}_script{k+1}.lua"
            if not p.is_file(): return None
            s = read(p)
            if len(s) > LIMIT: wrong.append(f"{p.name}: {len(s)} characters, the game allows {LIMIT}")
            e = compiles(p.name, s)
            if e: wrong.append(f"{p.name}: {e}")
            return s
        p = folder / f"{name}_formulas.json"; F = json.loads(read(p)) if p.is_file() else []
        if p.is_file():
            want = len(FORMULA.findall(body))
            if len(F) != want: wrong.append(f"{p.name}: {len(F)} formulas, the vehicle has {want}")
        swap(SCRIPT, lua, "script"); swap(FORMULA, lambda k: F[k] if k < len(F) else None, "formula")
        pieces += [text[at:m.start()], body]; at = m.end()
    if wrong: raise SystemExit("not built:\n  " + "\n  ".join(wrong))
    write(target, "".join(pieces) + text[at:]); return done
