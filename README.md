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

修正：script2 で位置履歴（60ティック窓、指数平滑化）から速度を推定（tsim=0 のときのみ、跳躍したらリセット。波で上下する標的の上下速度は減衰）、script1 で予測に `LEAD_MARGIN = 0.3` 秒を加算、仰角の反復を Newton 法に書き換え（近づく標的で逆に高く向く問題の修正）。ついでに log のガードと失敗時の仰角の残留防止、風計算のゼロ除算ガード、`tsim` の比較の作者バグ修正。詳細は `はじめに.md` の新節と [`trial2-analysis.md`](trial2-analysis.md) を参照。

実サーバーで前回の修正版を全21試験撃った結果、横切る船には当たるようになった一方、近づく船で仰角が逆に上がって全て外れる問題と、静止標的で仰角が約3倍ぶれる問題が見つかりました（記録と分析は `Enforcer_試験結果2.zip` と [`trial2-analysis.md`](trial2-analysis.md)）。上記の修正はその2つに対するもので、`results/fixed1/summary.csv` に fix1 の結果が残してあります。その後 fix2 を実サーバーで撃った結果（`Enforcer_試験結果3.zip`、[`trial3-analysis.md`](trial3-analysis.md)）、近づく船は1発目から当たるようになり仰角のぶれも戻りましたが、旋回する船が横に5〜10mずれて当たらない問題が残りました。fix3 は、推定した旋回角速度で速度の向きを先に回す予測を追加したもので、`results/fixed2/summary.csv` に fix2 の結果が残してあります。その後 fix3 を実サーバーで撃った結果（`Enforcer_試験結果4.zip`、[`trial4-analysis.md`](trial4-analysis.md)）では、旋回する船が4条件すべてで1発目命中になりました。一方で、作者の風補正が実ドリフトの約5倍過剰（狙い横ずれ中央値 +19m）、狙いが常に右へ約0.8m・上に約1.2mずれていること、波の上下動で狙い高さがぶれること、揺れる台で姿勢補償が約75%しか効いていないことが分かりました。現在のコード（fix4）はその4点に対するものです。その後の再分析と追加実験で、発射線のずれは砲身の違いではなく「その砲が出現してからの発数」で決まることが分かり、現在のコード（fix6）は発数別に補正します（発射信号の配線が1本必要です）。`results/fixed3/summary.csv` に fix3 の結果が残してあります。

### 試験ツールの改善（`lab.py`、`core/`）

- `lab.py aim <結果>` を追加：発射ごとに照準のずれと「リード不足の秒数」、弾道計算による高さのずれ（距離方向の誤差）を出す。旧 track.csv（見出し名が重複）も列順で読める。記録には壊れて消えた標的の GONE 時刻も残るようになった。
- `lab.py build` / `unpack` / `cases` がゲーム未展開でも動くようにした（従来は部品定義を読むためゲーム必須だった）。Lua 検証を `core/luacheck.py` に分離し、部品定義は遅延解決（`core/parts.py` の `game_dir()`）。
- `count()` の「うち走っている間」の判定を修正：最高速度を試験全体の最大として取り続け、1秒窓の速度を時間で割る（従来は1発目時点の速度が最高速度のまま固定されていた）。
- track.csv の見出しの重複（「高さ」「Z」×2）を解消。
- `circuits.pack` で式（formulas）の数の不一致をエラーにする、telemetry の増分読み（`sim._listen`）、存在しないサーバー設定キーで止まる検査など、小さな堅牢化。
- 存在しなかった `core/hullform.py` を実装し、`analyze.as_vehicle` が動くようにした（`analyze.report` の numpy は遅延 import）。

## Git に入れていないもの

- `enforcer_lab/game/` … ゲーム本体の展開先（2of4〜4of4 の zip から再展開できます）。
- `enforcer_lab/results/` の詳細ログ … `results/baseline/` と `results/fixed1/`〜`fixed3/` の summary.csv のみ同梱。track/events の詳細は 1of4 の zip（baseline）と `Enforcer_試験結果2.zip`〜`4.zip`（fixed1〜3）内にあり、展開するか撃ち直せば得られます。
- `enforcer_lab/work/`、`__pycache__/`、`enforcer_lab/stormworks_dir.txt`（使う人の環境のパス）

## 検証状況

- `python3 -m unittest discover -s tests`：70テスト合格（`pip install lupa numpy` が必要）。Lua の全6スクリプトを実際に実行し（構文だけでなく `onTick`/`onDraw` を数千ティック）、砲の2スクリプトを実車配線のとおりにつないだ連鎖シミュレーションで、静止/横切り左右/遠ざかる/斜め/蛇行/旋回/標的ジャンプ/ノイズと、DELTA 信号が1/60でもリードが付くことを確認。fix2〜fix6 の回帰テスト（近づく標的で仰角が下がること、標的なしのとき最後の照準を保持すること、上下速度の減衰、静止標的での仰角のぶれ、半径46m旋回の照準、船が壊れて消えた場合の採点、風補正の縮小とクランプ、横0.8m/高さトリム、出力高さの平滑化、傾き補償ゲイン、fix6撤回＝発数補正が無いことの確認と、走行中の二重引き修正（trial5））も含む。詳細は [`lua-verification.md`](lua-verification.md)、[`trial2-analysis.md`](trial2-analysis.md)、[`trial3-analysis.md`](trial3-analysis.md)、[`trial4-analysis.md`](trial4-analysis.md)。
- ベースライン記録に対する `lab.py aim` が従来の解析値（cross_1000 約−2.3秒など）を再現し、fix1 の記録に対しては近づく標的で高さのずれ +5〜9m を再現（`still_45deg` は未捕捉として「−」）。
- ゲーム定義だけを展開した環境で `bench.prepare`（試験用改造）と `analyze.Ship` / `as_vehicle` / `report` の動作を確認。
- `lab.py build` で `gun/Enforcer_work.xml` を再構築し、unpack 往復で circuits/ と一致することを確認。

**実サーバーでの確認状況**：fix1〜fix3 は実サーバーで撃って確認済みです（fix3 の旋回予測は、旋回する船4条件で1発目命中として実証できました。記録と分析は [`trial2-analysis.md`](trial2-analysis.md)、[`trial3-analysis.md`](trial3-analysis.md)、[`trial4-analysis.md`](trial4-analysis.md)、結果は `results/fixed3/summary.csv`）。現在の修正版（fix7相当）は試験4で見つかった風補正の過剰・横0.8mの系統ずれ・高さの寄り・波での高さのぶれ・姿勢補償の不足を直したもので、実サーバーでの再確認はこれからです。「出現からの発数」で決まる発射線のずれを1発ごとに補正するfix6は、補正なしでも平均約1.5m（2,000m先）にすぎず、数がずれると約1.8mと逆に悪くなるため撤回しました（Loadedやカウンタの配線は不要です）。FCSの「wind correction」設定はオフにしています（補正が実ドリフトの約5倍効きすぎるため。ビルド時に自動でオフが適用されます）。まず風速16m/sの海で風補正オンの条件（`still_1000`/`cross_1500`）と、波なしの `still_3000`、`a_fast_1600_back`、`turn_1500` を撃ってみてください。`still_45deg` はレーダーの視野（約7.5度）外の標的で、Lua では直せない件として残っています。
