"""
A DependentAPI only ever connects to an ExposedAPI on another component. No cluster needed.

Run: python -m pytest docker/tests
"""

import os
import sys

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import dependencyManagementKeycloakAuthzOperator as operator

SPECIFICATION = {"url": "https://example.com/TMF620.json"}
DEPENDENT_API = {
    "metadata": {"name": "pc-catalog-downstream", "namespace": "components"},
    "spec": {"name": "downstream", "specification": SPECIFICATION},
}


class FakeK8s:
    """Every component exposes a ready API that matches DEPENDENT_API."""

    def list_cluster_custom_object(self, label_selector, **kwargs):
        component = label_selector.split("=")[1]
        return {
            "items": [
                {
                    "spec": {"apiType": "openapi", "specification": SPECIFICATION},
                    "status": {
                        "implementation": {"ready": True},
                        "apiStatus": {"url": f"url-of-{component}"},
                    },
                }
            ]
        }


@pytest.fixture
def changes(monkeypatch):
    changes = []
    monkeypatch.setattr(
        operator,
        "_set_dependent_api_ready",
        lambda logw, depapi, url, k8s: changes.append(("ready", url)),
    )
    monkeypatch.setattr(
        operator,
        "_set_dependent_api_not_ready",
        lambda logw, depapi, k8s: changes.append(("not ready", None)),
    )
    return changes


@pytest.mark.parametrize(
    "operation,target,expected",
    [
        ("CREATE", "pc-catalog", []),
        ("UPDATE", "pc-catalog", []),
        ("DELETE", "pc-catalog", []),
        ("CREATE", "r-catalog", [("ready", "url-of-r-catalog")]),
        ("DELETE", "r-catalog", [("not ready", None)]),
    ],
)
def test_role_on_own_client_never_matches(changes, operation, target, expected):
    operator._process_depapi_matches(
        operator.LogWrapper(),
        operation,
        "pc-catalog",
        target,
        [DEPENDENT_API],
        FakeK8s(),
    )
    assert changes == expected
