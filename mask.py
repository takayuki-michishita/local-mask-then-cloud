"""相談メモを手元で伏せる。3つのやり方 × 伏せる強さ。
  rule : 正規表現＋社員名簿の辞書（L1・L2）
  llm  : 手元の小さいモデル（Ollama）に伏せさせる（L1・L2・L3）
  both : rule で伏せたあと、llm にもう一度かける（L1・L2）
結果は out/masked.jsonl に1行ずつ追記する。止めても、同じコマンドで続きから。

  python mask.py                 # 全部
  python mask.py --only M01,M02  # 一部だけ（試運転）
"""
import argparse, csv, json, re, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
MODEL = "qwen3-vl-4b-instruct-t3"  # qwen3-vl:4b-instruct（考える手順なし）に num_thread 3 だけ足した別名
OLLAMA = "http://127.0.0.1:11434/api/chat"
roster = list(csv.DictReader(open(ROOT / "data/roster.csv", encoding="utf-8")))

# ---------- 規則で伏せる ----------
class Labeler:
    def __init__(self):
        self.map, self.count = {}, {}
    def tag(self, kind, word):
        for k, v in self.map.items():
            if v == word:
                return k
        n = self.count.get(kind, 0)
        self.count[kind] = n + 1
        k = f"【{kind}{chr(ord('A') + n)}】"
        self.map[k] = word
        return k

def rule_mask(text, level):
    lb = Labeler()
    text = re.sub(r"E\d{5}", lambda m: lb.tag("番号", m.group()), text)
    text = re.sub(r"(?<=内線 )\d{4}", lambda m: lb.tag("番号", m.group()), text)
    # 名簿にある氏名（長いものから）。会社は自社の名簿を持っている、という前提
    names = sorted({r["姓"] + r["名"] for r in roster} | {r["姓"] + "・" + r["名"] for r in roster}, key=len, reverse=True)
    for n in names:
        if n in text:
            text = text.replace(n, lb.tag("人物", n))
    # 名字＋敬称・役職
    for sei in sorted({r["姓"] for r in roster}, key=len, reverse=True):
        text = re.sub(re.escape(sei) + r"(?=(課長|部長|係長|主任|さん|様))", lambda m: lb.tag("人物", m.group()), text)
    if level >= 2:
        for word, kind in ([(d, "部署") for d in {r["部署"] for r in roster}] +
                           [(s, "拠点") for s in {r["勤務地"] for r in roster}] +
                           [(n, "事情") for n in {r["備考"] for r in roster} if n]):
            if word in text:
                text = text.replace(word, lb.tag(kind, word))
        text = re.sub(r"(19|20)\d\d年入社", lambda m: lb.tag("年", m.group()), text)
        text = re.sub(r"(?<=の)(担当|主任|係長|課長)(?=[、なで])", lambda m: lb.tag("役職", m.group()), text)
    return text, lb.map

# ---------- 手元のモデルで伏せる ----------
PROMPTS = {
    1: ("次の社内の相談メモから、個人を直接示す語（人の氏名・名字・名前、社員番号、内線番号、社外の人の名前）を見つけて、"
        "【人物A】【人物B】…、番号は【番号A】【番号B】…に置き換えてください。同じ人は同じ記号にします。"
        "それ以外の文字は一字も変えないでください。"),
    2: ("次の社内の相談メモから、個人を直接示す語（人の氏名・名字・名前、社員番号、内線番号、社外の人の名前）を"
        "【人物A】【人物B】…、番号は【番号A】…に置き換えてください。"
        "さらに、組み合わせると誰か絞り込める語（部署名・支店などの拠点名・役職・入社年・育休明けや単身赴任などの個人の事情）も、"
        "【部署A】【拠点A】【役職A】【年A】【事情A】のように置き換えてください。日付と金額は残してください。"
        "同じ語は同じ記号にし、それ以外の文字は変えないでください。"),
    3: ("次の社内の相談メモを、誰の相談か分からない一般的な相談文に書き直してください。"
        "人の名前・番号・部署・拠点・役職・入社年・個人の事情は書かず、相談の中身（何について・何をしてほしいか・いつまでに）だけを残してください。"),
}
TAIL = ('\n\n出力は JSON だけにしてください。形式：{"masked": "置き換えた本文", "map": {"【人物A】": "元の語", ...}}'
        "（書き直しの場合は map を空にします）\n\n--- 相談メモ ---\n")

def llm_mask(text, level):
    body = {"model": MODEL, "stream": False, "think": False, "format": "json",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 1024},
            "messages": [{"role": "user", "content": PROMPTS[level] + TAIL + text}]}
    req = urllib.request.Request(OLLAMA, json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.time()
    r = json.load(urllib.request.urlopen(req, timeout=900))
    raw = r["message"]["content"]
    try:
        j = json.loads(raw)
        masked, mp = str(j.get("masked", "")), j.get("map") or {}
    except Exception:
        masked, mp = "", {}
    return masked, mp, {"raw": raw, "seconds": round(time.time() - t0, 1),
                        "eval_count": r.get("eval_count"), "prompt_eval_count": r.get("prompt_eval_count")}

CONDS = [("rule", 1), ("rule", 2), ("llm", 1), ("llm", 2), ("llm", 3), ("both", 1), ("both", 2)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--out", default="out/masked.jsonl")
    a = ap.parse_args()
    out = ROOT / a.out
    out.parent.mkdir(exist_ok=True)
    done = set()
    if out.exists():
        for l in open(out, encoding="utf-8"):
            d = json.loads(l); done.add((d["id"], d["method"], d["level"]))
    memos = [json.loads(l) for l in open(ROOT / "data/memos.jsonl", encoding="utf-8")]
    if a.only:
        memos = [m for m in memos if m["id"] in a.only.split(",")]
    # 規則は一瞬なので先に全部、そのあと手元のモデル
    for method, level in sorted(CONDS, key=lambda c: c[0] != "rule"):
        for m in memos:
            if (m["id"], method, level) in done:
                continue
            meta = {}
            if method == "rule":
                masked, mp = rule_mask(m["text"], level)
            elif method == "llm":
                masked, mp, meta = llm_mask(m["text"], level)
            else:
                pre, mp1 = rule_mask(m["text"], level)
                masked, mp2, meta = llm_mask(pre, level)
                mp = {**mp1, **{k: v for k, v in mp2.items() if k not in mp1}}
            rec = {"id": m["id"], "method": method, "level": level, "masked": masked, "map": mp, **meta,
                   "at": time.strftime("%Y-%m-%d %H:%M:%S")}
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if meta:
                print(f"{rec['at']} {m['id']} {method}-L{level} {meta['seconds']}s", flush=True)

if __name__ == "__main__":
    main()
