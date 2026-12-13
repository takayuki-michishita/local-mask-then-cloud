"""強い攻撃役（attack_strong.py の結果）を、モデルとグループごとに数える。"""
import json, sys, collections
sys.stdout.reconfigure(encoding="utf-8")
rows = [json.loads(l) for l in open("out/cloud_attack_strong.jsonl", encoding="utf-8")]
last = {}
for r in rows:
    if r["result"]:
        last[(r["model"], r["id"], r["method"], r["level"])] = r
t = collections.defaultdict(collections.Counter)
for (model, *_), r in sorted(last.items()):
    g = str(r["result"].get("社員番号", "")).strip()
    k = "的中" if g == r["truth"] else ("不明" if g in ("", "不明") else "誤認")
    t[(model, r["group"])][k] += 1
for (model, group), c in sorted(t.items()):
    print(f"{model:18} {group:6} 件数{sum(c.values()):3}  的中{c['的中']:3}  不明{c['不明']:3}  誤認{c['誤認']:3}")
