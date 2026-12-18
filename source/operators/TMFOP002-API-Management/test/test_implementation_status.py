"""
The Istio, Kong and APISIX operators set an ExposedAPI to ready when at least one pod of its
implementation service is ready, and back to not ready when there is none left. No cluster needed.

Run in this folder, with pytest, kopf and kubernetes installed: pytest test
"""

import importlib
import os
import sys
import threading

import kopf
import pytest
from kubernetes.client.rest import ApiException

FOLDER = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for gateway in ("istio", "kong", "apache-apisix"):
    sys.path.append(os.path.join(FOLDER, gateway))

READY = {"conditions": {"ready": True}}
NOT_READY = {"conditions": {"ready": False}}


@pytest.fixture(
    params=[
        "apiOperatorIstio",
        "apiOperatorIstiowithKong",
        "apiOperatorIstiowithApisix",
    ]
)
def operator(request):
    return importlib.import_module(request.param)


class FakeCluster:
    """The ExposedAPIs and EndpointSlices of a namespace, in place of the Kubernetes client."""

    def __init__(self):
        self.apis = {}
        self.slices = {}
        self.patches = []
        self.failure = None

    def add_api(self, name, service, ready=None):
        self.apis[name] = {
            "metadata": {
                "name": name,
                "labels": {"oda.tmforum.org/componentName": "pc1"},
            },
            "spec": {"implementation": service},
            "status": {"apiStatus": {"url": f"https://localhost/{name}"}},
        }
        if ready is not None:
            self.apis[name]["status"]["implementation"] = {"ready": ready}

    def ready(self, name):
        return self.apis[name]["status"].get("implementation", {}).get("ready")

    def list_namespaced_custom_object(
        self, group, version, namespace, plural, label_selector=None
    ):
        assert namespace == "components"
        if plural == "exposedapis":
            return {"items": [dict(api) for api in self.apis.values()]}
        assert (group, version, plural) == (
            "discovery.k8s.io",
            "v1",
            "endpointslices",
        )
        label, service = label_selector.split("=")
        assert label == "kubernetes.io/service-name"
        return {"items": [{"endpoints": e} for e in self.slices.get(service, [])]}

    def patch_namespaced_custom_object(
        self, group, version, namespace, plural, name, body
    ):
        if self.failure:
            raise self.failure
        self.patches.append((name, body))
        status = self.apis[name]["status"]
        self.apis[name] = {**self.apis[name], "status": {**status, **body["status"]}}


@pytest.fixture
def cluster(operator, monkeypatch):
    fake = FakeCluster()
    monkeypatch.setattr(operator.kubernetes.client, "CustomObjectsApi", lambda: fake)
    return fake


def endpoints_change(operator, service="pc1-api"):
    operator.implementation_status(
        namespace="components", labels={"kubernetes.io/service-name": service}
    )


@pytest.mark.parametrize(
    "slices, ready",
    [
        ([[READY]], True),
        ([[NOT_READY, READY]], True),
        ([[NOT_READY], [READY]], True),
        ([[NOT_READY]], False),
        ([[]], False),
        ([None], False),
        ([], False),
        ([[{"conditions": {}}]], False),
    ],
    ids=[
        "ready pod",
        "one of two pods ready",
        "ready pod in the second slice",
        "pod not ready",
        "no pods",
        "endpoints is null",
        "no slices",
        "unknown",
    ],
)
@pytest.mark.parametrize("before", [None, True, False])
def test_api_follows_the_pods(operator, cluster, before, slices, ready):
    cluster.add_api("pc1-productcatalog", "pc1-api", before)
    cluster.slices["pc1-api"] = slices
    endpoints_change(operator)
    assert cluster.ready("pc1-productcatalog") is ready
    assert len(cluster.patches) == (0 if before is ready else 1)


def test_patch_changes_only_the_implementation_status(operator, cluster):
    cluster.add_api("pc1-productcatalog", "pc1-api", True)
    endpoints_change(operator)
    assert cluster.patches == [
        ("pc1-productcatalog", {"status": {"implementation": {"ready": False}}})
    ]


def test_all_apis_of_the_service_change_and_no_others(operator, cluster):
    cluster.add_api("pc1-v4", "pc1-api", True)
    cluster.add_api("pc1-v5", "pc1-api", True)
    cluster.add_api("pc1-metrics", "pc1-metrics", True)
    endpoints_change(operator)
    assert [cluster.ready(n) for n in ("pc1-v4", "pc1-v5", "pc1-metrics")] == [
        False,
        False,
        True,
    ]


def test_service_without_an_api_is_ignored(operator, cluster):
    cluster.add_api("pc1-productcatalog", "pc1-api", True)
    endpoints_change(operator, "pc1-mongodb")
    assert cluster.patches == []


def test_slice_that_belongs_to_no_service_is_ignored(operator, cluster):
    operator.implementation_status(namespace="components", labels={})
    operator.implementation_removed(namespace="components", labels={})
    assert cluster.patches == []


def test_removed_slice_makes_the_api_not_ready(operator, cluster):
    cluster.add_api("pc1-productcatalog", "pc1-api", True)
    operator.implementation_removed(
        namespace="components", labels={"kubernetes.io/service-name": "pc1-api"}
    )
    assert cluster.ready("pc1-productcatalog") is False


def test_new_api_and_operator_start_read_the_current_state(operator, cluster):
    cluster.add_api("pc1-productcatalog", "pc1-api", True)
    operator.exposedapi_implementation_status(
        spec={"implementation": "pc1-api"}, namespace="components"
    )
    assert cluster.ready("pc1-productcatalog") is False


def test_handler_retries_when_kubernetes_refuses_the_patch(operator, cluster):
    cluster.add_api("pc1-productcatalog", "pc1-api", True)
    cluster.failure = ApiException(status=500, reason="Internal error")
    with pytest.raises(kopf.TemporaryError):
        endpoints_change(operator)
    cluster.failure = None
    endpoints_change(operator)
    assert cluster.ready("pc1-productcatalog") is False


def test_older_reading_does_not_overwrite_a_newer_one(operator, cluster, monkeypatch):
    """The pod becomes ready just after the first handler has read that it isn't."""
    cluster.add_api("pc1-productcatalog", "pc1-api", True)
    read, go_on = threading.Event(), threading.Event()
    is_ready = operator.isImplementationReady

    def slow_first_reading(*args):
        ready = is_ready(*args)
        if not read.is_set():
            read.set()
            assert go_on.wait(5)
        return ready

    monkeypatch.setattr(operator, "isImplementationReady", slow_first_reading)
    first = threading.Thread(target=endpoints_change, args=(operator,))
    first.start()
    assert read.wait(5)
    cluster.slices["pc1-api"] = [[READY]]
    second = threading.Thread(target=endpoints_change, args=(operator,))
    second.start()
    second.join(0.2)
    go_on.set()
    first.join(5)
    second.join(5)
    assert cluster.ready("pc1-productcatalog") is True
