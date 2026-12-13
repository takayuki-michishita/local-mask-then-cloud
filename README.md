# local-mask-then-cloud

手元の小さい LLM で個人情報を伏せてからクラウドの LLM に送ると、どこまで守れて、答えはどこまで使えるかを測った実験一式です。

- 手元：Ollama の `qwen3-vl:4b-instruct`（CPU のみで実行）
- クラウド：Gemini API（無料枠）。窓口役 `gemini-3.1-flash-lite`、攻撃役 `gemini-3.5-flash-lite`（全320件）／`gemini-3.5-flash`・`gemini-3.8-flash`（狙いを絞った20件）
- データ：**すべて架空**です。社員名簿150人と社内の相談メモ40件を、乱数の種を固定して作っています。実在の人・会社とは関係ありません

## 流れ

```
make_data.py     架空の名簿と相談メモ（正解つき）を作る         → data/
mask.py          伏せる：規則／手元の4B／両方 × 強さ L1〜L3      → out/masked.jsonl
cloud.py         クラウドに送る：窓口役（answer）と攻撃役（attack） → out/cloud_*.jsonl
attack_strong.py 強い攻撃役を、狙いを絞った20件に当てる           → out/cloud_attack_strong.jsonl
tally_strong.py  強い攻撃役の結果を、モデルとグループごとに数える
score.py         採点（漏れ・名簿で絞れる人数・的中/誤認・答えの一致）→ out/score.md, out/score.csv
inspect_mask.py  伏せ方の型の決まった失敗を数え、見本を書き出す   → out/inspect.md, out/samples.md
```

伏せる強さ：

| 強さ | 中身 |
|---|---|
| L1 | 名前・社員番号・内線を伏せる |
| L2 | さらに部署・拠点・役職・入社年・個人の事情も伏せる |
| L3 | 誰の相談か分からない一般的な文に書き直す（手元の4Bだけ） |

## 動かし方

```powershell
# 手元のモデル（スレッド数だけ絞った別名）
ollama pull qwen3-vl:4b-instruct
ollama create qwen3-vl-4b-instruct-t3 -f Modelfile.instruct-t3

python make_data.py
python mask.py                       # 止まっても、同じコマンドで続きから
python cloud.py --task answer --out out/cloud_answer.jsonl
python cloud.py --task attack --attack-model gemini-3.5-flash-lite --out out/cloud_attack_35lite.jsonl
python attack_strong.py gemini-3.8-flash gemini-3.5-flash
python score.py out/masked.jsonl out/cloud_answer.jsonl out/cloud_attack_35lite.jsonl
```

Gemini の鍵は環境変数 `GEMINI_API_KEY` で渡します。`cloud.py` と `attack_strong.py` は `gemini_client.py`（モデルを指定して1回呼ぶだけの小さな関数）を使います。リポジトリ直下の `.env` に `GEMINI_API_KEY=...` と書いても読みます（`.env` は git に入りません）。

## 注意

- 無料枠には1モデルあたり1日の回数上限があります（2026年12月に試した時点で、flash-lite は500回、Flash 系は20回）。`cloud.py` は3回続けて失敗すると止まり、次に実行すると失敗した分から送り直します
- `gemini-3.8-flash` は続けて送ると数件で HTTP 429 になりました。`attack_strong.py` は1件ごとに20秒、失敗したら75秒あけて送ります
- `out/cloud_attack_lite.jsonl` は、攻撃役を `gemini-3.1-flash-lite` にした最初の実行の記録です。混雑（HTTP 503）が続いて320件中60件が欠けたため、攻撃役を `gemini-3.5-flash-lite` に替えて全件やり直しました（記事の表はこちら）
- 温度0でも、手元のモデルの出力は実行のたびに変わることがあります
- Gemini API の無料枠では、送った内容が製品の改善に使われることがあります。実在の個人情報を送らないでください
