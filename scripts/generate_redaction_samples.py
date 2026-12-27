"""Generate >=200 synthetic redaction samples (data/redaction_samples.jsonl).

Every sample: {"id", "text", "expected": [{"type", "value"}]} where `value`
is the EXACT substring the SDK must redact. All values are SYNTHETIC:
names are drawn from a fake-name pool, phones are 13x/15x/18x numbers
generated from a fixed seed, ID numbers carry valid GB 11643 checksums
computed here, bank cards are Luhn-valid numbers computed here. Nothing
here is a real person's data.

Usage: python scripts/generate_redaction_samples.py [--out FILE] [--seed 42]
Writes JSONL (one sample per line) and prints per-type counts.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "redaction_samples.jsonl"

SURNAMES = ["王", "李", "张", "刘", "陈", "杨", "黄", "周", "吴", "徐", "孙",
            "胡", "朱", "高", "林", "何", "郭", "马", "罗", "梁", "宋", "郑",
            "谢", "韩", "唐", "冯", "于", "董", "程", "曹", "袁", "邓", "许",
            "傅", "沈", "曾", "彭", "吕", "苏", "卢", "蒋", "蔡", "贾", "丁",
            "魏", "薛", "叶", "阎", "余", "潘", "杜", "戴", "夏", "钟", "汪",
            "田", "任", "姜", "范", "方", "石", "姚", "谭", "廖", "邹", "熊",
            "金", "陆", "郝", "孔", "白", "崔", "康", "毛", "邱", "秦", "江",
            "史", "顾", "侯", "邵", "孟", "龙", "万", "段", "雷", "钱", "汤",
            "尹", "黎", "易", "常", "莫", "贺", "赖", "龚", "欧阳", "司马",
            "诸葛", "上官"]
GIVEN = ["伟", "芳", "娜", "敏", "静", "磊", "洋", "艳", "勇", "杰", "涛",
         "明", "超", "强", "军", "丽", "平", "刚", "辉", "鹏", "飞", "波",
         "小明", "小红", "晓明", "建国", "志强", "秀英", "国强", "玉兰",
         "文博", "子涵", "一诺", "思远", "雨泽", "欣怡", "浩然", "雅婷",
         "俊杰", "美玲", "志远", "雪梅", "立军", "桂花", "春生", "秋菊"]

FOREIGN_NAMES = ["John Smith", "Michael Johnson", "David Lee", "Emily Chen",
                 "James Wang", "Sarah Liu", "Robert Zhang", "Anna Li",
                 "Daniel Wu", "Grace Ho"]

STREETS = ["浆洗街", "新南路", "建设大道", "小寨路东段", "花园路", "解放路",
           "中山路", "人民路", "长安街", "滨江路", "天府大道", "梧桐街"]
AREAS = [
    ("四川省成都市武侯区", "成都"), ("重庆市渝北区", "重庆"),
    ("湖北省武汉市江汉区", "武汉"), ("陕西省西安市雁塔区", "西安"),
    ("河南省郑州市金水区", "郑州"),
]


def _fake_name(rng: random.Random) -> str:
    return rng.choice(SURNAMES) + rng.choice(GIVEN)


def _fake_phone(rng: random.Random) -> str:
    prefix = rng.choice(["13", "15", "18", "19"])
    second = rng.choice("0123456789")
    # 1[3-9]x: use 13x/15x/18x/19x (second digit 0-9 all valid for 13/15/18/19)
    rest = "".join(rng.choice("0123456789") for _ in range(8))
    return f"1{prefix[1]}{second}{rest}"


def _id18(rng: random.Random) -> str:
    area = rng.choice(["510104", "500112", "420103", "610113", "410105"])
    birth = f"{rng.randint(1985, 2005)}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}"
    seq = f"{rng.randint(0, 999):03d}"
    body = area + birth + seq
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    check = "10X98765432"
    total = sum(int(d) * w for d, w in zip(body, weights))
    return body + check[total % 11]


def _id15(rng: random.Random) -> str:
    area = rng.choice(["510104", "500112", "420103", "610113", "410105"])
    birth = f"{rng.randint(85, 99)}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}"
    seq = f"{rng.randint(0, 999):03d}"
    return area + birth + seq


def _luhn_check_digit(partial: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(partial + "0")):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - total % 10) % 10)


def _bank_card(rng: random.Random, length: int = 16) -> str:
    prefix = rng.choice(["622202", "621700", "622848", "621661", "623058"])
    body = prefix + "".join(
        rng.choice("0123456789") for _ in range(length - len(prefix) - 1)
    )
    return body + _luhn_check_digit(body)


def _fake_address(rng: random.Random) -> str:
    area, _ = rng.choice(AREAS)
    street = rng.choice(STREETS)
    num = rng.randint(1, 999)
    tail = rng.choice(["", f"{rng.randint(1, 20)}栋", f"{rng.randint(1, 20)}栋{rng.randint(1, 3)}单元{rng.randint(101, 3002)}室",
                       f"{rng.randint(1, 30)}号楼{rng.randint(1, 3)}单元{rng.randint(101, 3002)}室"])
    return f"{area}{street}{num}号{tail}"


def build_samples(seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    samples: list[dict] = []

    def add(text: str, expected: list[tuple[str, str]]):
        samples.append({
            "id": f"s{len(samples) + 1:04d}",
            "text": text,
            "expected": [{"type": t, "value": v} for t, v in expected],
        })

    # --- phones: plain (30) -------------------------------------------
    for _ in range(30):
        p = _fake_phone(rng)
        tmpl = rng.choice([
            "我的电话是{phone}，请联系我。",
            "请打这个号码：{phone}",
            "联系电话{phone}，随时可以接听。",
            "电话：{phone}",
        ])
        add(tmpl.format(phone=p), [("phone", p)])
    # --- phones: spaced / hyphenated / +86 (25) -----------------------
    for _ in range(25):
        p = _fake_phone(rng)
        style = rng.choice(["spaced", "hyphen", "plus86", "plus86_spaced"])
        if style == "spaced":
            shown = f"{p[:3]} {p[3:7]} {p[7:]}"
        elif style == "hyphen":
            shown = f"{p[:3]}-{p[3:7]}-{p[7:]}"
        elif style == "plus86":
            shown = f"+86{p}"
        else:
            shown = f"+86 {p[:3]} {p[3:7]} {p[7:]}"
        tmpl = rng.choice([
            "电话是{phone}，请尽快联系。",
            "我的手机号 {phone}，微信同号。",
            "请联系 {phone}。",
        ])
        add(tmpl.format(phone=shown), [("phone", shown)])
    # --- ID cards 18-digit (30) ---------------------------------------
    for _ in range(30):
        i = _id18(rng)
        tmpl = rng.choice([
            "身份证号是{id}，请核对。",
            "证件号码：{id}",
            "我的身份证 {id}，已上传照片。",
        ])
        add(tmpl.format(id=i), [("id_card", i)])
    # --- ID cards 15-digit (10) ---------------------------------------
    for _ in range(10):
        i = _id15(rng)
        add(f"老版身份证号码是{i}，请登记。", [("id_card", i)])
    # --- bank cards (25) ----------------------------------------------
    for _ in range(25):
        length = rng.choice([16, 19])
        c = _bank_card(rng, length)
        style = rng.choice(["plain", "spaced", "hyphen"])
        if style == "spaced":
            shown = " ".join(c[i:i + 4] for i in range(0, len(c), 4))
        elif style == "hyphen":
            shown = "-".join(c[i:i + 4] for i in range(0, len(c), 4))
        else:
            shown = c
        tmpl = rng.choice([
            "工资卡号是{card}，请打到这张卡。",
            "银行卡号：{card}",
            "我的银行卡 {card}，开户行在成都。",
        ])
        add(tmpl.format(card=shown), [("bank_card", shown)])
    # --- addresses (30) -----------------------------------------------
    for _ in range(30):
        a = _fake_address(rng)
        tmpl = rng.choice([
            "我住在{addr}，离站点很近。",
            "详细地址：{addr}",
            "住址是{addr}，随时可以上门。",
        ])
        add(tmpl.format(addr=a), [("address", a)])
    # --- address decoys: org names must NOT be redacted (10) ----------
    for org, area in [
        ("成都市武侯区人民法院", "成都市武侯区"),
        ("重庆市渝北区公安局", "重庆市渝北区"),
        ("武汉市江汉区人民政府", "武汉市江汉区"),
        ("西安市雁塔区第一医院", "西安市雁塔区"),
        ("郑州市金水区实验小学", "郑州市金水区"),
        ("成都市武侯区派出所", "成都市武侯区"),
        ("重庆市渝北区人民医院", "重庆市渝北区"),
        ("武汉市江汉区建设银行", "武汉市江汉区"),
        ("西安市雁塔区火车站", "西安市雁塔区"),
        ("郑州市金水区人民政府", "郑州市金水区"),
    ]:
        add(f"我在{org}附近工作，每天路过。", [])
    # --- Chinese names with cues (35) ---------------------------------
    for _ in range(35):
        n = _fake_name(rng)
        tmpl = rng.choice([
            "姓名：{name}",
            "我叫{name}，想应聘骑手。",
            "联系人：{name}",
            "求职者{name}已经到站。",
            "{name}先生来电咨询。",
            "{name}女士报名参加面试。",
            "{name}，男，28岁，有电动车。",
            "应聘者{name}已提交资料。",
            "骑手{name}报名了全职岗位。",
            "{name}师傅，请到前台登记。",
            "本人{name}，身份证已准备好。",
        ])
        add(tmpl.format(name=n), [("name", n)])
    # --- foreign names (10) -------------------------------------------
    for _ in range(10):
        n = rng.choice(FOREIGN_NAMES)
        tmpl = rng.choice([
            "My name is {name}, I want to apply.",
            "姓名：{name}",
            "外籍骑手 {name} 报名参加面试。",
            "Name: {name}",
        ])
        add(tmpl.format(name=n), [("name", n)])
    # --- mixed multi-PII sentences (20) -------------------------------
    for _ in range(20):
        n = _fake_name(rng)
        p = _fake_phone(rng)
        a = _fake_address(rng)
        i = _id18(rng)
        kind = rng.choice(["name_phone_addr", "name_phone_id", "all"])
        if kind == "name_phone_addr":
            text = f"{n}住在{a}，电话是{p}。"
            exp = [("name", n), ("address", a), ("phone", p)]
        elif kind == "name_phone_id":
            text = f"我叫{n}，身份证号是{i}，电话{p}。"
            exp = [("name", n), ("id_card", i), ("phone", p)]
        else:
            text = f"姓名：{n}，电话{p}，身份证{i}，住址{a}。"
            exp = [("name", n), ("phone", p), ("id_card", i), ("address", a)]
        add(text, exp)
    # --- no-PII decoys (10) -------------------------------------------
    for text in [
        "我想应聘全职骑手，有电动车，每周都可以上班。",
        "请问入职需要体检吗？体检费用是多少？",
        "站点在成都市，离我家不远，骑车十分钟就到。",
        "我的电动车续航80公里，跑单没有问题。",
        "请问工资是月结还是周结？有没有高温补贴？",
        "我今年28岁，有三年外卖经验，熟悉成都路况。",
        "面试需要带什么材料？要穿工装吗？",
        "全职和兼职的薪资怎么算？有社保吗？",
        "我住在武侯区，想就近分配站点。",
        "请问几点可以到站面试？需要提前预约吗？",
    ]:
        add(text, [])
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    samples = build_samples(args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for s in samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    counts: dict[str, int] = {}
    for s in samples:
        for e in s["expected"]:
            counts[e["type"]] = counts.get(e["type"], 0) + 1
    print(f"wrote {len(samples)} samples to {out}")
    print("expected spans by type:", counts)


if __name__ == "__main__":
    main()
