"""Components are read at v1, where an API can hold its fields in `specification`."""

import pytest
from kubernetes import client

from auth.models import AuthUser
from k8s.resources import components, exposed_apis, gateway_inventory
from models.component import ComponentResponse
from routers import components as components_router

USER = AuthUser(username="tester", email="tester@example.com")

COMPONENT = {
    "apiVersion": "oda.tmforum.org/v1",
    "metadata": {"name": "r1-productcatalogmanagement", "namespace": "components"},
    "spec": {
        "componentMetadata": {
            "id": "TMFC001",
            "version": "0.0.1",
            "description": "Product catalog",
            "functionalBlock": "CoreCommerce",
        },
        "coreFunction": {
            "exposedAPIs": [
                {
                    "name": "productcatalogmanagement",
                    "specification": [
                        {"url": "https://example.com/v4.json", "implementation": "r1-v4", "path": "/r1/v4", "port": 8080},
                        {"url": "https://example.com/v5.json", "implementation": "r1-v5", "path": "/r1/v5", "port": 8081},
                    ],
                },
                {
                    "name": "productcatalogmcp",
                    "specification": [{"apiType": "mcp", "implementation": "r1-mcp", "path": "/r1/mcp", "port": 8080}],
                },
                {
                    "name": "promotionmanagement",
                    "implementation": "r1-promo",
                    "path": "/r1/promo",
                    "port": 8080,
                    "specification": [{"url": "https://example.com/promo.json"}],
                },
            ]
        },
        "managementFunction": {
            "exposedAPIs": [{"name": "metrics", "implementation": "r1-sm", "path": "/r1/metrics", "port": 4000}]
        },
        "securityFunction": {},
    },
    "status": {"summary/status": {"deployment_status": "Complete"}},
}


class _FakeCustomApi:
    """Records the API version of each call."""

    def __init__(self, versions):
        self.versions = versions

    def list_cluster_custom_object(self, group, version, plural, **kwargs):
        self.versions.append(version)
        return {"items": []}

    def list_namespaced_custom_object(self, group, version, namespace, plural, **kwargs):
        self.versions.append(version)
        return {"items": []}

    def get_namespaced_custom_object(self, group, version, namespace, plural, name, **kwargs):
        self.versions.append(version)
        return {}


@pytest.mark.parametrize("namespace", [None, "components"])
def test_components_and_exposed_apis_are_read_at_v1(monkeypatch, namespace):
    versions = []
    for module in (components, exposed_apis, gateway_inventory):
        monkeypatch.setattr(module, "get_impersonated_client", lambda user: None)
    monkeypatch.setattr(client, "CustomObjectsApi", lambda api_client: _FakeCustomApi(versions))

    if namespace:
        components.list_components_in_namespace(namespace, USER)
    else:
        components.list_components(USER)
    components.get_component("r1", "components", USER)
    exposed_apis.list_exposed_apis(USER, namespace)
    exposed_apis.get_exposed_api("r1", "components", USER)
    gateway_inventory._list_exposedapis(USER, namespace)

    assert versions == ["v1"] * 5


def test_component_summary_reads_component_metadata():
    component = ComponentResponse.from_k8s(COMPONENT)

    assert component.version == "0.0.1"
    assert component.description == "Product catalog"
    assert component.functionalBlock == "CoreCommerce"
    assert component.phase == "Complete"


def test_component_apis_returns_one_entry_per_version(monkeypatch):
    monkeypatch.setattr(components_router, "get_component", lambda name, namespace, user: COMPONENT)

    apis = components_router.get_component_apis("components", "r1-productcatalogmanagement", USER)

    core = [(a["name"], a["implementation"], a["path"], a["port"], a["specification"]) for a in apis["coreFunction"]]
    assert core == [
        ("productcatalogmanagement", "r1-v4", "/r1/v4", 8080, "https://example.com/v4.json"),
        ("productcatalogmanagement", "r1-v5", "/r1/v5", 8081, "https://example.com/v5.json"),
        ("productcatalogmcp", "r1-mcp", "/r1/mcp", 8080, ""),
        ("promotionmanagement", "r1-promo", "/r1/promo", 8080, "https://example.com/promo.json"),
    ]
    assert [(a["name"], a["port"], a["specification"]) for a in apis["managementFunction"]] == [("metrics", 4000, "")]
    assert apis["securityFunction"] == []


def test_split_api_versions_keeps_urls_without_their_own_fields():
    api = {"name": "a", "specification": [{"url": "u4", "path": "/v4"}, {"url": "u5"}]}

    assert components.split_api_versions(api) == [
        {"name": "a", "url": "u4", "path": "/v4", "specification": "u4, u5"}
    ]
