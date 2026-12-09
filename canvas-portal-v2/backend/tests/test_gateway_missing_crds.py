"""Gateway inventory on a Canvas where some gateway CRDs are not installed (issue #687).

Kubernetes answers 404 when the resource type itself does not exist, for
example HTTPRoute without the Gateway API CRDs or VirtualService without Istio.
That must read as "no resources of this type", not as a failure of the whole
inventory.
"""

import pytest
from kubernetes import client

from auth.models import AuthUser
from k8s.resources import apisixroutes, gateway_inventory, httproutes, virtualservices

USER = AuthUser(username="tester", email="tester@example.com")
EXPOSEDAPI = {
    "metadata": {"name": "demo-productcatalogmanagement", "namespace": "components"},
    "spec": {},
}


class _FakeCustomApi:
    """CustomObjectsApi stand-in: the listed groups answer 404, the rest 500 or items."""

    def __init__(self, missing_groups, status=404, exposedapis=()):
        self.missing_groups = set(missing_groups)
        self.status = status
        self.exposedapis = list(exposedapis)

    def _answer(self, group):
        if group in self.missing_groups:
            raise client.exceptions.ApiException(status=self.status, reason="Not Found")
        return {"items": self.exposedapis}

    def list_cluster_custom_object(self, group, version, plural, **kwargs):
        return self._answer(group)

    def list_namespaced_custom_object(self, group, version, namespace, plural, **kwargs):
        return self._answer(group)

    def get_namespaced_custom_object(self, group, version, namespace, plural, name, **kwargs):
        return self._answer(group)


def _install(monkeypatch, fake):
    for module in (httproutes, virtualservices, apisixroutes, gateway_inventory):
        if hasattr(module, "_get_custom_api"):
            monkeypatch.setattr(module, "_get_custom_api", lambda user, use_base_client=False: fake)
    monkeypatch.setattr(
        gateway_inventory, "_list_exposedapis", lambda user, namespace=None: fake.exposedapis
    )


@pytest.mark.parametrize("namespace", [None, "components"])
def test_list_httproutes_without_gateway_api_crds_is_empty(monkeypatch, namespace):
    _install(monkeypatch, _FakeCustomApi({httproutes.GATEWAY_GROUP}))
    assert httproutes.list_httproutes(namespace, USER) == []


@pytest.mark.parametrize("namespace", [None, "components"])
def test_list_virtualservices_without_istio_crds_is_empty(monkeypatch, namespace):
    _install(monkeypatch, _FakeCustomApi({virtualservices.ISTIO_GROUP}))
    assert virtualservices.list_virtualservices(namespace, USER) == []


def test_list_httproutes_still_raises_on_other_errors(monkeypatch):
    _install(monkeypatch, _FakeCustomApi({httproutes.GATEWAY_GROUP}, status=500))
    with pytest.raises(client.exceptions.ApiException):
        httproutes.list_httproutes(None, USER)


def test_list_virtualservices_still_raises_on_other_errors(monkeypatch):
    _install(monkeypatch, _FakeCustomApi({virtualservices.ISTIO_GROUP}, status=500))
    with pytest.raises(client.exceptions.ApiException):
        virtualservices.list_virtualservices(None, USER)


def test_httproute_lookup_without_gateway_api_crds_finds_nothing(monkeypatch):
    _install(monkeypatch, _FakeCustomApi({httproutes.GATEWAY_GROUP}))
    assert httproutes.get_httproute_for_exposedapi("demo", "components", USER) is None


def test_virtualservice_lookup_without_istio_crds_finds_nothing(monkeypatch):
    _install(monkeypatch, _FakeCustomApi({virtualservices.ISTIO_GROUP}))
    assert virtualservices.get_virtualservice_for_exposedapi("demo", "components", USER) is None


def test_inventory_without_any_gateway_crds_is_empty(monkeypatch):
    fake = _FakeCustomApi(
        {httproutes.GATEWAY_GROUP, virtualservices.ISTIO_GROUP, apisixroutes.APISIX_GROUP},
        exposedapis=[EXPOSEDAPI],
    )
    _install(monkeypatch, fake)
    assert gateway_inventory.list_gateway_inventory(USER) == []


def test_inventory_keeps_virtualservices_when_gateway_api_crds_are_missing(monkeypatch):
    virtualservice = {
        "metadata": {"name": "demo-productcatalogmanagement", "namespace": "components"},
        "spec": {"hosts": ["*"], "http": []},
    }

    class _IstioOnly(_FakeCustomApi):
        def _answer(self, group):
            if group == virtualservices.ISTIO_GROUP:
                return {"items": [virtualservice]}
            return super()._answer(group)

    fake = _IstioOnly({httproutes.GATEWAY_GROUP, apisixroutes.APISIX_GROUP}, exposedapis=[EXPOSEDAPI])
    _install(monkeypatch, fake)
    items = gateway_inventory.list_gateway_inventory(USER)
    assert [item["name"] for item in items] == ["demo-productcatalogmanagement"]


def test_related_bindings_without_any_gateway_crds_is_empty(monkeypatch):
    fake = _FakeCustomApi(
        {httproutes.GATEWAY_GROUP, virtualservices.ISTIO_GROUP, apisixroutes.APISIX_GROUP}
    )
    _install(monkeypatch, fake)
    assert (
        gateway_inventory.find_related_gateway_bindings_for_exposedapi("demo", "components", USER)
        == []
    )
