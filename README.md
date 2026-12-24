# stormworks2 — Enforcer 試験台

これはゲーム『Stormworks: Build and Rescue』**ゲーム内**の車両（Enforcer 砲、Steam ワークショップ 2747543657）と、そのマイクロコントローラ（Lua）を扱うソフトウェアです。実在の兵器や実弾とは無関係で、話はすべてゲームの中のものです。

作者の砲を書き換えてゲームの専用サーバーで撃ち、当たったかを数字で確かめる一式（`enforcer_lab/`）を展開し、横切る標的に当たらない問題を中心に改善しました。元の説明は [`enforcer_lab/はじめに.md`](enforcer_lab/はじめに.md) です。

**自分だけで使ってください。** 作者の作品とゲームのファイルが入っています。人に渡したり、公開したりしないでください（元の説明書の注意書きをそのまま引き継ぎます）。

## 構成

| 場所 | 内容 |
|---|---|
| `enforcer_lab_1of4_program.zip` | プログラム一式（展開すると `enforcer_lab/` になる） |
| `enforcer_lab_2of4_game.zip` 〜 `4of4_game.zip` | ゲーム本体（専用サーバーとデータ、計 約250MB級）。プログラムと同じ場所に展開して使います |
| `enforcer_lab/` | 展開されたプログラム本体（`lab.py`、`core/`、`circuits/`、`gun/`、`cases.csv`、`はじめに.md`） |
| `tests/` | ゲームなしで実行する単体テスト（Lua 連鎖シミュレーション含む） |

zip を**全部、同じ場所**に展開すると `enforcer_lab/` の中に `game/` も揃います（下の「Git に入れていないもの」参照）。

## 使い方（要約）

詳しくは `enforcer_lab/はじめに.md`。

```sh
cd enforcer_lab
./setup_linux.sh                       # Linux/WSL2 の場合（1回だけ）
python3 lab.py cases                   # 試験の一覧
python3 lab.py fire cross_1000 --name fix1   # 組み立てて撃つ（約1分、要 Wine とメモリ約3GB）
python3 lab.py aim fix1                # 照準ずれ（リード不足の秒数）を見る
python3 lab.py compare baseline fix1   # 作者のままの結果と比べる
```

## 今回の改善

### 横切る標的へのリード（`circuits/3_Math_is_hard_101_*.lua`、`gun/Enforcer_work.xml` 再構築済み）

作者のままでは横切る船など移動標的にほぼ当たらず、砲は標的の後ろを向いていました。`lab.py aim baseline` の再現値（cross_1000 でリード不足 約−2.3秒＝飛行時間そのもの）から原因を特定しました。

1. Instrument Panel の DELTA ブロックは「m/ティック」を出すのに、弾道計算は m/s として読んでいた（リードが約1/60）。
2. 速度の成分の入れ替え忘れ（位置は `(IN1, IN3, IN2)`、速度は `(IN4, IN5, IN6)` のまま。前進速度が上下成分に入っていた。上下速度は未接続）。
3. レーダー/砲塔側の遅れ約0.2〜0.9秒が残る。

修正：script2 で位置履歴（30ティック窓）から速度を推定（tsim=0 のときのみ、跳躍したらリセット）、script1 で予測に `LEAD_MARGIN = 0.4` 秒を加算。ついでに log のガードと失敗時の仰角の残留防止、風計算のゼロ除算ガード。詳細は `はじめに.md` の新節を参照。

### 試験ツールの改善（`lab.py`、`core/`）

- `lab.py aim <結果>` を追加：発射ごとに照準のずれと「リード不足の秒数」を出す。旧 track.csv（見出し名が重複）も列順で読める。
- `lab.py build` / `unpack` / `cases` がゲーム未展開でも動くようにした（従来は部品定義を読むためゲーム必須だった）。Lua 検証を `core/luacheck.py` に分離し、部品定義は遅延解決（`core/parts.py` の `game_dir()`）。
- `count()` の「うち走っている間」の判定を修正：最高速度を試験全体の最大として取り続け、1秒窓の速度を時間で割る（従来は1発目時点の速度が最高速度のまま固定されていた）。
- track.csv の見出しの重複（「高さ」「Z」×2）を解消。
- `circuits.pack` で式（formulas）の数の不一致をエラーにする、telemetry の増分読み（`sim._listen`）、存在しないサーバー設定キーで止まる検査など、小さな堅牢化。
- 存在しなかった `core/hullform.py` を実装し、`analyze.as_vehicle` が動くようにした（`analyze.report` の numpy は遅延 import）。

## Git に入れていないもの

- `enforcer_lab/game/` … ゲーム本体の展開先（2of4〜4of4 の zip から再展開できます）。
- `enforcer_lab/results/` の詳細ログ … `results/baseline/summary.csv` のみ同梱。track/events の詳細は 1of4 の zip 内にあり、展開するか撃ち直せば得られます。
- `enforcer_lab/work/`、`__pycache__/`、`enforcer_lab/stormworks_dir.txt`（使う人の環境のパス）

## 検証状況

- `python3 -m unittest discover -s tests`：37テスト合格（`pip install lupa numpy` が必要）。Lua の全6スクリプトを実際に実行し（構文だけでなく `onTick`/`onDraw` を数千ティック）、砲の2スクリプトを実車配線のとおりにつないだ連鎖シミュレーションで、静止/横切り左右/遠ざかる/斜め/蛇行/旋回/標的ジャンプ/ノイズと、DELTA 信号が1/60でもリードが付くことを確認。詳細は [`lua-verification.md`](lua-verification.md)。
- ベースライン記録に対する `lab.py aim` が従来の解析値（cross_1000 約−2.3秒など）を再現。
- ゲーム定義だけを展開した環境で `bench.prepare`（試験用改造）と `analyze.Ship` / `as_vehicle` / `report` の動作を確認。
- `lab.py build` で `gun/Enforcer_work.xml` を再構築し、unpack 往復で circuits/ と一致することを確認。

**未検証**：実サーバー（Wine + server64.exe）での発射確認はしていません。開発環境に Wine 自体が無く（`server64.exe` は Windows 実行ファイル）、メモリ3.8GBではサーバー1台（約3GB）も不足気味だったためです。Lua コード自体の実行確認は上記のとおり実施済みで、残りはゲーム側（レーダー実測値・砲塔物理・当たり判定）です。`はじめに.md` の手順（`fire cross_1000 --name fix1` → `aim fix1` → `compare baseline fix1`）で、自分の Linux / WSL2 環境で確認してください。`still_45deg` がベンチで当たらない件も、砲計算自体は45度に向くことを確認済みですが、原因（レーダーロックか物理干渉か）の特定と修正は残っています。
