"""Unit tests for the Component status summary and optional dependent APIs (issue #663).

These tests need no Kubernetes cluster: they call the summary handler and the
normalize_apis helper directly.

Run from this folder with: pytest componentOperatorTest_SUMMARY.py
"""

import asyncio
import copy
import sys

sys.path.append("..")
from componentOperator import (  # noqa: E402
    is_dependentapi_required,
    normalize_apis,
    summary,
)

BODY = {"metadata": {"labels": {"oda.tmforum.org/componentName": "test-comp"}}}

# A Component status whose exposed APIs, identity config and secrets management
# are all done, so the deployment status depends only on the dependent APIs.
BASE_STATUS = {
    "coreAPIs": [
        {
            "name": "test-comp-productcatalogmanagement",
            "uid": "uid-exposed",
            "url": "http://localhost/test-comp/tmf-api/productCatalogManagement/v4",
            "ready": True,
        }
    ],
    "identityConfig": {"identityProvider": "Keycloak"},
    "securitySecretsManagement": {},
}


def depapi(name, ready=False, url=None, required=None):
    """Build a dependent API status entry; required=None leaves the flag out."""
    entry = {"name": name, "uid": f"uid-{name}", "ready": ready}
    if url is not None:
        entry["url"] = url
    if required is not None:
        entry["required"] = required
    return entry


def run_summary(**dependent_apis):
    status = copy.deepcopy(BASE_STATUS)
    status.update(dependent_apis)
    return asyncio.run(
        summary(
            meta={},
            spec={},
            status=status,
            body=BODY,
            namespace="components",
            labels={},
            name="test-comp",
        )
    )


def test_no_dependent_apis_is_complete():
    result = run_summary()
    assert result["deployment_status"] == "Complete"
    assert result["optionalDependentAPIsPending"] == 0


def test_unresolved_optional_dependent_api_does_not_block_complete():
    result = run_summary(
        coreDependentAPIs=[depapi("test-comp-optionalcatalog-v4", required=False)]
    )
    assert result["deployment_status"] == "Complete"
    assert result["optionalDependentAPIsPending"] == 1


def test_unresolved_required_dependent_api_blocks_complete():
    result = run_summary(
        coreDependentAPIs=[depapi("test-comp-catalog-v4", required=True)]
    )
    assert result["deployment_status"] == "In-Progress-DepApi"
    assert result["optionalDependentAPIsPending"] == 0


def test_missing_required_flag_defaults_to_required():
    result = run_summary(coreDependentAPIs=[depapi("test-comp-catalog-v4")])
    assert result["deployment_status"] == "In-Progress-DepApi"
    assert result["optionalDependentAPIsPending"] == 0


def test_ready_optional_does_not_stand_in_for_unready_required():
    result = run_summary(
        coreDependentAPIs=[
            depapi("test-comp-catalog-v4", required=True),
            depapi(
                "test-comp-optionalcatalog-v4",
                ready=True,
                url="http://localhost/other/tmf-api/productCatalogManagement/v4",
                required=False,
            ),
        ]
    )
    assert result["deployment_status"] == "In-Progress-DepApi"
    assert result["optionalDependentAPIsPending"] == 0


def test_ready_optional_with_ready_required_is_complete():
    result = run_summary(
        coreDependentAPIs=[
            depapi("test-comp-catalog-v4", ready=True, url="http://a/", required=True),
            depapi(
                "test-comp-optionalcatalog-v4",
                ready=True,
                url="http://b/",
                required=False,
            ),
        ]
    )
    assert result["deployment_status"] == "Complete"
    assert result["optionalDependentAPIsPending"] == 0
    assert result["coreDependentAPIsummary"] == "http://a/ http://b/ "


def test_all_segments_count_required_and_optional():
    result = run_summary(
        coreDependentAPIs=[
            depapi("test-comp-catalog-v4", ready=True, url="http://core/"),
            depapi("test-comp-optional-core-v4", required=False),
        ],
        managementDependentAPIs=[
            depapi("test-comp-optional-mgmt-v4", required=False),
        ],
        securityDependentAPIs=[
            depapi(
                "test-comp-permissions-v4",
                ready=True,
                url="http://sec/",
                required=True,
            ),
            depapi("test-comp-optional-sec-v4", required=False),
        ],
    )
    assert result["deployment_status"] == "Complete"
    assert result["optionalDependentAPIsPending"] == 3
    assert result["coreDependentAPIsummary"] == "http://core/ "
    assert result["managementDependentAPIsummary"] == ""
    assert result["securityDependentAPIsummary"] == "http://sec/ "


def test_unresolved_required_in_management_segment_blocks_complete():
    result = run_summary(
        coreDependentAPIs=[depapi("test-comp-optional-core-v4", required=False)],
        managementDependentAPIs=[depapi("test-comp-mgmt-v4")],
    )
    assert result["deployment_status"] == "In-Progress-DepApi"
    assert result["optionalDependentAPIsPending"] == 1


# A component-only Component, like the UC007-F003 test charts: no exposed APIs in
# any segment and no partyrole or userrolesandpermissions API, so identity config
# is done as soon as the Keycloak client exists.
COMPONENT_ONLY_STATUS = {
    "coreAPIs": [],
    "managementAPIs": [],
    "securityAPIs": [],
    "identityConfig": {"identityProvider": "Keycloak", "listenerRegistered": False},
    "securitySecretsManagement": {},
}


def run_component_only_summary(**dependent_apis):
    status = copy.deepcopy(COMPONENT_ONLY_STATUS)
    status.update(dependent_apis)
    return asyncio.run(
        summary(
            meta={},
            spec={},
            status=status,
            body=BODY,
            namespace="components",
            labels={},
            name="test-comp",
        )
    )


def test_component_only_with_unresolved_optional_dependent_api_is_complete():
    result = run_component_only_summary(
        coreDependentAPIs=[depapi("opt-optionalresourcecatalog-v4", required=False)]
    )
    assert result["deployment_status"] == "Complete"
    assert result["optionalDependentAPIsPending"] == 1


def test_component_only_with_unresolved_required_dependent_api_waits():
    result = run_component_only_summary(
        coreDependentAPIs=[depapi("req-unresolvedresourcecatalog-v4")]
    )
    assert result["deployment_status"] == "In-Progress-DepApi"
    assert result["optionalDependentAPIsPending"] == 0


def test_component_only_waits_for_identity_config():
    result = run_component_only_summary(
        identityConfig={"identityProvider": "Not set"},
        coreDependentAPIs=[depapi("opt-optionalresourcecatalog-v4", required=False)],
    )
    assert result["deployment_status"] != "Complete"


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
