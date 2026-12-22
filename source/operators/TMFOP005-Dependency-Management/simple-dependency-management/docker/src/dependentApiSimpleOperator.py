from utils import safe_get
import kopf
import logging
import os
from typing import List, Dict, Any
import kubernetes.client
from kubernetes.client.rest import ApiException

from service_inventory_client import ServiceInventoryAPI
from component_reg_client import ComponentRegistryClient

from log_wrapper import LogWrapper, logwrapper

DEPAPI_GROUP = "oda.tmforum.org"
DEPAPI_VERSION = "v1"
DEPAPI_PLURAL = "dependentapis"

COMP_GROUP = "oda.tmforum.org"
COMP_VERSION = "v1"
COMP_PLURAL = "components"

API_PLURAL = "exposedapis"

HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409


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


def implementationReady(depapiBody):
    return safe_get(None, depapiBody, "status", "implementation", "ready")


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


@logwrapper
def compreg_service_discovery(
    logw: LogWrapper, oas_specification: str, own_comp_name: str
) -> str:
    """
    Recursively search for ExposedAPIs implementing the oas_specification, starting from the given registry.
    Returns the first matching ExposedAPI.
    """
    logw.info(f"searching for spec", oas_specification)
    component_registry_urls = [COMPONENT_REGISTRY_URL]
    visited = set()
    while component_registry_urls:
        current_url = component_registry_urls.pop(0)
        if current_url in visited:
            continue
        visited.add(current_url)

        client = ComponentRegistryClient(current_url)
        # 1. Search local registry
        matches = client.find_exposed_apis(oas_specification)
        logw.debugInfo(f"found {len(matches)} in {current_url}", matches)
        if matches:
            # sort matches from same component to end of list
            matches = sorted(
                matches,
                key=lambda api: (
                    1 if api.get("name", "").startswith(own_comp_name) else 0
                ),
            )
            for api in matches:
                component_id = api["resourceRelationship"][0]["resource"]["id"]
                comp_reg = component_id.split(":")[0]
                comp_name = component_id.split(":")[1]
                logw.debug(f"Component: {comp_name} (Registry: {comp_reg})")
                api_name = api.get("name", None)
                api_url = get_characteristic(api["resourceCharacteristic"], "url")
                api_status = api["resourceStatus"]
                logw.debug(f"  - API: {api_name}, status: {api_status}, URL: {api_url}")
                if api_status == "available" and api_url:
                    logw.info(
                        f"return url {api_url} for api {api_name} from component {comp_name} in registry {comp_reg}"
                    )
                    return api_url
                raise kopf.TemporaryError(
                    f"compreg_service_discovery: API {api_name} in component {comp_name} is not ready (status: {api_status}) or missing url"
                )

        # 2. Query upstream registries
        upstreams = client.get_upstream_registries()
        component_registry_urls.extend(upstreams)

    return None  # No matches found in any registry


@logwrapper
def customresource_service_discovery(
    logw: LogWrapper, spec_url: str, own_comp_name: str
) -> str:
    exp_apis = get_expapi()
    # sort own component's APIs to end of list, to prioritize other components implementing the same API spec
    apis = sorted(
        exp_apis["items"],
        key=lambda api: (
            1
            if api.get("metadata", {}).get("name", "").startswith(own_comp_name)
            else 0
        ),
    )
    for exp_api in apis:
        if not ("specification" in exp_api["spec"].keys()):
            continue
        else:
            if (
                exp_api["spec"]["apiType"] == "openapi"
                and exp_api.get("spec", {}).get("specification", {}).get("url")
                == spec_url
                and safe_get(False, exp_api, "status", "implementation", "ready")
                == True
            ):
                return exp_api["status"]["apiStatus"]["url"]
    return None


@logwrapper
def service_discovery(logw: LogWrapper, spec_url: str, own_comp_name: str) -> str:
    if COMPONENT_REGISTRY_URL:
        return compreg_service_discovery(logw, spec_url, own_comp_name)
    return customresource_service_discovery(logw, spec_url, own_comp_name)


@logwrapper
def get_depapi_url(logw: LogWrapper, depapi_name, depapi_namespace):
    dep_api = get_depapi_spec(logw, depapi_name, depapi_namespace)
    dep_name = dep_api.get("name")
    comp_name = depapi_name[: depapi_name.rfind(dep_name) - 1]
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


# triggered when an oda.tmforum.org dependentapi resource is created or updated
@kopf.on.resume(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
@kopf.on.create(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
@kopf.on.update(DEPAPI_GROUP, DEPAPI_VERSION, DEPAPI_PLURAL, retries=5)
async def dependentApiCreate(
    meta, spec, status, body, namespace, labels, name, **kwargs
):
    logw = LogWrapper(
        handler_name="dependentApiCreate", function_name="dependentApiCreate"
    )
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=f"DepAPI/{name}",
    )

    logw.debugInfo(f"Create/Update  called with for name {name}.{namespace}", body)

    # Dummy implementation set dummy url and ready status
    if not implementationReady(body):  # avoid recursion
        url = get_depapi_url(logw, name, namespace)
        if url != None:
            setDependentAPIStatus(logw, namespace, name, url)
    elif ready_while_canvas_info_disabled(status):
        # The DependentAPI became ready while the canvas info service was disabled, and the
        # operator now runs with it enabled (it restarts when CANVAS_INFO_ENDPOINT changes,
        # and on.resume brings it here). Register the url it already has, so the component
        # can find the dependency.
        url = safe_get(None, status, "depapiStatus", "url")
        logw.info(
            f"canvas info service enabled, registering dependent api {name}.{namespace} that became ready while it was disabled"
        )
        api_instance = kubernetes.client.CustomObjectsApi()
        registerAndPatchDependentAPI(logw, api_instance, namespace, name, body, url)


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
    return ok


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


@kopf.on.field(
    DEPAPI_GROUP,
    DEPAPI_VERSION,
    DEPAPI_PLURAL,
    field="status.implementation",
    retries=5,
)
async def updateDepedentAPIReady(
    meta, spec, status, body, namespace, labels, name, **kwargs
):
    """moved from componentOperator to here, to avoid inifite loops.
    If possible to configure kopf correctly it should be ported back to componentOperator

    Processes status updates to the *implementation* status in the child DependentAPI Custom resources, so that the Component status reflects a summary of all the childrens status.

    Args:
        * meta (Dict): The metadata from the DependentAPI resource
        * spec (Dict): The spec from the yaml DependentAPI resource showing the intent (or desired state)
        * status (Dict): The status from the DependentAPI resource showing the actual state.
        * body (Dict): The entire DependentAPI resource definition
        * namespace (String): The namespace for the DependentAPI resource
        * labels (Dict): The labels attached to the DependentAPI resource. All ODA Components (and their children) should have a oda.tmforum.org/componentName label
        * name (String): The name of the DependentAPI resource

    Returns:
        No return value, nothing to write into the status.
    """
    logw = LogWrapper(
        handler_name="updateDepedentAPIReady", function_name="updateDepedentAPIReady"
    )
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=f"DepAPI/{name}",
    )
    logw.debugInfo(f"updateDepedentAPIReady called for {name}.{namespace}", body)
    if "ready" in status["implementation"].keys():
        if status["implementation"]["ready"] == True:
            depapi_url = safe_get(None, status, "depapiStatus", "url")
            if "ownerReferences" in meta.keys():
                parent_component_name = meta["ownerReferences"][0]["name"]
                logw.info(f"reading component {parent_component_name}")
                try:
                    api_instance = kubernetes.client.CustomObjectsApi()
                    parent_component = api_instance.get_namespaced_custom_object(
                        COMP_GROUP,
                        COMP_VERSION,
                        namespace,
                        COMP_PLURAL,
                        parent_component_name,
                    )
                except ApiException as e:
                    # Cant find parent component (if component in same chart as other kubernetes resources it may not be created yet)
                    if e.status == HTTP_NOT_FOUND:
                        raise kopf.TemporaryError(
                            "Cannot find parent component " + parent_component_name
                        )
                    logw.exception(
                        f"Exception when calling api_instance.get_namespaced_custom_object {parent_component_name}",
                        e.body,
                    )
                    raise kopf.TemporaryError(
                        f"Exception when calling api_instance.get_namespaced_custom_object {parent_component_name}: {e.body}"
                    )
                # find the correct array entry to update either in coreDependentAPIs, managementAPIs or securityAPIs
                for key in range(len(parent_component["status"]["coreDependentAPIs"])):
                    if (
                        parent_component["status"]["coreDependentAPIs"][key]["uid"]
                        == meta["uid"]
                    ):
                        if (
                            parent_component["status"]["coreDependentAPIs"][key][
                                "ready"
                            ]
                            != True
                        ):  # avoid recursion
                            logw.info(
                                f"patching coreDependentAPI {key} in component {parent_component_name}"
                            )
                            parent_component["status"]["coreDependentAPIs"][key][
                                "ready"
                            ] = True
                            parent_component["status"]["coreDependentAPIs"][key][
                                "url"
                            ] = depapi_url
                            try:
                                _ = api_instance.patch_namespaced_custom_object(
                                    COMP_GROUP,
                                    COMP_VERSION,
                                    namespace,
                                    COMP_PLURAL,
                                    parent_component_name,
                                    parent_component,
                                )
                            except ApiException as e:
                                raise kopf.TemporaryError(
                                    f"updateDepedentAPIReady: Exception in patch_namespaced_custom_object: {e.body}"
                                )
                        return
