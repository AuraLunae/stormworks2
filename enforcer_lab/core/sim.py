"""Runs a trial in the game's own dedicated server and collects what the trial script reports.
Linux: under Wine, each server in its own sandbox without network. Windows: the server runs directly."""
import os, re, shutil, signal, subprocess, sys, time
from pathlib import Path
from .luacheck import compiles  # re-exported for backwards compatibility
from .parts import game_dir


def __getattr__(name):
    if name == "GAME":  # backwards-compatible lazy GAME (see parts.game_dir)
        return game_dir()
    raise AttributeError(name)

HERE = Path(__file__).resolve().parent; WINDOWS = os.name == "nt"
WORK = Path(os.environ.get("LAB_WORK") or HERE.parent / "work"); PORT = 8099
RIG = """
PORT=%d; t=0; Q={}
function say(...) local s="" for i,v in ipairs({...}) do s=s..(i>1 and ";" or "")..(type(v)=="number" and string.format("%%.3f",v) or tostring(v)) end Q[#Q+1]=string.gsub(s,"[ #%%&?+]","_") end
function find(n) local a=server.getAddonIndex() local d=server.getAddonData(a) for l=0,d.location_count-1 do local L=server.getLocationData(a,l) for c=0,L.component_count-1 do local C=server.getLocationComponentData(a,l,c) if C.type=="vehicle" and C.display_name==n then return a,C.id end end end end
function spawn(n,m) local a,c=find(n) local v,ok=server.spawnAddonVehicle(m,a,c) say("spawn",n,v,ok) return v end
function ready(v) if not server.getVehicleSimulating(v) then return end local D,k=server.getVehicleComponents(v) return k and D and (D.mass or 0)>0 end
function onTick(dt) t=t+1 if t%%3==0 and #Q>0 then local s=table.remove(Q,1) while #Q>0 and #s+#Q[1]<1800 do s=s.."~"..table.remove(Q,1) end server.httpGet(PORT,"/"..s) end if t>=60 then step(t-60) end end
"""


_gate = None


def only_one():
    """Two runs at once would share server folders and spoil each other. Also clears what a run that was cut off left behind."""
    global _gate
    WORK.mkdir(parents=True, exist_ok=True); _gate = open(WORK / "running.lock", "a+")
    try:
        if WINDOWS: import msvcrt; _gate.seek(0); msvcrt.locking(_gate.fileno(), msvcrt.LK_NBLCK, 1)
        else: import fcntl; fcntl.flock(_gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: raise SystemExit("ほかの試験が動いています。終わってから始めてください（同時に撃つ時は -j 2 を使います）")
    if not WINDOWS:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped")); here = str(WORK / "sim"); marks = (here, here.replace("/", "\\"))
        for q in Path("/proc").glob("[0-9]*"):
            try: line = (q / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore")
            except OSError: continue
            if int(q.name) != os.getpid() and any(m in line for m in marks) and ("server_dir" in line or "telemetry.py" in line):
                try: os.kill(int(q.name), signal.SIGKILL)
                except OSError: pass
    for d in (game_dir() / "rom/data/missions").glob("lab_*"): shutil.rmtree(d, ignore_errors=True)


def prepare(name, slot, vehicles, lua, **settings):
    GAME = game_dir()
    addon = GAME / "rom/data/missions" / f"lab_{name}"; home = WORK / "sim" / name
    for d in (addon, home): shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    loc = ""
    for i, (n, x) in enumerate(vehicles.items(), 1):
        if 'd="no_sleep"' not in x: x = x.replace("<c><o ", '<c d="no_sleep"><o ', 1)
        (addon / f"vehicle_{i}.xml").write_text(x, encoding="utf-8")
        loc += (f'<l id="{i}" name="{n}" env_mod_spawn_num="1"><components><c component_type="3" id="{i}" name="" display_name="{n}" dynamic_object_type="2" character_outfit_category="11" character_type="1" '
                f'vehicle_file_name="rom/data/missions/lab_{name}/vehicle_{i}.xml" vehicle_file_store="4"><spawn_transform/><spawn_bounds><min x="-5" y="-5" z="-5"/><max x="5" y="5" z="5"/></spawn_bounds><graph_links/></c></components></l>')
    (addon / "playlist.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<playlist folder_path="data/missions/lab_{name}" file_store="4" name="lab_{name}"><locations location_id_counter="99" component_id_counter="99"><locations>{loc}</locations></locations></playlist>', encoding="utf-8")
    lua = RIG % (PORT + slot) + lua; wrong = compiles(name, lua)
    if wrong: raise SystemExit(f"the trial script has a mistake: {wrong}")
    (addon / "script.lua").write_text(lua, encoding="utf-8")
    c = re.sub(r"<playlists>.*?</playlists>", f'<playlists><path path="rom/data/missions/lab_{name}"/></playlists>', (HERE / "server_config.xml").read_text(encoding="utf-8"), flags=re.S)
    settings.update(port=25564 + 10 * slot, password="lab" + os.urandom(6).hex())
    unknown = []
    for k, v in settings.items():
        c, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', c)
        if not n: unknown.append(k)
    if unknown: raise SystemExit(f"server_config.xml has no setting(s) {', '.join(unknown)} (typo, or the template needs a new key)")
    (home / "server_config.xml").write_text(c, encoding="utf-8"); (home / "tel.txt").write_text("")
    return home


def _wine():
    w = next((w for w in ("/usr/lib/wine/wine64", shutil.which("wine64"), shutil.which("wine")) if w and Path(w).exists()), None)
    if not w: raise SystemExit("Wine is missing: run ./setup_linux.sh")
    return w


def _prefix(slot):
    p = WORK / f"wine/s{slot}"
    if not (p / "system.reg").exists():
        p.mkdir(parents=True, exist_ok=True); print("making a Wine folder (first time only, about a minute)", flush=True)
        subprocess.run(["xvfb-run", "-a", "wineboot", "-i"], env=dict(os.environ, WINEPREFIX=str(p), WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree,mshtml="), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    return p


def run(name, slot, seconds):
    """Returns the rows the trial reported. Ends when the script says "done", at `seconds`, or when nothing is heard for a while."""
    exe = game_dir() / "server64.exe"; home = WORK / "sim" / name; tel = home / "tel.txt"
    if not exe.is_file(): raise SystemExit(f"{exe} is missing: unpack the game archives into the same place")
    for attempt in (1, 2):
        rows = (_windows if WINDOWS else _linux)(name, slot, seconds, home, tel, exe)
        if rows: break
        if attempt == 1: print(f"{name}: no word from the server, once more", flush=True); shutil.rmtree(WORK / f"wine/s{slot}", ignore_errors=True)
    shutil.rmtree(game_dir() / "rom/data/missions" / f"lab_{name}", ignore_errors=True)
    return rows


def _listen(p, tel, seconds):
    """Wait for the trial to say "done", reading only new telemetry lines."""
    begun = time.time(); offset = 0; seen = False
    while p.poll() is None and time.time() - begun < seconds:
        time.sleep(1)
        try:
            with open(tel, "rb") as f: f.seek(offset); chunk = f.read()
        except OSError: chunk = b""
        if chunk:
            nl = chunk.rfind(b"\n")  # only consume whole lines; a partial last line waits
            if nl >= 0:
                offset += nl + 1
                rows = [l.split(";") for l in chunk[:nl].decode(errors="ignore").replace("~", "\n").split("\n") if l]
                if rows: seen = True
                if any(r[0] == "done" for r in rows): break
        if not seen and time.time() - begun > 150: break


def _linux(name, slot, seconds, home, tel, exe):
    wine, prefix = _wine(), _prefix(slot); win = "Z:" + str(home).replace("/", "\\") + "\\"
    cmd = f"ip link set lo up; python3 -I '{HERE/'telemetry.py'}' {PORT+slot} '{tel}' & P=$!; timeout -k 5 {int(seconds)} xvfb-run -a '{wine}' server64.exe +server_dir '{win}' > '{home}/server.log' 2>&1; kill $P"
    env = dict(HOME=os.environ.get("HOME", "/root"), PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", WINEPREFIX=str(prefix), WINEDEBUG="-all", LIBGL_ALWAYS_SOFTWARE="1")
    p = subprocess.Popen(["unshare", "-n" if os.geteuid() == 0 else "-rn", "bash", "-c", cmd], cwd=game_dir(), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try: _listen(p, tel, seconds)
    finally:
        for s in ("-TERM", "-KILL"): subprocess.run(["pkill", s, "-s", str(p.pid)]); time.sleep(.5)
        ws = next((w for w in ("/usr/lib/wine/wineserver", shutil.which("wineserver")) if w and Path(w).exists()), None)
        if ws: subprocess.run([ws, "-k"], env=dict(os.environ, WINEPREFIX=str(prefix)), stderr=subprocess.DEVNULL)
        p.wait()
    return read(tel)


def _windows(name, slot, seconds, home, tel, exe):
    ear = subprocess.Popen([sys.executable, "-I", str(HERE / "telemetry.py"), str(PORT + slot), str(tel)])
    with open(home / "server.log", "w") as log:
        p = subprocess.Popen([str(exe), "+server_dir", str(home) + "\\"], cwd=game_dir(), stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try: _listen(p, tel, seconds)
        finally:
            for q in (p, ear): q.kill(); q.wait()
    return read(tel)


def read(tel): return [l.split(";") for l in Path(tel).read_text(errors="ignore").replace("~", "\n").split("\n") if l]
