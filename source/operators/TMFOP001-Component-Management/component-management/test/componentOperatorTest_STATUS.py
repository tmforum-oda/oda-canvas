"""Unit tests for the Component deployment status (issue #725).

The Component status holds only status.summary/status.deployment_status, and the number of optional
DependentAPIs that aren't ready. Both are calculated from the status of the Component's child resources. These tests need no cluster:

    cd source/operators/TMFOP001-Component-Management/component-management/test
    pytest componentOperatorTest_STATUS.py
"""

import asyncio
import copy
import os
import sys
from unittest import mock

import pytest

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import componentOperator as co  # noqa: E402
from log_wrapper import LogWrapper  # noqa: E402

COMPONENT_NAME = "pc-productcatalogmanagement"
COMPONENT_UID = "821d73a9-c11b-44c9-be3f-da203f477955"
LABEL = "oda.tmforum.org/componentName"

TMF620_URL = "https://raw.githubusercontent.com/tmforum-apis/TMF620_ProductCatalog/master/TMF620-ProductCatalog-v4.0.0.swagger.json"
TMF622_URL = "https://raw.githubusercontent.com/tmforum-apis/TMF622_ProductOrder/master/TMF622-ProductOrder-v4.0.0.swagger.json"

CORE_API = f"{COMPONENT_NAME}-productcatalogmanagement-v4"
METRICS_API = f"{COMPONENT_NAME}-metrics"
CORE_DEPAPI = f"{COMPONENT_NAME}-productorder-v4"
MGMT_DEPAPI = f"{COMPONENT_NAME}-productcatalogmanagement-v4"


def make_component(secrets=False, management_dependent_api=False):
    """A Component with one core API, one metrics API and one core dependent API."""
    spec = {
        "coreFunction": {
            "exposedAPIs": [
                {
                    "name": "productcatalogmanagement",
                    "implementation": "pc-prodcatapiv4",
                    "path": "/pc/tmf-api/productCatalogManagement/v4",
                    "port": 8080,
                    "specification": [{"url": TMF620_URL, "version": "v4.0.0"}],
                }
            ],
            "dependentAPIs": [
                {
                    "name": "productorder",
                    "specification": [{"url": TMF622_URL, "version": "v4.0.0"}],
                }
            ],
        },
        "managementFunction": {
            "exposedAPIs": [
                {
                    "name": "metrics",
                    "apiType": "prometheus",
                    "implementation": "pc-metricsapi",
                    "path": "/pc/metrics",
                    "port": 4000,
                }
            ]
        },
        "securityFunction": {"canvasSystemRole": "Admin", "exposedAPIs": []},
    }
    if secrets:
        spec["securityFunction"]["secretsManagement"] = {"type": "sideCar"}
    if management_dependent_api:
        spec["managementFunction"]["dependentAPIs"] = [
            {
                "name": "productcatalogmanagement",
                "specification": [{"url": TMF620_URL, "version": "v4.0.0"}],
            }
        ]
    return {
        "apiVersion": "oda.tmforum.org/v1",
        "kind": "Component",
        "metadata": {
            "name": COMPONENT_NAME,
            "namespace": "components",
            "uid": COMPONENT_UID,
            "labels": {LABEL: COMPONENT_NAME},
        },
        "spec": spec,
        "status": {},
    }


def child(name, ready=True, component=COMPONENT_NAME, label=True, owner_uid=None):
    """A child resource whose readiness is in status.implementation.ready."""
    metadata = {"name": name, "namespace": "components"}
    if label:
        metadata["labels"] = {LABEL: component}
    if owner_uid:
        metadata["ownerReferences"] = [
            {"kind": "Component", "name": component, "uid": owner_uid}
        ]
    body = {"metadata": metadata}
    if ready is not None:
        body["status"] = {"implementation": {"ready": ready}}
    return body


def identity_config(provider="Keycloak", name=COMPONENT_NAME, owner_uid=None):
    body = child(name, ready=None, owner_uid=owner_uid)
    if provider is not None:
        body["status"] = {
            "identityConfig": {"identityProvider": provider, "listenerRegistered": True}
        }
    return body


def all_ready_children():
    """The children the Component operator created from the Component spec, all ready."""
    return {
        "ExposedAPI": [
            child(CORE_API, owner_uid=COMPONENT_UID),
            child(METRICS_API, owner_uid=COMPONENT_UID),
        ],
        "IdentityConfig": [identity_config(owner_uid=COMPONENT_UID)],
        "SecretsManagement": [],
        "DependentAPI": [child(CORE_DEPAPI, owner_uid=COMPONENT_UID)],
    }


# ------------------------------ stage transitions ------------------------------ #


def test_new_component_without_children_is_configuring_apis():
    assert co.calculateDeploymentStatus(make_component(), {}) == "In-Progress-CompCon"


def test_declared_api_not_created_yet_holds_compcon():
    children = all_ready_children()
    children["ExposedAPI"] = [child(CORE_API)]  # metrics API not created yet
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-CompCon"
    )


@pytest.mark.parametrize("ready", [False, None])
def test_api_not_ready_holds_compcon(ready):
    children = all_ready_children()
    children["ExposedAPI"] = [child(CORE_API), child(METRICS_API, ready=ready)]
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-CompCon"
    )


def test_apis_ready_without_identity_config_is_configuring_identity():
    children = all_ready_children()
    children["IdentityConfig"] = []
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-IDConfOp"
    )


@pytest.mark.parametrize("provider", [None, "", co.IDENTITY_PROVIDER_NOT_SET])
def test_identity_provider_not_set_holds_idconfop(provider):
    children = all_ready_children()
    children["IdentityConfig"] = [identity_config(provider)]
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-IDConfOp"
    )


def test_requested_secrets_management_not_ready_holds_secretman():
    children = all_ready_children()
    children["SecretsManagement"] = [child(COMPONENT_NAME, ready=False)]
    assert (
        co.calculateDeploymentStatus(make_component(secrets=True), children)
        == "In-Progress-SecretMan"
    )


def test_requested_secrets_management_not_created_holds_secretman():
    assert (
        co.calculateDeploymentStatus(make_component(secrets=True), all_ready_children())
        == "In-Progress-SecretMan"
    )


def test_dependent_api_not_ready_holds_depapi():
    children = all_ready_children()
    children["DependentAPI"] = [child(CORE_DEPAPI, ready=False)]
    assert (
        co.calculateDeploymentStatus(make_component(), children) == "In-Progress-DepApi"
    )


def test_management_dependent_api_counts():
    # the simple dependency operator only ever copied coreDependentAPIs readiness into the Component
    component = make_component(management_dependent_api=True)
    children = all_ready_children()
    assert co.calculateDeploymentStatus(component, children) == "In-Progress-DepApi"
    children["DependentAPI"].append(child(MGMT_DEPAPI))
    assert co.calculateDeploymentStatus(component, children) == "Complete"


@pytest.mark.parametrize(
    "segment", ["coreFunction", "managementFunction", "securityFunction"]
)
def test_dependent_api_of_every_segment_counts_in_both_directions(segment):
    component = {
        "metadata": {"name": COMPONENT_NAME, "uid": COMPONENT_UID},
        "spec": {segment: {"dependentAPIs": [{"name": "downstream"}]}},
    }
    for ready, expected in [
        (False, "In-Progress-DepApi"),
        (True, "Complete"),
        (False, "In-Progress-DepApi"),
    ]:
        children = {
            "DependentAPI": [child(f"{COMPONENT_NAME}-downstream", ready=ready)]
        }
        assert co.calculateDeploymentStatus(component, children) == expected


def test_all_children_ready_is_complete():
    assert (
        co.calculateDeploymentStatus(make_component(), all_ready_children())
        == "Complete"
    )


def test_secrets_management_ready_is_complete():
    children = all_ready_children()
    children["SecretsManagement"] = [child(COMPONENT_NAME)]
    assert (
        co.calculateDeploymentStatus(make_component(secrets=True), children)
        == "Complete"
    )


def test_api_that_stops_being_ready_moves_back_to_compcon():
    children = all_ready_children()
    assert co.calculateDeploymentStatus(make_component(), children) == "Complete"
    children["ExposedAPI"][0]["status"]["implementation"]["ready"] = False
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-CompCon"
    )


def test_stage_order_is_unchanged():
    assert [t.stage for t in co.CHILD_TYPES] + [co.DEPLOYMENT_COMPLETE] == [
        "In-Progress-CompCon",
        "In-Progress-IDConfOp",
        "In-Progress-SecretMan",
        "In-Progress-DepApi",
        "Complete",
    ]


# ------------------------------ which children count ------------------------------ #


def test_labelled_child_not_in_spec_counts():
    # an ExposedAPI packaged separately in the component's Helm chart (ADR-0022)
    children = all_ready_children()
    children["ExposedAPI"].append(child(f"{COMPONENT_NAME}-standalone-v4", ready=False))
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-CompCon"
    )


def test_child_owned_by_component_without_label_counts():
    children = all_ready_children()
    children["ExposedAPI"].append(
        child("unlabelled-api", ready=False, label=False, owner_uid=COMPONENT_UID)
    )
    assert (
        co.calculateDeploymentStatus(make_component(), children)
        == "In-Progress-CompCon"
    )


def test_children_of_other_components_are_ignored():
    children = all_ready_children()
    children["ExposedAPI"].append(
        child("other-api", ready=False, component="other-component")
    )
    children["DependentAPI"].append(
        child(
            "other-depapi",
            ready=False,
            component="other-component",
            owner_uid="other-uid",
        )
    )
    assert co.calculateDeploymentStatus(make_component(), children) == "Complete"


def test_component_name_of_child():
    assert co.componentNameOfChild(child("a")) == COMPONENT_NAME
    assert (
        co.componentNameOfChild(child("a", label=False, owner_uid="x"))
        == COMPONENT_NAME
    )
    assert co.componentNameOfChild(child("a", label=False)) is None


# ------------------------------ status patch ------------------------------ #


def test_status_patch_sets_deployment_status_of_new_component():
    assert co.buildStatusPatch(None, "In-Progress-CompCon", 0) == {
        "status": {
            "summary/status": {
                "deployment_status": "In-Progress-CompCon",
                "optionalDependentAPIsPending": 0,
            }
        }
    }


def test_status_patch_is_none_when_unchanged():
    summary = {"deployment_status": "Complete", "optionalDependentAPIsPending": 1}
    status = {"summary/status": summary, "kopf": {}}
    assert co.buildStatusPatch(status, "Complete", 1) is None


def test_status_patch_holds_only_what_changed():
    summary = {"deployment_status": "Complete", "optionalDependentAPIsPending": 1}
    assert co.buildStatusPatch({"summary/status": summary}, "Complete", 0) == {
        "status": {"summary/status": {"optionalDependentAPIsPending": 0}}
    }


def test_status_patch_removes_cached_child_status():
    # the status of a Component deployed with an earlier Canvas (see issue #725)
    status = {
        "coreAPIs": [{"name": CORE_API, "uid": "1", "ready": True}],
        "managementAPIs": [],
        "securityAPIs": [],
        "coreDependentAPIs": [],
        "managementDependentAPIs": [],
        "securityDependentAPIs": [],
        "securitySecretsManagement": {},
        "identityConfig": {"identityProvider": "Keycloak"},
        "identityConfig/status.summary/status.deployment_status": "unchanged",
        "publishedEvents": [],
        "subscribedEvents": [],
        "kopf": {"progress": {}},
        "summary/status": {
            "deployment_status": "Complete",
            "coreAPIsummary": "https://localhost/pc ",
            "developerUIsummary": "",
            "optionalDependentAPIsPending": 0,
        },
    }
    patch = co.buildStatusPatch(status, "Complete", 0)["status"]
    assert set(patch) == set(co.LEGACY_STATUS_KEYS) | {"summary/status"}
    assert all(patch[key] is None for key in co.LEGACY_STATUS_KEYS)
    assert patch["summary/status"] == {
        "coreAPIsummary": None,
        "developerUIsummary": None,
    }
    assert "kopf" not in patch


# ------------------------------ updateDeploymentStatus ------------------------------ #


def run_update(component, children):
    api = mock.MagicMock()
    api.get_namespaced_custom_object.return_value = copy.deepcopy(component)
    api.list_namespaced_custom_object.side_effect = (
        lambda group, version, namespace, plural: {
            "items": children.get(
                next(t.kind for t in co.CHILD_TYPES if t.plural == plural), []
            )
        }
    )
    with mock.patch.object(co.kubernetes.client, "CustomObjectsApi", return_value=api):
        result = asyncio.run(
            co.updateDeploymentStatus(LogWrapper(), "components", COMPONENT_NAME)
        )
    return result, api


def test_update_patches_component_when_status_changes():
    result, api = run_update(make_component(), all_ready_children())
    assert result == "Complete"
    api.patch_namespaced_custom_object.assert_called_once_with(
        "oda.tmforum.org",
        "v1",
        "components",
        "components",
        COMPONENT_NAME,
        {
            "status": {
                "summary/status": {
                    "deployment_status": "Complete",
                    "optionalDependentAPIsPending": 0,
                }
            }
        },
    )


def test_update_does_not_patch_when_status_unchanged():
    component = make_component()
    component["status"] = {
        "summary/status": {
            "deployment_status": "Complete",
            "optionalDependentAPIsPending": 0,
        }
    }
    result, api = run_update(component, all_ready_children())
    assert result == "Complete"
    api.patch_namespaced_custom_object.assert_not_called()


def test_update_ignores_component_being_deleted():
    component = make_component()
    component["metadata"]["deletionTimestamp"] = "2026-12-17T10:00:00Z"
    result, api = run_update(component, all_ready_children())
    assert result is None
    api.patch_namespaced_custom_object.assert_not_called()


# ------------------------------ spec changes ------------------------------ #


def test_apis_removed_from_spec_are_deleted_from_old_spec():
    old_spec = make_component()["spec"]
    new_spec = copy.deepcopy(old_spec)
    new_spec["managementFunction"]["exposedAPIs"] = []

    applied, deleted = [], []

    async def apply(logw, plural, version, namespace, resource, update_existing=True):
        applied.append(resource["metadata"]["name"])

    async def delete(logw, plural, version, namespace, name):
        deleted.append(name)

    def payload(api, component_name, segment):
        return {"metadata": {"name": co.build_exposedapi_name(component_name, api)}}

    with mock.patch.object(co, "applyChildResource", apply), mock.patch.object(
        co, "deleteChildResource", delete
    ), mock.patch.object(co, "constructAPIResourcePayload", payload):
        for segment in co.SEGMENTS:
            asyncio.run(
                co.processExposedAPIs(
                    LogWrapper(),
                    new_spec,
                    old_spec,
                    "components",
                    COMPONENT_NAME,
                    segment,
                )
            )

    assert applied == [CORE_API]
    assert deleted == [METRICS_API]


def test_handlers_store_nothing_in_component_status():
    async def noop(*args, **kwargs):
        return None

    with mock.patch.object(co, "processExposedAPIs", noop), mock.patch.object(
        co, "processDependentAPIs", noop
    ):
        component = make_component()
        for handler in (
            co.coreAPIs,
            co.managementAPIs,
            co.securityAPIs,
            co.coreDependentAPIs,
            co.managementDependentAPIs,
            co.securityDependentAPIs,
        ):
            result = asyncio.run(
                handler(
                    spec=component["spec"],
                    body=component,
                    namespace="components",
                    name=COMPONENT_NAME,
                    old=None,
                )
            )
            assert result is None


def test_unchanged_spec_from_kopf_deletes_nothing():
    """kopf passes body and spec as read-only Mapping views, not dicts.

    Reading them must work the same as reading plain dicts, or every child would look removed.
    """
    import kopf

    component = make_component()
    body = kopf.Body(copy.deepcopy(component))
    old = copy.deepcopy(component)

    applied, deleted = [], []

    async def apply(logw, plural, version, namespace, resource, update_existing=True):
        applied.append(resource["metadata"]["name"])

    async def delete(logw, plural, version, namespace, name):
        deleted.append(name)

    def payload(api, component_name, segment):
        return {"metadata": {"name": co.build_exposedapi_name(component_name, api)}}

    with mock.patch.object(co, "applyChildResource", apply), mock.patch.object(
        co, "deleteChildResource", delete
    ), mock.patch.object(co, "constructAPIResourcePayload", payload):
        for handler in (co.coreAPIs, co.managementAPIs, co.securityAPIs):
            asyncio.run(
                handler(
                    spec=body.spec,
                    body=body,
                    namespace="components",
                    name=COMPONENT_NAME,
                    old=old,
                )
            )

    assert deleted == []
    assert sorted(applied) == sorted([CORE_API, METRICS_API])


# ---------------------------- secrets management ---------------------------- #


@pytest.mark.parametrize(
    "declared_before,declared_now,expected",
    [
        (False, True, [("apply", COMPONENT_NAME)]),
        (True, True, [("apply", COMPONENT_NAME)]),
        # it used to look for sman_<component name>, so the SecretsManagement was never deleted
        (True, False, [("delete", COMPONENT_NAME)]),
        (False, False, []),
    ],
)
def test_secrets_management_follows_the_component(
    declared_before, declared_now, expected
):
    def component_with(declared):
        component = make_component()
        component["spec"].setdefault("securityFunction", {}).pop(
            "secretsManagement", None
        )
        if declared:
            component["spec"]["securityFunction"]["secretsManagement"] = {
                "type": "sideCar",
                "sideCar": {"port": 5000},
                "podSelector": {"name": "pc-*"},
            }
        return component

    calls = []

    async def apply(logw, plural, version, namespace, resource, **kwargs):
        assert plural == "secretsmanagements"
        calls.append(("apply", resource["metadata"]["name"]))

    async def delete(logw, plural, version, namespace, name):
        assert plural == "secretsmanagements"
        calls.append(("delete", name))

    def adopt(resource):
        resource["metadata"].update(
            name=COMPONENT_NAME,
            ownerReferences=[
                {"kind": "Component", "name": COMPONENT_NAME, "uid": COMPONENT_UID}
            ],
        )

    body = component_with(declared_now)
    with mock.patch.object(co, "applyChildResource", apply), mock.patch.object(
        co, "deleteChildResource", delete
    ), mock.patch.object(co.kopf, "adopt", adopt):
        asyncio.run(
            co.securitySecretsManagement(
                spec=body["spec"],
                body=body,
                namespace="components",
                name=COMPONENT_NAME,
                old=component_with(declared_before),
            )
        )
    assert calls == expected


# ------------------------- reinstalling a component ------------------------ #


def owned_child(uid, deleting=False):
    meta = {
        "name": CORE_API,
        "ownerReferences": [{"kind": "Component", "name": COMPONENT_NAME, "uid": uid}],
    }
    if deleting:
        meta["deletionTimestamp"] = "2026-12-17T11:48:05Z"
    return {"kind": "ExposedAPI", "metadata": meta, "spec": {"name": "x"}}


def test_child_being_deleted_is_stale():
    assert co.isStaleChild(owned_child("new", deleting=True), owned_child("new"))


def test_child_of_earlier_component_with_same_name_is_stale():
    assert co.isStaleChild(owned_child("old"), owned_child("new"))


def test_child_of_this_component_is_not_stale():
    assert not co.isStaleChild(owned_child("new"), owned_child("new"))


def test_child_without_component_owner_is_not_stale():
    standalone = {"metadata": {"name": CORE_API}, "spec": {}}
    assert not co.isStaleChild(standalone, owned_child("new"))


class FakeApi:
    """CustomObjectsApi that serves a sequence of reads: a dict, or None for 404."""

    def __init__(self, reads):
        self.reads = list(reads)
        self.created, self.patched = [], []

    def get_namespaced_custom_object(self, **kwargs):
        value = self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]
        if value is None:
            raise co.ApiException(status=404)
        return value

    def create_namespaced_custom_object(self, **kwargs):
        self.created.append(kwargs["body"]["metadata"]["name"])
        return kwargs["body"]

    def patch_namespaced_custom_object(self, **kwargs):
        self.patched.append(kwargs["name"])
        return kwargs["body"]


async def no_sleep(seconds):
    return None


def test_reinstalled_component_waits_for_old_child_then_creates_it():
    api = FakeApi([owned_child("old", deleting=True), owned_child("old"), None])
    with mock.patch.object(
        co.kubernetes.client, "CustomObjectsApi", return_value=api
    ), mock.patch.object(co.asyncio, "sleep", no_sleep):
        asyncio.run(
            co.applyChildResource(
                LogWrapper(), "exposedapis", "v1", "components", owned_child("new")
            )
        )
    assert api.created == [CORE_API]
    assert api.patched == []


def test_dependent_api_of_earlier_component_is_not_kept():
    api = FakeApi([owned_child("old"), None])
    with mock.patch.object(
        co.kubernetes.client, "CustomObjectsApi", return_value=api
    ), mock.patch.object(co.asyncio, "sleep", no_sleep):
        asyncio.run(
            co.applyChildResource(
                LogWrapper(),
                "dependentapis",
                "v1",
                "components",
                owned_child("new"),
                update_existing=False,
            )
        )
    assert api.created == [CORE_API]


def dependent_api_patches(existing, api, old_api=None):
    """Run processDependentAPIs for one declared dependent API that exists, and return the patches."""
    patches = []

    class RecordingApi(FakeApi):
        def patch_namespaced_custom_object(self, **kwargs):
            patches.append(kwargs["body"]["spec"])

    def adopt(resource):
        resource["metadata"].update(owned_child("new")["metadata"])

    spec = {"managementFunction": {"dependentAPIs": [api]}}
    fake = RecordingApi([existing])
    with mock.patch.object(
        co.kubernetes.client, "CustomObjectsApi", return_value=fake
    ), mock.patch.object(co.kopf, "adopt", adopt):
        asyncio.run(
            co.processDependentAPIs(
                LogWrapper(),
                spec,
                spec,
                "components",
                COMPONENT_NAME,
                "managementFunction",
            )
        )
    assert fake.created == []
    return patches


def declared(url, **fields):
    return {
        "name": "downstream",
        "apiType": "openapi",
        "specification": [{"url": url}],
        **fields,
    }


V400 = "https://example.com/TMF620-ProductCatalog-v4.0.0.swagger.json"
V401 = "https://example.com/TMF620-ProductCatalog-v4.0.1.swagger.json"


def existing_dependent_api(**fields):
    existing = owned_child("new")
    existing["spec"] = {
        "name": "downstream",
        "apiType": "openapi",
        "segment": "managementFunction",
        "required": True,
        "specification": {"url": V400, "version": "v4"},
        **fields,
    }
    return existing


def test_dependent_api_is_patched_when_its_specification_changes():
    (patch,) = dependent_api_patches(existing_dependent_api(), declared(V401))
    assert patch["specification"] == {"url": V401, "version": "v4"}


def test_dependent_api_is_patched_when_another_field_changes():
    existing = existing_dependent_api(resources=[{"name": "category"}])
    resources = [{"name": "catalog"}]
    (patch,) = dependent_api_patches(existing, declared(V400, resources=resources))
    assert patch["resources"] == resources


def test_fields_removed_from_the_component_are_removed_from_the_dependent_api():
    existing = existing_dependent_api(
        id="TMF620", specification={"url": V400, "version": "v4", "old": "x"}
    )
    (patch,) = dependent_api_patches(existing, declared(V400))
    assert patch["id"] is None
    assert patch["specification"] == {"url": V400, "version": "v4", "old": None}


def test_changed_required_flag_is_patched():
    (patch,) = dependent_api_patches(
        existing_dependent_api(), declared(V400, required=False)
    )
    assert patch["required"] is False


def test_unchanged_dependent_api_is_not_patched():
    assert dependent_api_patches(existing_dependent_api(), declared(V400)) == []


def test_dependent_api_packaged_separately_is_not_patched():
    adopted = existing_dependent_api()
    adopted["metadata"]["annotations"] = {co.ADOPTED_BY_ANNOTATION: "true"}
    assert dependent_api_patches(adopted, declared(V401)) == []
    not_adopted_yet = existing_dependent_api()
    del not_adopted_yet["metadata"]["ownerReferences"]
    assert dependent_api_patches(not_adopted_yet, declared(V401)) == []


def test_old_child_that_lingers_hands_back_to_kopf_to_retry():
    api = FakeApi([owned_child("old", deleting=True)])
    with mock.patch.object(
        co.kubernetes.client, "CustomObjectsApi", return_value=api
    ), mock.patch.object(co.asyncio, "sleep", no_sleep):
        with pytest.raises(co.kopf.TemporaryError):
            asyncio.run(
                co.applyChildResource(
                    LogWrapper(), "exposedapis", "v1", "components", owned_child("new")
                )
            )
    assert api.created == [] and api.patched == []


def test_existing_child_of_this_component_is_patched_not_recreated():
    current = owned_child("new")
    current["spec"] = {"name": "old-spec"}
    api = FakeApi([current])
    with mock.patch.object(co.kubernetes.client, "CustomObjectsApi", return_value=api):
        asyncio.run(
            co.applyChildResource(
                LogWrapper(), "exposedapis", "v1", "components", owned_child("new")
            )
        )
    assert api.patched == [CORE_API] and api.created == []


def test_operator_does_not_share_the_default_kopf_finalizer():
    """Watching the children must not strip the finalizer their own operators put on them."""
    import kopf

    settings = kopf.OperatorSettings()
    default = settings.persistence.finalizer
    co.configure(settings)
    assert settings.persistence.finalizer == co.OPERATOR_FINALIZER
    assert settings.persistence.finalizer != default


# ------------- sub-resources packaged separately in the Helm chart -------------- #


def make_slim_component():
    """A Component whose sub-resources are all packaged separately (ADR-0022): only metadata in its spec."""
    component = make_component()
    component["spec"] = {"componentMetadata": {"name": "productcatalogmanagement"}}
    return component


def test_slim_component_expects_no_identity_config_of_its_own():
    assert co.expectedIdentityConfigs({}, COMPONENT_NAME) == set()
    assert co.expectedIdentityConfigs(make_component()["spec"], COMPONENT_NAME) == {
        COMPONENT_NAME
    }


def test_slim_component_is_complete_when_its_labelled_children_are_ready():
    children = {
        "ExposedAPI": [child("pc-catalog"), child("pc-metrics")],
        "IdentityConfig": [identity_config(name="pc-identity")],
        "SecretsManagement": [],
        "DependentAPI": [child("pc-downstream")],
    }
    assert co.calculateDeploymentStatus(make_slim_component(), children) == "Complete"


def test_slim_component_waits_for_each_labelled_child():
    component = make_slim_component()
    cases = [
        ("ExposedAPI", child("pc-catalog", ready=False), "In-Progress-CompCon"),
        ("IdentityConfig", identity_config(provider=None), "In-Progress-IDConfOp"),
        (
            "SecretsManagement",
            child("pc-secrets", ready=False),
            "In-Progress-SecretMan",
        ),
        ("DependentAPI", child("pc-downstream", ready=False), "In-Progress-DepApi"),
    ]
    for kind, unready, stage in cases:
        children = {
            "ExposedAPI": [child("pc-catalog")],
            "IdentityConfig": [identity_config()],
            "SecretsManagement": [],
            "DependentAPI": [],
        }
        children[kind] = [unready]
        assert co.calculateDeploymentStatus(component, children) == stage, kind


class RecordingApi:
    """CustomObjectsApi that returns one IdentityConfig (or 404) and records writes."""

    def __init__(self, existing):
        self.existing = existing
        self.writes = []

    def get_namespaced_custom_object(self, **kwargs):
        if self.existing is None:
            raise co.ApiException(status=404)
        return copy.deepcopy(self.existing)

    def create_namespaced_custom_object(self, **kwargs):
        self.writes.append(("create", kwargs["body"]["metadata"]["name"]))
        return kwargs["body"]

    def patch_namespaced_custom_object(self, **kwargs):
        self.writes.append(("patch", kwargs["name"]))
        return kwargs["body"]


def run_identity_handler(component, api):
    with mock.patch.object(co.kubernetes.client, "CustomObjectsApi", return_value=api):
        return asyncio.run(
            co.identityConfig(
                meta=component["metadata"],
                spec=component["spec"],
                status={},
                body=component,
                namespace="components",
                labels=component["metadata"]["labels"],
                name=COMPONENT_NAME,
                old=None,
                new=None,
            )
        )


def test_handlers_of_one_change_run_on_the_same_version_of_the_component():
    """Otherwise a change that arrives between two handlers is recorded as handled, but never applied."""
    assert co.kopf.get_default_lifecycle() is co.kopf.lifecycles.all_at_once


def test_identity_handler_also_runs_for_a_component_that_starts_at_its_stage():
    """A Component without ExposedAPIs is at In-Progress-IDConfOp before kopf has finished with its
    creation. kopf sees no change of the status then, so an update handler alone would miss it.
    """
    handlers = [
        handler
        for handler in co.kopf.get_default_registry()._changing.get_all_handlers()
        if handler.fn is co.identityConfig
    ]
    assert {handler.value for handler in handlers} == {"In-Progress-IDConfOp"}
    reasons = {"resume" if h.initial else h.reason.value for h in handlers}
    assert reasons == {"create", "update", "resume"}


def test_identity_handler_creates_nothing_for_a_slim_component():
    api = RecordingApi(existing=None)
    assert run_identity_handler(make_slim_component(), api) is None
    assert api.writes == []


def test_identity_handler_leaves_a_chart_packaged_identity_config_alone():
    packaged = identity_config()
    packaged["spec"] = {"canvasSystemRole": "SomethingElse"}
    api = RecordingApi(existing=packaged)
    assert run_identity_handler(make_component(), api) is None
    assert api.writes == []


def test_identity_handler_updates_the_identity_config_it_created():
    own = identity_config()
    own["metadata"]["ownerReferences"] = [
        {"kind": "Component", "name": COMPONENT_NAME, "uid": COMPONENT_UID}
    ]
    own["spec"] = {"canvasSystemRole": "SomethingElse"}
    api = RecordingApi(existing=own)
    run_identity_handler(make_component(), api)
    assert api.writes == [("patch", COMPONENT_NAME)]


def test_identity_handler_waits_for_identity_config_of_earlier_component():
    leftover = identity_config()
    leftover["metadata"]["ownerReferences"] = [
        {"kind": "Component", "name": COMPONENT_NAME, "uid": "earlier-uid"}
    ]
    leftover["spec"] = {"canvasSystemRole": "Admin"}
    api = RecordingApi(existing=leftover)
    with pytest.raises(co.kopf.TemporaryError):
        run_identity_handler(make_component(), api)
    assert api.writes == []


# ---------------- adopting sub-resources packaged separately ---------------- #


def test_labelled_child_without_owner_is_adopted():
    packaged = child("pc-catalog")
    packaged["metadata"]["resourceVersion"] = "42"
    patch = co.adoptionPatch(packaged, make_component())
    assert patch["metadata"]["resourceVersion"] == "42"
    assert patch["metadata"]["annotations"] == {
        co.ADOPTED_BY_ANNOTATION: COMPONENT_NAME
    }
    (owner,) = patch["metadata"]["ownerReferences"]
    assert owner["kind"] == "Component"
    assert owner["name"] == COMPONENT_NAME
    assert owner["uid"] == COMPONENT_UID
    assert owner["controller"] is True


def test_adoption_keeps_existing_owners_and_controller():
    packaged = child("pc-catalog")
    other = {"kind": "Thing", "name": "x", "uid": "x-uid", "controller": True}
    packaged["metadata"]["ownerReferences"] = [other]
    owners = co.adoptionPatch(packaged, make_component())["metadata"]["ownerReferences"]
    assert owners[0] == other
    assert owners[1]["uid"] == COMPONENT_UID
    assert owners[1]["controller"] is False


def test_children_that_are_not_adopted():
    component = make_component()
    deleting = child("pc-catalog")
    deleting["metadata"]["deletionTimestamp"] = "2026-12-17T10:00:00Z"
    cases = {
        "created by the operator": child("pc-catalog", owner_uid=COMPONENT_UID),
        "of an earlier Component": child("pc-catalog", owner_uid="earlier-uid"),
        "of another Component": child("pc-catalog", component="other-component"),
        "without the label": child("pc-catalog", label=False),
        "being deleted": deleting,
    }
    for case, body in cases.items():
        assert co.adoptionPatch(body, component) is None, case


def test_update_adopts_separately_packaged_children_once():
    children = all_ready_children()
    children["ExposedAPI"].append(child("pc-catalog"))
    children["DependentAPI"].append(child("pc-downstream"))
    result, api = run_update(make_component(), children)
    assert result == "Complete"
    adopted = [
        (c.args[3], c.args[4])
        for c in api.patch_namespaced_custom_object.call_args_list
        if c.args[3] != "components"
    ]
    assert adopted == [
        ("exposedapis", "pc-catalog"),
        ("dependentapis", "pc-downstream"),
    ]


def test_adoption_conflict_does_not_stop_the_status_update():
    children = all_ready_children()
    children["ExposedAPI"].append(child("pc-catalog"))
    api_calls = []

    def patch(group, version, namespace, plural, name, body):
        api_calls.append(plural)
        if plural == "exposedapis":
            raise co.ApiException(status=409)

    api = mock.MagicMock()
    api.get_namespaced_custom_object.return_value = make_component()
    api.list_namespaced_custom_object.side_effect = (
        lambda group, version, namespace, plural: {
            "items": children.get(
                next(t.kind for t in co.CHILD_TYPES if t.plural == plural), []
            )
        }
    )
    api.patch_namespaced_custom_object.side_effect = patch
    with mock.patch.object(co.kubernetes.client, "CustomObjectsApi", return_value=api):
        result = asyncio.run(
            co.updateDeploymentStatus(LogWrapper(), "components", COMPONENT_NAME)
        )
    assert result == "Complete"
    assert api_calls == ["exposedapis", "components"]


def test_identity_handler_leaves_an_adopted_identity_config_alone():
    adopted = identity_config(owner_uid=COMPONENT_UID)
    adopted["metadata"]["annotations"] = {co.ADOPTED_BY_ANNOTATION: COMPONENT_NAME}
    adopted["spec"] = {"canvasSystemRole": "SomethingElse"}
    api = RecordingApi(existing=adopted)
    assert run_identity_handler(make_component(), api) is None
    assert api.writes == []


# ------------------------------ deleting a Component ------------------------------ #


def run_delete(component, children):
    """Run the componentDeleted handler against a fake API; return the result (or the exception) and the API."""
    api = mock.MagicMock()
    api.list_namespaced_custom_object.side_effect = (
        lambda group, version, namespace, plural: {
            "items": children.get(
                next(t.kind for t in co.CHILD_TYPES if t.plural == plural), []
            )
        }
    )
    with mock.patch.object(co.kubernetes.client, "CustomObjectsApi", return_value=api):
        try:
            result = asyncio.run(
                co.componentDeleted(
                    body=component, namespace="components", name=COMPONENT_NAME
                )
            )
        except co.kopf.TemporaryError as e:
            result = e
    return result, api


def deleting_component():
    component = make_component()
    component["metadata"]["deletionTimestamp"] = "2026-12-17T10:00:00Z"
    component["status"] = {"summary/status": {"deployment_status": "Complete"}}
    return component


def test_deleting_component_sets_deleting_and_deletes_every_child():
    children = all_ready_children()
    children["ExposedAPI"].append(child("pc-catalog"))  # packaged separately
    children["ExposedAPI"].append(child("other-api", component="other-component"))
    result, api = run_delete(deleting_component(), children)

    assert isinstance(result, co.kopf.TemporaryError)
    api.patch_namespaced_custom_object.assert_called_once_with(
        "oda.tmforum.org",
        "v1",
        "components",
        "components",
        COMPONENT_NAME,
        {"status": {"summary/status": {"deployment_status": "Deleting"}}},
    )
    deleted = sorted(
        (c.kwargs["plural"], c.kwargs["name"])
        for c in api.delete_namespaced_custom_object.call_args_list
    )
    assert deleted == sorted(
        [
            ("exposedapis", CORE_API),
            ("exposedapis", METRICS_API),
            ("exposedapis", "pc-catalog"),
            ("identityconfigs", COMPONENT_NAME),
            ("dependentapis", CORE_DEPAPI),
        ]
    )


def test_deleting_component_waits_for_children_already_being_deleted():
    terminating = child(CORE_API, owner_uid=COMPONENT_UID)
    terminating["metadata"]["deletionTimestamp"] = "2026-12-17T10:00:01Z"
    component = deleting_component()
    component["status"] = {"summary/status": {"deployment_status": "Deleting"}}
    result, api = run_delete(component, {"ExposedAPI": [terminating]})

    assert isinstance(result, co.kopf.TemporaryError)
    assert CORE_API in str(result)
    api.delete_namespaced_custom_object.assert_not_called()
    api.patch_namespaced_custom_object.assert_not_called()


def test_deleting_component_is_released_when_no_children_remain():
    others = {"ExposedAPI": [child("other-api", component="other-component")]}
    result, api = run_delete(deleting_component(), others)
    assert result is None
    api.delete_namespaced_custom_object.assert_not_called()


def test_status_is_not_recalculated_while_deleting():
    component = deleting_component()
    component["status"] = {"summary/status": {"deployment_status": "Deleting"}}
    children = all_ready_children()
    children["ExposedAPI"].append(child("pc-catalog"))
    result, api = run_update(component, children)
    assert result is None
    api.patch_namespaced_custom_object.assert_not_called()
