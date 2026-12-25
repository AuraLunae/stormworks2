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
acquired=false
error=0.05

-- Extra lead time (s) added to the shell flight time when predicting where
-- the target will be. It compensates the lag of the whole loop (radar
-- position latch + turret servo following a moving aim point). Bench
-- trials on the real server (see trial2-analysis.md): with 0.4 s the
-- first shot at a straight crossing boat landed about 0.1-0.2 s of
-- travel ahead of the boat, so the loop lag is about 0.2-0.3 s in total.
LEAD_MARGIN=0.3

-- fix6 (aim off a per-round table indexed by shots fired, counted
-- from the gun's Loaded output) is withdrawn: without any such
-- correction the mean launch offset is only ~1.5 m at 2000 m, while
-- a count that is off by one already aims worse (~1.8 m), and the
-- count cannot be trusted across save/load or rewiring. See
-- trial4-analysis.md. No Loaded/counter wiring is needed any more.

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

	tType = IB(1)

    if calType == 2 then
	else

		local d0=dist2(posX,posZ)
		if d0<60 or d0>6000 then
			-- No target: <60 m (radar reports own position at dist 0,
			-- own-ship parts tens of metres away when switched on
			-- facing the superstructure -- never aim at those) or
			-- >6000 m (radar reaches 5000 m max; on the spawn tick the
			-- target position is still 0,0 while the base position is
			-- set (~31 km away) -- aiming there set acquired=true
			-- forever and parked the gun at the azimuth of map
			-- origin; trial9 C-3). Hold the last aim; before the
			-- first acquisition hold the turret's current direction
			-- instead: IN(12) is script2's (compass - turret sensor)
			-- in radians (trial8 C-2). Elevation level, never down.
			if not acquired then rot=IN(12) offset=0 end
		else
			acquired=true
			-- Trial4 aim trims (trial4-analysis.md): live fire put the aim a
			-- constant ~0.8 m to the gunner's right of the target centre
			-- (median +0.76 m, 197 shots; radar/GPS mounting offset, kept).
			-- Old height drop (0.4 m, +0.3 past 2000 m) removed (F2,
			-- trial14): its cause was the altimeter 1.25 m below the
			-- barrel axis, fixed in script2 (F); the +0.3 m also averaged
			-- the per-shot random deviation, which we never correct.
			-- Rotate the aim point 0.8 m to the gunner's left at range.
			local dd=d0
			local dl=AT(0.8,dd) local cd,sd=C(dl),S(dl)
			local px2,pz2=posX*cd-posZ*sd,posX*sd+posZ*cd
			local sx2,sz2=speedX*cd-speedZ*sd,speedX*sd+speedZ*cd
			local py2=posY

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
	-- F3 (trial15): the shell leaves the MUZZLE, 5.5 m ahead of the
	-- pivot axis along the barrel, not the axis. Horizontal distance
	-- from the GPS origin (1.0 m ahead of the axis) shrinks by
	-- 5.5*cos(a)-1.0 and the start height rises by 5.5*sin(a).
	local a=AT(PY,dist2(PX,PZ))
	local t=dist3(PX,PY,PZ)/vel
	local step=1
	for i=1,15 do
		local tt=t+LEAD_MARGIN
		local w=dist2(PX+SX*tt,PZ+SZ*tt)-(5.5*C(a)-1)
		t=getTime(vel*C(a),w)
		if t>lifeSpan then
			return a,t,false
		end
		tt=t+LEAD_MARGIN
		local h=PY+SY*tt
		local y=5.5*S(a)+getY(vel*S(a),t)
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