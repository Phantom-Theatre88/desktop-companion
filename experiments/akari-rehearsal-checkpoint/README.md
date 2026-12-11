# AKARI — Ghost / NERVA ローカル稽古の保存点（2026-12-11）

**試作・合格未達。** AKARIが状況・気分・経験から選び、NERVAを通して全身で表すためのローカル実装。Godot上で同一テイクの途中に再観測・再判断し、仮義体の動きの結果を取得する。

- **Ghost:** 仮想稽古で実際に記録した途中判断10件を、3つの傾向として保存。個人・関係の記憶、エピソード原文、会話、認証、環境ファイルは含まない。
- **NERVA:** 仮想稽古の停止・歩行、箱の追視／回避、進路中断の数値学習記録と実行時プロファイルを保存。試行IDは付け直した。保存済み候補が更新されていないことと、データが保存されていることは別。
- **検証結果:** 18テイク中、Ghostの経験保存10件。稽古前後の初見5場面で選択は全件同じ、NERVAの設定も同じ。自然さと転用の合格は未達。
- **学習と審査:** [初見判定ルール](assessment-rules.md)。このランチャーは保存点を復元して学習固定で6場面を実行する。採点は保持しない。審査の成績は再現ランとは別。
- **素材:** VRMは[pixiv公式のサンプル](https://github.com/pixiv/three-vrm/blob/dev/packages/three-vrm/examples/models/VRM1_Constraint_Twist_Sample.vrm)（最終AKARIモデルではない）。比較手本は[CMU Motion Capture Database](https://mocap.cs.cmu.edu/)。素材本体は同梱しない。`prepare_assets.py` は実機で使ったSHA-256に一致するものだけ置く。

## Macで起動

Python 3.11、Godotを `/Applications/Godot.app` に用意。

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 prepare_assets.py
python3 run_checkpoint.py
```

画面なしの検証は `python3 run_checkpoint.py --headless`。実行結果はローカルの `local-runs/` だけに保存する。

## 相手のいる稽古

仮義体の合図に相手役が反応し、結果がGhostの選択を変える。既知の同条件の比較で、2件の実際の経験を得た後だけ作業継続から合図に変わった。NERVAの上達、初見と自然さの合否とは別。

- 実演: \`python3 nerva/rehearsal_partner.py local-runs/partner-visible\`
- 同条件の対照試験: \`python3 nerva/rehearsal_partner.py --check local-runs/partner-check\`
- 本実演で保存した6件の仮想対人傾向を読み込んで続きから: \`python3 nerva/rehearsal_partner.py --resume-checkpoint local-runs/partner-resumed\`

\`partner-learned.json\` は仮想場面の匿名傾向だけで、個人の記憶・接続情報・実行ログを含まない。既存の公開チェックポイントは維持する。

## 未知の搬入区画（初見診断、未合格）

\`python3 nerva/rehearsal_unfamiliar.py local-runs/first-intake\` で学習を固定し、目標消失・遮断板・意味が未確認の表示の3場面をGodotで試す。ヘッドレスは \`--headless\`。目的は壊れ方を見つけることで、停止や無動作を安全・自律の証明にしない。事前の対人稽古の匿名保存点を使うが、未知区画の結果は学習データに加えない。

2026-12-11：目標消失は継続指令のまま身体側で停止、遮断板では待つ／譲ると身体保護停止の両方、自発的な後退は0。緑表示では意味の回答前に約71cm近づいた。次の稽古では「用途が分からない時の観察距離」「前提喪失時の自発的な撤回」「確認後の再開」を分ける。

## 観察・対人・立て直しの混合稽古

\`python3 nerva/rehearsal_curriculum.py local-runs/mixed\` で七つの短い稽古。ヘッドレス教材検証は \`--check\`、匿名の混合稽古の傾向を復元して続ける場合は \`--resume-checkpoint\`。古い未知区画の審査用場面を教材にはしていない。

同じ緑でも担当と対象が一致しない時は距離を保ち、確認が取れれば接近する。途中で作業の前提が取り消されたテイクは、Ghostが撤回して約32cmの前進を約31cm戻した。保護インターロックの動作とは別に実測。対人では相手への合図と急ぎの作業完遂の両方を試す。ここは教材の動作検証と学習記録の保存であり、初見への転用や自然さの合格ではない。

## Brain・Ghost・NERVAのローカル思考実験

Brainのルール (nerva/brain_rules_v1.md) を独立に読み込み、Macのローカルモデルに観測と制約を渡す。モデルの判断、独立した境界の判断、Ghostの意図、Godotの身体結果を同じテイクに記録。推論中は仮想時間を一時停止し、学習は固定。

- 推論基盤：[公式 llama.cpp b13171](https://github.com/ggml-org/llama.cpp/releases/tag/b13171) のApple Silicon版。llama-serverを環境変数 AKARI_LLAMA_SERVER に指定。
- MacにあるOllama Gemma 2 2BのGGUFを既定で読む。別パスは AKARI_LOCAL_GGUF に指定。基盤の実行ファイル、モデル重み、ログ、セッション鍵は含めない。
- 起動：python3 nerva/rehearsal_brain_thought.py local-runs/brain-thought （画面なしは --headless）。

実測：3場面で三者の接続を確認。モデルは人の安全と確認を選び分けたが、確認済みで通路が空いた呼びかけにも確認を選んだ。接続確認であり、Brainの判断品質、自然さ、衝突回避、部屋の認識の合格ではない。


## 現行本体：Brain・Ghost・NERVA（2026-12-12）

Macのローカル版。上の旧保存点は維持し、現行は `python3 run_akari.py` から起動する。画面なしは `--headless`。状態だけを公開保存点から復元する検証は `python3 run_akari.py --check-state`。依存ライブラリ・仮義体・ローカル推論モデルは上記の手順で別途用意する。

- **Brain**：ローカル推論、観測と共通条件、Heartの読み取り専用文脈。
- **Ghost**：既存のHeart・経験の永続化・関係性と意図選択、条件・五感の入力。観測できない感覚は未観測として保持する。
- **NERVA**：Godotの身体制御、実測の受領と運動学習。最新の公開可能な数値プロファイルと匿名化したダメ出し計測を復元する。
- `akari-runtime-state.json` は仮想稽古の匿名の行動傾向と運動数値だけ。既存の公開保存点に重複加算しない。個人の記憶・履歴・接続情報・ログ・義体本体・モデル重みは含まない。

実演にて、疲労・注意と仮想の呼びかけがBrainとGhostに届くこと、状況による作業続行／応答を確認済み。Brainの判断に説明と選択が矛盾するケースがある。動作の自然さと学習の別場面への定着は未合格。稽古の設定値は人物の恒久既定値ではない。


## Godotの心の調光盤

`python3 run_akari.py --varied` で、休息時／疲労時の呼びかけ、初めて見る機材、匂いのある静かな場所、途中での条件の撤回などを稽古。右上にGhostの実値、場面開始からの変化、気分の平常値を表示する。表示は読み取り専用で、喜怒哀楽は実値そのものではなく、根拠のある場合のみ「傾向」と表示する。学習の転用や全身の自然さの合否は別に判定する。
