"""Cardinal numbers -> Armenian words (Eastern Armenian, modern orthography).

Examples:
    21   -> քսանմեկ
    125  -> հարյուր քսանհինգ
    2024 -> երկու հազար քսանչորս
    3.5  -> երեք ամբողջ հինգ տասնորդական
"""

from __future__ import annotations

UNITS = ["զրո", "մեկ", "երկու", "երեք", "չորս", "հինգ", "վեց", "յոթ", "ութ", "ինը"]
# 11..19 are written as one word: տասն + unit
TEENS = {
    10: "տասը",
    11: "տասնմեկ",
    12: "տասներկու",
    13: "տասներեք",
    14: "տասնչորս",
    15: "տասնհինգ",
    16: "տասնվեց",
    17: "տասնյոթ",
    18: "տասնութ",
    19: "տասնինը",
}
TENS = {
    20: "քսան",
    30: "երեսուն",
    40: "քառասուն",
    50: "հիսուն",
    60: "վաթսուն",
    70: "յոթանասուն",
    80: "ութսուն",
    90: "իննսուն",
}
SCALES = [
    (10**12, "տրիլիոն"),
    (10**9, "միլիարդ"),
    (10**6, "միլիոն"),
    (10**3, "հազար"),
]
FRACTION_NAMES = {1: "տասնորդական", 2: "հարյուրերորդական", 3: "հազարերորդական"}
MINUS = "մինուս"
POINT = "ամբողջ"


def _below_100(n: int) -> str:
    if n < 10:
        return UNITS[n]
    if n < 20:
        return TEENS[n]
    tens, unit = divmod(n, 10)
    word = TENS[tens * 10]
    # Compound tens are written as one word: քսանմեկ, երեսունհինգ
    return word + UNITS[unit] if unit else word


def _below_1000(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        # 100 is just "հարյուր"; 200 is "երկու հարյուր"
        parts.append("հարյուր" if hundreds == 1 else f"{UNITS[hundreds]} հարյուր")
    if rest:
        parts.append(_below_100(rest))
    return " ".join(parts)


def int_to_words(n: int) -> str:
    if n < 0:
        return f"{MINUS} {int_to_words(-n)}"
    if n == 0:
        return UNITS[0]
    parts: list[str] = []
    for value, name in SCALES:
        count, n = divmod(n, value)
        if count:
            # 1000 is "հազար" (not "մեկ հազար"); a million is "մեկ միլիոն"
            if value == 1000 and count == 1:
                parts.append(name)
            else:
                parts.append(f"{int_to_words(count)} {name}")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def number_to_words(text: str) -> str:
    """Convert a numeric string like '12', '-3', '3.14' or '2,5' to words."""
    s = text.strip().replace(" ", "").replace(" ", "")
    negative = s.startswith(("-", "−"))
    if negative:
        s = s[1:]
    s = s.replace(",", ".")
    if "." in s:
        whole, frac = s.split(".", 1)
        frac = frac.rstrip("0")
        words = int_to_words(int(whole or "0"))
        if frac:
            if len(frac) in FRACTION_NAMES:
                words += f" {POINT} {int_to_words(int(frac))} {FRACTION_NAMES[len(frac)]}"
            else:
                # Long fractions: read digit by digit
                words += f" {POINT} " + " ".join(UNITS[int(d)] for d in frac)
    else:
        words = int_to_words(int(s))
    return f"{MINUS} {words}" if negative else words
