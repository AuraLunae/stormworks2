-- Target standard （書くファイル その1）   決まりは「最初に読む.md」の ★1
-- いまは「座標をそのまま通すだけ」です。番号の処理を書き足してください。

function onTick()
  -- ▼ 受け取る値（変えないでください）
  -- 標的一覧: 1ティックに6組。k = 1〜6 の組は、チャンネル 4*k-3 〜 4*k
  --   x      = input.getNumber(4*k-3)          東 (m)
  --   y      = input.getNumber(4*k-2)          北 (m)
  --   height = input.getNumber(4*k-1)          高さ (m)
  --   number = input.getNumber(4*k) % 1000     標的の番号。0 ならその組は空
  local cannonNumber     = input.getNumber(25)   -- 砲の標的番号           0 = 指定なし
  local guillotineX      = input.getNumber(27)   -- Guillotine の座標      番号を打った時は 0
  local guillotineY      = input.getNumber(28)
  local mk41X            = input.getNumber(29)   -- MK41 の座標            番号を打った時は 0
  local mk41Y            = input.getNumber(30)
  local guillotineNumber = input.getNumber(31)   -- Guillotine の標的番号  0 = 番号ではなく座標
  local mk41Number       = input.getNumber(32)   -- MK41 の標的番号        0 = 番号ではなく座標
  local guillotineEnter  = input.getBool(19)     -- 決定ボタン。押している間だけ true
  local mk41Enter        = input.getBool(20)
  local cannonEnter      = input.getBool(21)

  -- ▼ ここに書く
  -- 番号は決定の時だけ見る。その後は位置で追う（番号は付け替わる）。
  -- 準備: 番号ごとに最後に見た X,Y を覚える（60ティック以内だけ使う）。
  _tsTick = (_tsTick or 0) + 1
  _tsCache = _tsCache or {}
  local groups = {}
  for k = 1, 6 do
    local gx = input.getNumber(4 * k - 3)
    local gy = input.getNumber(4 * k - 2)
    local num = input.getNumber(4 * k) % 1000
    groups[k] = { x = gx, y = gy, num = num }
    if num ~= 0 then _tsCache[num] = { x = gx, y = gy, t = _tsTick } end
  end
  local function track(st, num, btn, coordX, coordY, isCannon)
    st = st or { has = false, x = 0, y = 0, age = 0, cap = 0 }
    if btn then st.cap = 10 end
    local capturing = btn or st.cap > 0
    if not btn and st.cap > 0 then st.cap = st.cap - 1 end
    if num == 0 then
      st.has = false
      if isCannon then return 0, 0, st end
      return coordX, coordY, st
    end
    if capturing then
      local found = nil
      for k = 1, 6 do
        if groups[k].num == num then found = groups[k] break end
      end
      if found then
        st.has, st.x, st.y, st.age = true, found.x, found.y, 0
      else
        local c = _tsCache[num]
        if c and _tsTick - c.t <= 60 then
          st.has, st.x, st.y, st.age = true, c.x, c.y, _tsTick - c.t
        else
          st.has = false
        end
      end
    elseif st.has then
      if st.age > 600 then
        st.has = false
      else
        local best, bestD = nil, 150
        for k = 1, 6 do
          local g = groups[k]
          if g.num ~= 0 then
            local dx, dy = g.x - st.x, g.y - st.y
            local d = math.sqrt(dx * dx + dy * dy)
            if d <= 150 and (best == nil or d < bestD) then best, bestD = g, d end
          end
        end
        if best then st.x, st.y, st.age = best.x, best.y, 0 else st.age = st.age + 1 end
      end
    end
    if st.has and st.age <= 180 then return st.x, st.y, st end
    return 0, 0, st
  end
  _tsW = _tsW or {}
  guillotineX, guillotineY, _tsW.g = track(_tsW.g, guillotineNumber, guillotineEnter, guillotineX, guillotineY, false)
  mk41X, mk41Y, _tsW.m = track(_tsW.m, mk41Number, mk41Enter, mk41X, mk41Y, false)
  local cannonX, cannonY, _st = track(_tsW.c, cannonNumber, cannonEnter, 0, 0, true)
  _tsW.c = _st

  -- ▼ 出す値（毎ティック、6つとも必ず出す）
  output.setNumber(1, guillotineX)   -- Guillotine へ X
  output.setNumber(2, guillotineY)   -- Guillotine へ Y
  output.setNumber(3, mk41X)         -- MK41 へ X
  output.setNumber(4, mk41Y)         -- MK41 へ Y
  output.setNumber(5, cannonX)       -- 砲の標的 X （Cannon target へ）
  output.setNumber(6, cannonY)       -- 砲の標的 Y
end
