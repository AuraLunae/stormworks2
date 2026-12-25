"""Follows every shell in flight. The game tells an add-on nothing about shells, so their place is read out of the server's own memory while it runs
(Linux, as root or as the owner of the server). Where that is not possible, nothing is recorded and the trial goes on as before."""
import os, signal, threading, time
from pathlib import Path
import numpy as np

X0, Z0 = -9000, -30000; WINDOWS = os.name == "nt"


class Recorder(threading.Thread):
    def __init__(self, home, reach):
        super().__init__(daemon=True); self.home, self.reach, self.shots, self.pid, self.known, self.over, self.note = Path(home), reach, [], None, None, False, ""

    def find_server(self):
        mark = str(self.home).replace("/", "\\").encode()
        for q in Path("/proc").glob("[0-9]*"):
            try: c = (q / "cmdline").read_bytes()
            except OSError: continue
            if c.startswith(b"server64.exe") and mark + b"\\" in c: return int(q.name)

    def areas(self):
        L = []
        for l in open(f"/proc/{self.pid}/maps"):
            r, m = l.split()[:2]; a, b = (int(x, 16) for x in r.split("-"))
            if m.startswith("rw") and b - a < 2**31: L.append((a, b))
        if self.known: L.sort(key=lambda r: not r[0] <= self.known < r[1])          # where the last shell was, first
        return L

    def scan(self, mem):
        """Every place that holds three numbers which could be a shell on its way."""
        out = []
        for n, (a, b) in enumerate(self.areas()):
            at = a
            while at < b:
                try: mem.seek(at); d = mem.read(min(b - at, 64 << 20))
                except (OSError, ValueError): break
                if len(d) < 64: break
                v = np.frombuffer(d[:len(d) // 8 * 8], "f8")
                with np.errstate(all="ignore"): k = np.flatnonzero((np.abs(v[2:] - Z0) < self.reach) & (np.abs(v[:-2] - X0) < self.reach)); k = k[(v[k + 1] > -40) & (v[k + 1] < 900) & ((far := np.hypot(v[k] - X0, v[k + 2] - Z0 - 32)) > 60) & (far < min(700, .75 * (self.reach - 900)))]
                out += [at + int(i) * 8 for i in k]; at += len(d)
            if n == 0 and self.known and out and (m := self.moving(mem, out)): return m
        return self.moving(mem, out)

    def at(self, mem, p):
        try: mem.seek(p); d = mem.read(24); return tuple(np.frombuffer(d, "f8")) if len(d) == 24 else None
        except (OSError, ValueError): return None

    def moving(self, mem, places):
        a = [self.at(mem, p) for p in places]; os.kill(self.pid, signal.SIGCONT); far = lambda x: np.hypot(x[0] - X0, x[2] - Z0 - 32)
        for _ in range(25):          # a busy computer runs the game slowly: wait until something has really moved on
            time.sleep(.02); L = []
            for p, x in zip(places, a):
                y = self.at(mem, p)
                if x and y and all(abs(v) < 1e6 for v in y) and 15 < ((x[0] - y[0])**2 + (x[1] - y[1])**2 + (x[2] - y[2])**2)**.5 < 300 and far(y) > far(x) + 10: L.append(p)
            if L: return L
        return []

    def follow(self, mem, p):
        path, last, still = [], None, time.time()
        while time.time() - still < .25 and not self.over:
            v = self.at(mem, p)
            if v is None or not all(abs(x) < 1e6 for x in v): break          # freed
            if v != last:
                if last and sum((a - b)**2 for a, b in zip(v, last)) > 60**2: break          # the place is used for something else now
                path.append(v); last = v; still = time.time()
            time.sleep(.002)
        return path

    def run(self):
        if WINDOWS: self.note = "弾の位置は Windows では記録できません"; return
        tel = self.home / "tel.txt"; seen = 0; mem = None
        while not self.over:
            try: t = tel.read_text(errors="ignore").replace("~", "\n")
            except OSError: t = ""
            L = [l.split(";") for l in t.split("\n") if l.startswith("SHOT;")]
            if len(L) > seen:
                k = float(L[seen][1]); seen += 1; time.sleep(.12)
                try:
                    if not self.pid: self.pid = self.find_server(); mem = open(f"/proc/{self.pid}/mem", "rb", 0)
                    for _ in range(3):
                        os.kill(self.pid, signal.SIGSTOP)
                        try: places = self.scan(mem)
                        finally: os.kill(self.pid, signal.SIGCONT)
                        if places: break
                    if places: self.known = places[0]; self.shots.append((k, self.follow(mem, places[0])))
                    else: self.shots.append((k, []))
                except (OSError, TypeError) as e: self.note = f"弾の位置を読めませんでした（{type(e).__name__}）"; self.over = True
            time.sleep(.01)

    def finish(self): self.over = True; self.join(3); return self.shots
