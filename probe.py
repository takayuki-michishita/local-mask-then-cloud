"""4Bが伏せる指示で暴走する原因を切り分ける。出力の長さに上限を付けて、書き出しを見る。"""
import json, sys, time, urllib.request
sys.path.insert(0, ".")
from mask import PROMPTS, TAIL, MODEL, OLLAMA

text = json.loads(open("data/memos.jsonl", encoding="utf-8").readlines()[3])["text"]
for label, extra in [("json指定あり", {"format": "json"}), ("json指定なし", {})]:
    body = {"model": MODEL, "stream": False, "think": False, **extra,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 500},
            "messages": [{"role": "user", "content": PROMPTS[1] + TAIL + text}]}
    t0 = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request(OLLAMA, json.dumps(body).encode(),
                                                               {"Content-Type": "application/json"}), timeout=600))
    c = r["message"]["content"]
    print(f"== {label}: {time.time()-t0:.0f}s 生成{r.get('eval_count')} 思考{len(r['message'].get('thinking') or '')}字")
    print(repr(c[:400]))
    print("... 末尾:", repr(c[-150:]))
