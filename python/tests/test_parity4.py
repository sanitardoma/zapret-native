"""Тесты Python-паритета, часть 4: digest обновлений и мастер заново."""
from __future__ import annotations

from zapret_py import webui, zapret_tools


def test_zip_digest_from_release() -> None:
    release = {
        "assets": [
            {"browser_download_url": "https://example/other.rar", "digest": "sha256:111"},
            {"browser_download_url": "https://example/zapret.zip", "digest": "sha256:abc"},
        ]
    }
    assert zapret_tools.zip_digest(release) == "sha256:abc"


def test_zip_digest_missing() -> None:
    assert zapret_tools.zip_digest({"assets": []}) == ""


def test_wizard_reset_action() -> None:
    state = webui._demo_state("home")
    state.config.wizard_done = True
    state.wizard_open = False
    api = webui.Api(state)
    assert api.act_wizard_reset() == {"render": True}
    assert state.config.wizard_done is False
    assert state.wizard_open is True
