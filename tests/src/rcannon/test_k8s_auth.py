"""Tests for opt-in in-cluster auth and kubeconfig Secret reload."""

import asyncio
from pathlib import Path

import pytest

from rcannon.config import Settings
from rcannon.service import (
    ConfigurationError,
    RCAnnonService,
    _default_k8s_factory,
    k8s_config,
)


def test_settings_k8s_in_cluster_defaults_false():
    settings = Settings.from_env({})
    assert settings.k8s_in_cluster is False


def test_settings_k8s_in_cluster_parses_boolean():
    settings = Settings.from_env({"RCANNON_K8S_IN_CLUSTER": "true"})
    assert settings.k8s_in_cluster is True


def test_settings_k8s_in_cluster_rejects_invalid_boolean():
    with pytest.raises(ValueError, match="RCANNON_K8S_IN_CLUSTER"):
        Settings.from_env({"RCANNON_K8S_IN_CLUSTER": "maybe"})


def test_in_cluster_mode_is_not_missing_kubeconfig():
    settings = Settings(k8s_in_cluster=True, rcannon_kubeconfig_file=None)
    service = RCAnnonService(settings)
    assert service.is_kubeconfig_missing() is False


def test_in_cluster_mode_calls_load_incluster_config(monkeypatch):
    called = []

    def fake_load_incluster(*, client_configuration=None):
        called.append(client_configuration)
        client_configuration.host = "https://10.96.0.1:443"

    monkeypatch.setattr(
        k8s_config, "load_incluster_config", fake_load_incluster,
    )
    settings = Settings(
        k8s_in_cluster=True,
        rcannon_kubeconfig_file=None,
        restrict_namespaces=True,
        allowed_namespaces=("demo",),
    )
    service = RCAnnonService(
        settings,
        collector=lambda *_args, **_kwargs: {"pods": []},
    )
    asyncio.run(service.collect_evidence("demo"))
    assert len(called) == 1
    assert called[0] is not None


def test_in_cluster_mode_wraps_load_failure(monkeypatch):
    def fake_fail(*, client_configuration=None):
        raise RuntimeError("secret-token-value-should-not-leak")

    monkeypatch.setattr(k8s_config, "load_incluster_config", fake_fail)
    settings = Settings(
        k8s_in_cluster=True,
        rcannon_kubeconfig_file=None,
        restrict_namespaces=True,
        allowed_namespaces=("demo",),
    )
    service = RCAnnonService(
        settings,
        collector=lambda *_args, **_kwargs: {"pods": []},
    )
    with pytest.raises(ConfigurationError) as exc_info:
        asyncio.run(service.collect_evidence("demo"))
    assert "secret-token-value-should-not-leak" not in str(exc_info.value)


def test_kubeconfig_factory_reloads_rotated_file(tmp_path: Path, monkeypatch):
    kubeconfig = tmp_path / "kubeconfig"
    kubeconfig.write_text("server-v1", encoding="utf-8")
    seen_contents: list[str] = []

    def fake_load_kube(
        *, config_file, client_configuration=None, persist_config=False,
    ):
        assert persist_config is False
        content = Path(config_file).read_text(encoding="utf-8")
        seen_contents.append(content)
        client_configuration.host = f"https://{content}:6443"

    monkeypatch.setattr(k8s_config, "load_kube_config", fake_load_kube)

    _, _, client1 = _default_k8s_factory(kubeconfig)
    client1.close()
    kubeconfig.write_text("server-v2", encoding="utf-8")
    _, _, client2 = _default_k8s_factory(kubeconfig)
    client2.close()

    assert seen_contents == ["server-v1", "server-v2"]
