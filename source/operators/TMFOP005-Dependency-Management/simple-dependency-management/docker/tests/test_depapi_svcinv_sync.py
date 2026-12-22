"""Unit tests for the Service Inventory registration of resolved DependentAPIs (issue #664).

They need no cluster and no canvas info service: the Kubernetes API and the Service
Inventory client are replaced with mocks.
"""

import asyncio
import os
import sys
from unittest import mock

import pytest
import requests
import requests_mock

try:
    import dependentApiSimpleOperator as op
except ModuleNotFoundError:
    # allow running the tests locally without setting PYTHONPATH
    sys.path.append(
        os.path.abspath(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "../src")
        )
    )
    import dependentApiSimpleOperator as op

from service_inventory_client import ServiceInventoryAPI

NAMESPACE = "components"
NAME = "poc-productordercaptureandvalidation-downstreamproductcatalog"
URL = "http://localhost/r-cat-productcatalogmanagement/tmf-api/productCatalogManagement/v4"
SVC_ID = "5406c1d2-8df8-4e35-bdfc-73548b8bffac"


def depapi(status=None):
    body = {
        "apiVersion": "oda.tmforum.org/v1",
        "kind": "DependentAPI",
        "metadata": {
            "name": NAME,
            "namespace": NAMESPACE,
            "labels": {
                "oda.tmforum.org/componentName": "poc-productordercaptureandvalidation"
            },
            "annotations": {"kopf.zalando.org/last-handled-configuration": "{}"},
        },
        "spec": {
            "name": "downstreamproductcatalog",
            "specification": {"url": "https://example.org/TMF620.json"},
        },
    }
    if status is not None:
        body["status"] = status
    return body


# the ExposedAPI that the DependentAPI is connected to
PROVIDER = {
    "metadata": {"name": "provider", "namespace": NAMESPACE},
    "spec": {"apiType": "openapi", "specification": depapi()["spec"]["specification"]},
    "status": {"implementation": {"ready": True}, "apiStatus": {"url": URL}},
}


@pytest.fixture
def k8s():
    api = mock.MagicMock()
    api.get_namespaced_custom_object.return_value = depapi()
    api.list_cluster_custom_object.return_value = {"items": [PROVIDER]}
    with mock.patch.object(op.kubernetes.client, "CustomObjectsApi", return_value=api):
        yield api


@pytest.fixture
def svc_inv():
    client = mock.MagicMock()
    client.list_services.return_value = []
    client.create_service.return_value = {"id": SVC_ID}
    with mock.patch.object(op, "cavas_info_instance", return_value=client):
        yield client


@pytest.fixture
def canvas_info_disabled():
    with mock.patch.object(op, "CANVAS_INFO_ENDPOINT", ""):
        yield


def patches(k8s):
    """The bodies sent to patch_namespaced_custom_object."""
    return [c.args[5] for c in k8s.patch_namespaced_custom_object.call_args_list]


def test_registration_succeeds_marks_ready(k8s, svc_inv):
    assert op.setDependentAPIStatus(None, NAMESPACE, NAME, URL) is True

    [patch] = patches(k8s)
    assert patch == {
        "status": {
            "depapiStatus": {
                "url": URL,
                "svcInvSync": "ok",
                "svcInvSyncMessage": None,
                "svcInvID": SVC_ID,
            },
            "implementation": {"ready": True},
        }
    }
    svc_inv.create_service.assert_called_once()
    assert svc_inv.create_service.call_args.kwargs["url"] == URL


def test_patch_changes_only_the_status(k8s, svc_inv):
    op.setDependentAPIStatus(None, NAMESPACE, NAME, URL)

    [patch] = patches(k8s)
    # the old code sent the whole object back, including kopf's annotations
    assert list(patch.keys()) == ["status"]


def test_registration_fails_writes_url_and_cause_and_stays_not_ready(k8s, svc_inv):
    svc_inv.list_services.side_effect = requests.exceptions.ConnectionError(
        "connection refused"
    )

    # must not raise: the retryServiceInventory timer does the retries
    assert op.setDependentAPIStatus(None, NAMESPACE, NAME, URL) is False

    [patch] = patches(k8s)
    status = patch["status"]
    assert status["implementation"] == {"ready": False}
    assert status["depapiStatus"]["url"] == URL
    assert status["depapiStatus"]["svcInvSync"] == "failed"
    assert status["depapiStatus"]["svcInvSyncMessage"] == (
        "ConnectionError: connection refused"
    )
    assert "svcInvID" not in status["depapiStatus"]


def test_failure_message_is_truncated(k8s, svc_inv):
    svc_inv.list_services.side_effect = ValueError("x" * 1000)

    op.setDependentAPIStatus(None, NAMESPACE, NAME, URL)

    [patch] = patches(k8s)
    message = patch["status"]["depapiStatus"]["svcInvSyncMessage"]
    assert len(message) == op.SVCINV_MESSAGE_MAX_LENGTH
    assert message.endswith("...")


def test_canvas_info_disabled_marks_ready_without_registration(
    k8s, svc_inv, canvas_info_disabled
):
    assert op.setDependentAPIStatus(None, NAMESPACE, NAME, URL) is True

    [patch] = patches(k8s)
    assert patch["status"]["implementation"] == {"ready": True}
    assert patch["status"]["depapiStatus"]["url"] == URL
    assert patch["status"]["depapiStatus"]["svcInvSync"] == "disabled"
    svc_inv.list_services.assert_not_called()
    svc_inv.create_service.assert_not_called()


FAILED_STATUS = {
    "depapiStatus": {
        "url": URL,
        "svcInvSync": "failed",
        "svcInvSyncMessage": "ConnectionError: connection refused",
    },
    "implementation": {"ready": False},
}


def run_timer(status):
    body = depapi(status)
    asyncio.run(
        op.retryServiceInventory(
            body=body, status=status, namespace=NAMESPACE, name=NAME
        )
    )


def test_timer_registers_once_canvas_info_is_back(k8s, svc_inv):
    run_timer(FAILED_STATUS)

    [patch] = patches(k8s)
    assert patch["status"]["implementation"] == {"ready": True}
    assert patch["status"]["depapiStatus"]["svcInvSync"] == "ok"
    assert patch["status"]["depapiStatus"]["svcInvID"] == SVC_ID
    # clears the message left by the failure
    assert patch["status"]["depapiStatus"]["svcInvSyncMessage"] is None


def test_timer_does_not_patch_while_the_failure_is_unchanged(k8s, svc_inv):
    svc_inv.list_services.side_effect = requests.exceptions.ConnectionError(
        "connection refused"
    )

    run_timer(FAILED_STATUS)

    assert patches(k8s) == []


def test_timer_updates_the_message_when_the_failure_changes(k8s, svc_inv):
    svc_inv.list_services.side_effect = ValueError("Unexpected http status code 500")

    run_timer(FAILED_STATUS)

    [patch] = patches(k8s)
    assert patch["status"]["depapiStatus"]["svcInvSyncMessage"] == (
        "ValueError: Unexpected http status code 500"
    )
    assert patch["status"]["implementation"] == {"ready": False}


@pytest.mark.parametrize(
    "status, expected",
    [
        (FAILED_STATUS, True),
        ({**FAILED_STATUS, "implementation": {"ready": True}}, False),
        (
            {
                "depapiStatus": {"url": URL, "svcInvSync": "ok"},
                "implementation": {"ready": True},
            },
            False,
        ),
        ({"depapiStatus": {"svcInvSync": "failed"}}, False),
        ({}, False),
    ],
)
def test_timer_runs_only_for_failed_registrations(status, expected):
    assert op.svcinv_retry_pending(status=status) is expected


def test_timer_does_not_run_when_canvas_info_disabled(canvas_info_disabled):
    assert op.svcinv_retry_pending(status=FAILED_STATUS) is False


DISABLED_STATUS = {
    "depapiStatus": {"url": URL, "svcInvSync": "disabled"},
    "implementation": {"ready": True},
}


def run_create_handler(status):
    asyncio.run(
        op.dependentApiCreate(
            meta={},
            spec=depapi()["spec"],
            status=status,
            body=depapi(status),
            namespace=NAMESPACE,
            labels={},
            name=NAME,
        )
    )


def test_resume_registers_a_dependency_made_ready_while_canvas_info_was_disabled(
    k8s, svc_inv
):
    run_create_handler(DISABLED_STATUS)

    [patch] = patches(k8s)
    assert patch["status"]["implementation"] == {"ready": True}
    assert patch["status"]["depapiStatus"]["svcInvSync"] == "ok"
    assert patch["status"]["depapiStatus"]["svcInvID"] == SVC_ID
    assert svc_inv.create_service.call_args.kwargs["url"] == URL


def test_resume_leaves_a_disabled_dependency_alone_while_canvas_info_is_disabled(
    k8s, svc_inv, canvas_info_disabled
):
    run_create_handler(DISABLED_STATUS)

    assert patches(k8s) == []
    svc_inv.list_services.assert_not_called()


def test_resume_leaves_a_registered_dependency_alone(k8s, svc_inv):
    run_create_handler(
        {
            "depapiStatus": {"url": URL, "svcInvSync": "ok", "svcInvID": SVC_ID},
            "implementation": {"ready": True},
        }
    )

    assert patches(k8s) == []
    svc_inv.list_services.assert_not_called()


def test_delete_does_not_raise_when_canvas_info_is_down(svc_inv):
    svc_inv.delete_service.side_effect = requests.exceptions.ConnectionError(
        "connection refused"
    )

    assert op.removeServiceInventory(None, SVC_ID) is False


def test_delete_skips_the_inventory_when_canvas_info_disabled(
    svc_inv, canvas_info_disabled
):
    assert op.removeServiceInventory(None, SVC_ID) is False
    svc_inv.delete_service.assert_not_called()


def test_delete_handler_completes_when_canvas_info_is_down(svc_inv):
    svc_inv.delete_service.side_effect = requests.exceptions.ConnectionError(
        "connection refused"
    )
    status = {"depapiStatus": {"url": URL, "svcInvID": SVC_ID, "svcInvSync": "ok"}}

    asyncio.run(
        op.dependentApiDelete(
            meta={},
            spec={},
            status=status,
            body=depapi(status),
            namespace=NAMESPACE,
            labels={},
            name=NAME,
        )
    )


def test_service_inventory_client_passes_the_timeout():
    with requests_mock.Mocker() as m:
        m.delete("http://info.test/service/1", status_code=204)
        assert ServiceInventoryAPI("http://info.test", timeout=7).delete_service("1")
        assert m.request_history[0].timeout == 7


def test_service_inventory_client_default_timeout_is_unchanged():
    with requests_mock.Mocker() as m:
        m.delete("http://info.test/service/1", status_code=204)
        ServiceInventoryAPI("http://info.test").delete_service("1")
        assert m.request_history[0].timeout is None


# A DependentAPI that is connected, but whose registration failed or whose entry can't be deleted

SPEC_CHANGE = (("change", ("spec", "specification", "url"), "old", "new"),)
CONNECTED_STATUS = {
    "depapiStatus": {"url": URL, "svcInvSync": "ok", "svcInvID": SVC_ID},
    "implementation": {"ready": True},
}


def update(status, found, diff=()):
    """Run the create/update handler. Found is the url of the provider that it finds, or None."""
    with mock.patch.object(op, "get_depapi_url", return_value=found) as search:
        asyncio.run(
            op.dependentApiCreate(
                meta={},
                spec={},
                status=status,
                body=depapi(status),
                namespace=NAMESPACE,
                labels={},
                name=NAME,
                diff=diff,
            )
        )
    return search


def test_failed_registration_is_repeated_without_a_new_search(k8s, svc_inv):
    search = update(FAILED_STATUS, "another-url")

    search.assert_not_called()
    [patch] = patches(k8s)
    assert patch["status"]["depapiStatus"]["url"] == URL
    assert patch["status"]["implementation"] == {"ready": True}


def test_failed_registration_becomes_ready_when_canvas_info_is_disabled(
    k8s, svc_inv, canvas_info_disabled
):
    update(FAILED_STATUS, None)

    [patch] = patches(k8s)
    assert patch["status"]["depapiStatus"]["svcInvSync"] == "disabled"
    assert patch["status"]["implementation"] == {"ready": True}


def test_failed_registration_is_dropped_when_the_specification_changes(k8s, svc_inv):
    """Otherwise the timer would register the provider of the old specification."""
    update(FAILED_STATUS, None, SPEC_CHANGE)

    [patch] = patches(k8s)
    assert patch == {
        "status": {"depapiStatus": None, "implementation": {"ready": False}}
    }


def test_disconnects_while_canvas_info_is_down_and_keeps_the_entry_id(k8s, svc_inv):
    svc_inv.delete_service.side_effect = requests.exceptions.ConnectionError("down")

    with pytest.raises(op.kopf.TemporaryError, match=SVC_ID):
        update(CONNECTED_STATUS, None, SPEC_CHANGE)

    [patch] = patches(k8s)
    assert patch["status"]["implementation"] == {"ready": False}
    # svcInvID isn't in the merge patch, so it stays
    assert patch["status"]["depapiStatus"] == {
        "url": None,
        "svcInvSync": None,
        "svcInvSyncMessage": None,
    }


ENTRY_LEFT = {"depapiStatus": {"svcInvID": SVC_ID}, "implementation": {"ready": False}}


def test_entry_that_was_left_is_deleted_by_the_retry(k8s, svc_inv):
    update(ENTRY_LEFT, None)

    svc_inv.delete_service.assert_called_once_with(SVC_ID, ignore_not_found=True)
    [patch] = patches(k8s)
    assert patch["status"]["depapiStatus"] is None


def test_entry_that_was_left_is_used_again_by_a_new_provider(k8s, svc_inv):
    svc_inv.list_services.return_value = [{"id": SVC_ID}]
    svc_inv.update_service.return_value = {"id": SVC_ID}

    update(ENTRY_LEFT, URL)

    svc_inv.delete_service.assert_not_called()
    [patch] = patches(k8s)
    assert patch["status"]["depapiStatus"]["svcInvID"] == SVC_ID
    assert patch["status"]["implementation"] == {"ready": True}


def test_failed_registration_is_dropped_when_its_provider_goes_away(k8s, svc_inv):
    """Otherwise the timer would register a url that doesn't work."""
    k8s.list_cluster_custom_object.return_value = {"items": []}

    update(FAILED_STATUS, None)

    [patch] = patches(k8s)
    assert patch == {
        "status": {"depapiStatus": None, "implementation": {"ready": False}}
    }


def test_failed_registration_moves_to_another_provider(k8s, svc_inv):
    k8s.list_cluster_custom_object.return_value = {"items": []}

    update(FAILED_STATUS, "another-url")

    [patch] = patches(k8s)
    assert patch["status"]["depapiStatus"]["url"] == "another-url"
    assert patch["status"]["implementation"] == {"ready": True}
