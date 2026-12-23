"""Conservative normalisation of spoken digits, decimals and short identifiers."""

from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

ZH_DIGITS = dict(zip("零〇一二两三四五六七八九幺", "0012234567891"))
EN_DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))
ZH_DIGITS.update({char: char for char in "0123456789"})
ZH_DIGIT = "[" + "".join(ZH_DIGITS) + "]"
ZH_INTEGER = r"(?:" + ZH_DIGIT + r"|[十百千万亿])"
ZH_NUMBER = rf"(?:(?P<sign>[正负+−-])\s*)?(?P<whole>{ZH_INTEGER}+)(?:(?P<point>[点.])(?P<part>{ZH_DIGIT}+))?"
EN_DIGIT = r"(?:zero|one|two|three|four|five|six|seven|eight|nine)"
EN_WHOLE = rf"(?:[0-9]+|{EN_DIGIT}(?:[ -]+{EN_DIGIT})*)"
EN_PART = rf"(?:[0-9]+|{EN_DIGIT}(?:[ -]+{EN_DIGIT})*)"
EN_NUMBER = rf"(?:(?P<sign>minus|negative|plus|positive|[+−-])\s*)?(?P<whole>{EN_WHOLE})(?:(?P<point>\s+(?:point|dot)\s+|\.)\s*(?P<part>{EN_PART}))?"
SERIAL_LABEL = re.compile(r"(?:crate|code|unit|serial|model|rack|port|channel|slot|label|version)\s*$", re.I)
EN_LEFT = re.compile(r"(?:=|\b(?:value|number|is|read|at|to|of|as|set|equals|stage|step|phase|track))\s*$", re.I)
EN_RIGHT = re.compile(r"^\s*(?:amps?|volts?|degrees?|meters?|metres?|percent|seconds?|minutes?|kg|mm|%)\b", re.I)
ZH_LEFT = re.compile(r"(?:为|是|成|编号|等于|数值|读数|设为|版本|通道|温度|电压)\s*$")
ZH_RIGHT = re.compile(r"^\s*(?:号|个|米|度|伏|安|秒|分贝|克|枚|毫秒|节|点位|厘米|组|件|格|级|档|人|项|层|%|[℃°])")
SERIAL = re.compile(
    rf"(?<![A-Za-z0-9])(?P<prefix>[A-Za-z]{{1,3}})(?P<separator>[ -]?)"
    rf"(?P<digits>[0-9]+|{EN_DIGIT}(?:[ -]+{EN_DIGIT})*|{ZH_DIGIT}+)(?![A-Za-z0-9])",
    re.I,
)
ZH_PATTERN = re.compile(ZH_NUMBER)
EN_PATTERN = re.compile(rf"(?<![A-Za-z0-9.]){EN_NUMBER}(?![A-Za-z0-9])", re.I)


@dataclass(frozen=True)
class Number:
    start: int
    end: int
    spelling: str
    value: str
    kind: str


def chinese_whole(text):
    if all(char in ZH_DIGITS for char in text):
        return "".join(ZH_DIGITS[char] for char in text)
    if not any(char in ZH_DIGITS for char in text) and text != "十":
        return None
    total = section = part = 0
    digits = ""
    units = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}
    previous = 10000
    for char in text:
        if char in ZH_DIGITS:
            digits += ZH_DIGITS[char]
            continue
        unit = units[char]
        part = int(digits) if digits else 1 if unit == 10 and not section else 0
        if unit >= 10000:
            if not (section or part):
                return None
            total += (section + part) * unit
            section = 0
            previous = 10000
        else:
            if unit >= previous or not part:
                return None
            section += part * unit
            previous = unit
        digits = ""
    return str(total + section + (int(digits) if digits else 0))


def digits(text):
    if all(char in ZH_DIGITS for char in text):
        return "".join(ZH_DIGITS[char] for char in text)
    words = re.split(r"[ -]+", text.lower())
    if all(word in EN_DIGITS for word in words):
        return "".join(EN_DIGITS[word] for word in words)
    return None


def find_numbers(text):
    text = unicodedata.normalize("NFKC", text)
    found = []
    for match in SERIAL.finditer(text):
        prefix = match["prefix"]
        gap = match["separator"]
        spelling = match["digits"]
        if gap and not (len(prefix) == 1 and prefix.isupper() or SERIAL_LABEL.search(text[:match.start()])):
            continue
        if not gap and len(prefix) > 1 and not spelling.isascii():
            continue
        if not gap and not any(c.isdigit() or c in ZH_DIGITS for c in spelling):
            continue
        if value := digits(spelling):
            found.append(Number(*match.span(), match[0], prefix.upper() + ("-" if gap == "-" else "") + value, "id"))
    for pattern, chinese in ((ZH_PATTERN, True), (EN_PATTERN, False)):
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < item.end and end > item.start for item in found):
                continue
            sign, whole, point, part = (match[key] for key in ("sign", "whole", "point", "part"))
            before, after = text[:start], text[end:]
            if chinese and not any(char in ZH_DIGITS and not char.isascii() for char in whole + (part or "")):
                if not any(char in "十百千万亿" for char in whole) and sign not in {"正", "负"} and point != "点":
                    continue
            if not (sign or point or any(char.isdigit() for char in whole)):
                if chinese and len(whole) == 1 and not (ZH_RIGHT.match(after) or (
                    ZH_LEFT.search(before) and (not after or after[0] in "，。；,.!?！？、 ")
                )):
                    continue
                if not chinese and whole.lower() in EN_DIGITS and not (
                    EN_LEFT.search(before) or EN_RIGHT.match(after)
                ):
                    continue
            if chinese:
                value = chinese_whole(whole)
                # Avoid treating standalone emphatic numerals as measurements.
                if not sign and not point and whole in {"一", "十", "百", "千", "万", "亿"} and not (
                    ZH_RIGHT.match(after) or ZH_LEFT.search(before)
                ):
                    continue
            else:
                value = digits(whole)
            if value is None:
                continue
            fraction = digits(part) if part else None
            prefix = "-" if sign and sign.lower() in {"负", "minus", "negative", "−", "-"} else "+" if sign else ""
            value = prefix + value + ("." + fraction if fraction is not None else "")
            found.append(Number(start, end, match[0], value, "decimal" if fraction is not None else "integer"))
    return sorted(found, key=lambda item: item.start)


def canonical_numbers(text):
    source = unicodedata.normalize("NFKC", text)
    items = find_numbers(source)
    pieces = []
    start = 0
    for item in items:
        pieces.extend([source[start:item.start], item.value])
        start = item.end
    pieces.append(source[start:])
    return "".join(pieces), items


def drops_number_evidence(baseline, candidate):
    """Guard an explicit sign or leading zero when both passes hear the same digits."""
    after = find_numbers(candidate)
    before_items = find_numbers(baseline)
    exact = Counter((item.kind, item.value) for item in after)
    originals = Counter((item.kind, item.value) for item in before_items)
    missing = originals - exact
    if exact and exact <= originals and any(missing[item.kind, item.value] and any(
        char.isascii() and char.isdigit() for char in item.spelling
    ) for item in before_items):
        return True
    for original in before_items:
        original_key = original.kind, original.value
        if exact[original_key]:
            exact[original_key] -= 1
            continue
        for alternative in after:
            before, proposed = original.value, alternative.value
            if before == proposed or original.kind != alternative.kind:
                continue
            if before.startswith(("+", "-")) and before[1:] == proposed:
                return True
            match = re.fullmatch(r"([A-Z]+-?)?(0+)([0-9]+)", before)
            if match and (match[1] or "") + match[3] == proposed:
                return True
    return False
