from realspeak_engine.text import detect_language, normalize, segment, split_sentences
from realspeak_engine.text.armenian_numbers import int_to_words, number_to_words


def test_armenian_numbers():
    assert int_to_words(0) == "զրո"
    assert int_to_words(10) == "տասը"
    assert int_to_words(15) == "տասնհինգ"
    assert int_to_words(21) == "քսանմեկ"
    assert int_to_words(100) == "հարյուր"
    assert int_to_words(125) == "հարյուր քսանհինգ"
    assert int_to_words(1000) == "հազար"
    assert int_to_words(2024) == "երկու հազար քսանչորս"
    assert int_to_words(1_000_000) == "մեկ միլիոն"
    assert number_to_words("3.5") == "երեք ամբողջ հինգ տասնորդական"
    assert number_to_words("-7") == "մինուս յոթ"


def test_detect_language():
    assert detect_language("Բարև, ինչպես ես։") == "hy"
    assert detect_language("Привет, как дела?") == "ru"
    assert detect_language("Hello there") == "en"
    assert detect_language("123", default="ru") == "ru"


def test_normalize_numbers_and_abbreviations():
    assert "двадцать пять процентов" in normalize("25% и т.д.", "ru")
    assert "и так далее" in normalize("и т.д.", "ru")
    assert normalize("Dr. Smith has 1,500 books", "en") == "Doctor Smith has one thousand, five hundred books"
    assert normalize("2024 թ.", "hy") == "երկու հազար քսանչորս թվական"
    assert "😀" not in normalize("Hi 😀", "en")


def test_sentence_split():
    assert split_sentences("Բարև։ Ինչպե՞ս ես։") == ["Բարև։", "Ինչպե՞ս ես։"]
    assert split_sentences("Hello. How are you? Fine!") == ["Hello.", "How are you?", "Fine!"]
    assert split_sentences("А. С. Пушкин родился. Да.") == ["А. С. Пушкин родился.", "Да."]


def test_segment_mixed_languages_and_pauses():
    text = "Բարև ձեզ։ Это пример текста.\n\nThis is English. And more English."
    chunks = segment(text, "auto", max_chars=200)
    langs = [c.lang for c in chunks]
    assert langs[0] == "hy" and "ru" in langs and langs[-1] == "en"
    assert chunks[-1].pause_after_ms == 0
    para_ends = [c for c in chunks if c.paragraph_end]
    assert len(para_ends) == 2


def test_segment_respects_max_chars():
    long = ("Это очень длинное предложение, " * 30) + "конец."
    chunks = segment(long, "ru", max_chars=120)
    assert all(len(c.text) <= 120 for c in chunks)
    assert len(chunks) > 3


def test_currency():
    assert normalize("It costs $5", "en") == "It costs five dollars"
    assert normalize("Цена 300 ₽", "ru") == "Цена триста рублей"
    assert normalize("1500 ֏", "hy") == "հազար հինգ հարյուր դրամ"


def test_user_stress_marks_survive_normalization():
    assert normalize("Старинный з+амок, 2 + 2", "ru") == "Старинный з+амок, два плюс два"
    assert "+" not in normalize("C++ code", "en")
