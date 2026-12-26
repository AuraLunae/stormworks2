-- MK41 aim Lua (Stormworks). Overall 8192 bytes max.

-- 弾から見た向きを場所に直す（確かめた式）
-- d = 距離, az = 左右, el = 上下（az, el の単位は回転。1 = 360度）。返す値は 東X, 高さ, 北Y
function toWorld(d,az,el)
  local N,s,c=input.getNumber,math.sin,math.cos
  local a,b,g=N(28),N(29),N(30) local ca,cb,cg,sa,sb,sg=c(a),c(b),c(g),s(a),s(b),s(g)
  local right={cb*cg,cb*sg,-sb}
  local up={-ca*sg+sa*sb*cg,ca*cg+sa*sb*sg,sa*cb}
  local nose={sa*sg+ca*sb*cg,-sa*cg+ca*sb*sg,ca*cb}
  az,el=az*2*math.pi,el*2*math.pi local p,q,r=d*c(el)*s(az),d*s(el),d*c(el)*c(az)
  return N(25)+p*right[1]+q*up[1]+r*nose[1], N(26)+p*right[2]+q*up[2]+r*nose[2], N(27)+p*right[3]+q*up[3]+r*nose[3]
end

-- 標的 i の 距離,左右,上下。なければ nil
function target(i)
  if not input.getBool(i) then return nil end
  local N=input.getNumber if i<7 then return N(4*i-3),N(4*i-2),N(4*i-1) elseif i==7 then return N(4),N(8),N(12) end return N(16),N(20),N(24)
end


-- prediction
local MP={buf={},fit=nil,lk=false,fly=false,lm=-9,hgt=nil,foff=0,omS=0}
local MPT=0
local function mpReset() MP.buf={} MP.fit=nil MP.lk=false MP.lm=-9 MP.hgt=nil MP.foff=0 MP.omS=0 end
local function mpProp(px,py,vx,vy,om,H)
  if math.abs(om*H)<1e-9 then return px+vx*H,py+vy*H end
  local sn=math.sin(om*H)/om local cn=(1-math.cos(om*H))/om
  return px+sn*vx-cn*vy,py+cn*vx+sn*vy
end
local function mpCorr(vx,vy,tc,tlast,om,span)
  local sp=math.sqrt(vx*vx+vy*vy)
  if sp>2 and math.abs(om)>1e-6 then
    local th=math.atan(vy,vx)+om*(tlast-tc) local phi=math.abs(om)*span*0.5
    if phi>0.05 then local sn=math.sin(phi) local f=sn>0.3 and phi/sn or 1.35 sp=sp*math.min(f,1.35) end
    vx,vy=sp*math.cos(th),sp*math.sin(th)
  end
  return vx,vy
end
local function mpWfit(i0,i1,tref) -- 重み付き回帰
  local sw,su,sx,sy,sx2,sux,suy=0,0,0,0,0,0,0
  for i=i0,i1 do local s=MP.buf[i] local u=s[1]-tref local w=s[4]*s[4]*s[4]
    sw=sw+w su=su+w*u sx=sx+w*s[2] sy=sy+w*s[3] sx2=sx2+w*u*u sux=sux+w*u*s[2] suy=suy+w*u*s[3] end
  local den=sw*sx2-su*su if sw<=0 or den<=1e-9 then return nil end
  local vx=(sw*sux-su*sx)/den local vy=(sw*suy-su*sy)/den local ub=su/sw
  return sx/sw-vx*ub,sy/sw-vy*ub,vx,vy,ub+tref
end
local function mpFit()
  local b=MP.buf local n=#b if n<10 then return end
  local tlast=b[n][1]
  local i0=1 while i0<n and b[i0][1]<tlast-2.2 do i0=i0+1 end
  local span=tlast-b[i0][1] if span<0.55 then return end
  local px,py,vx,vy,tc=mpWfit(i0,n,tlast) if not px then return end
  local om=0
  local nw=n-i0+1
  if nw>=24 then
    local third=math.floor(nw/3) local hs={} local tcs={} local okb=true
    for bi=0,2 do
      local a0=i0+bi*third local a1=(bi<2) and (a0+third-1) or n
      local _,_,gvx,gvy,gtc=mpWfit(a0,a1,tlast)
      if not gvx or gvx*gvx+gvy*gvy<9 then okb=false break end
      hs[bi+1]=math.atan(gvy,gvx) tcs[bi+1]=gtc
    end
    if okb then
      local hu={hs[1]} for k=2,3 do local d=(hs[k]-hu[k-1]+math.pi)%(2*math.pi)-math.pi hu[k]=hu[k-1]+d end
      local mt=(tcs[1]+tcs[2]+tcs[3])/3 local mh=(hu[1]+hu[2]+hu[3])/3
      local den=0 for k=1,3 do den=den+(tcs[k]-mt)^2 end
      if den>0.04 then om=0 for k=1,3 do om=om+(tcs[k]-mt)*(hu[k]-mh) end om=om/den
        if om>0.30 then om=0.30 elseif om<-0.30 then om=-0.30 end om=om*0.4 end
    end
  end
  if om~=0 then vx,vy=mpCorr(vx,vy,tc,tlast,om,span) end
  local sp=math.sqrt(vx*vx+vy*vy)
  if sp<=45 then MP.fit={tlast=tlast,px=px,py=py,vx=vx,vy=vy,om=om} MP.lk=true MP.omS=MP.omS+0.02*(om-MP.omS) end
end
local function mpPred(sx,sy)
  local f=MP.fit
  if f and MPT/60-MP.lm<=2.5 then return mpProp(f.px,f.py,f.vx,f.vy,f.om,MPT/60-f.tlast) end
  if #MP.buf>0 and MPT/60-MP.lm<=2.5 then local s=MP.buf[#MP.buf] return s[2],s[3] end
  return sx,sy
end
local function mpMeas(sx,sy) -- cluster
  local pts={}
  for i=1,8 do local d,az,el=target(i)
    if d then local X,H,Y=toWorld(d,az,el) if H<40 then pts[#pts+1]={X,H,Y} end end end
  if #pts==0 then return nil end
  local px,py=mpPred(sx,sy)
  local bi,bd=1,1e18
  for i=1,#pts do local dx,dy=pts[i][1]-px,pts[i][3]-py local dd=dx*dx+dy*dy if dd<bd then bd,bi=dd,i end end
  local cl={pts[bi]} local used={[bi]=true} local grow=true
  while grow do grow=false
    for i=1,#pts do if not used[i] then
      for j=1,#cl do local dx,dy=pts[i][1]-cl[j][1],pts[i][3]-cl[j][3]
        if dx*dx+dy*dy<8100 then cl[#cl+1]=pts[i] used[i]=true grow=true break end end
    end end
  end
  local cx,cy,mh=0,0,0
  for i=1,#cl do cx=cx+cl[i][1] cy=cy+cl[i][3] mh=mh+cl[i][2] end
  mh=mh/#cl
  cx,cy=cx/#cl,cy/#cl
  local now=MPT/60
  local gate=(MP.fit and now-MP.lm<=2.5) and (160+40*(now-MP.lm)) or 500
  local dx,dy=cx-px,cy-py
  if dx*dx+dy*dy>gate*gate then return nil end
  local fo=nil local f=MP.fit
  if f then local sp=math.sqrt(f.vx*f.vx+f.vy*f.vy)
    if sp>5 and #MP.buf>=60 then local ux,uy=f.vx/sp,f.vy/sp local fr,re=nil,nil
      for i=1,#cl do local q=(cl[i][1]-cx)*ux+(cl[i][3]-cy)*uy if not fr or q>fr then fr=q end if not re or q<re then re=q end end
      fo=fr-0.20*(fr-re) end end
  return cx,cy,#cl,mh,fo
end

local function mpDir(ax,ay,hh) -- 数3,4 direction
  local N=input.getNumber
  local a,b,g=N(28),N(29),N(30) local ca,cb,cg,sa,sb,sg=math.cos(a),math.cos(b),math.cos(g),math.sin(a),math.sin(b),math.sin(g)
  local dx,dz,dy=ax-N(25),hh-N(26),ay-N(27)
  local p=dx*(cb*cg)+dz*(cb*sg)-dy*sb
  local q=dx*(-ca*sg+sa*sb*cg)+dz*(ca*cg+sa*sb*sg)+dy*(sa*cb)
  local r=dx*(sa*sg+ca*sb*cg)+dz*(-sa*cg+ca*sb*sg)+dy*(ca*cb)
  local d=math.sqrt(dx*dx+dz*dz+dy*dy) if d<1e-6 then return 0,0 end
  local z=q/d if z>1 then z=1 elseif z<-1 then z=-1 end
  return math.atan(p,r)/(2*math.pi),math.asin(z)/(2*math.pi)
end

function onTick()
  local shipX,shipY=input.getNumber(31),input.getNumber(32)   -- ship place
  local aimX,aimY,own=shipX,shipY,true

  -- ▼ write here
  MPT=MPT+1
  if input.getBool(9) then
    if not MP.fly then mpReset() MP.fly=true end
    local cx,cy,nn,mh,fo=mpMeas(shipX,shipY)
    if cx then
      MP.buf[#MP.buf+1]={MPT/60,cx,cy,nn} MP.lm=MPT/60
      if mh then if MP.hgt then MP.hgt=MP.hgt+0.08*(mh-MP.hgt) else MP.hgt=mh end end
      if fo then MP.foff=MP.foff+0.08*(fo-MP.foff) else MP.foff=MP.foff*0.99 end
      while #MP.buf>1 and MP.buf[1][1]<MPT/60-6.0 do table.remove(MP.buf,1) end
      mpFit()
    end
    own=((MP.fit~=nil and MP.lk and MPT/60-MP.lm<=2.5) or (MPT/60-MP.lm<=0.5 and #MP.buf>=10))
    local f=MP.fit
    if f and MP.lk and MPT/60-MP.lm<=2.5 then
      local mx,my=input.getNumber(25),input.getNumber(27)
      local dt0=MPT/60-f.tlast
      local T=0 local ix,iy
      for _=1,3 do
        ix,iy=mpProp(f.px,f.py,f.vx,f.vy,f.om,dt0+T)
        local dx,dy=ix-mx,iy-my T=math.sqrt(dx*dx+dy*dy)/420
      end
      local sp2=math.sqrt(f.vx*f.vx+f.vy*f.vy) local gt=(sp2-4)/6 if gt>1 then gt=1 elseif gt<0 then gt=0 end
      local oms=math.abs(MP.omS)*6 if oms>0.8 then oms=0.8 end gt=gt*(1-oms)
      if gt>0 and MP.foff~=0 then
        local th=math.atan(f.vy,f.vx)+f.om*(dt0+T)
        ix=ix+math.cos(th)*MP.foff*gt iy=iy+math.sin(th)*MP.foff*gt
      end
      aimX,aimY=ix,iy
    end
  else
    MP.fly=false own=false
  end
  local hh=MP.hgt and (MP.hgt>20 and MP.hgt or 2) or 12 -- 海面から2m
  local tx,ty=aimX,aimY -- 数3,4 は本当の狙いへ
  -- 背の低い船の終末だけ: 数1,2 の狙いを35m手前へ置くとゲームの降下が早く進む。数4は少し低めに
  if own and MP.hgt and MP.hgt<=8 then local mx,my,mz=input.getNumber(25),input.getNumber(27),input.getNumber(26) local dx,dy=tx-mx,ty-my local R=math.sqrt(dx*dx+dy*dy) local dh=mz-hh
    if R>1 and R<=450 and dh>2 and dh<=13 then local ex=0.06*R if ex>12 then ex=12 end hh=hh-ex aimX,aimY=tx-dx/R*35,ty-dy/R*35 end end
  local az3,el3=mpDir(tx,ty,hh)
  output.setNumber(3,az3) output.setNumber(4,el3)
  -- ▲ end

  output.setNumber(1,aimX) output.setNumber(2,aimY)           -- aim X, Y
  output.setBool(1,own)                                       -- sharp rudder ok
end
