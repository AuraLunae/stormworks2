"""Lua syntax checking without the game files.

Kept separate from sim/parts so that tools which only unpack, edit and
rebuild vehicle files (core/circuits.py) do not need a full game install:
a slip in a script only makes it silent in the game, so it is looked at
first (needs `pip install lupa`). The game's Lua is 5.3-flavoured
(// and | appear in the author's scripts), so 5.3/5.4 are preferred.
"""
from __future__ import annotations


def _runtime():
    for name in ("lupa.lua53", "lupa.lua54", "lupa"):
        try:
            module = __import__(name, fromlist=["LuaRuntime"])
        except ImportError:
            continue
        return module.LuaRuntime()
    return None


def compiles(name, lua):
    """Return a syntax error string for `lua`, or None if it parses (or lupa is absent)."""
    rt = _runtime()
    if rt is None:
        return None
    try:
        loader = rt.eval("function(s) local f, e = load(s) return e end")
    except Exception:
        try:
            loader = rt.eval("function(s) local f, e = loadstring(s) return e end")
        except Exception:
            return None
    try:
        return loader(lua)
    except Exception as e:  # a 5.1-only runtime and friends: report, never crash the build
        return str(e)
