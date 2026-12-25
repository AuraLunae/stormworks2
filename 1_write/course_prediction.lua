-- Course prediction （書くファイル。これ1つだけ）   決まりは「最初に読む.md」
-- 標的が「ミサイルが着く時」にいる場所を計算して出す。
-- いまは「そのまま通すだけ」です。

function onTick()
  -- ▼ 受け取る値（変えないでください）
  local gX = input.getNumber(1)       -- Guillotine の標的 X（東, m）   0,0 = 標的なし、または見失った
  local gY = input.getNumber(2)       --                    Y（北, m）
  local mX = input.getNumber(3)       -- MK41 の標的 X
  local mY = input.getNumber(4)       --             Y
  local gNumber = input.getNumber(5)  -- Guillotine の標的番号  0 = なし、999 = 見失った
  local mNumber = input.getNumber(6)  -- MK41 の標的番号
  local ownX = input.getNumber(7)     -- 自分の船の X
  local ownY = input.getNumber(8)     --             Y
  local on   = input.getBool(1)       -- 「Course prediction」ボタン。false の時は、そのまま通す
  local gNew = input.getBool(2)       -- Guillotine に新しい標的が渡された瞬間だけ true
  local mNew = input.getBool(3)       -- MK41 に新しい標的が渡された瞬間だけ true

  -- ▼ ここに書く
  -- 3モデルを誤差で重み付けして着弾位置を出す
  CP_TICK=(CP_TICK or 0)+1
  local function cpWrap(a) return (a+math.pi)%(2*math.pi)-math.pi end
  local function cpClv(vx,vy) local s=math.sqrt(vx*vx+vy*vy) if s>18 and s>0 then vx,vy=vx*18/s,vy*18/s end return vx,vy end
  local function cpFlight(isG,d) if isG then return 1.5+0.0025*d else return 2.9+0.0024*d end end
  local function cpLinfit(buf,i0,i1,tref)
    local sw,su,sx,sy,sx2,sux,suy=0,0,0,0,0,0,0
    for i=i0,i1 do local u=buf[i][1]-tref local w=math.exp(u/7) local X,Y=buf[i][2],buf[i][3]
      sw=sw+w su=su+w*u sx=sx+w*X sy=sy+w*Y sx2=sx2+w*u*u sux=sux+w*u*X suy=suy+w*u*Y end
    if i1-i0+1<2 then return nil end
    local den=sw*sx2-su*su if den<=1e-9 or sw<=0 then return nil end
    local vx=(sw*sux-su*sx)/den local vy=(sw*suy-su*sy)/den local ub=su/sw
    return sx/sw-vx*ub,sy/sw-vy*ub,vx,vy,ub+tref
  end
  local function cpCorr(vx,vy,tc,tlast,om,span) -- 終端まで回転+弦補正
    local sp=math.sqrt(vx*vx+vy*vy)
    if sp>1.5 and math.abs(om)>1e-6 then
      local th=math.atan(vy,vx)+om*(tlast-tc) local phi=math.abs(om)*span*0.5
      if phi>0.05 then local sn=math.sin(phi) local f=sn>0.3 and phi/sn or 1.35 sp=sp*math.min(f,1.35) end
      vx,vy=sp*math.cos(th),sp*math.sin(th)
    end
    return cpClv(vx,vy)
  end
  local function cpOmHalves(buf,i0,i1,tlast)
    local h=math.floor((i1-i0+1)/2) if h<2 then return 0 end
    local _,_,v1x,v1y,tc1=cpLinfit(buf,i0,i0+h-1,tlast)
    local _,_,v2x,v2y,tc2=cpLinfit(buf,i0+h,i1,tlast)
    if not tc1 or not tc2 or tc2-tc1<=0.5 then return 0 end
    if v2x*v2x+v2y*v2y<2.25 then return 0 end
    local om=cpWrap(math.atan(v2y,v2x)-math.atan(v1y,v1x))/(tc2-tc1)
    if om>0.35 then om=0.35 elseif om<-0.35 then om=-0.35 end
    return om
  end
  local function cpProp(px,py,vx,vy,om,H)
    if math.abs(om*H)<1e-9 then return px+vx*H,py+vy*H end
    local sn=math.sin(om*H)/om local cn=(1-math.cos(om*H))/om
    return px+sn*vx-cn*vy,py+cn*vx+sn*vy
  end
  local function cpModels(f,H)
    local bx,by=cpProp(f.pSx,f.pSy,f.vSx,f.vSy,f.omS,H)
    local cx,cy=cpProp(f.pTx,f.pTy,f.vTx,f.vTy,f.omF,H)
    return f.pFx+f.vFx*H,f.pFy+f.vFy*H,bx,by,cx,cy
  end
  local function cpRefit(tr)
    local b=tr.buf local n=#b if n<2 then tr.fit=nil return end
    local tlast=b[n][1]
    local pFx,pFy,vFx,vFy,ftc=cpLinfit(b,1,n,tlast)
    if not pFx then tr.fit=nil return end
    local h=math.floor(n/2) local omS,pSx,pSy,vSx,vSy
    if n>=48 then omS=cpOmHalves(b,n-47,n,tlast) else omS=cpOmHalves(b,1,n,tlast) end
    if n-h>=2 then local qx,qy,vx,vy,tc=cpLinfit(b,h+1,n,tlast)
      if qx then pSx,pSy=qx,qy vSx,vSy=cpCorr(vx,vy,tc,tlast,omS,tlast-b[h+1][1]) end end
    if not pSx then pSx,pSy=pFx,pFy vSx,vSy=cpClv(vFx,vFy) end
    local gsx,gsy,gsvx,gsvy,gstc,spanF
    if n>=14 then gsx,gsy,gsvx,gsvy,gstc=cpLinfit(b,n-13,n,tlast) spanF=tlast-b[n-13][1]
    else gsx,gsy,gsvx,gsvy,gstc=pFx,pFy,vFx,vFy,ftc spanF=0 end
    local omF=0 local pTx,pTy,vTx,vTy
    if n>=36 then
      local _,_,w1x,w1y,t1=cpLinfit(b,n-35,n-24,tlast)
      local _,_,w2x,w2y,t2=cpLinfit(b,n-23,n-12,tlast)
      local _,_,w3x,w3y,t3=cpLinfit(b,n-11,n,tlast)
      if t1 and t2 and t3 and w1x*w1x+w1y*w1y>2.25 and w2x*w2x+w2y*w2y>2.25 and w3x*w3x+w3y*w3y>2.25 then
        local a1=math.atan(w1y,w1x) local a2=a1+cpWrap(math.atan(w2y,w2x)-a1) local a3=a2+cpWrap(math.atan(w3y,w3x)-a2)
        local mt=(t1+t2+t3)/3 local mh=(a1+a2+a3)/3
        local den=(t1-mt)*(t1-mt)+(t2-mt)*(t2-mt)+(t3-mt)*(t3-mt)
        if den>0.25 then omF=((t1-mt)*(a1-mh)+(t2-mt)*(a2-mh)+(t3-mt)*(a3-mh))/den
          if omF>0.35 then omF=0.35 elseif omF<-0.35 then omF=-0.35 end end
      end
    end
    if gsx then pTx,pTy=gsx,gsy vTx,vTy=cpCorr(gsvx,gsvy,gstc,tlast,omF,spanF)
    else pTx,pTy=pFx,pFy vTx,vTy=cpClv(vFx,vFy) end
    local cvx,cvy=cpClv(vFx,vFy)
    tr.fit={tlast=tlast,n=n,span=tlast-b[1][1],pFx=pFx,pFy=pFy,vFx=cvx,vFy=cvy,
      pSx=pSx,pSy=pSy,vSx=vSx,vSy=vSy,omS=omS,pTx=pTx,pTy=pTy,vTx=vTx,vTy=vTy,omF=omF}
  end
  local function cpScore(tr,x,y,tk)
    local snap
    for i=#tr.sn,1,-1 do if tr.sn[i].tlast<=tk/60-6 then snap=tr.sn[i] break end end
    if not snap then return end
    local H=tk/60-snap.tlast if H<=0 then return end
    local ax,ay,bx,by,cx,cy=cpModels(snap,H)
    tr.E1=0.9*tr.E1+0.1*((ax-x)*(ax-x)+(ay-y)*(ay-y))
    tr.E2=0.9*tr.E2+0.1*((bx-x)*(bx-x)+(by-y)*(by-y))
    tr.E3=0.9*tr.E3+0.1*((cx-x)*(cx-x)+(cy-y)*(cy-y))
  end
  local function cpFeed(tr,x,y,tk)
    cpScore(tr,x,y,tk)
    tr.buf[#tr.buf+1]={tk/60,x,y}
    if #tr.buf>72 then table.remove(tr.buf,1) end
    tr.lf=tk cpRefit(tr)
    if tr.fit then
      tr.sn[#tr.sn+1]=tr.fit
      local lim=tk/60-9
      while #tr.sn>1 and tr.sn[1].tlast<lim do table.remove(tr.sn,1) end
    end
  end
  local function cpReset(tr)
    tr.buf={} tr.lf=nil tr.rx=nil tr.ry=nil tr.pdx=nil tr.pdy=nil tr.pdn=0
    tr.pl={} tr.E1,tr.E2,tr.E3=400,400,400 tr.sn={} tr.fit=nil
  end
  local function cpSample(tr,x,y)
    if x==0 and y==0 then return end
    if tr.rx==x and tr.ry==y then return end
    tr.rx,tr.ry=x,y local tk=CP_TICK
    if tr.lf and tk-tr.lf<15 then return end
    if tr.fit then
      local H=tk/60-tr.fit.tlast local dx,dy=x-(tr.fit.pFx+tr.fit.vFx*H),y-(tr.fit.pFy+tr.fit.vFy*H)
      if dx*dx+dy*dy>2500 then -- 50m超は保留
        if tr.pdn>0 and (x-tr.pdx)*(x-tr.pdx)+(y-tr.pdy)*(y-tr.pdy)<=625 then
          tr.pdx,tr.pdy=x,y tr.pdn=tr.pdn+1 tr.pl[#tr.pl+1]={tk/60,x,y}
        else tr.pdx,tr.pdy=x,y tr.pdn=1 tr.pl={{tk/60,x,y}} end
        if tr.pdn>=3 then local pl=tr.pl cpReset(tr) tr.rx,tr.ry=x,y
          for i=1,#pl do cpFeed(tr,pl[i][2],pl[i][3],math.floor(pl[i][1]*60+0.5)) end end
        return
      end
    end
    tr.pdn=0 tr.pl={} cpFeed(tr,x,y,tk)
  end
  local function cpOutput(tr,x,y,ox,oy)
    if x==0 and y==0 then return 0,0 end
    local f=tr.fit if not f or f.n<10 or f.span<2.5 then return x,y end
    local w1,w2,w3=1/(tr.E1+150),1/(tr.E2+150),1/(tr.E3+150)
    local ws=w1+w2+w3 w1,w2,w3=w1/ws,w2/ws,w3/ws
    local dt0=CP_TICK/60-f.tlast
    local ax,ay,bx,by,cx,cy=cpModels(f,dt0)
    local gx,gy=w1*ax+w2*bx+w3*cx,w1*ay+w2*by+w3*cy
    local function fl(px,py) local d=math.sqrt((px-ox)*(px-ox)+(py-oy)*(py-oy)) if d>9000 then d=9000 end return cpFlight(tr.isG,d) end
    local T=fl(gx,gy) local ix,iy,iax,iay,ibx,iby,icx,icy
    for _=1,2 do
      iax,iay,ibx,iby,icx,icy=cpModels(f,dt0+1.5+T)
      ix,iy=w1*iax+w2*ibx+w3*icx,w1*iay+w2*iby+w3*icy T=fl(ix,iy)
    end
    iax,iay,ibx,iby,icx,icy=cpModels(f,dt0+1.5+T)
    ix,iy=w1*iax+w2*ibx+w3*icx,w1*iay+w2*iby+w3*icy
    local dis=math.sqrt(w1*((iax-ix)^2+(iay-iy)^2)+w2*((ibx-ix)^2+(iby-iy)^2)+w3*((icx-ix)^2+(icy-iy)^2))
    local sh=1/(1+dis/150)
    return gx+sh*(ix-gx),gy+sh*(iy-gy)
  end
  if not CP_G then CP_G={isG=true} CP_M={isG=false} cpReset(CP_G) cpReset(CP_M) end
  if gNew then cpReset(CP_G) end
  if mNew then cpReset(CP_M) end
  cpSample(CP_G,gX,gY) cpSample(CP_M,mX,mY)
  if on then gX,gY=cpOutput(CP_G,gX,gY,ownX,ownY) mX,mY=cpOutput(CP_M,mX,mY,ownX,ownY) end

  -- ▼ 出す値（毎ティック、4つとも必ず出す）
  output.setNumber(1, gX)   -- Guillotine を飛ばす場所 X
  output.setNumber(2, gY)   --                         Y
  output.setNumber(3, mX)   -- MK41 を飛ばす場所 X
  output.setNumber(4, mY)   --                   Y
end
