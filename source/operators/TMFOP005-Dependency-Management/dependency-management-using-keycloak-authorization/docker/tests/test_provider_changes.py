"""
A DependentAPI disconnects when its ExposedAPI is removed or isn't ready any more, and connects again
when the ExposedAPI comes back, if its component still has the role. No cluster or Keycloak needed.

Run: python -m pytest docker/tests
"""

import os
import sys

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import dependencyManagementKeycloakAuthzOperator as operator
import keycloakUtils

SPECIFICATION = {"url": "https://example.com/TMF620.json"}


def exposed_api(component, ready=True, **metadata):
    return {
        "metadata": {
            "name": f"{component}-api",
            "uid": f"uid-{component}",
            "labels": {operator.COMPONENT_NAME_LABEL: component},
            **metadata,
        },
        "spec": {"apiType": "openapi", "specification": SPECIFICATION},
        "status": {
            "implementation": {"ready": ready},
            "apiStatus": {"url": f"url-of-{component}"},
        },
    }


def dependent_api(connected_to=None, specification=SPECIFICATION):
    status = {}
    if connected_to:
        status = {
            "implementation": {"ready": True},
            "depapiStatus": {"url": f"url-of-{connected_to}", "svcInvID": "svc-1"},
        }
    return {
        "metadata": {
            "name": "pc-catalog-downstream",
            "namespace": "components",
            "uid": "uid-depapi",
            "labels": {operator.COMPONENT_NAME_LABEL: "pc-catalog"},
        },
        "spec": {"name": "downstream", "specification": specification},
        "status": status,
    }


class FakeK8s:
    def __init__(self, depapi, exposed_apis):
        self.depapi = depapi
        self.exposed_apis = exposed_apis
        self.patches = []

    def list_cluster_custom_object(self, group, version, plural):
        if plural == operator.DEPAPI_PLURAL:
            return {"items": [self.depapi]}
        if isinstance(self.exposed_apis, Exception):
            raise self.exposed_apis
        return {"items": self.exposed_apis}

    def patch_namespaced_custom_object(self, name, body, **kwargs):
        self.patches.append(body["status"])


class FakeKeycloak:
    def __init__(self, granted=()):
        self.granted = granted
        self.asked = []

    def has_client_role(self, token, realm, client_id, target_client_id):
        self.asked.append((client_id, target_client_id))
        return target_client_id in self.granted


@pytest.fixture
def inventory(monkeypatch):
    calls = []

    class FakeInventory:
        def delete_service(self, id, ignore_not_found):
            calls.append(("delete", id))
            return True

        def list_services(self, **kwargs):
            return []

        def create_service(self, url, **kwargs):
            calls.append(("create", url))
            return {"id": "svc-2"}

    monkeypatch.setattr(operator, "_canvas_info_instance", FakeInventory)
    return calls


def disconnect(k8s):
    operator._disconnect_from_lost_providers(operator.LogWrapper(), k8s)


def connect(k8s, keycloak, checked):
    operator._connect_to_ready_providers(
        operator.LogWrapper(), "token", keycloak, "realm", k8s, checked
    )


@pytest.mark.parametrize(
    "exposed_apis",
    [
        [],
        [exposed_api("r-catalog", ready=False)],
        [exposed_api("r-catalog", deletionTimestamp="2026-12-18T09:00:00Z")],
        [exposed_api("another")],
    ],
)
def test_disconnects_when_the_provider_goes_away(inventory, exposed_apis):
    k8s = FakeK8s(dependent_api(connected_to="r-catalog"), exposed_apis)
    disconnect(k8s)
    assert k8s.patches == [
        {
            "implementation": {"ready": False},
            "depapiStatus": {"url": None, "svcInvID": None},
        }
    ]
    assert inventory == [("delete", "svc-1")]


def test_changed_specification_disconnects_from_the_old_provider(inventory):
    depapi = dependent_api("r-catalog", {"url": "https://example.com/TMF620-v5.json"})
    k8s = FakeK8s(depapi, [exposed_api("r-catalog")])
    disconnect(k8s)
    assert [patch["implementation"] for patch in k8s.patches] == [{"ready": False}]


@pytest.mark.parametrize("connected_to", [None, "r-catalog"])
def test_leaves_the_other_dependent_apis_alone(inventory, connected_to):
    k8s = FakeK8s(dependent_api(connected_to), [exposed_api("r-catalog")])
    disconnect(k8s)
    assert k8s.patches == inventory == []


def test_failure_to_list_exposed_apis_disconnects_nothing(inventory):
    k8s = FakeK8s(dependent_api(connected_to="r-catalog"), ConnectionError("down"))
    with pytest.raises(ConnectionError):
        disconnect(k8s)
    assert k8s.patches == inventory == []


def test_connects_to_a_provider_that_the_component_has_a_role_for(inventory):
    k8s = FakeK8s(
        dependent_api(),
        [exposed_api("pc-catalog"), exposed_api("another"), exposed_api("r-catalog")],
    )
    keycloak = FakeKeycloak(granted=["pc-catalog", "r-catalog"])
    connect(k8s, keycloak, set())
    # never asks about the component's own API
    assert keycloak.asked == [("pc-catalog", "another"), ("pc-catalog", "r-catalog")]
    assert [patch["depapiStatus"]["url"] for patch in k8s.patches] == [
        "url-of-r-catalog"
    ]
    assert inventory == [("create", "url-of-r-catalog")]


def test_asks_keycloak_once_until_the_provider_comes_back(inventory):
    k8s = FakeK8s(dependent_api(), [exposed_api("r-catalog")])
    keycloak, checked = FakeKeycloak(), set()
    connect(k8s, keycloak, checked)
    connect(k8s, keycloak, checked)
    assert len(keycloak.asked) == 1
    k8s.exposed_apis = [exposed_api("r-catalog", ready=False)]
    connect(k8s, keycloak, checked)
    k8s.exposed_apis = [exposed_api("r-catalog")]
    connect(k8s, keycloak, checked)
    assert len(keycloak.asked) == 2
    assert k8s.patches == []


def test_connected_dependent_api_needs_no_role_check(inventory):
    k8s = FakeK8s(
        dependent_api(connected_to="r-catalog"),
        [exposed_api("another"), exposed_api("r-catalog")],
    )
    keycloak = FakeKeycloak(granted=["another"])
    connect(k8s, keycloak, set())
    assert keycloak.asked == k8s.patches == []


@pytest.mark.parametrize(
    "client,roles,account_status,expected",
    [
        ("pc-catalog", [{"name": "Admin"}], 200, True),
        ("pc-catalog", [], 200, False),
        ("pc-catalog", [], 400, False),  # no service account
        ("unknown", [], 200, False),
    ],
)
def test_has_client_role(monkeypatch, client, roles, account_status, expected):
    class Response:
        def __init__(self, body, status_code=200):
            self.body = body
            self.status_code = status_code

        def raise_for_status(self):
            assert self.status_code == 200

        def json(self):
            return self.body

    admin = "http://kc/admin/realms/odari"
    responses = {
        f"{admin}/clients": Response(
            [
                {"clientId": "pc-catalog", "id": "c1"},
                {"clientId": "r-catalog", "id": "c2"},
            ]
        ),
        f"{admin}/clients/c1/service-account-user": Response(
            {"id": "u1"}, account_status
        ),
        f"{admin}/users/u1/role-mappings/clients/c2": Response(roles),
    }
    monkeypatch.setattr(
        keycloakUtils.requests, "get", lambda url, headers: responses[url]
    )
    keycloak = keycloakUtils.Keycloak("http://kc")
    assert keycloak.has_client_role("token", "odari", client, "r-catalog") is expected
