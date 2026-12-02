from pathlib import Path

import pytest

from nexo.config import ConfigError, Settings, is_loopback_host, load_settings


def make(**kwargs) -> Settings:
    base = {"secret_key": "k" * 40, "data_dir": Path("/tmp/nexo-test")}
    base.update(kwargs)
    return Settings(**base)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "10.0.0.1", "example.com", "::"])
def test_rejects_non_loopback_listen_address(host):
    with pytest.raises(ConfigError, match="loopback"):
        make(host=host)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_accepts_loopback_listen_address(host):
    assert make(host=host).host == host


@pytest.mark.parametrize(
    "url", ["http://192.168.1.5:1234/v1", "https://api.example.com/v1", "http://10.0.0.2/v1"]
)
def test_rejects_remote_llm_without_opt_in(url):
    with pytest.raises(ConfigError, match="NEXO_ALLOW_REMOTE_LLM"):
        make(llm_base_url=url)


def test_remote_llm_allowed_only_with_explicit_opt_in():
    assert make(llm_base_url="https://api.example.com/v1", allow_remote_llm=True)


@pytest.mark.parametrize("secret", ["cambia-esto", "corta"])
def test_rejects_weak_secret_key(secret):
    with pytest.raises(ConfigError, match="NEXO_SECRET_KEY"):
        make(secret_key=secret)


def test_is_loopback_host():
    assert is_loopback_host("127.0.0.5")
    assert not is_loopback_host("localhost.example.com")


def test_load_settings_reads_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("NEXO_SECRET_KEY", "s" * 40)
    monkeypatch.setenv("NEXO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NEXO_PORT", "5055")
    monkeypatch.setenv("NEXO_HOST", "0.0.0.0")
    with pytest.raises(ConfigError):
        load_settings(env_file=None)
    monkeypatch.setenv("NEXO_HOST", "127.0.0.1")
    settings = load_settings(env_file=None)
    assert settings.port == 5055
    assert settings.data_dir == tmp_path.resolve()
    assert settings.allowed_hosts == {"127.0.0.1:5055", "localhost:5055"}
