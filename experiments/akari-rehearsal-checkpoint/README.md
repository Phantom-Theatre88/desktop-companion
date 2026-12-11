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
