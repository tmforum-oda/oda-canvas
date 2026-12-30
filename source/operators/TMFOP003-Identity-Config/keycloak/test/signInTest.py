"""Run with: pytest signInTest.py. It needs no cluster and no Keycloak."""

import os
import sys
from unittest import mock

import pytest
from requests import HTTPError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import keycloakUtils  # noqa: E402

OWNER = "components/r1-ui"
SIGN_IN = {"redirectUris": ["https://host/ui/callback"], "postLogoutRedirectUris": ["https://host/ui/", "https://host/bye"]}


@pytest.fixture
def web():
    with mock.patch.object(keycloakUtils, "requests") as requests:
        requests.HTTPError = HTTPError
        yield requests


def client(**attributes):
    return {"id": "1", "clientId": "r1-ui", "attributes": attributes, "directAccessGrantsEnabled": True}


@pytest.mark.parametrize("mark", [keycloakUtils.OWNER_ATTRIBUTE, keycloakUtils.EARLIER_OWNER_ATTRIBUTE])
def test_the_client_is_only_for_people_and_only_for_these_addresses(web, mark):
    web.get.return_value.json.return_value = client(**{mark: OWNER, "kept": "yes"})
    keycloakUtils.Keycloak("http://kc").set_sign_in("1", SIGN_IN, OWNER, "t", "odari")
    sent = web.put.call_args.kwargs["json"]
    assert sent["redirectUris"] == ["https://host/ui/callback"]
    assert not sent["publicClient"] and not sent["directAccessGrantsEnabled"] and not sent["serviceAccountsEnabled"]
    assert sent["attributes"]["pkce.code.challenge.method"] == "S256"
    assert sent["attributes"]["post.logout.redirect.uris"] == "https://host/ui/##https://host/bye"
    assert sent["attributes"]["kept"] == "yes" and sent["attributes"][keycloakUtils.OWNER_ATTRIBUTE] == OWNER


@pytest.mark.parametrize("attributes", [{}, {keycloakUtils.OWNER_ATTRIBUTE: "other/r1-ui"}])
def test_the_client_of_something_else_is_neither_changed_nor_deleted(web, attributes):
    keycloak = keycloakUtils.Keycloak("http://kc")
    web.get.return_value.json.return_value = client(**attributes)
    with pytest.raises(keycloakUtils.NotOurClient):
        keycloak.set_sign_in("1", SIGN_IN, OWNER, "t", "odari")
    web.put.assert_not_called()
    web.get.return_value.json.return_value = [client(**attributes)]
    keycloak.del_client("r1-ui", "t", "odari", OWNER)
    web.delete.assert_not_called()
