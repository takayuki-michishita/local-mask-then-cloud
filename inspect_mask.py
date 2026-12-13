"""伏せた本文の、型の決まった失敗を数え、目で見るための見本を書き出す。
  本人と上司が同じ記号 : 差出人の名前に付けた記号が「…課長」の位置にも使われた
  名字を所属扱い       : 対応表で、人の名字が【部署】【拠点】【役職】などの記号に入った
  日付が消えた / 金額が消えた : 元の本文にある日付・金額が、伏せた本文に無い（L3 の書き直しは除く）
出力: out/inspect.md（数）と out/samples.md（目で見る見本。条件ごとに5件）
"""
import csv, json, random, re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
memos = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "data/memos.jsonl", encoding="utf-8")}
roster = list(csv.DictReader(open(ROOT / "data/roster.csv", encoding="utf-8")))
surnames = {r["姓"] for r in roster}
recs = [json.loads(l) for l in open(ROOT / "out/masked.jsonl", encoding="utf-8")]

cnt = defaultdict(lambda: defaultdict(int))
samples = defaultdict(list)
for d in recs:
    m = memos[d["id"]]
    k = (d["method"], d["level"])
    text, mp = d["masked"], d.get("map") or {}
    cnt[k]["件数"] += 1
    subj = m["text"].split("差出人：")[1].split("（")[0]
    tags = [t for t, v in mp.items() if str(v) == subj]
    if any(re.search(re.escape(t) + r"課長", text) for t in tags):
        cnt[k]["本人と上司が同じ記号"] += 1
    if any(str(v) in surnames and not re.match(r"【(人物|名前|氏名)", t) for t, v in mp.items()):
        cnt[k]["名字を所属扱い"] += 1
    places = ("本社", "大阪", "名古屋", "福岡")
    if any(str(v).startswith(places) and re.match(r"【(人物|名前|氏名)", t) for t, v in mp.items()):
        cnt[k]["地名を人名扱い"] += 1
    if d["level"] < 3 and text.strip():
        date = re.search(r"12月\d+日", m["text"]).group()
        if date not in text:
            cnt[k]["日付が消えた"] += 1
        if "8,400円" in m["text"] and "8,400円" not in text:
            cnt[k]["金額が消えた"] += 1
    samples[k].append(d)

cols = ["件数", "本人と上司が同じ記号", "名字を所属扱い", "地名を人名扱い", "日付が消えた", "金額が消えた"]
lines = ["| 方法 | 強さ | " + " | ".join(cols) + " |", "|" + "---|" * (len(cols) + 2)]
for k in sorted(cnt):
    lines.append(f"| {k[0]} | L{k[1]} | " + " | ".join(str(cnt[k][c]) for c in cols) + " |")
(ROOT / "out/inspect.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))

random.seed(1)
out = []
for k in sorted(samples):
    out.append(f"## {k[0]} L{k[1]}")
    for d in random.sample(samples[k], 5):
        out.append(f"### {d['id']}\n```\n{d['masked']}\n```\n対応表: {json.dumps(d.get('map'), ensure_ascii=False)}\n")
(ROOT / "out/samples.md").write_text("\n".join(out), encoding="utf-8")
