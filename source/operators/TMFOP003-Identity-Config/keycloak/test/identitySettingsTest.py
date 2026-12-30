"""Run with: pytest identitySettingsTest.py. It needs no cluster and no Keycloak."""

import os
import sys
from unittest import mock

import pytest
from kubernetes.client.rest import ApiException

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import identitySettings  # noqa: E402

ISSUER = "http://canvas-keycloak.canvas.svc.cluster.local:8083/auth/realms/odari"
WITHOUT_PORT = "http://canvas-keycloak.canvas.svc.cluster.local/auth/realms/odari"
OWNER = {
    "apiVersion": "oda.tmforum.org/v1",
    "kind": "IdentityConfig",
    "metadata": {"name": "r1-catalog", "namespace": "components", "uid": "u1"},
}


def settings(**kwargs):
    return identitySettings.identity_settings("r1-catalog", ISSUER, **kwargs)


def test_settings_have_addresses_in_the_cluster_and_both_forms_of_the_issuer():
    assert settings() == {
        "issuer": ISSUER + "," + WITHOUT_PORT,
        "jwks_uri": ISSUER + "/protocol/openid-connect/certs",
        "token_endpoint": ISSUER + "/protocol/openid-connect/token",
        "audience": "r1-catalog",
        "roles_claim": "resource_access.r1-catalog.roles",
    }


def test_additional_issuers_come_first_and_none_is_repeated():
    others = f"https://idp.example.com/realms/odari, {ISSUER},"
    assert settings(additional_issuers=others)["issuer"].split(",") == [
        "https://idp.example.com/realms/odari",
        ISSUER,
        WITHOUT_PORT,
    ]


def test_an_address_without_a_port_gives_one_issuer():
    result = identitySettings.identity_settings("c", "https://idp.example.com/realms/odari/")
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
    assert body["data"]["audience"] == "r1-catalog"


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


def test_sign_in_sends_browsers_to_the_address_where_they_reach_the_identity_provider():
    public = "https://idp.example.com/realms/odari"
    assert identitySettings.sign_in_settings(public + "/") == {
        "sign_in_issuer": public,
        "authorization_endpoint": public + "/protocol/openid-connect/auth",
        "end_session_endpoint": public + "/protocol/openid-connect/logout",
    }
