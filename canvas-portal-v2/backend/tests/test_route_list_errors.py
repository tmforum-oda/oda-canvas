"""Route list errors in the gateway listers and lookups (issue #705).

Only a 404 means "no routes here". A 403 must reach `_call_with_fallback`, so the
Portal retries with its own service account, and other errors must propagate
instead of looking like an empty list.
"""

import pytest
from kubernetes import client

from auth.models import AuthUser
from k8s.resources import apisixroutes, httproutes

USER = AuthUser(username="tester", email="tester@example.com")


def _route(name, namespace, exposedapi=None):
    labels = {"oda.tmforum.org/exposedapi": exposedapi} if exposedapi else {}
    return {"metadata": {"name": name, "namespace": namespace, "labels": labels}}


class _FakeCustomApi:
    """Answers list calls per namespace: a status code raises, a list is returned as items.

    Get by name always answers 404, so lookups reach their fallback list call.
    """

    def __init__(self, answers, default=404):
        self.answers = answers
        self.default = default

    def list_namespaced_custom_object(self, group, version, namespace, plural, **kwargs):
        answer = self.answers.get(namespace, self.default)
        if isinstance(answer, int):
            raise client.exceptions.ApiException(status=answer, reason="error")
        return {"items": answer}

    def get_namespaced_custom_object(self, group, version, namespace, plural, name, **kwargs):
        raise client.exceptions.ApiException(status=404, reason="Not Found")


def _install(monkeypatch, module, user_api, base_api=None):
    base_api = base_api or user_api
    monkeypatch.setattr(
        module,
        "_get_custom_api",
        lambda user, use_base_client=False: base_api if use_base_client else user_api,
    )


def test_list_apisixroutes_skips_namespaces_answering_404(monkeypatch):
    route = _route("apisix-api-route-demo", "istio-ingress")
    _install(monkeypatch, apisixroutes, _FakeCustomApi({"istio-ingress": [route]}))
    assert apisixroutes.list_apisixroutes(USER) == [route]


def test_list_apisixroutes_falls_back_to_base_client_on_403(monkeypatch):
    route = _route("apisix-api-route-demo", "apisix")
    _install(
        monkeypatch,
        apisixroutes,
        _FakeCustomApi({}, default=403),
        _FakeCustomApi({"apisix": [route]}),
    )
    assert apisixroutes.list_apisixroutes(USER) == [route]


def test_list_apisixroutes_is_empty_when_base_client_is_also_denied(monkeypatch):
    _install(monkeypatch, apisixroutes, _FakeCustomApi({}, default=403))
    assert apisixroutes.list_apisixroutes(USER) == []


@pytest.mark.parametrize("namespace", [None, "apisix"])
def test_list_apisixroutes_raises_on_500(monkeypatch, namespace):
    _install(monkeypatch, apisixroutes, _FakeCustomApi({"apisix": 500}))
    with pytest.raises(client.exceptions.ApiException) as error:
        apisixroutes.list_apisixroutes(USER, namespace)
    assert error.value.status == 500


def test_apisixroute_lookup_finds_nothing_on_404(monkeypatch):
    _install(monkeypatch, apisixroutes, _FakeCustomApi({}))
    assert apisixroutes.get_apisixroute_for_exposedapi("demo", USER, "components") is None


def test_apisixroute_lookup_falls_back_to_base_client_on_403(monkeypatch):
    route = _route("custom-route", "apisix", exposedapi="demo")
    _install(
        monkeypatch,
        apisixroutes,
        _FakeCustomApi({}, default=403),
        _FakeCustomApi({"apisix": [route]}),
    )
    assert apisixroutes.get_apisixroute_for_exposedapi("demo", USER, "components") == route


def test_apisixroute_lookup_raises_on_500(monkeypatch):
    _install(monkeypatch, apisixroutes, _FakeCustomApi({"components": 500}))
    with pytest.raises(client.exceptions.ApiException) as error:
        apisixroutes.get_apisixroute_for_exposedapi("demo", USER, "components")
    assert error.value.status == 500


def test_httproute_lookup_finds_nothing_on_404(monkeypatch):
    _install(monkeypatch, httproutes, _FakeCustomApi({}))
    assert httproutes.get_httproute_for_exposedapi("demo", "components", USER) is None


def test_httproute_lookup_falls_back_to_base_client_on_403(monkeypatch):
    route = _route("custom-route", "components", exposedapi="demo")
    _install(
        monkeypatch,
        httproutes,
        _FakeCustomApi({}, default=403),
        _FakeCustomApi({"components": [route]}),
    )
    assert httproutes.get_httproute_for_exposedapi("demo", "components", USER) == route


def test_httproute_lookup_raises_on_500(monkeypatch):
    _install(monkeypatch, httproutes, _FakeCustomApi({"components": 500}))
    with pytest.raises(client.exceptions.ApiException) as error:
        httproutes.get_httproute_for_exposedapi("demo", "components", USER)
    assert error.value.status == 500
