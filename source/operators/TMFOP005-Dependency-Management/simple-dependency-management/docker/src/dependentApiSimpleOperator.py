from utils import safe_get
import kopf
import logging
import os
from typing import List, Dict, Any, Iterator, Tuple
import kubernetes.client
from kubernetes.client.rest import ApiException

from service_inventory_client import ServiceInventoryAPI
from component_reg_client import ComponentRegistryClient

from log_wrapper import LogWrapper, logwrapper

DEPAPI_GROUP = "oda.tmforum.org"
DEPAPI_VERSION = "v1"
DEPAPI_PLURAL = "dependentapis"


API_PLURAL = "exposedapis"

HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409

# The finalizer name this operator uses. It must not be kopf's default, which other kopf operators
# in the Canvas use: this operator watches ExposedAPIs with kopf.on.event only, and kopf removes its
# finalizer from any object it watches without a deletion handler. With the shared name it would strip
# the finalizer that the API operators need to run their deletion handlers.
OPERATOR_FINALIZER = "oda.tmforum.org/dependentapi-simple-operator"
KOPF_DEFAULT_FINALIZER = "kopf.zalando.org/KopfFinalizerMarker"

# Set on a DependentAPI that is waiting for a provider when a matching ExposedAPI becomes ready
PROVIDER_READY_ANNOTATION = "oda.tmforum.org/providerReady"

# Set on a connected DependentAPI when the ExposedAPI it is connected to is removed or isn't ready.
# The value starts with the url that is gone.
PROVIDER_GONE_ANNOTATION = "oda.tmforum.org/providerGone"


# https://kopf.readthedocs.io/en/stable/install/

# Setup logging
logging_level = os.environ.get("LOGGING", logging.INFO)
root_logger = logging.getLogger()
root_logger.setLevel(logging.INFO)
logger = logging.getLogger("depapiop")
logger.setLevel(int(logging_level))
logger.info("Logging set to %s", logging_level)
logger.debug("debug logging is on")

LogWrapper.set_defaultLogger(logger)

SOURCE_DATE_EPOCH = os.getenv("SOURCE_DATE_EPOCH")
CICD_BUILD_TIME = os.getenv("CICD_BUILD_TIME")
GIT_COMMIT_SHA = os.getenv("GIT_COMMIT_SHA")
if SOURCE_DATE_EPOCH:
    logger.info("SOURCE_DATE_EPOCH=%s", SOURCE_DATE_EPOCH)
if CICD_BUILD_TIME:
    logger.info("CICD_BUILD_TIME=%s", CICD_BUILD_TIME)
if GIT_COMMIT_SHA:
    logger.info("GIT_COMMIT_SHA=%s", GIT_COMMIT_SHA)

# for local testing set environment variable $CANVAS_INFO_ENDPOINT to "http://localhost:8638"
# Not set: use the default address. Set to an empty string: the canvas info service
# is disabled (canvas-info-service.enabled: false in the canvas-oda chart), so resolved
# dependencies are not registered in the Service Inventory.
DEFAULT_CANVAS_INFO_ENDPOINT = "http://info.canvas.svc.cluster.local"
CANVAS_INFO_ENDPOINT = os.getenv(
    "CANVAS_INFO_ENDPOINT", DEFAULT_CANVAS_INFO_ENDPOINT
).strip()
if CANVAS_INFO_ENDPOINT:
    logger.info(f"CANVAS_INFO_ENDPOINT=%s", CANVAS_INFO_ENDPOINT)
else:
    logger.info(
        "CANVAS_INFO_ENDPOINT is empty: canvas info service disabled, "
        "resolved dependencies are not registered in the Service Inventory"
    )

# timeout in seconds for each request to the canvas info service
CANVAS_INFO_TIMEOUT_SECONDS = float(os.getenv("CANVAS_INFO_TIMEOUT_SECONDS", "10"))
# interval in seconds between retries of a failed Service Inventory registration
SVCINV_RETRY_INTERVAL_SECONDS = float(os.getenv("SVCINV_RETRY_INTERVAL_SECONDS", "30"))

# values of status.depapiStatus.svcInvSync
SVCINV_SYNC_OK = "ok"
SVCINV_SYNC_FAILED = "failed"
SVCINV_SYNC_DISABLED = "disabled"
# longest svcInvSyncMessage written to the DependentAPI status
SVCINV_MESSAGE_MAX_LENGTH = 300


def canvas_info_enabled() -> bool:
    return bool(CANVAS_INFO_ENDPOINT)


componentname_label = os.getenv("COMPONENTNAME_LABEL", "oda.tmforum.org/componentName")

# for local testing set environment variable $COMPONENT_REGISTRY_URL to "http://localhost:8080"
# COMPONENT_REGISTRY_URL = os.getenv("COMPONENT_REGISTRY_URL", "http://canvas-compreg.canvas.svc.cluster-local")
COMPONENT_REGISTRY_URL = os.getenv("COMPONENT_REGISTRY_URL", None)
if COMPONENT_REGISTRY_URL:
    logger.info("COMPONENT_REGISTRY_URL=%s", COMPONENT_REGISTRY_URL)

INSTANCES = {}


@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    settings.peering.priority = 110
    settings.peering.name = "dependentapi"
    settings.watching.server_timeout = 1 * 60
    settings.persistence.finalizer = OPERATOR_FINALIZER


def exposedApiReady(exp_api):
    """Return True if an ExposedAPI is ready, has a url to connect to, and isn't being deleted."""
    return (
        safe_get(None, exp_api, "status", "implementation", "ready") is True
        and bool(exposedApiUrl(exp_api))
        and "deletionTimestamp" not in exp_api["metadata"]
    )


def exposedApiUrl(exp_api):
    return safe_get(None, exp_api, "status", "apiStatus", "url")


def implementationReady(depapiBody):
    return safe_get(None, depapiBody, "status", "implementation", "ready")


def isConnected(depapiBody) -> bool:
    """Return True if a DependentAPI has a provider.

    It has the provider's url then, but it isn't ready until it is registered in the Service Inventory.
    """
    return bool(
        implementationReady(depapiBody)
        or safe_get(None, depapiBody, "status", "depapiStatus", "url")
    )


@logwrapper
def get_depapi_spec(logw: LogWrapper, depapi_name, depapi_namespace):
    api_instance = kubernetes.client.CustomObjectsApi()
    try:
        depapi = api_instance.get_namespaced_custom_object(
            DEPAPI_GROUP, DEPAPI_VERSION, depapi_namespace, DEPAPI_PLURAL, depapi_name
        )
        return depapi["spec"]
    except ApiException as e:
        if e.status == HTTP_NOT_FOUND:
            logw.error("dependentapi not found", f"{depapi_namespace}:{depapi_name}")
        else:
            logw.error(
                "error getting dependentapi {depapi_name}.{depapi_namespace}", e.body
            )
            raise kopf.TemporaryError(
                f"get_depapi_spec: Exception in get_namespaced_custom_object: {e.body}"
            )


@logwrapper
def get_expapi(logw: LogWrapper):
    api_instance = kubernetes.client.CustomObjectsApi()
    try:
        exp_apis = api_instance.list_cluster_custom_object(
            DEPAPI_GROUP, DEPAPI_VERSION, API_PLURAL, pretty="true"
        )
        return exp_apis
    except ApiException as e:
        if e.status == HTTP_NOT_FOUND:
            logw.error(f"exposedapis not found")
        else:
            logw.error(f"Exception in list_cluster_custom_object", e.body)
            raise kopf.TemporaryError(
                f"openAPIStatus: Exception in list_cluster_custom_object: {e.body}"
            )


def get_characteristic(characteristics: List[Dict[str, Any]], name: str) -> Any:
    for charac in characteristics:
        if charac.get("name") == name:
            return charac.get("value")
    return None


def exposed_by(api: Dict[str, Any]) -> List[str]:
    """Return the registry ids of the components that expose a registered ExposedAPI."""
    return [
        safe_get(None, relationship, "resource", "id")
        for relationship in api.get("resourceRelationship") or []
    ]


def in_this_canvas(api: Dict[str, Any], registry_url: str, own_comp_id: str) -> bool:
    """Return True if a registered ExposedAPI is one of this Canvas, where own_comp_id is."""
    own_canvas = own_comp_id.split(":")[0]
    if own_canvas == "self" and registry_url != COMPONENT_REGISTRY_URL:
        # An upstream registry that got the ids of this Canvas unchanged: "self:" can be either one
        return own_comp_id in exposed_by(api)
    return any((id or "").split(":")[0] == own_canvas for id in exposed_by(api))


def apis_in_other_canvases(
    logw: LogWrapper, oas_specification: str, own_comp_name: str, strict: bool = False
) -> Iterator[Dict[str, Any]]:
    """
    Search the Component Registry of this Canvas, and then its upstream registries, for ExposedAPIs
    that implement the oas_specification.

    The ExposedAPIs of this Canvas are left out: customresource_service_discovery finds those. A registry
    learns about a change to them a little later, so it could still offer one that was just removed.
    With strict=True a registry that can't be reached raises an error.
    """
    # Each registry to search, with the id that the own component has in it. Only the id tells the own
    # Canvas apart from another one, which may have a component with the same name.
    component_registries = [(COMPONENT_REGISTRY_URL, f"self:{own_comp_name}")]
    visited = set()
    while component_registries:
        current_url, own_comp_id = component_registries.pop(0)
        if current_url in visited:
            continue
        visited.add(current_url)

        client = ComponentRegistryClient(current_url, strict=strict)
        matches = client.find_exposed_apis(oas_specification)
        logw.debugInfo(f"found {len(matches)} in {current_url}", matches)
        for api in matches:
            if not in_this_canvas(api, current_url, own_comp_id):
                yield api

        for upstream_url, source in client.get_upstream_sources().items():
            upstream_id = own_comp_id
            if source and own_comp_id.startswith("self:"):
                upstream_id = own_comp_id.replace("self:", f"{source}:", 1)
            component_registries.append((upstream_url, upstream_id))


@logwrapper
def compreg_service_discovery(
    logw: LogWrapper, oas_specification: str, own_comp_name: str
) -> str:
    """Return the url of the first ready ExposedAPI in another Canvas for the oas_specification, or None."""
    logw.info(f"searching for spec", oas_specification)
    not_ready = []
    for api in apis_in_other_canvases(logw, oas_specification, own_comp_name):
        api_name = api.get("name", None)
        api_url = get_characteristic(api["resourceCharacteristic"], "url")
        api_status = api["resourceStatus"]
        if api_status == "available" and api_url:
            logw.info(
                f"return url {api_url} for api {api_name} from component {exposed_by(api)}"
            )
            return api_url
        logw.info(
            f"API {api_name} in component {exposed_by(api)} is not ready (status: {api_status}) or missing url"
        )
        not_ready.append(api_name)

    if not_ready:
        # Retry: there is no event in this Canvas when an ExposedAPI in another one becomes ready
        raise kopf.TemporaryError(
            f"compreg_service_discovery: upstream APIs {not_ready} are not ready or missing url"
        )
    return None  # No ready match found in any registry


def belongs_to_component(exp_api: Dict[str, Any], comp_name: str) -> bool:
    """Return True if an ExposedAPI resource is labelled for, or owned by, the component."""
    if not comp_name:
        return False
    metadata = exp_api.get("metadata", {})
    if safe_get(None, metadata, "labels", componentname_label) == comp_name:
        return True
    return any(
        owner.get("kind") == "Component" and owner.get("name") == comp_name
        for owner in metadata.get("ownerReferences") or []
    )


@logwrapper
def customresource_service_discovery(
    logw: LogWrapper, spec_url: str, own_comp_name: str
) -> List[str]:
    """Return the urls of the ready ExposedAPIs in this Canvas for the spec_url.

    The ExposedAPIs of the component own_comp_name are left out: a component never depends on its own.
    """
    return [
        exposedApiUrl(exp_api)
        for exp_api in get_expapi()["items"]
        if not belongs_to_component(exp_api, own_comp_name)
        and exp_api["spec"].get("apiType") == "openapi"
        and safe_get(None, exp_api, "spec", "specification", "url") == spec_url
        and exposedApiReady(exp_api)
    ]


@logwrapper
def service_discovery(logw: LogWrapper, spec_url: str, own_comp_name: str) -> str:
    urls = customresource_service_discovery(logw, spec_url, own_comp_name)
    if urls:
        return urls[0]
    if COMPONENT_REGISTRY_URL:
        return compreg_service_discovery(logw, spec_url, own_comp_name)
    return None


def component_of(comp_name, depapi_name, depapi_spec):
    """Return the component of a DependentAPI, from its name if it has no component label."""
    if comp_name:
        return comp_name
    # <component name>-<dependency name>...
    return depapi_name[: depapi_name.rfind(depapi_spec.get("name")) - 1]


@logwrapper
def provider_is_gone(logw: LogWrapper, body, name) -> bool:
    """Return True if the ExposedAPI that a DependentAPI is connected to was removed or isn't ready."""
    url = safe_get(None, body, "status", "depapiStatus", "url")
    spec_url = safe_get(None, body, "spec", "specification", "url")
    comp_name = component_of(quick_get_comp_name(body), name, body["spec"])
    if url in customresource_service_discovery(logw, spec_url, comp_name):
        return False
    gone = safe_get("", body, "metadata", "annotations", PROVIDER_GONE_ANNOTATION)
    if gone.startswith(f"{url} ") or not COMPONENT_REGISTRY_URL:
        return True
    # No event about this url. Either this operator wasn't running when its ExposedAPI went away, or the
    # provider is in another Canvas. Stay connected if a registry can't be reached to tell which.
    try:
        return all(
            get_characteristic(api["resourceCharacteristic"], "url") != url
            for api in apis_in_other_canvases(logw, spec_url, comp_name, strict=True)
        )
    except Exception as e:
        raise kopf.TemporaryError(f"Could not look for the provider of {url}: {e}")


@logwrapper
def get_depapi_url(logw: LogWrapper, depapi_name, depapi_namespace, comp_name=None):
    dep_api = get_depapi_spec(logw, depapi_name, depapi_namespace)
    comp_name = component_of(comp_name, depapi_name, dep_api)
    depapi_specification = dep_api.get("specification", {})
    if "url" in depapi_specification.keys():
        service_url = service_discovery(logw, depapi_specification["url"], comp_name)
        if service_url:
            return service_url
    return None


def quick_get_comp_name(body):
    return safe_get(None, body, "metadata", "labels", componentname_label)


def get_sman_name(body):
    return safe_get(None, body, "metadata", "name")


def specificationChanged(diff):
    """Return True if a kopf diff changes the specification that a DependentAPI depends on."""
    return any(field[:2] == ("spec", "specification") for _, field, _, _ in diff)


# triggered when an oda.tmforum.org dependentapi resource is created or updated
@kopf.on.resume(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
@kopf.on.create(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
@kopf.on.update(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
async def dependentApiCreate(
    meta, spec, status, body, namespace, labels, name, diff=(), **kwargs
):
    logw = LogWrapper(
        handler_name="dependentApiCreate", function_name="dependentApiCreate"
    )
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=f"DepAPI/{name}",
    )

    logw.debugInfo(f"Create/Update  called with for name {name}.{namespace}", body)

    connected = isConnected(body)
    if (
        connected
        and not specificationChanged(diff)
        and not provider_is_gone(logw, body, name)
    ):
        if not implementationReady(body) or ready_while_canvas_info_disabled(status):
            # It isn't in the Service Inventory. Either its registration failed, or the canvas info
            # service was disabled when it connected. This operator restarts when CANVAS_INFO_ENDPOINT
            # changes, and on.resume brings the DependentAPI here.
            logw.info(f"registering dependent api {name}.{namespace} again")
            registerAndPatchDependentAPI(
                logw,
                kubernetes.client.CustomObjectsApi(),
                namespace,
                name,
                body,
                safe_get(None, status, "depapiStatus", "url"),
            )
        return
    # left behind if the canvas info service couldn't be reached when it was disconnected
    old_entry = canvas_info_enabled() and safe_get(
        None, status, "depapiStatus", "svcInvID"
    )
    url = None
    try:
        url = get_depapi_url(logw, name, namespace, quick_get_comp_name(body))
    finally:
        # the old provider is gone, or it doesn't provide the new specification
        if url is None and (connected or old_entry):
            clearDependentAPIStatus(logw, namespace, name, status)
    if url is None:
        # exposedApiEvent triggers this handler again when a matching ExposedAPI becomes ready
        logw.info("Waiting for another component to provide the API")
        return
    setDependentAPIStatus(logw, namespace, name, url)


@logwrapper
def provides(exp_api, depapi) -> bool:
    """Return True if an ExposedAPI, when it is ready, is a provider for a DependentAPI."""
    spec_url = safe_get(None, exp_api, "spec", "specification", "url")
    return (
        bool(spec_url)
        and safe_get(None, exp_api, "spec", "apiType") == "openapi"
        and safe_get(None, depapi, "spec", "specification", "url") == spec_url
        and not belongs_to_component(exp_api, quick_get_comp_name(depapi))
    )


def affected_depapis(exp_api, available) -> List[Dict[str, Any]]:
    """Return the DependentAPIs that a change to an ExposedAPI affects.

    If they wait for a provider: those that could connect to it. If they are connected to its url:
    those that it doesn't provide for any more, because it isn't available or has another specification.
    """
    url = exposedApiUrl(exp_api)
    depapis = kubernetes.client.CustomObjectsApi().list_cluster_custom_object(
        DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL
    )
    affected = []
    for depapi in depapis["items"]:
        if "deletionTimestamp" in depapi["metadata"]:
            continue
        provided = available and provides(exp_api, depapi)
        connected_url = safe_get(None, depapi, "status", "depapiStatus", "url")
        if not isConnected(depapi):
            if provided:
                affected.append(depapi)
        elif url and connected_url == url and not provided:
            affected.append(depapi)
    return affected


# triggered by every change to an ExposedAPI, and once for each existing one when the operator starts
@kopf.on.event(DEPAPI_GROUP, DEPAPI_VERSION, API_PLURAL)
async def exposedApiEvent(event, body, name, namespace, **kwargs):
    """Connect DependentAPIs when an ExposedAPI becomes ready, and disconnect them when it goes away.

    kopf doesn't retry event handlers, so this one only annotates the DependentAPIs. That is an
    update, which triggers dependentApiCreate to look at the provider, with retries if it fails.
    """
    available = event["type"] != "DELETED" and exposedApiReady(body)
    logw = LogWrapper(handler_name="exposedApiEvent", function_name="exposedApiEvent")
    logw.set(
        component_name=quick_get_comp_name(body), resource_name=f"ExposedAPI/{name}"
    )
    # the resourceVersion makes each event a change, also for an ExposedAPI that was ready before
    provider = f"{namespace}/{name}@{body['metadata']['resourceVersion']}"
    for depapi in affected_depapis(body, available):
        depapi_name = depapi["metadata"]["name"]
        if isConnected(depapi):
            annotation = {PROVIDER_GONE_ANNOTATION: f"{exposedApiUrl(body)} {provider}"}
            logw.info(f"ExposedAPI is gone for DependentAPI {depapi_name}")
        else:
            annotation = {PROVIDER_READY_ANNOTATION: provider}
            logw.info(f"ExposedAPI is ready for DependentAPI {depapi_name}")
        try:
            kubernetes.client.CustomObjectsApi().patch_namespaced_custom_object(
                DEPAPI_GROUP,
                DEPAPI_VERSION,
                depapi["metadata"]["namespace"],
                DEPAPI_PLURAL,
                depapi_name,
                {"metadata": {"annotations": annotation}},
            )
        except ApiException as e:
            # carry on with the other DependentAPIs; this one may have been deleted just now
            logw.error(f"Could not annotate DependentAPI {depapi_name}", e.body)


def hasDefaultFinalizer(body, **_):
    return KOPF_DEFAULT_FINALIZER in (body["metadata"].get("finalizers") or [])


@kopf.on.event(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, when=hasDefaultFinalizer)
async def replaceDefaultFinalizer(event, body, status, patch, name, **kwargs):
    """Remove kopf's default finalizer, which earlier versions of this operator put on DependentAPIs.

    Nothing else removes it now that the operator has a finalizer of its own, so without this an
    existing DependentAPI could never be deleted.
    """
    if event["type"] == "DELETED":
        return
    finalizers = body["metadata"]["finalizers"]
    if "deletionTimestamp" in body["metadata"] and OPERATOR_FINALIZER not in finalizers:
        # deleted while no operator was running: kopf can't call dependentApiDelete without its finalizer
        svc_id = safe_get(None, status, "depapiStatus", "svcInvID")
        if svc_id:
            logw = LogWrapper(
                handler_name="replaceDefaultFinalizer",
                function_name="replaceDefaultFinalizer",
            )
            logw.set(
                component_name=quick_get_comp_name(body), resource_name=f"DepAPI/{name}"
            )
            removeServiceInventory(logw, svc_id)
    # kopf may have added the operator's own finalizer to the same patch already
    metadata = patch.setdefault("metadata", {})
    metadata["finalizers"] = [
        finalizer
        for finalizer in metadata.get("finalizers", finalizers)
        if finalizer != KOPF_DEFAULT_FINALIZER
    ]


def ready_while_canvas_info_disabled(status) -> bool:
    return (
        canvas_info_enabled()
        and safe_get(None, status, "depapiStatus", "svcInvSync") == SVCINV_SYNC_DISABLED
        and bool(safe_get(None, status, "depapiStatus", "url"))
    )


@logwrapper
def removeServiceInventory(logw: LogWrapper, svc_id):
    """Delete the Service Inventory entry of a DependentAPI.

    Best effort: a canvas info service that is disabled or can't be reached must not
    block the deletion of the DependentAPI, so this function never raises.

    Returns:
        False if the entry may still be there.
    """
    if not canvas_info_enabled():
        logw.info(
            f"canvas info service disabled, not deleting ServiceInventory entry {svc_id}"
        )
        return False
    try:
        svc_info = cavas_info_instance()
        ok = svc_info.delete_service(svc_id, ignore_not_found=True)
    except Exception as e:
        logw.log(
            logging.WARNING,
            f"could not delete ServiceInventory entry {svc_id}, delete it by hand",
            _svcinv_error_message(e),
        )
        return False
    if ok:
        logw.info(f"deleted ServiceInventory entry {svc_id}")
    return True


# when an oda.tmforum.org api resource is deleted
@kopf.on.delete(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
async def dependentApiDelete(
    meta, spec, status, body, namespace, labels, name, **kwargs
):
    logw = LogWrapper(
        handler_name="dependentApiDelete", function_name="dependentApiDelete"
    )
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=f"DepAPI/{name}",
    )

    logw.debugInfo(f"Delete DepAPI {name}.{namespace}", body)
    svc_id = safe_get(None, status, "depapiStatus", "svcInvID")
    if svc_id:
        removeServiceInventory(logw, svc_id)


def cavas_info_instance() -> ServiceInventoryAPI:
    if "svc_inv" not in INSTANCES:
        INSTANCES["svc_inv"] = ServiceInventoryAPI(
            CANVAS_INFO_ENDPOINT, timeout=CANVAS_INFO_TIMEOUT_SECONDS
        )
    return INSTANCES["svc_inv"]


@logwrapper
def updateServiceInventory(
    logw: LogWrapper, component_name, dependency_name, specification, url
):
    svc_info = cavas_info_instance()
    svcs = svc_info.list_services(
        component_name=component_name, dependency_name=dependency_name, state=None
    )
    assert len(svcs) <= 1
    if len(svcs) == 0:
        svc = svc_info.create_service(
            componentName=component_name,
            dependencyName=dependency_name,
            url=url,
            specification=specification,
            state="active",
        )
        logw.debugInfo(f'ServiceInventory created {svc["id"]}', svc)
    else:
        svc = svc_info.update_service(
            id=svcs[0]["id"],
            componentName=component_name,
            dependencyName=dependency_name,
            url=url,
            specification=specification,
            state="active",
        )
        logw.debugInfo(f'ServiceInventory updated {svc["id"]}', svc)
    return svc["id"]


@logwrapper
def clearDependentAPIStatus(logw: LogWrapper, namespace, name, status):
    """Disconnect a DependentAPI: not ready, no url and no service inventory entry.

    If the entry can't be deleted, the DependentAPI is disconnected all the same. It keeps the id of
    the entry then, and the error makes kopf call the handler again to delete it.
    """
    logw.info(f"disconnecting dependent api {name}.{namespace}")
    svc_id = safe_get(None, status, "depapiStatus", "svcInvID")
    entry_left = bool(svc_id) and removeServiceInventory(logw, svc_id) is False
    depapi_status = None
    if entry_left:
        depapi_status = {"url": None, "svcInvSync": None, "svcInvSyncMessage": None}
    kubernetes.client.CustomObjectsApi().patch_namespaced_custom_object(
        DEPAPI_GROUP,
        DEPAPI_VERSION,
        namespace,
        DEPAPI_PLURAL,
        name,
        {"status": {"depapiStatus": depapi_status, "implementation": {"ready": False}}},
    )
    if entry_left and canvas_info_enabled():
        raise kopf.TemporaryError(
            f"ServiceInventory entry {svc_id} of {name}.{namespace} is not deleted yet"
        )


@logwrapper
def setDependentAPIStatus(logw: LogWrapper, namespace, name, url):
    """Helper function to update the url and implementation Ready status on the DependentAPI custom resource.

    The url is always written. The DependentAPI becomes ready once it is registered in the
    Service Inventory, or straight away if the canvas info service is disabled
    (see registerAndPatchDependentAPI).

    Args:
        * namespace (String): namespace of the DependentAPI cutom resours
        * name (String): name of the DependentAPI cutom resours
        * url (String): communication parameter url

    Returns:
        True if the DependentAPI was marked ready.
    """
    logw.info(f"resolved dependent api {name}.{namespace} to {url}")
    api_instance = kubernetes.client.CustomObjectsApi()
    try:
        depapi = api_instance.get_namespaced_custom_object(
            DEPAPI_GROUP, DEPAPI_VERSION, namespace, DEPAPI_PLURAL, name
        )
    except ApiException as e:
        if e.status == HTTP_NOT_FOUND:
            logw.error(f"dependentapi {name}.{namespace} not found")
            raise e
        else:
            logw.error(f"exception getting {name}.{namespace} not found", e.body)
            raise kopf.TemporaryError(
                f"setDependentAPIStatus: Exception in get_namespaced_custom_object: {e.body}"
            )
    return registerAndPatchDependentAPI(
        logw, api_instance, namespace, name, depapi, url
    )


def _svcinv_error_message(e: Exception) -> str:
    message = f"{type(e).__name__}: {e}"
    if len(message) > SVCINV_MESSAGE_MAX_LENGTH:
        message = message[: SVCINV_MESSAGE_MAX_LENGTH - 3] + "..."
    return message


def depapi_status_patch(url, ready, svc_inv_sync, message=None, svc_id=None):
    """Build a merge patch that changes only the status of a DependentAPI.

    A key set to None is removed from the status by the merge patch, so a message
    left by an earlier failure is cleared once the registration succeeds.
    """
    depapi_status = {
        "url": url,
        "svcInvSync": svc_inv_sync,
        "svcInvSyncMessage": message,
    }
    if svc_id is not None:
        depapi_status["svcInvID"] = svc_id
    return {
        "status": {"depapiStatus": depapi_status, "implementation": {"ready": ready}}
    }


def patchDependentAPIStatus(api_instance, namespace, name, patch):
    try:
        _ = api_instance.patch_namespaced_custom_object(
            DEPAPI_GROUP, DEPAPI_VERSION, namespace, DEPAPI_PLURAL, name, patch
        )
    except ApiException as e:
        raise kopf.TemporaryError(
            f"patchDependentAPIStatus: Exception in patch_namespaced_custom_object: {e.body}"
        )


@logwrapper
def registerAndPatchDependentAPI(
    logw: LogWrapper, api_instance, namespace, name, depapi, url
) -> bool:
    """Register a resolved DependentAPI in the Service Inventory and write the result to its status.

    Components find their dependencies only through the canvas info service (UC007), so the
    DependentAPI is ready only once its Service Inventory entry exists. If the registration
    fails, the url and the failure are still written, the DependentAPI stays not ready and
    the retryServiceInventory timer tries again. If the canvas info service is disabled,
    there is nothing to wait for and the DependentAPI is ready straight away.

    Returns:
        True if the DependentAPI was marked ready.
    """
    if not canvas_info_enabled():
        logw.info(
            f"canvas info service disabled, dependent api {name}.{namespace} is ready without a ServiceInventory entry"
        )
        patch = depapi_status_patch(url, True, SVCINV_SYNC_DISABLED)
        patchDependentAPIStatus(api_instance, namespace, name, patch)
        return True

    component_name = safe_get(None, depapi, "metadata", "labels", componentname_label)
    dependency_name = safe_get(None, depapi, "spec", "name")
    specification = safe_get(None, depapi, "spec", "specification")
    try:
        svc_id = updateServiceInventory(
            logw, component_name, dependency_name, specification, url
        )
    except Exception as e:
        message = _svcinv_error_message(e)
        logw.log(
            logging.WARNING,
            f"ServiceInventory registration failed for dependent api {name}.{namespace}, retrying every {SVCINV_RETRY_INTERVAL_SECONDS}s",
            message,
        )
        previous_message = safe_get(
            None, depapi, "status", "depapiStatus", "svcInvSyncMessage"
        )
        previous_sync = safe_get(None, depapi, "status", "depapiStatus", "svcInvSync")
        previous_url = safe_get(None, depapi, "status", "depapiStatus", "url")
        if (
            previous_sync != SVCINV_SYNC_FAILED
            or previous_message != message
            or previous_url != url
        ):
            patch = depapi_status_patch(url, False, SVCINV_SYNC_FAILED, message)
            patchDependentAPIStatus(api_instance, namespace, name, patch)
        return False

    patch = depapi_status_patch(url, True, SVCINV_SYNC_OK, svc_id=svc_id)
    patchDependentAPIStatus(api_instance, namespace, name, patch)
    return True


def svcinv_retry_pending(status, **_) -> bool:
    return (
        canvas_info_enabled()
        and safe_get(None, status, "depapiStatus", "svcInvSync") == SVCINV_SYNC_FAILED
        and bool(safe_get(None, status, "depapiStatus", "url"))
        and safe_get(None, status, "implementation", "ready") is not True
    )


@kopf.timer(
    DEPAPI_GROUP,
    DEPAPI_VERSION,
    DEPAPI_PLURAL,
    interval=SVCINV_RETRY_INTERVAL_SECONDS,
    initial_delay=SVCINV_RETRY_INTERVAL_SECONDS,
    when=svcinv_retry_pending,
)
async def retryServiceInventory(body, status, namespace, name, **kwargs):
    """Retry the Service Inventory registration of a resolved DependentAPI.

    Runs only for DependentAPIs whose registration failed (status.depapiStatus.svcInvSync
    is 'failed'). The create/update handler gives up after its kopf retries, so without
    this timer a DependentAPI would stay not ready after the canvas info service
    comes back.
    """
    logw = LogWrapper(
        handler_name="retryServiceInventory", function_name="retryServiceInventory"
    )
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=f"DepAPI/{name}",
    )
    url = safe_get(None, status, "depapiStatus", "url")
    api_instance = kubernetes.client.CustomObjectsApi()
    if registerAndPatchDependentAPI(logw, api_instance, namespace, name, body, url):
        logw.info(f"ServiceInventory registration of {name}.{namespace} succeeded")
