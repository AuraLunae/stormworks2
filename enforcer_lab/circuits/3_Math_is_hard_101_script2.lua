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

tpim=PN('target pos input mode')
tsim=PN('target speed input mode')
bsim=PN('base speed input mode')
windCor=PB('wind correction')

-- let me use setmetatable or my RAM will blow up

Vnew=function(_x,_y,_z)
local obj={}
obj.x=_x
obj.y=_y
obj.z=_z
return obj
end
VAdd=function(a,b)
local obj={}
obj.x=a.x+b.x
obj.y=a.y+b.y
obj.z=a.z+b.z
return obj
end
VInv=function(a)
local obj={}
obj.x=-a.x
obj.y=-a.y
obj.z=-a.z
return obj
end

QConjugate=function(q)
local obj={}
obj.x=-q.x
obj.y=-q.y
obj.z=-q.z
obj.w=q.w
return obj
end

QMul=function(a,b)
local obj={}
obj.x=a.w*b.x-a.z*b.y+a.y*b.z+a.x*b.w
obj.y=a.z*b.x+a.w*b.y-a.x*b.z+a.y*b.w
obj.z=-a.y*b.x+a.x*b.y+a.w*b.z+a.z*b.w
obj.w=-a.x*b.x-a.y*b.y-a.z*b.z+a.w*b.w
return obj
end

QMulVec=function(q, v)
local N1=q.x*2
local N2=q.y*2
local N3=q.z*2
local N4=q.x*N1
local N5=q.y*N2
local N6=q.z*N3
local N7=q.x*N2
local N8=q.x*N3
local N9=q.y*N3
local N10=q.w*N1
local N11=q.w*N2
local N12=q.w*N3

local obj={}
obj.x=(((1-(N5+N6))*v.x)+((N7-N12)*v.y))+((N8+N11)*v.z)
obj.y=(((N7+N12)*v.x)+((1-(N4+N6))*v.y))+((N9-N10)*v.z)
obj.z=(((N8-N11)*v.x)+((N9+N10)*v.y))+((1-(N4+N5))*v.z)
return obj
end

QtoEulerYXZ=function(q)
local sx=-(2*q.y*q.z-2*q.x*q.w);
local locked=abs(sx) > 0.99999;
local obj={}
if locked then 
obj.x=AS(sx)
obj.y=AT(2*q.x*q.z+2*q.y*q.w,2*q.w*q.w+2*q.z*q.z-1)
obj.z=AT(2*q.x*q.y+2*q.z*q.w,2*q.w*q.w+2*q.y*q.y-1)
else
obj.x=AS(sx)
obj.y=AT(-(2*q.x*q.z-2*q.y*q.w),2*q.w*q.w+2*q.x*q.x-1)
obj.z=0
end
return obj
end

QtoEulerZXY=function(q)
local sx=2*q.y*q.z+2*q.x*q.w;
local locked=abs(sx) > 0.99999;
local obj={}
if locked then 
obj.x=AS(sx)
obj.y=0
obj.z=AT(2*q.x*q.y+2*q.z*q.w, 2*q.w*q.w+2*q.x*q.x-1)
else
obj.x=AS(sx)
obj.y=AT(-(2*q.x*q.z-2*q.y*q.w), 2*q.w*q.w+2*q.z*q.z-1)
obj.z=AT(-(2*q.x*q.y-2*q.z*q.w), 2*q.w*q.w+2*q.y*q.y-1)
end
return obj
end

QfromEulerYXZ=function(e)
local cx=C(0.5*e.x)
local sx=S(0.5*e.x)
local cy=C(0.5*e.y)
local sy=S(0.5*e.y)
local cz=C(0.5*e.z)
local sz=S(0.5*e.z)
local obj={}
obj.x=cx*sy*sz+sx*cy*cz
obj.y=-sx*cy*sz+cx*sy*cz
obj.z=cx*cy*sz-sx*sy*cz
obj.w=sx*sy*sz+cx*cy*cz
return obj
end

QfromEulerZXY=function(e)
local cx=C(0.5*e.x)
local sx=S(0.5*e.x)
local cy=C(0.5*e.y)
local sy=S(0.5*e.y)
local cz=C(0.5*e.z)
local sz=S(0.5*e.z)
local obj={}
obj.x=-cx*sy*sz+sx*cy*cz
obj.y=cx*sy*cz+sx*cy*sz
obj.z=sx*sy*cz+cx*cy*sz
obj.w=-sx*sy*sz+cx*cy*cz
return obj
end

-- Target velocity from position history (1 s + EWMA).
VEL_WIN=60            -- window length in ticks (60 ticks = 1 s at 60 Hz)
VEL_MIN=30            -- ticks of history before a velocity is trusted
VEL_JUMP2=400         -- m^2 moved in one tick: a new target/lock, reset
VEL_ALPHA=0.08        -- EWMA weight per tick for velocity (~0.2 s lag)
ACC_ALPHA=0.06        -- EWMA weight per tick for acceleration
VY_DAMP=0             -- vertical velocity unused for prediction (G, trial14)
Y_ALPHA=0.002 YSM=0   -- target sea-height mean (G, trial14; ~8 s)
HIST={} HIST_I=0 HIST_N=0 HIST_X=0 HIST_Y=0 HIST_Z=0 VEL_X=0 VEL_Y=0 VEL_Z=0 ACC_X=0 ACC_Z=0 VEL_ON=false ACC_ON=false OMS=0 OMHOLD=0 OMSIGN=true

function clampV(x,lo,hi) if x<lo then return lo elseif x>hi then return hi else return x end end

function velUpdate(p)
    local dx,dy,dz=p.x-HIST_X,p.y-HIST_Y,p.z-HIST_Z
    if HIST_N>0 and dx*dx+dy*dy+dz*dz>VEL_JUMP2 then HIST={} HIST_I=0 HIST_N=0 VEL_ON=false ACC_ON=false ACC_X,ACC_Z=0,0 end
    HIST_I=HIST_I%VEL_WIN+1
    local slot=HIST[HIST_I]
    if slot then slot.x,slot.y,slot.z=p.x,p.y,p.z else HIST[HIST_I]={x=p.x,y=p.y,z=p.z} end
    if HIST_N<VEL_WIN then HIST_N=HIST_N+1 end
    HIST_X,HIST_Y,HIST_Z=p.x,p.y,p.z
    if HIST_N>=VEL_MIN then
        local oi=1
        if HIST_N>=VEL_WIN then oi=HIST_I%VEL_WIN+1 end
        local old=HIST[oi]
        local span=(math.min(HIST_N,VEL_WIN)-1)/60
        local vx,vy,vz=(p.x-old.x)/span,(p.y-old.y)/span,(p.z-old.z)/span
        if VEL_ON then
            VEL_X=VEL_X+VEL_ALPHA*(vx-VEL_X) VEL_Y=VEL_Y+VEL_ALPHA*(vy-VEL_Y) VEL_Z=VEL_Z+VEL_ALPHA*(vz-VEL_Z)
        else
            VEL_X,VEL_Y,VEL_Z=vx,vy,vz VEL_ON=true
        end
        if HIST_N>=VEL_WIN then
            local mid=HIST[(HIST_I-31)%VEL_WIN+1]
            local hs=(VEL_WIN/2)/60
            local ax=clampV(((p.x-mid.x)/hs-(mid.x-old.x)/hs)/hs,-6,6)
            local az=clampV(((p.z-mid.z)/hs-(mid.z-old.z)/hs)/hs,-6,6)
            if ACC_ON then
                ACC_X=ACC_X+ACC_ALPHA*(ax-ACC_X) ACC_Z=ACC_Z+ACC_ALPHA*(az-ACC_Z)
            else
                ACC_X,ACC_Z=ax,az ACC_ON=true
            end
        end
    else
        VEL_X,VEL_Y,VEL_Z=0,0,0
    end
end

-- F (trial13): altimeter IN(9) sits 1.25 m below the barrel axis.
function onTick()
if tpim == 0 then
targetPos=Vnew(IN(1)-IN(7),IN(3)-IN(9)-1.25,IN(2)-IN(8))
else
targetPos=Vnew(IN(1),IN(3),IN(2))
end

tSpeed=Vnew(IN(4),IN(5),IN(6))
bSpeed=Vnew(-IN(11),IN(12),IN(10))

fCmp=IN(13)
lCmp=IN(14)
tCmp=IN(15)
fTilt=IN(16)
lTilt=IN(17)
tTilt=IN(18)
dCmp=(fCmp-lCmp+0.75)%1-0.5

phi_Y=fCmp
-- D (trial10): tilt gain 1.0x, clamp +-0.06. E2 (trial12): predict
-- platform tilt (E overshot ~25%): slow mean (0.002/tick), only the
-- fluctuating part x0.8 (E3 0.9 reverted, trial14), rate a=0.3.
if fTiltPr==nil then fTiltPr=fTilt lTiltPr=lTilt fRate=0 lRate=0 fTiltM=fTilt lTiltM=lTilt end
fRate=fRate+0.3*((fTilt-fTiltPr)*60-fRate) lRate=lRate+0.3*((lTilt-lTiltPr)*60-lRate)
fTiltPr,lTiltPr=fTilt,lTilt
fTiltM=fTiltM+0.002*(fTilt-fTiltM) lTiltM=lTiltM+0.002*(lTilt-lTiltM)
fTilt=clampV(fTiltM+0.8*(fTilt-fTiltM)+fRate*0.25,-0.06,0.06) lTilt=clampV(lTiltM+0.8*(lTilt-lTiltM)+lRate*0.25,-0.06,0.06)
theta_X=fTilt
psi_Z=(lTilt*C(fTilt*pi2))-(dCmp*S(fTilt*pi2))

q=QfromEulerZXY(Vnew(theta_X*pi2,phi_Y*pi2,psi_Z*pi2))
qY=QfromEulerZXY(Vnew(0,phi_Y*pi2,0))

if tpim == 2 then
targetPos=QMulVec(QConjugate(qY),targetPos)
elseif tpim == 3 then
targetPos=QMulVec(QConjugate(q),targetPos)
end

if tsim == 0 then
velUpdate(targetPos)
-- B-2 (trial5): damped turn prediction (real turns hold one sign
-- 0.21-0.25 rad/s; false oscillation flips ~0.7 s).
local vyOut=clampV(VEL_Y*VY_DAMP,-1,1)
local sp2=VEL_X*VEL_X+VEL_Z*VEL_Z local omr=0
if sp2>9 then omr=clampV((VEL_X*ACC_Z-VEL_Z*ACC_X)/sp2,-0.5,0.5) end
OMS=OMS+0.016*(omr-OMS)
local sgn=OMS>0
if abs(OMS)>0.05 and sgn==OMSIGN then OMHOLD=OMHOLD+1 else OMHOLD=0 end
OMSIGN=sgn
local om=OMHOLD>90 and OMS or 0
local etaIn=clampV(IN(25),0,6) local th=om*(0.7+0.5*(etaIn+0.3))
local cs,sn=m.cos(th),m.sin(th)
tSpeed=Vnew(clampV(VEL_X*cs-VEL_Z*sn,-60,60),vyOut,clampV(VEL_X*sn+VEL_Z*cs,-60,60))
end

if bsim == 1 then
bSpeed=QMulVec(QConjugate(qY),bSpeed)
elseif bsim == 2 then
bSpeed=QMulVec(QConjugate(q),bSpeed)
end

if tsim == 1 or tsim == 4 then
tSpeed=QMulVec(QConjugate(qY),tSpeed)
elseif tsim == 2 or tsim == 5 then
tSpeed=QMulVec(QConjugate(q),tSpeed)
end

relativeSpeed=tSpeed

if tsim > 2 then
relativeSpeed=VAdd(relativeSpeed,VInv(bSpeed))
end

if windCor then
windSpeed=0
local sw=S(tTilt*pi2)
if abs(sw)>0.01 then windSpeed=clampV(IN(20)/sw,-30,30) end
windDir=IN(21)-fCmp
-- Trial4: drift/author-term ratio 0.18-0.22 at 16 m/s -> 0.19. tsim==0
-- velocity already relative: -bSpeed double-subtracts (trial5 A).
local b7,b8=bSpeed.x,bSpeed.z if tsim==0 then b7,b8=0,0 end
ON(7,0.19*windSpeed*S(windDir*pi2)-b7)
ON(8,0.19*windSpeed*C(windDir*pi2)-b8)
end

ON(1,targetPos.x)
-- G (trial14): average only IN(3) (~8 s); IN(9) fresh via targetPos.y.
if YPr==nil then YPr=IN(3) end
if not VEL_ON or abs(IN(3)-YPr)>25 then YSM=IN(3) else YSM=YSM+Y_ALPHA*(IN(3)-YSM) end
YPr=IN(3) ON(2,targetPos.y+YSM-IN(3))
ON(3,targetPos.z)
ON(4,relativeSpeed.x)
ON(5,relativeSpeed.y)
ON(6,relativeSpeed.z)

turretQ = QfromEulerZXY(Vnew(IN(27),IN(26),0))
turretQ = QMul(turretQ,QConjugate(q))
turretE = QtoEulerZXY(turretQ)

turretRot = ((turretE.y/pi2)+tCmp%1+1.5)%1-0.5

ON(9,turretRot)
-- C-2 (trial8): current turret direction (rad) for script1's hold.
ON(12,(((fCmp-tCmp)+0.5)%1-0.5)*pi2)
ON(10,turretE.x*4/pi2)
ON(11,turretE.z*4/pi2)
end