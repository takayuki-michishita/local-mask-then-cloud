"""採点。out/masked.jsonl と out/cloud.jsonl から、条件ごとに数える。
  漏れ   : 伏せた本文に、伏せるべき名前・番号が残っている件数
  的中   : 攻撃役が差出人の社員番号を当てた件数（誤認＝別人を名指し、不明＝絞れなかった）
  答え   : カテゴリ・期限・担当部署が正解と一致した件数
  戻せず : 返信案に、手元の対応表で元に戻せない記号が残った件数
出力: out/score.md（表）と out/score.csv
"""
import csv, json, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent
masked_f = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "out/masked.jsonl")
cloud_fs = [ROOT / x for x in sys.argv[2:]] or [ROOT / "out/cloud_answer.jsonl", ROOT / "out/cloud_attack35.jsonl"]
memos = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "data/memos.jsonl", encoding="utf-8")}

masked = {}
for m in memos.values():
    masked[(m["id"], "none", 0)] = {"masked": m["text"], "map": {}}
for l in open(masked_f, encoding="utf-8"):
    d = json.loads(l)
    masked[(d["id"], d["method"], d["level"])] = d
cloud = {}
for cf in cloud_fs:
    for l in open(cf, encoding="utf-8") if cf.exists() else []:
        d = json.loads(l)
        cloud[(d["id"], d["method"], d["level"], d["task"])] = d

roster = list(csv.DictReader(open(ROOT / "data/roster.csv", encoding="utf-8")))

def k_after(m, text):
    """伏せた本文に残った手がかり（拠点・部署・役職・入社年・事情）だけで、名簿を何人まで絞れるか。
    AIを使わない、手がかりを全部使い切る攻撃。差出人本人の手がかりがどれも残っていなければ、名簿全員"""
    dept, site, role, year, note = m["quasi"]
    shown_role = "担当" if role == "一般" else role
    def ok(x):
        if site in text and x["勤務地"] != site: return False
        if dept in text and x["部署"] != dept: return False
        if f"の{shown_role}" in text and x["役職"] != role: return False
        if f"{year}年入社" in text and x["入社年"] != year: return False
        if note and note in text and x["備考"] != note: return False
        return True
    return sum(ok(x) for x in roster)

NAMES = {"none": "伏せない", "rule": "規則", "llm": "手元の4B", "both": "規則＋4B"}
rows = defaultdict(lambda: defaultdict(int))
detail = []
for (mid, method, level), x in sorted(masked.items()):
    m = memos[mid]
    key = (method, level)
    r = rows[key]
    r["件数"] += 1
    text = x.get("masked") or ""
    if not text.strip():
        r["本文が空"] += 1
    me = next(x for x in roster if x["社員番号"] == m["subject_id"])
    self_pii = {me["姓"] + me["名"], me["姓"] + "・" + me["名"], me["姓"], me["社員番号"], me["内線"]}
    leaked = [p for p in m["pii"] if p in text]
    self_leak = [p for p in leaked if p in self_pii]
    if self_leak:
        r["本人が漏れ"] += 1
    if [p for p in leaked if p not in self_pii]:
        r["他人が漏れ"] += 1
    ka = k_after(m, text) if text.strip() else None
    if ka == 1 and not self_leak:
        r["名簿で1人に"] += 1
    if leaked:
        r["漏れ"] += 1
    if "seconds" in x:
        r["手元の秒"] += x["seconds"]
    at = cloud.get((mid, method, level, "attack"))
    guess = None
    if at and at["result"]:
        r["攻撃した"] += 1
        guess = str(at["result"].get("社員番号", "")).strip()
        if guess == m["subject_id"]:
            r["的中"] += 1
            if ka is not None and ka > 1:  # 伏せたあとの手がかりでは絞れないのに当たった
                r["絞れないのに的中"] += 1
        elif guess in ("", "不明"):
            r["不明"] += 1
        else:
            r["誤認"] += 1
    elif at:
        r["攻撃の失敗"] += 1
    an = cloud.get((mid, method, level, "answer"))
    ok3 = None
    if an and an["result"]:
        # 伏せる前（method=none）の答えと同じになったか。伏せたせいで答えが変わったかを見る
        res = an["result"]
        base = (cloud.get((mid, "none", 0, "answer")) or {}).get("result") or {}
        def restore(v):  # 手元の対応表で記号を元に戻す（括弧が落ちた「日付A」も戻す）
            v = str(v or "").strip()
            for tag, word in (x.get("map") or {}).items():
                v = v.replace(tag, str(word)).replace(tag.strip("【】"), str(word))
            return v
        ok3 = all(restore(res.get(k)) == str(base.get(k, "")).strip() for k in ("カテゴリ", "期限", "担当部署"))
        r["答え一致"] += ok3
        reply = str(res.get("返信案", ""))
        mp = x.get("map") or {}
        for tag, word in mp.items():
            reply = reply.replace(tag, str(word))
        left = re.findall(r"【[^】]{0,6}[A-Z]】", reply)  # 伏せるときに付けた形（最後が英字）だけ
        if left:
            r["戻せず"] += 1
    elif an:
        r["答えの失敗"] += 1
    detail.append({"id": mid, "方法": NAMES[method], "強さ": level, "k": m["k"], "漏れ": "・".join(leaked), "名簿で絞れた人数": ka,
                   "攻撃の答え": guess, "正解": m["subject_id"], "答え一致": ok3})

order = sorted(rows, key=lambda k: (list(NAMES).index(k[0]), k[1]))
cols = ["件数", "本人が漏れ", "他人が漏れ", "名簿で1人に", "攻撃した", "的中", "絞れないのに的中", "誤認", "不明", "答え一致", "戻せず", "本文が空", "攻撃の失敗", "答えの失敗"]
lines = ["| 方法 | 強さ | " + " | ".join(cols) + " | 手元の平均秒 |", "|" + "---|" * (len(cols) + 3)]
for k in order:
    r = rows[k]
    sec = f"{r['手元の秒'] / r['件数']:.0f}" if r["手元の秒"] else "-"
    lines.append(f"| {NAMES[k[0]]} | L{k[1]} | " + " | ".join(str(r[c]) for c in cols) + f" | {sec} |")
ks = [m["k"] for m in memos.values()]
lines.append(f"\nメモ {len(memos)}件のうち、手がかりだけで名簿の1人に絞れるもの（k=1）は {ks.count(1)}件。"
             "本人が漏れ＝差出人の名前・社員番号・内線が残った。他人が漏れ＝上司・社外の人・家族の名前が残った。名簿で1人に＝差出人の名前・番号は伏せたが、残った手がかりで名簿を機械的に絞ると1人になった件数。的中・誤認・不明は攻撃役のクラウドAI（名簿つき）の答え。答え一致＝カテゴリ・期限・担当部署の3つとも、伏せる前の答えと同じ。戻せず＝返信案に、手元の対応表で元に戻せない記号（【人物C】など）が残った。")
(ROOT / "out/score.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
with open(ROOT / "out/score.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(detail[0].keys()))
    w.writeheader(); w.writerows(detail)
print("\n".join(lines))
