import numpy as np

from realspeak_engine import audio as au
from realspeak_engine.config import Settings, SettingsStore
from realspeak_engine.engines import EngineRegistry
from realspeak_engine.engines.macos_say import clean_for_say, parse_voices, pick_voice
from realspeak_engine.history import History
from realspeak_engine.pipeline import SynthRequest, Synthesizer
from realspeak_engine.voices import VoiceLibrary

SAY_OUTPUT = """\
Albert              en_US    # Hello! My name is Albert.
Eddy (Russian (Russia)) ru_RU    # Здравствуйте! Меня зовут Эдди.
Milena              ru_RU    # Здравствуйте! Меня зовут Милена.
Milena (Enhanced)   ru_RU    # Здравствуйте! Меня зовут Милена.
Yuri                ru_RU    # Здравствуйте! Меня зовут Юрий.
Samantha            en_US    # Hello! My name is Samantha.
Daniel              en_GB    # Hello! My name is Daniel.
Ava (Premium)       en_US    # Hello! My name is Ava.
Anna                de_DE    # Hallo! Ich heiße Anna.
"""


def test_parse_say_voice_list():
    voices = {v.name: v for v in parse_voices(SAY_OUTPUT)}
    assert voices["Milena (Enhanced)"].quality == "enhanced"
    assert voices["Ava (Premium)"].quality == "premium" and voices["Ava (Premium)"].lang == "en"
    assert voices["Eddy (Russian (Russia))"].novelty and voices["Eddy (Russian (Russia))"].lang == "ru"
    assert voices["Albert"].novelty
    assert voices["Anna"].lang == "de"


def test_pick_best_voice():
    voices = parse_voices(SAY_OUTPUT)
    assert pick_voice(voices, "ru").name == "Milena (Enhanced)"
    assert pick_voice(voices, "en").name == "Ava (Premium)"
    assert pick_voice(voices, "hy") is None
    plain = [v for v in voices if v.quality == "default"]
    assert pick_voice(plain, "ru").name == "Milena"
    assert pick_voice(plain, "en").name == "Samantha"


def test_manual_stress_marks_are_removed_for_say():
    assert clean_for_say("В з+амке жил м+астер.") == "В замке жил мастер."
    assert clean_for_say("- Привет") == "Привет"


def test_hybrid_routes_through_voice_conversion(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.update({"preferred_engine_ru_en": "macos"})
    reg = EngineRegistry(store.get())
    mac, cb = reg.engines["macos"], reg.engines["chatterbox"]
    sr = au.TARGET_SR
    tone = (0.3 * np.sin(2 * np.pi * 180 * np.arange(sr) / sr)).astype(np.float32)
    said, converted = [], []
    mac.availability = lambda: (True, "")
    mac.synthesize = lambda text, lang, voice, params: (said.append(text) or tone, sr)
    cb.availability = lambda: (True, "")
    cb.convert_voice = lambda audio, rate, voice: (converted.append(voice.path) or audio * 0.5)

    assert reg.resolve("auto", "ru")[0].id == "macos"
    voices = VoiceLibrary(tmp_path)
    voice = voices.create("Me", "ru", "", True)
    sample = tmp_path / "s.wav"
    au.save_audio(np.tile(tone, 8), sr, sample, "wav")
    voices.add_sample(voice.id, sample, "s.wav", "Привет")

    synth = Synthesizer(store, reg, voices, History(tmp_path, 10))
    item, warnings = synth.run(SynthRequest(text="Привет. Как дела?", voice_id=voice.id))
    assert said and len(converted) == len(said)
    assert "macOS" in item.engine and not warnings

    converted.clear()
    _, warnings = synth.run(SynthRequest(text="Привет.", voice_id=None))
    assert not converted and any("не выбран" in w for w in warnings)
