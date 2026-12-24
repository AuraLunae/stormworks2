#!/usr/bin/env python3
"""Enforcer の試験台。
  python lab.py unpack                     作者のファイルから Lua と計算式を circuits/ に取り出す（書き換えは消えます）
  python lab.py build                      circuits/ の内容で gun/Enforcer_work.xml を組み立てる
  python lab.py cases                      試験の一覧
  python lab.py fire cross_1000 still_1000 組み立ててから、選んだ試験を撃つ
  python lab.py fire all --name try1       全部の試験を撃ち、results/try1 に残す
  python lab.py compare baseline try1      2つの結果を並べる
  python lab.py aim try1                   発射の瞬間の照準ずれ（リード不足の秒数）を見る
fire の追加: --gun ファイル.xml（ゲームで直したものを撃つ） --trigger author（席の引き金で撃つ） -j 2（同時に2台。1台で約3GB使う）
            --physics 60（低い設定） --sea 0.4（風と波）
自分で条件を作る: python lab.py fire --ahead 1200 --side -200 --boat 35 --heading 90 --move weave --seconds 50"""
import argparse, csv, math, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent; ORIGINAL, WORKFILE, CIRCUITS = ROOT / "gun/Enforcer_original.xml", ROOT / "gun/Enforcer_work.xml", ROOT / "circuits"
sys.stdout.reconfigure(encoding="utf-8"); TICK = 6
TRIAL = """
H,DS,LK=0,0,-99 BOAT=@BOAT@ MOVE="@MOVE@" SEC=@SEC@
function onVehicleDamaged(v,d,x,y,z) if v==box and d>0 then H=H+1 DS=DS+d say("HIT",K or 0,d,x,y,z) elseif v==gun and d>0 then say("SELF",K or 0,d) end end
function step(k)
 if k==0 then server.setWeather(0,0,@SEA@) gun=spawn("gun",matrix.translation(-9000,25,-30000)) end
 if not box then if k%30==0 and ready(gun) or k>1500 then say("LOADED",k,ready(gun) and 1 or 0) box=spawn("target",matrix.multiply(matrix.translation(-9000+@SIDE@,BOAT and 2 or 3,-30000+@AHEAD@),matrix.rotationY(@TURN@))) K0=k end return end
 k=k-K0 K=k
 -- the boat: full ahead by its own captain's seat, tanks kept full
 if BOAT and k>180 then if k%600==190 and ready(box) then for _,n in ipairs({"diesel1","diesel2"}) do server.setVehicleTank(box,n,999,1) end server.setVehicleBattery(box,"battery1",1) end
  local st=MOVE=="weave" and (math.floor(k/300)%2==0 and 1 or -1) or MOVE=="turn" and 1 or 0 server.setVehicleSeat(box,"Captain",1,st,0,0,k%120<60 and k<420,false,false,false,false,false,false) end
 local function press(at,n) if k==at then server.pressVehicleButton(gun,n) end if k==at+20 then local b=server.getVehicleButton(gun,n) say("SWITCH",k,n,b and b.on) end end
 press(200,"Monitor") press(210,"Turret") press(300,"Radar targeting") press(360,"Master arm") @FIRE@
 if k>300 then server.setVehicleSeat(gun,"Gunner",0,0,0,0,false,false,false,false,false,k>900,false) end
 local wp=server.getVehicleWeapon(gun,0,17,130) local ammo=wp and wp.ammo or -1 if (LA or 0)>0 and ammo==0 then say("SHOT",k) end LA=ammo
 if k%@TICK@==0 then local p=server.getVehiclePos(box,0,0,0) local a=server.getVehiclePos(gun,0,17,130) local z=server.getVehiclePos(gun,0,17,152) say("S",k,H,DS,p[13]+9000,p[14],p[15]+30000,a[13]+9000,a[14],a[15]+30000,z[13]+9000,z[14],z[15]+30000,ammo) end
 if k>SEC*60 then say("done") end end"""


def cases():
    with open(ROOT / "cases.csv", encoding="utf-8-sig") as f: return {r["name"]: r for r in csv.DictReader(f)}


def table(path, head, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f: w = csv.writer(f); w.writerow(head); w.writerows(rows)


def count(track, shots, hits):
    """A shell counts when damage comes at the time it should arrive (about 690 m/s); fire on board goes on doing damage and is left out.
    Returns shells that hit, and of the shots fired while the target was still under way: hits, shots."""
    if not track: return 0, 0, 0
    speeds = []
    for i, q in enumerate(track):
        a = track[max(0, i - 10)]; dt = q[0] - a[0]
        speeds.append(math.hypot(q[1] - a[1], q[3] - a[3]) / dt if dt > 0 else 0.0)
    top = max(speeds)  # fastest the target ever went in this trial (not just at the first shot)
    shells = moving = under = 0
    for x in shots:
        i = next((k for k, q in enumerate(track) if q[0] >= x), len(track) - 1); f = track[i][4] / 690
        got = any(f * .8 - .2 <= h - x <= f * 1.6 + .4 for h in hits); shells += got
        if top > 2 and speeds[i] > .6 * top: under += 1; moving += got
    return shells, moving, under


def shoot(case, slot, gun, a, out):
    from core import sim, bench
    name, boat = case["name"], case["boat"]; sec = float(case["seconds"])
    target = bench.box() if boat == "box" else (sim.game_dir() / f"rom/data/missions/default_ai/vehicle_{boat}.xml").read_text(encoding="utf-8", errors="replace")
    lua = TRIAL
    fire = 'press(500,"Single") press(560,"Single") press(900,"Direct fire")' if a.trigger == "direct" else 'press(500,"Single") press(900,"Auto")'
    for k, v in dict(BOAT="false" if boat == "box" else "true", MOVE=case["move"], SEC=sec, SIDE=case["side_m"], AHEAD=case["ahead_m"], TURN=math.radians(float(case["heading_deg"])), SEA=a.sea, FIRE=fire, TICK=TICK).items(): lua = lua.replace(f"@{k}@", str(v))
    sim.prepare(name, slot, {"gun": gun, "target": target}, lua, vehicle_damage="true", physics_timestep=a.physics); began = time.time()
    rows = sim.run(name, slot, sec * 5 + 150); num = lambda r: [float(x) for x in r[1:]]
    S = [num(r) for r in rows if r[0] == "S"]; shots = [float(r[1]) / 60 for r in rows if r[0] == "SHOT"]; hits = [num(r) for r in rows if r[0] == "HIT"]; track = []
    for r in S:
        t, h, d, px, py, pz, gx, gy, gz, mx, my, mz, am = r; g = math.degrees(math.atan2(mx - gx, mz - gz)); w = math.degrees(math.atan2(px - gx, pz - gz)); e = math.degrees(math.atan2(my - gy, math.hypot(mx - gx, mz - gz)))
        track.append([round(t / 60, 2), px, py, pz, round(math.hypot(px - gx, pz - gz), 1), round(w, 3), round(g, 3), round(e, 3), gx, gy, gz, mx, my, mz, int(am), int(h), d])
    table(out / f"{name}_track.csv", ["秒", "標的X", "標的Y", "標的Z", "距離m", "標的の方位(度)", "砲の方位(度)", "砲の上下角(度)", "砲の根元X", "砲の根元Y", "砲の根元Z", "砲口X", "砲口Y", "砲口Z", "装填(1=済)", "損傷の回数", "損傷の累計"], track)
    ev = [[round(float(r[1]) / 60, 3), {"SHOT": "発射", "HIT": "損傷", "SWITCH": "スイッチ", "LOADED": "砲の読込み", "SELF": "砲の損傷"}.get(r[0], r[0])] + r[2:] for r in rows if r[0] in ("SHOT", "HIT", "SWITCH", "LOADED", "SELF")]
    table(out / f"{name}_events.csv", ["秒", "出来事", "値1", "値2", "値3", "値4"], ev)
    try: log = (sim.WORK / "sim" / name / "server.log").read_text(errors="replace"); (out / f"{name}_server.log").write_text("\n".join(l for l in log.splitlines() if "Server Config" not in l), encoding="utf-8")
    except OSError: pass
    shells, moving, under = count(track, shots, [h[0] / 60 for h in hits])
    ok = bool(S) and S[-1][0] >= sec * 60 - 60 and any(r[0] == "LOADED" and float(r[2]) > 0 for r in rows)
    row = dict(name=name, note=case["note"], ok="有効" if ok else "無効", shots=len(shots), shells=shells, moving=f"{moving}/{under}", damage=round(S[-1][2]) if S else 0)
    print(f"{name:18} {row['ok']}  発射 {row['shots']}  命中した弾 {row['shells']}  うち走っている間 {row['moving']}  損傷 {row['damage']:>7}  （{case['note']}、{time.time()-began:.0f}秒）", flush=True); return row


def fire(a):
    from core import bench, circuits, sim
    sim.only_one()
    if a.gun: source = Path(a.gun)
    else:
        source = WORKFILE; changed = circuits.pack(ORIGINAL, CIRCUITS, WORKFILE); print("書き換えた所:", ", ".join(changed) or "なし（作者のまま）")
    known = cases(); chosen = list(known.values()) if a.cases == ["all"] else []
    if not chosen:
        for c in a.cases:
            if c not in known: raise SystemExit(f"{c} という試験はありません。python lab.py cases で一覧が出ます")
            chosen.append(known[c])
    if a.ahead is not None: chosen.append(dict(name="own", ahead_m=a.ahead, side_m=a.side, seconds=a.seconds, boat=a.boat, heading_deg=a.heading, move=a.move, note="自分で決めた条件"))
    if not chosen: raise SystemExit("試験の名前か --ahead を付けてください")
    out = ROOT / "results" / (a.name or time.strftime("%m%d_%H%M%S")); out.mkdir(parents=True, exist_ok=True); gun = bench.prepare(source, out / "_gun", a.trigger)
    (out / "Enforcer_used.xml").write_bytes(source.read_bytes()); slots = list(range(1, a.j + 1))
    def one(c):
        s = slots.pop(); 
        try: return shoot(c, s, gun, a, out)
        finally: slots.append(s)
    with ThreadPoolExecutor(a.j) as pool: rows = list(pool.map(one, chosen))
    old = {r["name"]: r for r in load(out)} if (out / "summary.csv").is_file() else {}
    old.update({r["name"]: r for r in rows}); table(out / "summary.csv", ["name", "note", "ok", "shots", "shells", "moving", "damage"], [[r[k] for k in ("name", "note", "ok", "shots", "shells", "moving", "damage")] for r in old.values()])
    print("記録:", out)


def load(folder):
    p = folder / "summary.csv"
    if not p.is_file(): raise SystemExit(f"{p} がありません（{folder} は結果のフォルダーですか？）")
    with open(p, encoding="utf-8-sig") as f: return list(csv.DictReader(f))


def _numeric_rows(path):
    """track.csv / events.csv を列の順番で読む（旧ファイルの重複した見出し名でも壊れない）。"""
    with open(path, encoding="utf-8-sig", newline="") as f: rows = list(csv.reader(f))
    out = []
    for r in rows:
        try: out.append([float(x) for x in r])
        except ValueError: pass  # 見出し行など
    return out


def aim(folder, only=None):
    """発射の瞬間に砲がどこを向いていたかと、弾が届く時刻の標的の位置とのずれを出す。

    ずれは標的の進む向きに投影したメートル数と、それを速度で割った「リード不足の秒数」。
    リード不足が飛行時間（距離/690秒）と同じくらいなら速度のリードが効いていない。
    0に近いと、届くはずの位置を向いている（残差はレーダーや砲塔の遅れ分）。
    """
    p = Path(folder)
    if not p.exists(): p = ROOT / "results" / folder
    if not p.is_dir(): raise SystemExit(f"{folder} という結果フォルダーはありません")
    print(f"{'試験':18} {'発射':>4} {'移動中':>5} {'進路方向のずれ':>13} {'リード不足':>10}   （飛行時間は距離/690秒で近似）")
    for tf in sorted(p.glob("*_track.csv")):
        case = tf.name[:-len("_track.csv")]
        if only and case != only: continue
        track = [r for r in _numeric_rows(tf) if len(r) >= 14]
        shots = []
        ef = p / f"{case}_events.csv"
        if ef.is_file():
            with open(ef, encoding="utf-8-sig", newline="") as f:
                for r in csv.reader(f):
                    if len(r) >= 2 and r[1] == "発射":
                        try: shots.append(float(r[0]))
                        except ValueError: pass
        alongs = []
        for x in shots:
            if not track: break
            i = min(range(len(track)), key=lambda k: abs(track[k][0] - x))
            a, b = track[max(0, i - 5)], track[min(len(track) - 1, i + 5)]; dt = b[0] - a[0]
            if dt <= 0: continue
            vx, vz = (b[1] - a[1]) / dt, (b[3] - a[3]) / dt; spd = math.hypot(vx, vz)
            if spd < 2: continue  # 静止した標的の揺れを移動とみなさない
            r = track[i]; gx, gz, px, pz = r[8], r[10], r[1], r[3]
            dh = math.hypot(px - gx, pz - gz); gb = math.radians(r[6]); tof = r[4] / 690
            aimx, aimz = gx + math.sin(gb) * dh, gz + math.cos(gb) * dh
            alongs.append((((aimx - (px + vx * tof)) * vx + (aimz - (pz + vz * tof)) * vz) / spd, spd))
        if alongs:
            mean_m = sum(a for a, _ in alongs) / len(alongs)
            mean_s = sum(a / s for a, s in alongs) / len(alongs)
            print(f"{case:18} {len(shots):>4} {len(alongs):>5} {mean_m:>+12.1f}m {mean_s:>+9.2f}秒")
        else:
            print(f"{case:18} {len(shots):>4} {0:>5}   （静止か低速）        -")


def compare(a, b):
    A, B = ({r["name"]: r for r in load(ROOT / "results" / n)} for n in (a, b)); print(f"{'':18} {a:>16} {b:>16}   （命中した弾/発射、[ ]は標的が走っている間だけ）")
    show = lambda r: f"{r['shells']}/{r['shots']}" + (f" [{r['moving']}]" if r["moving"] != "0/0" else "") + ("" if r["ok"] == "有効" else " 無効") if r else "-"
    for n in {**A, **B}: print(f"{n:18} {show(A.get(n)):>16} {show(B.get(n)):>16}   {(A.get(n) or B[n])['note']}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest="do", required=True)
    s.add_parser("unpack"); s.add_parser("build"); s.add_parser("cases"); c = s.add_parser("compare"); c.add_argument("a"); c.add_argument("b"); am = s.add_parser("aim"); am.add_argument("folder"); am.add_argument("case", nargs="?"); f = s.add_parser("fire"); f.add_argument("cases", nargs="*")
    for n, d in dict(name=None, gun=None, boat="35", move="go").items(): f.add_argument("--" + n, default=d)
    for n, d in dict(ahead=None, side=0, heading=90, seconds=50, sea=0).items(): f.add_argument("--" + n, type=float, default=d)
    f.add_argument("--trigger", choices=("direct", "author"), default="direct"); f.add_argument("--physics", type=int, choices=(60, 120, 180), default=180); f.add_argument("-j", type=int, default=1); a = p.parse_args()
    if a.do == "cases": [print(f"{n:18} {r['note']}") for n, r in cases().items()]
    elif a.do == "compare": compare(a.a, a.b)
    elif a.do == "aim": aim(a.folder, a.case)
    elif a.do == "fire": fire(a)
    else:
        from core import circuits
        if a.do == "unpack": [print(f"{n:36} Lua {l}  計算式 {f}") for n, l, f in circuits.unpack(ORIGINAL, CIRCUITS)]
        else: print("書き換えた所:", ", ".join(circuits.pack(ORIGINAL, CIRCUITS, WORKFILE)) or "なし（作者のまま）"); print("できました:", WORKFILE)


if __name__ == "__main__": main()
