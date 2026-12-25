M=math
si=M.sin
co=M.cos
atan=M.atan
pi=M.pi
pi2=pi*2
sqrt = M.sqrt


function onTick()
	radarPitch = input.getNumber(1) * pi2
	radarYaw = input.getNumber(2) *-1* pi2
	TargetDistance = input.getNumber(3)
	yaw = input.getNumber(4) *-1* pi2
	tiltForward = input.getNumber(5) *-1* pi2
	tiltLeft = input.getNumber(6) *-1* pi2
	tiltUpForward = input.getNumber(7) * pi2
	cX = input.getNumber(8)
	cY = input.getNumber(9)
	cZ = input.getNumber(10)
	
	globalRoll = atan(si(tiltLeft), si(tiltUpForward))
	
	adjustedRadarPitch = (radarYaw * si(globalRoll)) + (radarPitch * co(globalRoll))
	adjustedRadarYaw = (radarYaw * co(globalRoll)) - (radarPitch * si(globalRoll))
	finalRadarPitch = adjustedRadarPitch - tiltForward
	finalRadarYaw = (adjustedRadarYaw + yaw) * 1
	
	tZ = (si(finalRadarPitch) * TargetDistance) + cZ
	distanceXY = co(finalRadarPitch) * TargetDistance
	tX = (si(finalRadarYaw) * distanceXY) + cX
	tY = (co(finalRadarYaw) * distanceXY) + cY
	
	output.setNumber(4, tX)
	output.setNumber(5, tY)
	output.setNumber(6, tZ)
	output.setNumber(7, radarPitch)
	

	
end

function onDraw()
	
end

