"""Desensitization SDK (task 5/5).

Detects Chinese names (context-based), mobile numbers, ID card numbers,
bank card numbers and detailed addresses in free text and replaces them
with placeholders like 〔手机号_1〕. The mapping can refill the text in a
controlled environment (POST /api/v1/redact/refill).

Rules, in priority order (earlier rules win overlapping spans):
1. mobile phone — 11 digits, optional +86 / spaces / hyphens
2. ID card — 18-digit (GB 11643 checksum + valid birthdate) or 15-digit
   (valid YYMMDD birthdate)
3. bank card — 16–19 digits, optional spaces/hyphens, Luhn-valid
4. address — chain of >=2 address suffix tokens （省/市/区/县/路/街/号/栋/单元/室…),
   not followed by an organisation suffix （人民法院/公安局/医院/学校…)
5. Chinese name — common surname + 1–2 chars, only with a context cue
   (姓名/叫/我是/联系人/… before it, or 先生/女士/师傅/报名/应聘/，男/，女 after it)
6. foreign name — Capitalized Words with a name cue (My name is / 姓名：/ …)

Only synthetic data is ever fed to this module in the MVP. No text is
sent to any external model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PLACEHOLDER_TYPES = {
    "phone": "手机号",
    "id_card": "身份证号",
    "bank_card": "银行卡号",
    "name": "姓名",
    "address": "地址",
}

# ---------------------------------------------------------------- patterns

PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d(?:[\s\-]?\d{4}){2}(?!\d)"
)

ID18_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
ID15_RE = re.compile(r"(?<!\d)\d{15}(?!\d)")

# 16–19 digits, digits possibly grouped by spaces/hyphens.
BANK_RE = re.compile(r"(?<!\d)(?:\d[\s\-]?){15,18}\d(?!\d)")

_ADDR_SUFFIX = r"(?:省|自治区|自治州|市|区|县|镇|乡|街道|路|街|巷|弄|道|胡同|号|栋|幢|单元|层|室|段)"
_ORG_SUFFIX = (
    r"(?:人民法院|公安局|派出所|检察院|医院|学校|大学|中学|小学|幼儿园|"
    r"公司|银行|商场|超市|地铁站|火车站|汽车站|机场|政府|街道办|居委会|村委会)"
)
# The address cue (我住在/住址是/…) is consumed but NOT part of the value
# span (named group `v`), so "我住在四川省…" redacts only the address.
# Each token's prefix is capped at 4 chars/digits: a longer run means the
# match started inside a preceding name or cue word (e.g. 孙思远住在…).
_ADDR_CUE = r"(?:我住在|住址是|住址|详细地址是|详细地址|地址是|地址|住在|在)?[：:\s]*"
ADDRESS_RE = re.compile(
    rf"{_ADDR_CUE}(?P<v>(?:[\u4e00-\u9fa5\d]{{1,4}}{_ADDR_SUFFIX}){{2,}}(?:号楼|栋|幢)?)(?!{_ORG_SUFFIX})"
)
# Organisation names that may follow a district (人民政府/建设银行/第一医院…):
# if one appears within the next few chars, the "address" is an org name.
_ORG_NEAR = (
    r"(?:人民法院|人民检察院|人民医院|人民银行|人民政府|公安局|派出所|检察院|"
    r"医院|学校|大学|中学|小学|幼儿园|公司|银行|商场|超市|地铁站|火车站|汽车站|"
    r"机场|政府|街道办|居委会|村委会)"
)
_ORG_NEAR_RE = re.compile(rf"[\u4e00-\u9fa5]{{0,4}}{_ORG_NEAR}")

# Common single-character surnames (top ~120 by frequency) + compound ones.
_SURNAMES_1 = (
    "王李张刘陈杨黄周吴徐孙胡朱高林何郭马罗梁宋郑谢韩唐冯于董萧程曹袁邓"
    "许傅沈曾彭吕苏卢蒋蔡贾丁魏薛叶阎余潘杜戴夏钟汪田任姜范方石姚谭廖"
    "邹熊金陆郝孔白崔康毛邱秦江史顾侯邵孟龙万段雷钱汤尹黎易常莫贺赖龚"
    "文康施安肖"
)
_SURNAMES_2 = [
    "欧阳", "上官", "司马", "诸葛", "皇甫", "令狐", "宇文", "慕容", "夏侯",
    "公孙", "长孙", "轩辕", "东方", "西门", "南宫", "北堂", "澹台", "公羊",
    "淳于", "单于", "申屠", "尉迟",
]
_SURNAMES = sorted(set(_SURNAMES_2) | set(_SURNAMES_1), key=len, reverse=True)
_SURNAME_ALT = "|".join(re.escape(s) for s in _SURNAMES)

# A given name is 1–2 chars; the boundary lookahead decides the length
# (so "任静已提交" yields 任静, not 任静已, and "司马雅婷已提交" still
# yields the full 2-char given name 司马雅婷).
_NAME_BOUNDARY = (
    r"(?:[，。、；：！？\s]|$|先生|女士|师傅|报名|应聘|来电|来访|入职|到站|面试|"
    r"男|女|岁|电话|手机|住在|已|在|是|的|了|和|与|（|\(|:|：|,)"
)
_NAME_CUE_BEFORE = r"(?:姓名|叫|我是|本人|联系人|求职者|应聘者|骑手|应聘人|申请人|候选人|名字)"
_NAME_CUE_AFTER = r"(?:先生|女士|师傅|报名|应聘|来电|来访|入职|到站|面试)"
_NAME = (
    rf"(?P<v>(?:{_SURNAME_ALT})"
    rf"(?:[\u4e00-\u9fa5]{{2}}(?={_NAME_BOUNDARY})|[\u4e00-\u9fa5](?={_NAME_BOUNDARY})))"
)
NAME_RULES = [
    re.compile(rf"{_NAME_CUE_BEFORE}[：:\s]*?{_NAME}"),
    re.compile(rf"{_NAME}{_NAME_CUE_AFTER}"),
    re.compile(rf"{_NAME}[，,、](?:男|女|\d{{1,3}}岁)"),
    # Bare name at a sentence start / before a parenthesis or 住在/电话.
    re.compile(rf"{_NAME}(?:[（(]|的电话|的手机|住在)"),
]

FOREIGN_RE = re.compile(
    r"(?:(?:My name is|Name|name is|I am|I'm|姓名|叫)[：:\s]*)?"
    r"(?P<v>[A-Z][a-z]+(?:\s[A-Z][a-z]+){1,2})"
    r"(?=(?:\s*(?:先生|女士|师傅|骑手|报名|应聘|，|。|、|：|,|\.)|$))"
)

# ---------------------------------------------------------------- helpers


def _id18_valid(value: str) -> bool:
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    check = "10X98765432"
    try:
        total = sum(int(d) * w for d, w in zip(value[:17], weights))
        if check[total % 11] != value[17].upper():
            return False
        y, m, d = int(value[6:10]), int(value[10:12]), int(value[12:14])
        return 1900 <= y <= 2099 and 1 <= m <= 12 and 1 <= d <= 31
    except ValueError:
        return False


def _id15_valid(value: str) -> bool:
    try:
        m, d = int(value[8:10]), int(value[10:12])
        return 1 <= m <= 12 and 1 <= d <= 31
    except ValueError:
        return False


def _luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


# ---------------------------------------------------------------- result


@dataclass
class RedactionSpan:
    placeholder: str
    type: str
    value: str
    start: int
    end: int


@dataclass
class RedactionResult:
    redacted_text: str
    mapping: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"redacted_text": self.redacted_text, "mapping": self.mapping}


def _collect_spans(text: str) -> list[tuple[int, int, str, str]]:
    """Return (start, end, type, value) spans, priority order, no overlaps."""
    spans: list[tuple[int, int, str, str]] = []

    def claimed(s: int, e: int) -> bool:
        return any(s < ce and e > cs for cs, ce, _, _ in spans)

    def add(m: re.Match, type_: str, group: str | int = 0) -> None:
        s, e = m.span(group)
        if s == e or claimed(s, e):
            return
        spans.append((s, e, type_, m.group(group)))

    for m in PHONE_RE.finditer(text):
        add(m, "phone")

    for m in ID18_RE.finditer(text):
        if _id18_valid(m.group(0)):
            add(m, "id_card")
    for m in ID15_RE.finditer(text):
        if _id15_valid(m.group(0)):
            add(m, "id_card")

    for m in BANK_RE.finditer(text):
        digits = re.sub(r"[\s\-]", "", m.group(0))
        if 16 <= len(digits) <= 19 and _luhn_valid(digits):
            add(m, "bank_card")

    for m in ADDRESS_RE.finditer(text):
        # Org-name guard: "成都市武侯区人民法院" is not a home address.
        if _ORG_NEAR_RE.match(text[m.end("v") :]):
            continue
        add(m, "address", "v")

    for rule in NAME_RULES:
        for m in rule.finditer(text):
            add(m, "name", "v")

    for m in FOREIGN_RE.finditer(text):
        # Accept a foreign name only with a name cue: either the cue is
        # part of the match itself ("My name is John Smith", "姓名：John
        # Smith"), or it sits just before the match ("外籍骑手 David Lee
        # 报名"), or a Chinese cue follows the name.
        matched = m.group(0)
        cue_in_match = bool(
            re.match(r"(?:My name is|Name|name is|I am|I'm|姓名|叫)", matched)
        )
        head = text[max(0, m.start() - 12) : m.start()]
        cue_in_head = bool(
            re.search(
                r"(?:My name is|Name|name is|I am|I'm|姓名|叫|外籍|外国|骑手)\s*[：:]*\s*$",
                head,
            )
        )
        after = text[m.end() : m.end() + 4].lstrip()
        tail_ok = bool(
            re.match(r"(?:先生|女士|师傅|骑手|报名|应聘|，|。|、|：)", after)
        )
        if cue_in_match or cue_in_head or tail_ok:
            add(m, "name", "v")

    return spans


def redact(text: str) -> RedactionResult:
    """Replace detected PII with 〔类型_序号〕 placeholders.

    Counters restart per call and follow first-appearance order.
    """
    spans = _collect_spans(text)
    spans.sort(key=lambda s: s[0])
    counters: dict[str, int] = {}
    mapping: list[dict] = []
    out: list[str] = []
    pos = 0
    for start, end, type_, value in spans:
        counters[type_] = counters.get(type_, 0) + 1
        placeholder = f"〔{PLACEHOLDER_TYPES[type_]}_{counters[type_]}〕"
        out.append(text[pos:start])
        out.append(placeholder)
        mapping.append(
            {
                "placeholder": placeholder,
                "type": type_,
                "type_label": PLACEHOLDER_TYPES[type_],
                "value": value,
            }
        )
        pos = end
    out.append(text[pos:])
    return RedactionResult(redacted_text="".join(out), mapping=mapping)


def refill(redacted_text: str, mapping: list[dict]) -> str:
    """Restore original values from a mapping (controlled environment only)."""
    text = redacted_text
    for item in mapping:
        text = text.replace(item["placeholder"], item["value"], 1)
    return text
