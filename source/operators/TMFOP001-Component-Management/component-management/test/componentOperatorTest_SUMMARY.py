"""Unit tests for optional dependent APIs (issue #663).

Only required DependentAPIs hold a Component at In-Progress-DepApi. The Component status reports how
many optional ones aren't ready. These tests need no Kubernetes cluster.

Run from this folder with: pytest componentOperatorTest_SUMMARY.py
"""

import os
import sys

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from componentOperator import (  # noqa: E402
    calculateDeploymentStatus,
    countPendingOptionalDependentAPIs,
    is_dependentapi_required,
    normalize_apis,
)

COMPONENT_NAME = "test-comp"


def resource(name, spec=None, status=None):
    """A child resource of the Component."""
    return {
        "metadata": {
            "name": name,
            "labels": {"oda.tmforum.org/componentName": COMPONENT_NAME},
        },
        "spec": spec or {},
        "status": status or {},
    }


def depapi(name, ready=False, required=None, segment="coreFunction"):
    """Build a DependentAPI; required=None leaves the flag out."""
    spec = {"segment": segment}
    if required is not None:
        spec["required"] = required
    return resource(name, spec, {"implementation": {"ready": ready}})


def run_status(*dependent_apis, exposed_api=True, identity_provider="Keycloak"):
    """The deployment status and the number of pending optional DependentAPIs of a Component whose
    ExposedAPI and IdentityConfig are ready, so that they depend only on its DependentAPIs.
    """
    component = {
        "metadata": {"name": COMPONENT_NAME},
        "spec": {"securityFunction": {"canvasSystemRole": "Admin"}},
    }
    ready = {"implementation": {"ready": True}}
    children = {
        "ExposedAPI": [resource("test-comp-catalog", status=ready)] * exposed_api,
        "IdentityConfig": [
            resource(
                COMPONENT_NAME,
                status={"identityConfig": {"identityProvider": identity_provider}},
            )
        ],
        "DependentAPI": list(dependent_apis),
    }
    return (
        calculateDeploymentStatus(component, children),
        countPendingOptionalDependentAPIs(component, children),
    )


def test_no_dependent_apis_is_complete():
    assert run_status() == ("Complete", 0)


def test_unresolved_optional_dependent_api_does_not_block_complete():
    api = depapi("test-comp-optionalcatalog-v4", required=False)
    assert run_status(api) == ("Complete", 1)


def test_unresolved_required_dependent_api_blocks_complete():
    api = depapi("test-comp-catalog-v4", required=True)
    assert run_status(api) == ("In-Progress-DepApi", 0)


def test_missing_required_flag_defaults_to_required():
    assert run_status(depapi("test-comp-catalog-v4")) == ("In-Progress-DepApi", 0)


def test_ready_optional_does_not_stand_in_for_unready_required():
    assert run_status(
        depapi("test-comp-catalog-v4", required=True),
        depapi("test-comp-optionalcatalog-v4", ready=True, required=False),
    ) == ("In-Progress-DepApi", 0)


def test_ready_optional_with_ready_required_is_complete():
    assert run_status(
        depapi("test-comp-catalog-v4", ready=True, required=True),
        depapi("test-comp-optionalcatalog-v4", ready=True, required=False),
    ) == ("Complete", 0)


def test_all_segments_count_required_and_optional():
    management, security = "managementFunction", "securityFunction"
    assert run_status(
        depapi("test-comp-catalog-v4", ready=True),
        depapi("test-comp-optional-core-v4", required=False),
        depapi("test-comp-optional-mgmt-v4", required=False, segment=management),
        depapi("test-comp-permissions-v4", True, required=True, segment=security),
        depapi("test-comp-optional-sec-v4", required=False, segment=security),
    ) == ("Complete", 3)


def test_unresolved_required_in_management_segment_blocks_complete():
    assert run_status(
        depapi("test-comp-optional-core-v4", required=False),
        depapi("test-comp-mgmt-v4", segment="managementFunction"),
    ) == ("In-Progress-DepApi", 1)


def test_optional_dependent_api_of_another_component_is_not_counted():
    other = depapi("other-optionalcatalog-v4", required=False)
    other["metadata"]["labels"]["oda.tmforum.org/componentName"] = "other"
    assert run_status(other) == ("Complete", 0)


# A component-only Component, like the UC007-F003 test charts: no exposed APIs.


def test_component_only_with_unresolved_optional_dependent_api_is_complete():
    api = depapi("opt-optionalresourcecatalog-v4", required=False)
    assert run_status(api, exposed_api=False) == ("Complete", 1)


def test_component_only_with_unresolved_required_dependent_api_waits():
    api = depapi("req-unresolvedresourcecatalog-v4")
    assert run_status(api, exposed_api=False) == ("In-Progress-DepApi", 0)


def test_component_only_waits_for_identity_config():
    api = depapi("opt-optionalresourcecatalog-v4", required=False)
    status, _ = run_status(api, exposed_api=False, identity_provider="Not set")
    assert status == "In-Progress-IDConfOp"


def test_is_dependentapi_required_defaults():
    assert is_dependentapi_required({}) is True
    assert is_dependentapi_required({"required": None}) is True
    assert is_dependentapi_required({"required": True}) is True
    assert is_dependentapi_required({"required": False}) is False


def test_normalize_apis_keeps_required_for_every_version():
    dependent_apis = [
        {
            "name": "downstreamresourcecatalog",
            "apiType": "openapi",
            "required": False,
            "specification": [
                {
                    "url": "https://example.com/TMF634-ResourceCatalog-v4.0.0.swagger.json"
                },
                {"url": "https://example.com/TMF634-ResourceCatalog-v5.0.0.oas.yaml"},
            ],
        },
        {
            "name": "downstreamproductcatalog",
            "apiType": "openapi",
            "specification": [
                {"url": "https://example.com/TMF620-ProductCatalog-v4.0.0.swagger.json"}
            ],
        },
    ]
    normalized = normalize_apis(dependent_apis, "dependent")
    by_name = {}
    for entry in normalized:
        by_name.setdefault(entry["name"], []).append(entry)

    assert len(by_name["downstreamresourcecatalog"]) == 2
    for entry in by_name["downstreamresourcecatalog"]:
        assert entry["required"] is False
    assert "required" not in by_name["downstreamproductcatalog"][0]
    assert is_dependentapi_required(by_name["downstreamproductcatalog"][0])


def test_normalize_apis_leaves_exposed_apis_unchanged():
    exposed_apis = [
        {
            "name": "productcatalogmanagement",
            "apiType": "openapi",
            "required": True,
            "path": "/test-comp/tmf-api/productCatalogManagement/v4",
            "port": 8080,
            "implementation": "test-comp-prodcatapi",
            "specification": [
                {"url": "https://example.com/TMF620-ProductCatalog-v4.0.0.swagger.json"}
            ],
        }
    ]
    normalized = normalize_apis(exposed_apis, "exposed")
    assert len(normalized) == 1
    assert "required" not in normalized[0]
