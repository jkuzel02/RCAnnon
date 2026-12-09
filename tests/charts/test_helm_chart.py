"""Offline helm lint and template security tests for charts/rcannon."""

from pathlib import Path
import shutil
import subprocess

import pytest
import yaml


CHART_DIR = Path(__file__).resolve().parents[2] / "charts" / "rcannon"
FORBIDDEN_RESOURCES = frozenset({
    "secrets", "pods/exec", "pods/proxy", "nodes/proxy", "*",
})
FORBIDDEN_VERBS = frozenset({
    "create", "update", "patch", "delete", "deletecollection", "*",
})


def _require_helm() -> str:
    helm = shutil.which("helm")
    if helm is None:
        pytest.skip("helm binary not installed")
    return helm


def _helm_template(*extra_args: str) -> list[dict]:
    helm = _require_helm()
    proc = subprocess.run(
        [helm, "template", "rcannon", str(CHART_DIR), *extra_args],
        check=True,
        capture_output=True,
        text=True,
    )
    return [doc for doc in yaml.safe_load_all(proc.stdout) if doc]


def _helm_template_fails(*extra_args: str) -> str:
    helm = _require_helm()
    proc = subprocess.run(
        [helm, "template", "rcannon", str(CHART_DIR), *extra_args],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0, "Expected helm template to fail"
    return proc.stderr + proc.stdout


def test_helm_lint_kubeconfig_and_incluster():
    helm = _require_helm()
    for args in (
        [
            "--set", "targetCluster.mode=kubeconfig",
            "--set", "targetCluster.kubeconfig.existingSecret=target-kube",
            "--set", "secrets.existingSecret=rcannon-creds",
            "--set", "rcannon.allowedNamespaces={demo}",
        ],
        [
            "--set", "targetCluster.mode=inCluster",
            "--set", "secrets.existingSecret=rcannon-creds",
            "--set", "rcannon.allowedNamespaces={demo,orders}",
        ],
    ):
        proc = subprocess.run(
            [helm, "lint", str(CHART_DIR), *args],
            check=False,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr


def test_kubeconfig_mode_separate_cluster_isolation():
    docs = _helm_template(
        "--set", "targetCluster.mode=kubeconfig",
        "--set", "targetCluster.kubeconfig.existingSecret=workload-kube",
        "--set", "secrets.existingSecret=rcannon-creds",
        "--set", "rcannon.allowedNamespaces={demo,payments}",
    )
    kinds = [d["kind"] for d in docs]
    assert "Role" not in kinds
    assert "RoleBinding" not in kinds
    assert "ClusterRole" not in kinds
    assert "ClusterRoleBinding" not in kinds

    sa = next(d for d in docs if d["kind"] == "ServiceAccount")
    assert sa["automountServiceAccountToken"] is False

    dep = next(d for d in docs if d["kind"] == "Deployment")
    pod_spec = dep["spec"]["template"]["spec"]
    assert pod_spec["automountServiceAccountToken"] is False
    assert pod_spec["securityContext"]["runAsNonRoot"] is True

    container = pod_spec["containers"][0]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]

    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["RCANNON_ENABLE_LOCAL_MCP"] == "false"
    assert env["RCANNON_K8S_IN_CLUSTER"] == "false"
    assert env["RCANNON_KUBECONFIG_FILE"] == "/etc/rcannon/kubeconfig"
    assert env["RCANNON_ALLOWED_NAMESPACES"] == "demo,payments"

    vols = {v["name"]: v for v in pod_spec["volumes"]}
    assert vols["kubeconfig"]["secret"]["secretName"] == "workload-kube"


def test_incluster_mode_rbac_is_strictly_readonly():
    docs = _helm_template(
        "--set", "targetCluster.mode=inCluster",
        "--set", "secrets.existingSecret=rcannon-creds",
        "--set", "rcannon.allowedNamespaces={demo,orders}",
    )
    roles = [d for d in docs if d["kind"] == "Role"]
    assert {r["metadata"]["namespace"] for r in roles} == {"demo", "orders"}

    for obj in docs:
        if obj["kind"] in ("Role", "ClusterRole"):
            for rule in obj["rules"]:
                assert not (FORBIDDEN_RESOURCES & set(rule["resources"]))
                assert not (FORBIDDEN_VERBS & set(rule["verbs"]))

    dep = next(d for d in docs if d["kind"] == "Deployment")
    container = dep["spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["RCANNON_K8S_IN_CLUSTER"] == "true"
    assert env["RCANNON_ENABLE_LOCAL_MCP"] == "false"
    assert "RCANNON_KUBECONFIG_FILE" not in env


def test_validation_rejects_default_token_missing_kubeconfig_and_mcp_ingress():
    err = _helm_template_fails(
        "--set", "targetCluster.mode=kubeconfig",
        "--set", "secrets.existingSecret=rcannon-creds",
        "--set", "rcannon.allowedNamespaces={demo}",
    )
    assert "existingSecret" in err

    err = _helm_template_fails(
        "--set", "targetCluster.mode=inCluster",
        "--set", "secrets.openaiApiKey=test-key",
        "--set", "secrets.apiToken=rcannon-local-test",
        "--set", "rcannon.allowedNamespaces={demo}",
    )
    assert "rcannon-local-test" in err

    err = _helm_template_fails(
        "--set", "targetCluster.mode=inCluster",
        "--set", "secrets.existingSecret=rcannon-creds",
        "--set", "rcannon.allowedNamespaces={demo}",
        "--set", "ingress.enabled=true",
        "--set", "ingress.hosts[0].host=rcannon.example.com",
        "--set", "ingress.hosts[0].paths[0].path=/mcp",
    )
    assert "/mcp" in err
