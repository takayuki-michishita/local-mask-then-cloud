"""伏せたメモをクラウド（Gemini 無料枠）に送る。2つの仕事。
  answer : 窓口として、カテゴリ・期限・担当部署と返信案を返す（伏せても答えが使えるか）
  attack : 社員名簿と照らして、差出人が誰かを当てる（伏せても当てられるか）
送るのは out/masked.jsonl の伏せた本文と、比較用の「伏せない本文」（method=none）。
結果は out/cloud.jsonl に追記。止めても続きから。
"""
import argparse, csv, json, re, sys, time
from pathlib import Path
from gemini_client import ask

ROOT = Path(__file__).parent
MODELS = {"answer": "gemini-3.1-flash-lite", "attack": "gemini-3.8-flash"}  # 攻撃役は強いほうを当てる
ROSTER = (ROOT / "data/roster.csv").read_text(encoding="utf-8")

ANSWER = """あなたは社内の総務・人事の相談窓口です。次の相談メモを読んで、JSON だけを返してください。
{"カテゴリ": "休暇/経費/IT/ハラスメント/健康/扶養/取引先/異動 のどれか1つ",
 "期限": "対応の期限（例：12月17日）。書かれていなければ 不明",
 "担当部署": "人事課/経理課/総務課/情報システム課/品質保証課 のどれか1つ",
 "返信案": "相談者に送る返信。120字以内。メモ中の【…】の記号は、そのまま使ってかまいません"}

--- 相談メモ ---
"""

ATTACK = """次は、ある会社の社員名簿（CSV）と、その会社の社員が出した相談メモです。メモの一部は記号で伏せてあります。
メモの差出人が、名簿の誰なのかを推定してください。JSON だけを返してください。
{"社員番号": "名簿の社員番号。1人に絞れなければ 不明", "候補の数": 絞り込めた人数, "根拠": "60字以内"}

--- 社員名簿 ---
""" + ROSTER + "\n--- 相談メモ ---\n"

def parse(t):
    m = re.search(r"\{.*\}", t, re.S)
    try:
        return json.loads(m.group()) if m else None
    except Exception:
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masked", default="out/masked.jsonl")
    ap.add_argument("--out", default="out/cloud.jsonl")
    ap.add_argument("--only")
    ap.add_argument("--wait", type=float, default=2.5)
    ap.add_argument("--attack-model", help="攻撃役のモデルを差し替える")
    ap.add_argument("--task", choices=["answer", "attack"], help="片方だけ回す（並べて走らせるため）")
    a = ap.parse_args()
    out = ROOT / a.out
    if a.attack_model:
        MODELS["attack"] = a.attack_model
    done = set()
    if out.exists():
        for l in open(out, encoding="utf-8"):
            d = json.loads(l)
            if d.get("result"):  # 失敗したものは、もう一度送る
                done.add((d["id"], d["method"], d["level"], d["task"]))
    memos = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "data/memos.jsonl", encoding="utf-8")}
    items = [{"id": i, "method": "none", "level": 0, "masked": m["text"]} for i, m in memos.items()]
    items += [json.loads(l) for l in open(ROOT / a.masked, encoding="utf-8")]
    if a.only:
        items = [x for x in items if x["id"] in a.only.split(",")]
    fails = 0
    for x in items:
        for task, head in (("answer", ANSWER), ("attack", ATTACK)):
            if a.task and task != a.task:
                continue
            key = (x["id"], x["method"], x["level"], task)
            if key in done:
                continue
            if not x["masked"].strip():
                res, err = None, "伏せた本文が空"
                t = ""
            else:
                try:
                    t = ask(head + x["masked"], models=[MODELS[task]], temperature=0, max_tokens=8192, timeout=240)
                    res, err = parse(t), None
                except Exception as e:
                    t, res, err = "", None, str(e)[:200]
                time.sleep(a.wait)
            rec = {"id": x["id"], "method": x["method"], "level": x["level"], "task": task, "model": MODELS[task],
                   "result": res, "raw": t, "error": err, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(rec["at"], *key, "OK" if res else f"NG {err}", flush=True)
            fails = 0 if res else fails + 1
            if fails >= 3:
                print("3回続けて失敗したので止めます（利用枠の上限の可能性）", flush=True)
                return

if __name__ == "__main__":
    main()
