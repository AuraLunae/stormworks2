-- Cannon target （書くファイル その2）   決まりは「最初に読む.md」の ★2
-- いまは「見ている標的を、そのまま通すだけ」です。見分ける処理を書き足してください。

function onTick()
  -- ▼ 受け取る値（変えないでください）
  local seenX      = input.getNumber(1)   -- 砲のレーダーがいま見ている標的 X (m)
  local seenY      = input.getNumber(2)   --                               Y (m)
  local seenHeight = input.getNumber(3)   --                               高さ (m)
  local wantedX    = input.getNumber(4)   -- 頼まれた標的 X （Target standard の出力5）
  local wantedY    = input.getNumber(5)   -- 頼まれた標的 Y （Target standard の出力6）
  local number     = input.getNumber(6)   -- 頼まれた標的の番号。0 = 指定なし

  -- ▼ ここに書く
  -- 上から順に調べる。番号（6）が0の時だけ「指定なし」。
  local fireOk = true
  if number ~= 0 and not (wantedX == 0 and wantedY == 0) then
    local dx, dy = seenX - wantedX, seenY - wantedY
    if math.sqrt(dx * dx + dy * dy) <= 150 then
      fireOk = true
    else
      seenX, seenY, seenHeight = wantedX, wantedY, 0
      fireOk = false
    end
  elseif number ~= 0 then
    fireOk = false
  end

  -- ▼ 出す値（毎ティック必ず出す）
  output.setNumber(1, seenX)        -- 砲が狙う X
  output.setNumber(2, seenY)        -- 砲が狙う Y
  output.setNumber(3, seenHeight)   -- 砲が狙う 高さ
  output.setBool(1, fireOk)         -- 撃ってよいか。false の間は、発射ボタンを押しても撃てない
end
