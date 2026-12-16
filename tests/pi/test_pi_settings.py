"""Pi default settings name the provider, model, and thinking level every session starts with."""

import json

from tests.runtime import REPO_ROOT


def test_pi_settings_own_only_the_default_provider_model_and_thinking_level() -> None:
    settings = json.loads((REPO_ROOT / "agents/pi/settings.json").read_text())
    assert settings == {
        "defaultProvider": "command-code",
        "defaultModel": "deepseek/deepseek-v4.1-flash",
        "defaultThinkingLevel": "high",
    }
