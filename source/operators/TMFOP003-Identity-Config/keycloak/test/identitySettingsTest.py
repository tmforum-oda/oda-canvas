"""Run with: pytest identitySettingsTest.py. It needs no cluster and no Keycloak."""

import os
import sys
from unittest import mock

import pytest
from kubernetes.client.rest import ApiException

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import identitySettings  # noqa: E402

BASE = "http://canvas-keycloak.canvas.svc.cluster.local:8083/auth"
OWNER = {
    "apiVersion": "oda.tmforum.org/v1",
    "kind": "IdentityConfig",
    "metadata": {"name": "r1-catalog", "namespace": "components", "uid": "u1"},
}


def settings(**kwargs):
    return identitySettings.identity_settings("r1-catalog", BASE, "odari", **kwargs)


def test_settings_have_addresses_in_the_cluster_and_both_forms_of_the_issuer():
    assert settings() == {
        "issuer": BASE + "/realms/odari,http://canvas-keycloak.canvas.svc.cluster.local/auth/realms/odari",
        "jwks_uri": BASE + "/realms/odari/protocol/openid-connect/certs",
        "token_endpoint": BASE + "/realms/odari/protocol/openid-connect/token",
        "client_id": "r1-catalog",
        "audience": "r1-catalog",
        "roles_claim": "resource_access.{clientId}.roles",
    }


def test_public_issuers_come_first_and_none_is_repeated():
    public = f"https://idp.example.com/realms/odari, {BASE}/realms/odari,"
    assert settings(public_issuers=public)["issuer"].split(",") == [
        "https://idp.example.com/realms/odari",
        BASE + "/realms/odari",
        "http://canvas-keycloak.canvas.svc.cluster.local/auth/realms/odari",
    ]


def test_an_address_without_a_port_gives_one_issuer():
    result = identitySettings.identity_settings("c", "https://idp.example.com/", "odari")
    assert result["issuer"] == "https://idp.example.com/realms/odari"


def write(api):
    with mock.patch.object(identitySettings.kubernetes.client, "CoreV1Api", return_value=api):
        identitySettings.write_configmap(OWNER, "components", "r1-catalog", settings())


def test_the_configmap_belongs_to_the_identityconfig():
    api = mock.Mock()
    write(api)
    body = api.create_namespaced_config_map.call_args.kwargs["body"]
    assert body["metadata"]["name"] == "r1-catalog-identity"
    assert body["metadata"]["namespace"] == "components"
    assert [ref["uid"] for ref in body["metadata"]["ownerReferences"]] == ["u1"]
    assert body["data"]["client_id"] == "r1-catalog"


def test_an_existing_configmap_is_replaced():
    api = mock.Mock()
    api.create_namespaced_config_map.side_effect = ApiException(status=409)
    write(api)
    assert api.replace_namespaced_config_map.call_args.kwargs["name"] == "r1-catalog-identity"


def test_another_failure_is_a_runtime_error():
    api = mock.Mock()
    api.create_namespaced_config_map.side_effect = ApiException(status=403, reason="Forbidden")
    with pytest.raises(RuntimeError, match="403"):
        write(api)
    api.replace_namespaced_config_map.assert_not_called()
