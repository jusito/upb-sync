"""OD1: VIDEO_PRESET and VIDEO_THREADS for the encoding service (D64, plan ops-diagnostics §4.1)."""

import pytest

from upb_sync_encode_videos import encoder_settings


@pytest.mark.parametrize("environ", [{}, {"VIDEO_PRESET": "", "VIDEO_THREADS": ""}])
def test_missing_or_empty_gives_the_defaults(environ):
    assert encoder_settings.read(environ) == encoder_settings.EncoderSettings("veryslow", "auto")


@pytest.mark.parametrize("preset", ["veryslow", "medium"])
@pytest.mark.parametrize("threads", ["auto", "1"])
def test_valid_values(preset, threads):
    settings = encoder_settings.read({"VIDEO_PRESET": preset, "VIDEO_THREADS": threads})
    assert (settings.preset, settings.threads) == (preset, threads)


@pytest.mark.parametrize("name,value", [
    ("VIDEO_PRESET", "slow"), ("VIDEO_PRESET", "Medium"), ("VIDEO_PRESET", "veryslow "),
    ("VIDEO_THREADS", "0"), ("VIDEO_THREADS", "2"), ("VIDEO_THREADS", "AUTO"),
])
def test_invalid_value_names_only_the_setting(name, value):
    with pytest.raises(encoder_settings.InvalidSetting) as error:
        encoder_settings.read({name: value})
    assert error.value.name == name.lower()
    assert error.value.args == (name.lower(),)  # never the value


def test_uses_the_checks_of_validate_env_cs20(monkeypatch):
    """Plan calendar-sync §3b (CS20): the encoding service checks its values with the shared functions."""
    from upb_sync_core import env_checks
    from upb_sync_encode_videos import encoding_service
    asked = []
    for name in ("VIDEO_MAX_MIB", "VIDEO_PRESET", "VIDEO_THREADS"):
        monkeypatch.setitem(env_checks.CHECKS, name, lambda env, name=name: asked.append(name))
    assert encoder_settings.read({"VIDEO_PRESET": "anything"}) == encoder_settings.EncoderSettings("anything")
    assert asked == ["VIDEO_PRESET", "VIDEO_THREADS"]
    monkeypatch.setitem(env_checks.CHECKS, "VIDEO_MAX_MIB", lambda env: "rule")
    monkeypatch.setenv("VIDEO_MAX_MIB", "2048")
    assert encoding_service.main([]) == 4
