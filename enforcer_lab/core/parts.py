"""Part catalogue: sizes, prices and connection points, read from the game's own definition files."""
from __future__ import annotations
import functools, os, re
from pathlib import Path



def _game() -> Path:
    """Folder that holds `rom` (and server64.exe for the trials): $STORMWORKS_DIR, or the path written in stormworks_dir.txt."""
    note = Path(__file__).resolve().parents[1] / "stormworks_dir.txt"
    d = os.environ.get("STORMWORKS_DIR") or (note.read_text(encoding="utf-8").strip() if note.is_file() else "")
    if not d: d = str(Path(__file__).resolve().parents[1] / "game")
    if not d or not (Path(d) / "rom/data/definitions").is_dir(): raise SystemExit("Stormworks files not found. Unpack the game archives here (game folder), or set STORMWORKS_DIR to the folder that contains 'rom'.")
    return Path(d)


def game_dir() -> Path:
    """The game folder, looked up on first use (see _game). Tools that do
    not need part definitions (unpack/build/cases, Lua checks) must work
    without a game install, so importing this module must not fail."""
    return _game()


def definitions_dir() -> Path:
    return game_dir() / "rom/data/definitions"


def __getattr__(name):
    # Backwards-compatible lazy GAME / DEFINITIONS (PEP 562).
    if name == "GAME":
        return game_dir()
    if name == "DEFINITIONS":
        return definitions_dir()
    raise AttributeError(name)


AXES = "xyz"


def attr(text: str, name: str, default="0") -> str:
    m = re.search(r'\b%s="([^"]*)"' % name, text)
    return m[1] if m else default


def vec(text: str) -> tuple[int, int, int]:
    return tuple(int(float(attr(text, a))) for a in AXES)


class PartDef:
    """One buildable part: price, mass, the voxels it fills and its logic nodes."""

    def __init__(self, name: str):
        path = definitions_dir() / f"{name}.xml"
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            raise SystemExit(f"part definition not found: {path} (is the game unpacked? see STORMWORKS_DIR)")
        self.name = name
        self.cost = float(attr(text, "value"))
        self.mass = float(attr(text, "mass"))
        body = lambda tag: "".join(re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.S))
        self.voxels = [vec(p) for p in re.findall(r"<voxel[ >][^<]*<position([^>]*)/>", body("voxels"))]
        self.surfaces = len(re.findall(r"<surface[ >]", body("surfaces")))
        self.nodes: dict[str, tuple] = {}
        for head, pos in re.findall(r"<logic_node ([^>]*)>\s*<position([^>]*)/>", body("logic_nodes")):
            label = attr(head, "label", "").split(" [")[0]
            key, n = label, 2
            while key in self.nodes:
                key, n = f"{label} {n}", n + 1
            self.nodes[key] = (vec(pos), int(attr(head, "type")), attr(head, "mode") == "1")
        self.slots = len(self.nodes)


@functools.lru_cache(None)
def part(name: str) -> PartDef:
    return PartDef(name)
