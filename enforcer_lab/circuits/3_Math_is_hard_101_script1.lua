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
-- the target will be. The radar/turret loop lags the real target position
-- (measured on the lab bench: roughly 0.2-0.9 s depending on the target),
-- so aiming only at pos+vel*tof still falls astern of a crossing target.
-- 0.4 s is the middle of that range; tune it if your radar lags more/less.
LEAD_MARGIN=0.4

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

		rot = AT(-posX,posZ)/pi2

		elv,t,success=iterateCor(posX,posY,posZ,speedX,speedY,speedZ)
		if success then
			rot = AT(-posX-speedX*(t+LEAD_MARGIN),posZ+speedZ*(t+LEAD_MARGIN))
			offset=elv
			eta=t
		else
			offset=AT(posY,dist2(posX,posZ))
		end
    end

	ON(25,eta)
	ON(26,rot)
	ON(27,offset)
end

function iterateCor(PX,PY,PZ,SX,SY,SZ)
	local dist = dist3(PX,PY,PZ)
	local elv = AT(PY,dist2(PX,PZ))
	local w,h=dist*C(elv),dist*S(elv)

	local a,t=elv,0

	-- if tType then a=pi2/4-elv end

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
		
		dist = dist3(PX+SX*(t+LEAD_MARGIN),PY+SY*(t+LEAD_MARGIN),PZ+SZ*(t+LEAD_MARGIN))
		elv = AT(PY+SY*(t+LEAD_MARGIN),dist2(PX+SX*(t+LEAD_MARGIN),PZ+SZ*(t+LEAD_MARGIN)))
		w,h = dist*C(elv),dist*S(elv)
		a=a+elv-AT(y,w)
	end
	return a,t,false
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