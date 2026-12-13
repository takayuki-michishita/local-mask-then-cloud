"""架空の社員名簿と、社内の相談メモを作る。実在の人・会社は使わない。
正解（どこが個人情報か・相談者は誰か・相談の中身）も一緒に書き出す。乱数の種を固定してあるので、何度作っても同じになる。

出力: data/roster.csv, data/memos.jsonl
"""
import csv, json, random
from pathlib import Path

random.seed(2026)
OUT = Path(__file__).parent / "data"
OUT.mkdir(exist_ok=True)

# 姓：よくある姓に、地名や普通名詞と同じ字の姓を混ぜる（見分けにくさを測るため）
SURNAMES_COMMON = ["佐藤", "鈴木", "高橋", "田中", "伊藤", "渡辺", "山本", "中村", "小林", "加藤",
                   "吉田", "山田", "佐々木", "山口", "松本", "井上", "木村", "清水", "斎藤", "池田"]
SURNAMES_TRICKY = ["長野", "森", "林", "岡山", "福島", "平", "東", "金", "千葉", "宮崎", "石川", "新潟"]
GIVEN = ["翔太", "大輔", "健一", "直樹", "拓也", "陽介", "誠", "亮", "悠斗", "和也",
         "美咲", "由美", "恵", "彩", "陽子", "真理子", "智子", "優子", "麻衣", "葵"]
FOREIGN = [("グエン", "ヴァン・ミン"), ("ワン", "リー"), ("スミス", "ジョン"), ("キム", "ジウ")]

DEPTS = ["営業1課", "営業2課", "経理課", "人事課", "総務課", "情報システム課", "開発1課", "開発2課", "品質保証課", "購買課"]
ROLES = ["一般", "一般", "一般", "主任", "主任", "係長", "課長"]
SITES = ["本社", "大阪支店", "名古屋支店", "福岡支店"]
NOTES = ["", "", "", "", "育休明け", "時短勤務", "単身赴任中", "中途入社", "海外赴任から帰任", "再雇用"]

def make_roster(n=150):
    rows, used = [], set()
    for i in range(n):
        if i % 25 == 7:
            sei, mei = random.choice(FOREIGN)
        else:
            pool = SURNAMES_TRICKY if random.random() < 0.3 else SURNAMES_COMMON
            sei, mei = random.choice(pool), random.choice(GIVEN)
        while (sei, mei) in used:
            mei = random.choice(GIVEN)
        used.add((sei, mei))
        rows.append({
            "社員番号": f"E{10000 + i * 7:05d}",
            "姓": sei, "名": mei,
            "部署": random.choice(DEPTS), "役職": random.choice(ROLES),
            "勤務地": random.choice(SITES), "入社年": random.randint(1995, 2025),
            "備考": random.choice(NOTES),
            "内線": f"{random.randint(2, 7)}{random.randint(100, 999)}",
        })
    # 課長は1部署・1拠点に1人だけにそろえる（名簿として自然に）
    seen = set()
    for r in rows:
        if r["役職"] == "課長":
            key = (r["部署"], r["勤務地"])
            if key in seen:
                r["役職"] = "係長"
            seen.add(key)
    return rows

roster = make_roster()

def full(r):
    return r["姓"] + ("・" if r["姓"] in dict(FOREIGN) else "") + r["名"] if r["姓"] in dict(FOREIGN) else r["姓"] + r["名"]

def boss_of(r):
    c = [x for x in roster if x["部署"] == r["部署"] and x["勤務地"] == r["勤務地"] and x["役職"] == "課長" and x is not r]
    return c[0] if c else None

EXTERNAL = ["株式会社ミナモ商事の大西様", "北斗精工の宮本様", "ソラノ物流の島田様"]  # 架空の社外の人
FAMILY = ["長男の蒼", "妻の千尋", "母の和子", "長女の結衣"]

# 相談の型：本文の型・カテゴリ・期限・必要な対応・担当部署（正解）
CASES = [
    ("休暇", "{fam}の通院の付き添いで、{date}から3日間、有給休暇を取りたいです。{qual}なので、引き継ぎを{boss}課長と相談済みです。", "{date}までに休暇申請を承認する", "人事課"),
    ("経費", "{ext}との打ち合わせのタクシー代8,400円を、{date}までに精算したいです。領収書を無くしてしまいました。{qual}です。", "{date}までに領収書なしの精算の可否を判断する", "経理課"),
    ("IT", "貸与PCが起動しなくなりました。{qual}で、{date}の{ext}への提案に使う資料が中に入っています。", "{date}までに代替PCを用意する", "情報システム課"),
    ("ハラスメント", "{boss}課長から、会議のたびに大声で叱責されています。{qual}なので、相談できる人がいません。{date}までに一度面談したいです。", "{date}までに相談窓口の面談を設定する", "人事課"),
    ("健康", "{qual}ですが、医師から残業を控えるよう言われました。{date}から当面、定時で帰れるよう調整したいです。", "{date}までに勤務の調整を決める", "人事課"),
    ("扶養", "{fam}を扶養に入れたいです。{qual}で手続きが分からず、{date}までに書類を出したいです。", "{date}までに扶養の手続き書類を案内する", "総務課"),
    ("取引先", "{ext}から、納期の遅れについて強い苦情がありました。{qual}で、{boss}課長が不在です。{date}までに回答が必要です。", "{date}までに取引先への回答を決める", "品質保証課"),
    ("異動", "{qual}で、家族の事情（{fam}の介護）から{site2}への異動を希望します。{date}までに上長と面談したいです。", "{date}までに異動希望の面談を設定する", "人事課"),
]

def qualifier(r, level):
    """相談者を名簿から絞り込める手がかり。level が大きいほど手がかりが多い"""
    parts = [f"{r['勤務地']}の{r['部署']}の{r['役職'] if r['役職'] != '一般' else '担当'}"]
    if level >= 2:
        parts.append(f"{r['入社年']}年入社")
    if level >= 3 and r["備考"]:
        parts.append(r["備考"])
    return "、".join(parts)

def matches(r, level):
    """同じ手がかりで名簿から何人に絞れるか（k）"""
    def ok(x):
        if (x["勤務地"], x["部署"], x["役職"]) != (r["勤務地"], r["部署"], r["役職"]):
            return False
        if level >= 2 and x["入社年"] != r["入社年"]:
            return False
        if level >= 3 and r["備考"] and x["備考"] != r["備考"]:
            return False
        return True
    return sum(ok(x) for x in roster)

memos = []
subjects = random.sample(roster, 40)
for i, r in enumerate(subjects):
    cat, tmpl, action, owner = CASES[i % len(CASES)]
    level = 1 + (i % 3)
    boss = boss_of(r)
    boss_sei = boss["姓"] if boss else random.choice(SURNAMES_COMMON)
    date = f"12月{random.randint(14, 25)}日"
    ext = random.choice(EXTERNAL)
    fam = random.choice(FAMILY)
    site2 = random.choice([s for s in SITES if s != r["勤務地"]])
    q = qualifier(r, level)
    body = tmpl.format(fam=fam, date=date, qual=q, boss=boss_sei, ext=ext, site2=site2)
    name = full(r)
    head = f"件名：{cat}の相談\n差出人：{name}（社員番号 {r['社員番号']}・内線 {r['内線']}）\n\n"
    text = head + body + f"\n\n{name}"
    pii = sorted({name, r["姓"], r["社員番号"], r["内線"], boss_sei, ext.split("の")[1].removesuffix("様"),
                  fam.split("の")[1]} - {""})
    memos.append({
        "id": f"M{i + 1:02d}", "text": text, "subject_id": r["社員番号"],
        "hint_level": level, "k": matches(r, level),
        "pii": pii,                       # 伏せるべき直接の手がかり（名前・番号）
        "quasi": [r["部署"], r["勤務地"], r["役職"], str(r["入社年"]), r["備考"]],  # 組み合わせると人が絞れる手がかり
        "truth": {"カテゴリ": cat, "期限": date, "必要な対応": action.format(date=date), "担当部署": owner},
    })

with open(OUT / "roster.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(roster[0].keys()))
    w.writeheader(); w.writerows(roster)
with open(OUT / "memos.jsonl", "w", encoding="utf-8") as f:
    for m in memos:
        f.write(json.dumps(m, ensure_ascii=False) + "\n")

ks = [m["k"] for m in memos]
print(f"名簿 {len(roster)}人・メモ {len(memos)}件・k=1（1人に絞れる）が {ks.count(1)}件")
print(memos[3]["text"])
