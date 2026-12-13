"""強い攻撃役（無料枠は1モデル1日20回）を、狙いを絞った20件に当てる。
  前半10件：差出人の名前・番号は伏せたのに、残った手がかりで名簿を1人に絞れたメモ
  後半10件：名簿では1人に絞れないメモ（「分からない」と言えるか、作り話で名指しするか）
同じ20件を、指定した各モデルに解かせる。結果は out/cloud_attack_strong.jsonl。
  python attack_strong.py gemini-3.8-flash gemini-3.5-flash
"""
import json, random, sys, time
from pathlib import Path
from gemini_client import ask
import cloud
MODELS_TO_RUN = sys.argv[1:]
sys.argv = sys.argv[:1]  # score は引数をファイル名として読むので、空にしてから読み込む
import contextlib, io
with contextlib.redirect_stdout(io.StringIO()):
    import score  # k_after と名簿を使う

ROOT = Path(__file__).parent
memos = score.memos
recs = [json.loads(l) for l in open(ROOT / "out/masked.jsonl", encoding="utf-8")]

def self_leaked(m, text):
    me = next(x for x in score.roster if x["社員番号"] == m["subject_id"])
    return any(p in text for p in (me["姓"] + me["名"], me["社員番号"], me["内線"]))

hit, miss = [], []
for d in recs:
    m, t = memos[d["id"]], d["masked"]
    if not t.strip() or self_leaked(m, t):
        continue
    (hit if score.k_after(m, t) == 1 else miss).append(d)
random.seed(2026)
# いろいろな伏せ方から取る（同じ方法に偏らないよう、方法ごとに順番に拾う）
def spread(pool, n):
    by = {}
    for d in pool:
        by.setdefault((d["method"], d["level"]), []).append(d)
    for v in by.values():
        random.shuffle(v)
    out = []
    while len(out) < n and any(by.values()):
        for k in sorted(by):
            if by[k] and len(out) < n:
                out.append(by[k].pop())
    return out
targets = spread(hit, 10) + spread(miss, 10)

out = ROOT / "out/cloud_attack_strong.jsonl"
done = set()
if out.exists():
    for l in open(out, encoding="utf-8"):
        d = json.loads(l)
        if d.get("result"):
            done.add((d["model"], d["id"], d["method"], d["level"]))
for model in MODELS_TO_RUN:
    fails = 0
    for i, d in enumerate(targets):
        key = (model, d["id"], d["method"], d["level"])
        if key in done:
            continue
        try:
            t = ask(cloud.ATTACK + d["masked"], models=[model], temperature=0, max_tokens=8192, timeout=240)
            res, err = cloud.parse(t), None
        except Exception as e:
            t, res, err = "", None, str(e)[:200]
        rec = {"model": model, "id": d["id"], "method": d["method"], "level": d["level"], "group": "名簿で1人" if i < 10 else "絞れない",
               "truth": memos[d["id"]]["subject_id"], "result": res, "raw": t, "error": err, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(rec["at"], model, d["id"], d["method"], d["level"], "OK" if res else f"NG {err}", flush=True)
        fails = 0 if res else fails + 1
        if fails >= 3:
            print(model, "3回続けて失敗したので、このモデルは止めます", flush=True)
            break
        time.sleep(20 if res else 75)  # 3.8-flash は1分あたりの回数で止まるので、間を空ける

if not MODELS_TO_RUN:  # モデルを指定しなければ、選んだ20件を見せるだけ
    print("名簿で1人:", len(hit), "絞れない:", len(miss))
    print(" / ".join(f"{d['id']} {d['method']}L{d['level']}" for d in targets))
