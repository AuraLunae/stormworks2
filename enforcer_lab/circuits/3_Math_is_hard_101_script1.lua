i=input
o=output
p=property
IB=i.getBool
IN=i.getNumber
OB=o.setBool
ON=o.setNumber
PB=p.getBool
PN=p.getNumber
m=math
abs=m.abs
S=m.sin
C=m.cos
T=m.tan
AS=m.asin
AT=m.atan
e=m.exp(1)
pi=m.pi
pi2=2*pi

tick=60
g=30
offset=0
eta=0
rot=0
error=0.05

-- Extra lead time (s) added to the shell flight time when predicting where
-- the target will be. It compensates the lag of the whole loop (radar
-- position latch + turret servo following a moving aim point). Bench
-- trials on the real server (see trial2-analysis.md): with 0.4 s the
-- first shot at a straight crossing boat landed about 0.1-0.2 s of
-- travel ahead of the boat, so the loop lag is about 0.2-0.3 s in total.
LEAD_MARGIN=0.3

-- Rounds fired since the gun spawned, counted on IB(1). That input used
-- to be "using high trajectory", which the solver never used (only the
-- dead iterate() below reads it), so the gun's Loaded output is wired
-- there instead. Loaded falls when a round actually leaves; the
-- autoloader's FIRE output is only a fire command and can be asserted
-- while the gun is unloaded (or never, on the bench's direct trigger),
-- so it must not be counted. No timed re-count either: the cycle is
-- 7.917 s, and any fixed timer drifts off the true count within a few
-- rounds -- and a wrong count aims worse than no correction at all.
-- shotCount is the higher of this Lua edge count and IN(9), the
-- persisted count from the in-micro Up/Down Counter (type 37,
-- increment 1, no clamp) fed by a Pulse block (type 48, m=0:
-- falling edge) on Loaded inside this microcontroller -- i.e. the
-- counter ticks exactly when a round leaves, and only then.
-- Measured on the real gun: 0 before the first shot, 4 after four
-- shots, 11 after save/load plus seven more; fresh spawn reads 0.
-- No NOT gate before the Pulse: NOT is on at
-- spawn, so NOT->Pulse(rising) counts a spurious round and stays
-- one ahead. Never wire NOT straight to the counter (every tick). (The vehicle-level Counter block is a rate
-- integrator, not a pulse counter -- do not substitute it; leave
-- the counter's down/reset inputs unconnected.) IN(9) is the
-- shots-fired count, so the round about to fire is IN(9)+1. While
-- IN(9) is unwired it reads 0 and the Lua edge count stands alone.
-- shotEl/shotAz: measured launch-line offsets from the barrel direction
-- (degrees; elevation +up, azimuth + toward +x at zero gun azimuth),
-- by round number since spawn (240 shots from the deviation-check
-- experiments plus 381 trial-4 shots; rounds 27+ rest on single shots).
-- The gun's numbering survives save/load and ammo reload (measured);
-- IN(9) carries the same number across a load. Until the counter
-- wiring is in the vehicle file, this is exact only for a gun that
-- has not been save-loaded since it spawned.
shotEl={-0.0203,-0.0117,0.0569,0.0030,0.0571,-0.0121,-0.0024,0.0544,0.0210,0.0038,0.0623,0.0079,0.0589,0.0293,0.0416,0.0669,0.0544,0.0594,-0.0142,0.0036,0.0170,0.0580,-0.0220,0.0094,0.0112,0.0469,0.0152,0.0560,-0.0228,-0.0061,0.0138,0.0473,0.0632,0.0621,0.0589,0.0636,0.0030,0.0037,0.0548,-0.0251,0.0108}
shotAz={0.0316,-0.0001,-0.0333,0.0339,-0.0429,-0.0344,-0.0094,-0.0078,-0.0089,-0.0018,-0.0318,0.0194,0.0341,-0.0093,0.0407,-0.0032,0.0422,-0.0234,0.0321,-0.0239,0.0414,0.0024,0.0103,-0.0353,-0.0377,-0.0267,-0.0215,0.0316,-0.0298,-0.0188,0.0176,0.0025,0.0320,-0.0155,0.0124,0.0299,0.0361,0.0315,0.0211,0.0158,0.0266}
shotCount=0
shotPrev=false
d2r=pi/180

calType=PN('calc mode')
windCor=PB('wind correction')
wType=PN('weapon type')//1|0
params={
{800,0.025,300},
{1000,0.02,300},
{1000,0.01,300},
{900,0.005,600},
{800,0.002,3600},
{700,0.001,3600},
{600,0.0005,3600},
{600,0.003,3600}
}
wType=wType<1 and 1 or wType>#params and #params or wType
vel=params[wType][1]
drag=params[wType][2]*tick
lifeSpan=params[wType][3]/tick


function onTick()
    posX = IN(1)
    posY = IN(2)
    posZ = IN(3)
    speedX = (IN(4) + IN(7) * 0.5)
    speedY = IN(5)
    speedZ = (IN(6) + IN(8) * 0.5)

	local loaded=IB(1)
	if shotPrev and not loaded then shotCount=shotCount+1 end
	shotPrev=loaded
	-- Persisted shots-fired count from the in-micro Up/Down Counter
	-- (see the header): it survives save/load, this Lua variable
	-- does not, so after a load it is ahead and takes over. Unwired,
	-- it reads 0 and the edge count above stands alone.
	local persisted=m.floor(IN(9))
	if persisted>shotCount then shotCount=persisted end
	tType=false

    if calType == 2 then
	else

		if dist2(posX,posZ)<5 then
			-- No target: the radar reports the gun's own position
			-- (distance 0), which after the base subtraction is a
			-- point a few metres away. Aiming at it swings the
			-- turret to a meaningless angle, so hold the last aim.
		else
			-- Trial4 aim trims (trial4-analysis.md): live fire put the aim a
			-- constant ~0.8 m to the gunner's right of the target centre
			-- (median +0.76 m, 197 shots, all ranges; shells follow the barrel
			-- to ~0.1 m, so the offset is in the aim chain) and ~1.0-1.4 m above
			-- centre (radar point on the superstructure; shells flew a further
			-- +0.6 m high past 2000 m). Rotate the aim point 0.8 m to the
			-- gunner's left at the target range and drop it 0.4 m, +0.3 m more
			-- past 2000 m.
			-- Shot-number correction (fix6, trial4-analysis.md): the
			-- round about to fire is shotCount+1, so aim off its measured
			-- launch-line offset (past round 41, unmeasured, use the
			-- overall rounds 1-41 mean). Unwired, every round gets round
			-- 1's correction -- right for the first shot, wrong for rounds
			-- 3 and 5, so the Loaded wire matters.
			local dd=dist2(posX,posZ)
			local idx=shotCount+1 if idx>42 then idx=42 end
			local dl=AT(0.8,dd)+(shotAz[idx] or 0.0032)*d2r local cd,sd=C(dl),S(dl)
			local px2,pz2=posX*cd-posZ*sd,posX*sd+posZ*cd
			local sx2,sz2=speedX*cd-speedZ*sd,speedX*sd+speedZ*cd
			local py2=posY-(0.4+0.3*m.min(1,m.max(0,(dd-2000)/1000)))-m.tan((shotEl[idx] or 0.0253)*d2r)*dd

			rot = AT(-px2,pz2)/pi2

			elv,t,success=iterateCor(px2,py2,pz2,sx2,speedY,sz2)
			if success then
				rot = AT(-px2-sx2*(t+LEAD_MARGIN),pz2+sz2*(t+LEAD_MARGIN))
				offset=elv
				eta=t
			else
				offset=AT(py2,dd)
			end
		end
    end

	ON(25,eta)
	ON(26,rot)
	ON(27,offset)
end

function iterateCor(PX,PY,PZ,SX,SY,SZ)
	-- Solve for the launch angle that puts the shell through the
	-- predicted point. The author's iteration returned the first angle
	-- whose shell height reached the target height, checking the height
	-- at the *previous* predicted range: for a target closing in range
	-- that overshoots (the step is computed with the old, larger range
	-- but checked against the new, shorter one), so the gun aimed high
	-- for closing targets -- the bench closer_* cases all flew over.
	-- This is a Newton iteration on getY(a,t)-h instead: each step
	-- re-predicts the point at the current flight time and corrects the
	-- angle by the height error divided by d(getY)/da.
	local a=AT(PY,dist2(PX,PZ))
	local t=dist3(PX,PY,PZ)/vel
	local step=1
	for i=1,15 do
		local tt=t+LEAD_MARGIN
		local w=dist2(PX+SX*tt,PZ+SZ*tt)
		t=getTime(vel*C(a),w)
		if t>lifeSpan then
			return a,t,false
		end
		tt=t+LEAD_MARGIN
		local h=PY+SY*tt
		local y=getY(vel*S(a),t)
		local dyda=vel*C(a)*(1-m.exp(-drag*t))/drag
		if dyda<=0 then
			return a,t,false
		end
		step=(h-y)/dyda
		a=a+step
		if abs(step)<0.00001 then
			return a,t,true
		end
	end
	return a,t,abs(step)<0.002
end

function iterate(dist,elv)
    local w,h=dist*C(elv),dist*S(elv)
	local a,t=elv,0

	if tType then a=pi2/4-elv end
	
	for i=1,10 do
		local vx,vy=vel*C(a),vel*S(a)
		t=getTime(vx,w)
		if t>lifeSpan then
			return a,t,false
		end
		y=getY(vy,t)
		if y>=h-error then
			return a,t,true
		end
		a=a+elv-AT(y,w)
	end
	return a,t,false
end

function sgn(x) if x>=0 then return 1 else return -1 end end
function getY(v,t) return -g*t/drag+(g/drag+v)*(1-m.exp(-drag*t))/drag end
function getTime(v,x) local a=1-drag*x/v if a<=0 then return lifeSpan+1 end return -m.log(a)/drag end
function dist2(x,y) return m.sqrt(x*x+y*y) end
function dist3(x,y,z) return m.sqrt(x*x+y*y+z*z) end