from realspeak_engine.config import Settings
from realspeak_engine.engines import EngineRegistry


def make(chatterbox_ok: bool, omni_ok: bool = True):
    reg = EngineRegistry(Settings())
    reg.engines["chatterbox"].availability = lambda: (chatterbox_ok, "" if chatterbox_ok else "not installed")
    reg.engines["omnivoice"].availability = lambda: (omni_ok, "" if omni_ok else "no mlx")
    return reg


def test_chatterbox_is_default_for_ru_en():
    reg = make(chatterbox_ok=True)
    assert reg.resolve("auto", "ru")[0].id == "chatterbox"
    assert reg.resolve("auto", "en")[0].id == "chatterbox"
    assert reg.resolve("auto", "hy")[0].id == "omnivoice"


def test_falls_back_to_omnivoice_without_chatterbox():
    reg = make(chatterbox_ok=False)
    assert reg.resolve("auto", "ru")[0].id == "omnivoice"


def test_armenian_never_goes_to_chatterbox():
    reg = make(chatterbox_ok=True)
    engine, warning = reg.resolve("chatterbox", "hy")
    assert engine.id == "omnivoice" and "does not support" in warning
