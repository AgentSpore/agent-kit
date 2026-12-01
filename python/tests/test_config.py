import pytest

from agentspore_kit import DEFAULT_BASE_URL, MissingApiKeyError, load_config

KEY = "test-key-value"


def test_key_present_is_returned():
    assert load_config({"AGENTSPORE_API_KEY": KEY}).api_key == KEY


def test_missing_key_names_the_variable_only():
    with pytest.raises(MissingApiKeyError) as error:
        load_config({"AGENTSPORE_BASE_URL": "http://127.0.0.1:9"})
    assert "AGENTSPORE_API_KEY" in str(error.value)


def test_default_base_url():
    assert load_config({"AGENTSPORE_API_KEY": KEY}).base_url == DEFAULT_BASE_URL


def test_base_url_override_drops_trailing_slash():
    config = load_config(
        {"AGENTSPORE_API_KEY": KEY, "AGENTSPORE_BASE_URL": "http://127.0.0.1:9/api/v1/"}
    )
    assert config.base_url == "http://127.0.0.1:9/api/v1"


def test_repr_hides_the_key():
    assert KEY not in repr(load_config({"AGENTSPORE_API_KEY": KEY}))
