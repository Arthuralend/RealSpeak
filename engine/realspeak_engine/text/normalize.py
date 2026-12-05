"""Language detection and text normalization for hy / ru / en."""

from __future__ import annotations

import re
import unicodedata

from .armenian_numbers import number_to_words as hy_number_to_words

LANGUAGES = {"hy": "Հայերեն", "ru": "Русский", "en": "English"}

_ARMENIAN = re.compile(r"[Ա-Ֆա-ևﬓ-ﬗ]")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")


def script_counts(text: str) -> dict[str, int]:
    return {
        "hy": len(_ARMENIAN.findall(text)),
        "ru": len(_CYRILLIC.findall(text)),
        "en": len(_LATIN.findall(text)),
    }


def detect_language(text: str, default: str = "en") -> str:
    counts = script_counts(text)
    lang, count = max(counts.items(), key=lambda kv: kv[1])
    return lang if count > 0 else default


# --------------------------------------------------------------------------- #
# Abbreviations (applied before sentence splitting so that dots don't split)
# --------------------------------------------------------------------------- #
_ABBREVIATIONS: dict[str, list[tuple[str, str]]] = {
    "ru": [
        (r"\bт\.\s?е\.", "то есть"),
        (r"\bи\s+т\.\s?д\.", "и так далее"),
        (r"\bи\s+т\.\s?п\.", "и тому подобное"),
        (r"\bи\s+др\.", "и другие"),
        (r"\bнапр\.", "например"),
        (r"\bт\.\s?к\.", "так как"),
        (r"\bруб\.", "рублей"),
        (r"\bкоп\.", "копеек"),
        (r"\bтыс\.", "тысяч"),
        (r"\bмлн\.?", "миллионов"),
        (r"\bмлрд\.?", "миллиардов"),
        (r"(\d)\s?гг\.", r"\1 годы"),
        (r"(\d)\s?г\.", r"\1 год"),
        (r"\bул\.", "улица"),
        (r"\bстр\.", "страница"),
        (r"\bсм\.", "смотрите"),
    ],
    "en": [
        (r"\bDr\.", "Doctor"),
        (r"\bMr\.", "Mister"),
        (r"\bMrs\.", "Missus"),
        (r"\bMs\.", "Miz"),
        (r"\bProf\.", "Professor"),
        (r"\bSt\.(?=\s+[A-Z])", "Saint"),
        (r"\betc\.", "et cetera"),
        (r"\be\.g\.", "for example"),
        (r"\bi\.e\.", "that is"),
        (r"\bvs\.", "versus"),
        (r"\bNo\.(?=\s*\d)", "number"),
        (r"\s&\s", " and "),
    ],
    "hy": [
        (r"\bմ\.\s?թ\.\s?ա\.", "մեր թվարկությունից առաջ"),
        (r"\bմ\.\s?թ\.", "մեր թվարկության"),
        (r"(\d)\s?թթ\.", r"\1 թվականներ"),
        (r"(\d)\s?թ\.", r"\1 թվական"),
        (r"\bդր\.", "դրամ"),
        (r"\bկմ\b", "կիլոմետր"),
        (r"\bկգ\b", "կիլոգրամ"),
        (r"\bՀՀ\b", "Հայաստանի Հանրապետություն"),
        (r"\bև\s+այլն\b", "և այլն"),
    ],
}

_STRESS_PLUS = re.compile(r"\+(?=[аеёиоуыэюяАЕЁИОУЫЭЮЯ])")
_KEEP = "\uE000"  # placeholder that survives the symbol filter

_PERCENT = {"ru": "процентов", "en": "percent", "hy": "տոկոս"}
_PLUS = {"ru": "плюс", "en": "plus", "hy": "գումարած"}

_CURRENCY = {
    "$": {"en": "dollars", "ru": "долларов", "hy": "դոլար"},
    "€": {"en": "euros", "ru": "евро", "hy": "եվրո"},
    "£": {"en": "pounds", "ru": "фунтов", "hy": "ֆունտ"},
    "₽": {"en": "rubles", "ru": "рублей", "hy": "ռուբլի"},
    "֏": {"en": "drams", "ru": "драмов", "hy": "դրամ"},
}
_CUR_SYMBOLS = re.escape("".join(_CURRENCY))
_CUR_PREFIX = re.compile(rf"([{_CUR_SYMBOLS}])\s?(\d[\d\s.,]*\d|\d)")
_CUR_SUFFIX = re.compile(rf"(\d)\s?([{_CUR_SYMBOLS}])")

_THOUSANDS_SPACE = re.compile(r"(?<!\d)(\d{1,3})((?:[   ]\d{3})+)(?!\d)")
_EN_THOUSANDS_COMMA = re.compile(r"(?<!\d)(\d{1,3})((?:,\d{3})+)(?![\d,])")
_NUMBER = re.compile(r"(?<![\w.,])[-−]?\d+(?:[.,]\d+)?(?![\w])")
_ORDINAL_RU = re.compile(r"(\d+)-?(й|я|е|го|му|м|х|ого|ому|ым|ых)\b")
_ORDINAL_EN = re.compile(r"\b(\d+)(st|nd|rd|th)\b", re.IGNORECASE)


def _num_words(num: str, lang: str) -> str:
    if lang == "hy":
        return hy_number_to_words(num)
    try:
        from num2words import num2words
    except ImportError:  # pragma: no cover - dependency is declared
        return num
    s = num.replace("−", "-").replace(",", ".")
    value: float | int = float(s) if "." in s else int(s)
    try:
        return num2words(value, lang=lang)
    except Exception:
        return num


def _expand_numbers(text: str, lang: str) -> str:
    text = _THOUSANDS_SPACE.sub(lambda m: m.group(1) + re.sub(r"\D", "", m.group(2)), text)
    if lang == "en":
        text = _EN_THOUSANDS_COMMA.sub(lambda m: m.group(1) + m.group(2).replace(",", ""), text)
        text = _ORDINAL_EN.sub(lambda m: _en_ordinal(m.group(1)), text)
    elif lang == "ru":
        text = _ORDINAL_RU.sub(lambda m: _ru_ordinal(m.group(1), m.group(2)), text)
    text = _CUR_PREFIX.sub(lambda m: f"{m.group(2)} {_CURRENCY[m.group(1)][lang]}", text)
    text = _CUR_SUFFIX.sub(lambda m: f"{m.group(1)} {_CURRENCY[m.group(2)][lang]}", text)
    text = re.sub(r"(\d)\s?%", lambda m: f"{m.group(1)} {_PERCENT[lang]}", text)
    return _NUMBER.sub(lambda m: _num_words(m.group(0), lang), text)


def _en_ordinal(n: str) -> str:
    try:
        from num2words import num2words

        return num2words(int(n), lang="en", to="ordinal")
    except Exception:
        return n


def _ru_ordinal(n: str, suffix: str) -> str:
    # num2words gives the nominative masculine form; good enough for most text.
    try:
        from num2words import num2words

        return num2words(int(n), lang="ru", to="ordinal")
    except Exception:
        return n


def expand_abbreviations(text: str) -> str:
    """Expand abbreviations of all three languages (patterns are script-specific).

    Run before sentence splitting so dots inside "т.е." or "e.g." don't split.
    """
    for rules in _ABBREVIATIONS.values():
        for pattern, repl in rules:
            text = re.sub(pattern, repl, text)
    return text


def normalize(text: str, lang: str) -> str:
    """Make text speakable: expand abbreviations/numbers, clean punctuation."""
    text = unicodedata.normalize("NFC", text)
    # Unify quotes / dashes / ellipsis
    text = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("„", '"')
        .replace("…", "...")
        .replace("–", "-")
        .replace("—", " - ")
    )
    text = expand_abbreviations(text)
    text = re.sub(r"\s\+\s?(?=\d)", f" {_PLUS[lang]} ", text)
    text = _expand_numbers(text, lang)
    # Keep user stress marks: "+" right before a Russian vowel ("з+амок")
    text = _STRESS_PLUS.sub(_KEEP, text)
    # Drop characters that TTS models cannot pronounce (emoji, symbols)
    text = "".join(
        ch for ch in text if unicodedata.category(ch)[0] in ("L", "M", "N", "P", "Z") or ch in "\n" + _KEEP
    )
    text = text.replace(_KEEP, "+")
    text = re.sub(r"[ \t ]+", " ", text)
    return text.strip()
