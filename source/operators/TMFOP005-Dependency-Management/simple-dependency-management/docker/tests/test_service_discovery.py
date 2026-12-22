"""
A DependentAPI connects to a ready ExposedAPI on another component, and never to one on its own
component. If there is none, it waits for the event of an ExposedAPI that becomes ready. It disconnects
when the ExposedAPI that it is connected to is removed or isn't ready any more. No cluster needed.
"""

import asyncio
import os
import sys

import kopf
import pytest

try:
    import dependentApiSimpleOperator as operator
except ModuleNotFoundError:
    # allow running locally without setting PYTHONPATH
    sys.path.append(
        os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
    )
    import dependentApiSimpleOperator as operator

import component_reg_client  # noqa: E402

SPEC = "https://example.com/TMF620.json"
LOCAL = "http://local-compreg"
UPSTREAM = "http://global-compreg"


def registered(component_id, status="available"):
    component = component_id.split(":")[-1]
    return {
        "name": f"{component}-productcatalogmanagement-v4",
        "resourceStatus": status,
        "resourceCharacteristic": [{"name": "url", "value": f"url-of-{component_id}"}],
        "resourceRelationship": [
            {"relationshipType": "exposedBy", "resource": {"id": component_id}}
        ],
    }


def use_registries(monkeypatch, apis, upstreams=None, unreachable=()):
    class FakeClient:
        def __init__(self, url, strict=False):
            self.url = url
            self.strict = strict

        def find_exposed_apis(self, spec):
            if self.url in unreachable:
                if self.strict:
                    raise ConnectionError(self.url)
                return []
            return apis.get(self.url, []) if spec == SPEC else []

        def get_upstream_sources(self):
            return (upstreams or {}).get(self.url, {})

    monkeypatch.setattr(operator, "get_expapi", lambda: {"items": []})
    monkeypatch.setattr(operator, "COMPONENT_REGISTRY_URL", LOCAL)
    monkeypatch.setattr(operator, "ComponentRegistryClient", FakeClient)


def discover(component):
    return operator.service_discovery(operator.LogWrapper(), SPEC, component)


def test_own_api_never_matches(monkeypatch):
    use_registries(monkeypatch, {LOCAL: [registered("self:pc-catalog")]})
    assert discover("pc-catalog") is None


def test_apis_of_this_canvas_in_a_registry_never_match(monkeypatch):
    """The registry may still have one that was just removed. Its ExposedAPI resource decides."""
    use_registries(
        monkeypatch,
        {
            LOCAL: [registered("self:r-catalog")],
            UPSTREAM: [registered("canvas-a:r-catalog")],
        },
        {LOCAL: {UPSTREAM: "canvas-a"}},
    )
    assert discover("pc-catalog") is None


def test_own_api_that_is_not_ready_does_not_block_another_canvas(monkeypatch):
    use_registries(
        monkeypatch,
        {
            LOCAL: [
                registered("self:pc-catalog", status="standby"),
                registered("canvas-b:r-catalog"),
            ]
        },
    )
    assert discover("pc-catalog") == "url-of-canvas-b:r-catalog"


def test_unchanged_ids_in_an_upstream_registry_can_be_another_canvas(monkeypatch):
    use_registries(
        monkeypatch,
        {UPSTREAM: [registered("self:r-catalog")]},
        {LOCAL: {UPSTREAM: None}},
    )
    assert discover("pc-catalog") == "url-of-self:r-catalog"


def test_own_api_in_an_upstream_registry_never_matches(monkeypatch):
    use_registries(
        monkeypatch,
        {
            LOCAL: [registered("self:pc-catalog")],
            UPSTREAM: [registered("canvas-a:pc-catalog")],
        },
        {LOCAL: {UPSTREAM: "canvas-a"}},
    )
    assert discover("pc-catalog") is None


def test_same_component_name_in_another_canvas_matches(monkeypatch):
    use_registries(
        monkeypatch,
        {
            UPSTREAM: [
                registered("canvas-a:pc-catalog"),
                registered("canvas-b:pc-catalog"),
            ]
        },
        {LOCAL: {UPSTREAM: "canvas-a"}},
    )
    assert discover("pc-catalog") == "url-of-canvas-b:pc-catalog"


def test_upstream_subscription_without_source_keeps_the_ids(monkeypatch):
    use_registries(
        monkeypatch,
        {UPSTREAM: [registered("self:pc-catalog")]},
        {LOCAL: {UPSTREAM: None}},
    )
    assert discover("pc-catalog") is None


def test_not_ready_api_in_this_canvas_is_not_retried(monkeypatch):
    """Its event triggers the next search."""
    use_registries(monkeypatch, {LOCAL: [registered("self:r-catalog", "standby")]})
    assert discover("pc-catalog") is None


def test_not_ready_api_in_another_canvas_is_retried(monkeypatch):
    """There is no event for it in this Canvas."""
    use_registries(
        monkeypatch,
        {UPSTREAM: [registered("canvas-b:r-catalog", "standby")]},
        {LOCAL: {UPSTREAM: "canvas-a"}},
    )
    with pytest.raises(kopf.TemporaryError, match="not ready"):
        discover("pc-catalog")


def exposed_api(name, labels=None, owners=None, ready=True, url=True, **metadata):
    return {
        "metadata": {
            "name": name,
            "namespace": "components",
            "resourceVersion": "7",
            "labels": labels or {},
            "ownerReferences": owners or [],
            **metadata,
        },
        "spec": {"apiType": "openapi", "specification": {"url": SPEC}},
        "status": {
            "implementation": {"ready": ready},
            "apiStatus": {"url": f"url-of-{name}"} if url else {},
        },
    }


def dependent_api(name, component="pc-catalog", spec_url=SPEC, ready=None, **metadata):
    return {
        "metadata": {
            "name": name,
            "namespace": "components",
            "labels": {operator.componentname_label: component},
            **metadata,
        },
        "spec": {"name": "downstream", "specification": {"url": spec_url}},
        "status": {} if ready is None else {"implementation": {"ready": ready}},
    }


OWN_LABELLED = exposed_api("a", labels={operator.componentname_label: "pc-catalog"})
OWN_BY_OWNER = exposed_api("b", owners=[{"kind": "Component", "name": "pc-catalog"}])
OTHER = exposed_api("c", labels={operator.componentname_label: "pc-catalog-b"})
DELETING = exposed_api("f", deletionTimestamp="2026-12-18T09:00:00Z")


@pytest.mark.parametrize(
    "apis,expected",
    [
        ([OWN_LABELLED, OWN_BY_OWNER], None),
        ([OWN_LABELLED, OTHER], "url-of-c"),
        ([exposed_api("d", ready=False), exposed_api("e", url=False), DELETING], None),
    ],
)
def test_without_component_registry(monkeypatch, apis, expected):
    monkeypatch.setattr(operator, "COMPONENT_REGISTRY_URL", None)
    monkeypatch.setattr(operator, "get_expapi", lambda: {"items": apis})
    assert discover("pc-catalog") == expected


def test_exposed_api_that_the_registry_does_not_have_yet(monkeypatch):
    use_registries(monkeypatch, {})
    monkeypatch.setattr(operator, "get_expapi", lambda: {"items": [OTHER]})
    assert discover("pc-catalog") == "url-of-c"


@pytest.mark.parametrize(
    "apis,connected", [([OWN_LABELLED], []), ([OWN_LABELLED, OTHER], ["url-of-c"])]
)
def test_dependent_api_handler(monkeypatch, apis, connected):
    """Connects, or waits without an error. The component comes from the label, not the name."""
    use_registries(monkeypatch, {LOCAL: [registered("self:pc-catalog")]})
    monkeypatch.setattr(operator, "get_expapi", lambda: {"items": apis})
    depapi = dependent_api("custom-name")
    monkeypatch.setattr(operator, "get_depapi_spec", lambda *args: depapi["spec"])
    urls = []
    monkeypatch.setattr(
        operator,
        "setDependentAPIStatus",
        lambda logw, namespace, name, url: urls.append(url),
    )
    asyncio.run(
        operator.dependentApiCreate(
            meta={},
            spec={},
            status={},
            body=kopf.Body(depapi),
            namespace="components",
            labels={},
            name="custom-name",
        )
    )
    assert urls == connected


def test_unreachable_registry_is_an_error_only_if_strict(monkeypatch):
    def no_connection(*args, **kwargs):
        raise ConnectionError("no route")

    monkeypatch.setattr(component_reg_client.auth_requests, "get", no_connection)
    client = component_reg_client.ComponentRegistryClient(LOCAL)
    assert client.find_exposed_apis(SPEC) == []
    assert client.get_upstream_sources() == {}
    client = component_reg_client.ComponentRegistryClient(LOCAL, strict=True)
    with pytest.raises(ConnectionError):
        client.find_exposed_apis(SPEC)
    with pytest.raises(ConnectionError):
        client.get_upstream_sources()


SPEC_CHANGE = (("change", ("spec", "specification", "url"), "old", SPEC),)
REQUIRED_CHANGE = (("change", ("spec", "required"), True, False),)


@pytest.mark.parametrize(
    "diff,found,expected",
    [
        (SPEC_CHANGE, "new-url", [("connect", "new-url")]),
        (SPEC_CHANGE, None, [("disconnect", "svc-1")]),
        (SPEC_CHANGE, kopf.TemporaryError("not ready"), [("disconnect", "svc-1")]),
        (REQUIRED_CHANGE, "new-url", []),
        ((), "new-url", []),
    ],
)
def test_connected_dependent_api_is_updated(monkeypatch, diff, found, expected):
    """A new specification makes a connected DependentAPI look for a provider again."""
    calls = []
    # the ExposedAPI that it is connected to is still there
    monkeypatch.setattr(operator, "provider_is_gone", lambda *args: False)

    def get_url(*args):
        if isinstance(found, Exception):
            raise found
        return found

    class FakeApi:
        def patch_namespaced_custom_object(self, *args):
            assert args[-1]["status"] == {
                "depapiStatus": None,
                "implementation": {"ready": False},
            }

    monkeypatch.setattr(operator.kubernetes.client, "CustomObjectsApi", FakeApi)
    monkeypatch.setattr(operator, "get_depapi_url", get_url)
    monkeypatch.setattr(
        operator,
        "setDependentAPIStatus",
        lambda logw, namespace, name, url: calls.append(("connect", url)),
    )
    monkeypatch.setattr(
        operator,
        "removeServiceInventory",
        lambda logw, svc_id: calls.append(("disconnect", svc_id)),
    )
    body = dependent_api("connected", ready=True)
    body["status"]["depapiStatus"] = {"url": "old-url", "svcInvID": "svc-1"}

    def update():
        asyncio.run(
            operator.dependentApiCreate(
                meta={},
                spec={},
                status=body["status"],
                body=kopf.Body(body),
                namespace="components",
                labels={},
                name="connected",
                diff=diff,
            )
        )

    if isinstance(found, Exception):
        with pytest.raises(kopf.TemporaryError):
            update()
    else:
        update()
    assert calls == expected


def connected_to(provider, gone=None, **metadata):
    """A DependentAPI that is connected to the ExposedAPI with the name provider."""
    if gone:
        metadata["annotations"] = {operator.PROVIDER_GONE_ANNOTATION: gone}
    depapi = dependent_api("connected", ready=True, **metadata)
    depapi["status"]["depapiStatus"] = {"url": f"url-of-{provider}", "svcInvID": "svc"}
    return depapi


def update_connected(monkeypatch, depapi, exposed_apis):
    """Run the DependentAPI handler without a specification change, and return what it did."""
    calls = []

    class FakeApi:
        def patch_namespaced_custom_object(self, *args):
            calls.append(("patch", args[-1]))

    monkeypatch.setattr(operator.kubernetes.client, "CustomObjectsApi", FakeApi)
    monkeypatch.setattr(operator, "get_expapi", lambda: {"items": exposed_apis})
    monkeypatch.setattr(operator, "get_depapi_spec", lambda *args: depapi["spec"])
    monkeypatch.setattr(
        operator,
        "setDependentAPIStatus",
        lambda logw, namespace, name, url: calls.append(("connect", url)),
    )
    monkeypatch.setattr(
        operator,
        "removeServiceInventory",
        lambda logw, svc_id: calls.append(("remove service", svc_id)),
    )
    asyncio.run(
        operator.dependentApiCreate(
            meta={},
            spec={},
            status=depapi["status"],
            body=kopf.Body(depapi),
            namespace="components",
            labels={},
            name="connected",
        )
    )
    return calls


DISCONNECTED = [
    ("remove service", "svc"),
    ("patch", {"status": {"depapiStatus": None, "implementation": {"ready": False}}}),
]


@pytest.mark.parametrize(
    "exposed_apis,expected",
    [
        ([OTHER], []),
        ([], DISCONNECTED),
        ([exposed_api("c", ready=False)], DISCONNECTED),
        ([exposed_api("c", deletionTimestamp="2026-12-18T09:00:00Z")], DISCONNECTED),
        # another component provides the API too
        ([exposed_api("c", ready=False), exposed_api("d")], [("connect", "url-of-d")]),
        # its own component provides it, but that never counts
        ([OWN_LABELLED], DISCONNECTED),
    ],
)
def test_dependent_api_disconnects_when_its_provider_goes_away(
    monkeypatch, exposed_apis, expected
):
    monkeypatch.setattr(operator, "COMPONENT_REGISTRY_URL", None)
    assert update_connected(monkeypatch, connected_to("c"), exposed_apis) == expected


def test_registry_that_still_has_the_removed_api_does_not_keep_it_connected(
    monkeypatch,
):
    removed = registered("self:r-catalog")
    removed["resourceCharacteristic"][0]["value"] = "url-of-c"
    use_registries(monkeypatch, {LOCAL: [removed]})
    assert update_connected(monkeypatch, connected_to("c"), []) == DISCONNECTED


def test_provider_in_another_canvas_stays_connected(monkeypatch):
    use_registries(
        monkeypatch,
        {UPSTREAM: [registered("canvas-b:r-catalog")]},
        {LOCAL: {UPSTREAM: "canvas-a"}},
    )
    depapi = connected_to("canvas-b:r-catalog")
    assert update_connected(monkeypatch, depapi, [OTHER]) == []


def test_stays_connected_while_a_registry_cannot_be_reached(monkeypatch):
    """The provider may be in another Canvas. This happens when a whole cluster restarts."""
    use_registries(monkeypatch, {}, unreachable=[LOCAL])
    with pytest.raises(kopf.TemporaryError, match="url-of-c"):
        update_connected(monkeypatch, connected_to("c"), [])


def test_event_about_the_provider_needs_no_registry(monkeypatch):
    use_registries(monkeypatch, {}, unreachable=[LOCAL])
    depapi = connected_to("c", gone="url-of-c components/c@7")
    assert update_connected(monkeypatch, depapi, []) == DISCONNECTED


def test_provider_that_came_back_stays_connected(monkeypatch):
    """The annotation about an earlier provider with the same url doesn't count."""
    use_registries(monkeypatch, {})
    depapi = connected_to("c", gone="url-of-c components/c@7")
    assert update_connected(monkeypatch, depapi, [OTHER]) == []


def annotated_by_event(
    monkeypatch,
    exp_api,
    depapis,
    event_type="MODIFIED",
    fail=(),
    annotation=operator.PROVIDER_READY_ANNOTATION,
):
    """Run the ExposedAPI event handler, and return the names of the DependentAPIs it annotated."""
    annotated = []
    name = exp_api["metadata"]["name"]
    value = {
        operator.PROVIDER_READY_ANNOTATION: f"components/{name}@7",
        operator.PROVIDER_GONE_ANNOTATION: f"url-of-{name} components/{name}@7",
    }[annotation]

    class FakeApi:
        def list_cluster_custom_object(self, group, version, plural):
            assert plural == operator.DEPAPI_PLURAL
            return {"items": depapis}

        def patch_namespaced_custom_object(
            self, group, version, namespace, plural, name, body
        ):
            if name in fail:
                raise operator.ApiException(status=404)
            assert body == {"metadata": {"annotations": {annotation: value}}}
            annotated.append(name)

    monkeypatch.setattr(operator.kubernetes.client, "CustomObjectsApi", FakeApi)
    asyncio.run(
        operator.exposedApiEvent(
            event={"type": event_type, "object": exp_api},
            body=kopf.Body(exp_api),
            name=exp_api["metadata"]["name"],
            namespace="components",
        )
    )
    return annotated


def test_event_triggers_only_the_waiting_dependent_apis(monkeypatch):
    # connected, but not ready: its registration in the Service Inventory failed
    not_registered = dependent_api("not-registered", ready=False)
    not_registered["status"]["depapiStatus"] = {"url": "url-of-d"}
    depapis = [
        dependent_api("waiting"),
        dependent_api("not-ready", ready=False),
        dependent_api("connected", ready=True),
        not_registered,
        dependent_api("other-spec", spec_url="https://example.com/TMF637.json"),
        dependent_api("own-component", component="pc-catalog-b"),
        dependent_api("deleting", deletionTimestamp="2026-12-18T09:00:00Z"),
    ]
    assert annotated_by_event(monkeypatch, OTHER, depapis) == ["waiting", "not-ready"]


@pytest.mark.parametrize(
    "exp_api,event_type,expected",
    [
        (exposed_api("c", ready=False), "MODIFIED", ["connected", "not-registered"]),
        (exposed_api("c", ready=False), None, ["connected", "not-registered"]),
        (
            exposed_api("c", deletionTimestamp="2026-12-18T09:00:00Z"),
            "MODIFIED",
            ["connected", "not-registered"],
        ),
        (exposed_api("c"), "DELETED", ["connected", "not-registered"]),
        # no url: it was never connected to anything
        (exposed_api("c", url=False), "MODIFIED", []),
    ],
)
def test_event_of_an_exposed_api_that_is_not_available(
    monkeypatch, exp_api, event_type, expected
):
    """Triggers only the DependentAPIs that are connected to it."""
    to_another = connected_to("d")
    to_another["metadata"]["name"] = "connected-to-another"
    not_registered = connected_to("c")
    not_registered["metadata"]["name"] = "not-registered"
    not_registered["status"]["implementation"]["ready"] = False
    depapis = [
        dependent_api("waiting"),
        to_another,
        connected_to("c"),
        not_registered,
    ]
    assert (
        annotated_by_event(
            monkeypatch,
            exp_api,
            depapis,
            event_type,
            annotation=operator.PROVIDER_GONE_ANNOTATION,
        )
        == expected
    )


@pytest.mark.parametrize("event_type,ready", [("MODIFIED", True), ("DELETED", True)])
def test_event_of_an_exposed_api_whose_specification_changed(
    monkeypatch, event_type, ready
):
    """It doesn't provide the API of the DependentAPIs that connected to it before the change."""
    changed = exposed_api("c", ready=ready)
    changed["spec"]["specification"] = {"url": "https://example.com/TMF620-new.json"}
    depapis = [
        connected_to("c"),
        dependent_api("waiting"),
        {**connected_to("d"), "metadata": {"name": "other", "namespace": "components"}},
    ]
    assert annotated_by_event(
        monkeypatch,
        changed,
        depapis,
        event_type,
        annotation=operator.PROVIDER_GONE_ANNOTATION,
    ) == ["connected"]


def test_event_at_operator_start_has_no_type(monkeypatch):
    assert annotated_by_event(
        monkeypatch, OTHER, [dependent_api("waiting")], event_type=None
    ) == ["waiting"]


def test_event_triggers_a_dependent_api_without_a_component_label(monkeypatch):
    """dependentApiCreate gets the component from the name then."""
    unlabelled = dependent_api("waiting", labels={})
    assert annotated_by_event(monkeypatch, exposed_api("c"), [unlabelled]) == [
        "waiting"
    ]


def test_event_carries_on_after_a_failed_patch(monkeypatch):
    depapis = [dependent_api("gone"), dependent_api("waiting")]
    assert annotated_by_event(monkeypatch, OTHER, depapis, fail=["gone"]) == ["waiting"]


def replace_finalizer(body, patch):
    asyncio.run(
        operator.replaceDefaultFinalizer(
            event={"type": None},
            body=kopf.Body(body),
            status=body["status"],
            patch=patch,
            name=body["metadata"]["name"],
        )
    )
    return patch


def test_operator_has_its_own_finalizer():
    settings = kopf.OperatorSettings()
    operator.configure(settings=settings)
    assert settings.persistence.finalizer == operator.OPERATOR_FINALIZER
    assert settings.persistence.finalizer != operator.KOPF_DEFAULT_FINALIZER


def test_default_finalizer_is_replaced():
    OLD, NEW = operator.KOPF_DEFAULT_FINALIZER, operator.OPERATOR_FINALIZER
    body = dependent_api("old", finalizers=["keep", OLD])
    # kopf adds its own finalizer to the patch before it calls the event handlers
    patch = {"metadata": {"finalizers": ["keep", OLD, NEW]}}
    assert replace_finalizer(body, patch) == {"metadata": {"finalizers": ["keep", NEW]}}
    assert operator.hasDefaultFinalizer(body)
    assert not operator.hasDefaultFinalizer(dependent_api("new", finalizers=[NEW]))
    assert not operator.hasDefaultFinalizer(dependent_api("new"))


def test_default_finalizer_of_a_deleted_dependent_api(monkeypatch):
    """Cleans up as dependentApiDelete does, because kopf doesn't call that without its finalizer."""
    removed = []
    monkeypatch.setattr(
        operator, "removeServiceInventory", lambda logw, svc_id: removed.append(svc_id)
    )
    body = dependent_api(
        "old",
        finalizers=[operator.KOPF_DEFAULT_FINALIZER],
        deletionTimestamp="2026-12-18T09:00:00Z",
    )
    body["status"] = {"depapiStatus": {"svcInvID": "svc-1"}}
    assert replace_finalizer(body, {}) == {"metadata": {"finalizers": []}}
    assert removed == ["svc-1"]
