"""Kubernetes operator for ODA Component custom resources.

Normally this module is deployed as part of an ODA Canvas. It uses the kopf kubernetes operator framework (https://kopf.readthedocs.io/).
It registers handler functions for:

1. New ODA Components - to create, update or delete child ExposedAPI, DependentAPI, SecretsManagement and IdentityConfig custom resources. see `coreAPIs <#componentOperator.componentOperator.coreAPIs>`_ and `securityAPIs <#componentOperator.componentOperator.securityAPIs>`_
2. Changes to those child resources, so that the Component's deployment status (status.summary/status.deployment_status) reflects the status of all its children. Each child reports its own status, and only the overall deployment status is stored in the Component. see `childChanged <#componentOperator.componentOperator.childChanged>`_ and `calculateDeploymentStatus <#componentOperator.componentOperator.calculateDeploymentStatus>`_
3. For new Services, Deployments, PersistentVolumeClaims and Jobs that have a oda.tmforum.org/componentName label. These resources are updated to become children of the ODA Component resource. see `adopt_deployment <#componentOperator.componentOperator.adopt_deployment>`_ , `adopt_persistentvolumeclaim <#componentOperator.componentOperator.adopt_persistentvolumeclaim>`_ , `adopt_job <#componentOperator.componentOperator.adopt_job>`_ and `adopt_service <#componentOperator.componentOperator.adopt_service>`_
"""

import kopf
import kubernetes.client
import logging
import traceback
from kubernetes.client.rest import ApiException
import os
import asyncio
from log_wrapper import LogWrapper, logwrapper
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable

# Setup logging
logging_level = os.environ.get("LOGGING", logging.INFO)
kopf_logger = logging.getLogger()
kopf_logger.setLevel(logging.WARNING)
logger = logging.getLogger("ComponentOperator")
logger.setLevel(int(logging_level))
logger.info(f"Logging set to %s", logging_level)
logger.debug("debug logging active")

LogWrapper.set_defaultLogger(logger)

CICD_BUILD_TIME = os.getenv("CICD_BUILD_TIME")
GIT_COMMIT_SHA = os.getenv("GIT_COMMIT_SHA")
if CICD_BUILD_TIME:
    logger.info(f"CICD_BUILD_TIME=%s", CICD_BUILD_TIME)
if GIT_COMMIT_SHA:
    logger.info(f"GIT_COMMIT_SHA=%s", GIT_COMMIT_SHA)

# get namespace to monitor
component_namespace = os.environ.get("COMPONENT_NAMESPACE", "components")
logger.info(f"Monitoring namespace %s", component_namespace)

componentname_label = os.getenv("COMPONENTNAME_LABEL", "oda.tmforum.org/componentName")

# Constants
HTTP_CONFLICT = 409
HTTP_NOT_FOUND = 404
GROUP = "oda.tmforum.org"
VERSION = "v1"
EXPOSEDAPIS_PLURAL = "exposedapis"
EXPOSEDAPI_KIND = "ExposedAPI"
COMPONENTS_PLURAL = "components"

SECRETSMANAGEMENT_GROUP = "oda.tmforum.org"
SECRETSMANAGEMENT_VERSION = "v1"
SECRETSMANAGEMENT_PLURAL = "secretsmanagements"
SECRETSMANAGEMENT_KIND = "SecretsManagement"

IDENTITYCONFIG_GROUP = "oda.tmforum.org"
IDENTITYCONFIG_VERSION = "v1"
IDENTITYCONFIG_PLURAL = "identityconfigs"
IDENTITYCONFIG_KIND = "IdentityConfig"

DEPENDENTAPI_GROUP = "oda.tmforum.org"
DEPENDENTAPI_VERSION = "v1"
DEPENDENTAPI_PLURAL = "dependentapis"
DEPENDENTAPI_KIND = "DependentAPI"

IDENTITY_PROVIDER_NOT_SET = "Not set"

PUBLISHEDNOTIFICATIONS_PLURAL = "publishednotifications"
SUBSCRIBEDNOTIFICATIONS_PLURAL = "subscribednotifications"

# The Component segments that can declare ExposedAPIs and DependentAPIs.
SEGMENTS = ("coreFunction", "managementFunction", "securityFunction")

# Status keys that earlier versions of the Canvas cached in the Component status. The status of each
# child now lives only in the child resource, so these keys are removed from existing Components the
# first time their deployment status is calculated (see build_status_patch).
LEGACY_STATUS_KEYS = (
    "coreAPIs",
    "managementAPIs",
    "securityAPIs",
    "coreDependentAPIs",
    "managementDependentAPIs",
    "securityDependentAPIs",
    "securitySecretsManagement",
    "identityConfig",
    "identityConfig/status.summary/status.deployment_status",
    "publishedEvents",
    "subscribedEvents",
)

# The key kopf uses for the summary handler result in earlier versions. Kept, because the Canvas
# portals, the BDD tests, the Resource Inventory and the Component CRD printer column all read
# status.summary/status.deployment_status.
SUMMARY_STATUS_KEY = "summary/status"


# The finalizer name this operator uses. It must not be kopf's default, which every other kopf
# operator in the Canvas shares: this operator watches the child resources (ExposedAPI, DependentAPI,
# IdentityConfig, SecretsManagement) with kopf.on.event only, and kopf removes its finalizer from any
# object it watches without a deletion handler. With the shared name it would strip the finalizer
# that the child's own operator needs to run its deletion handler, and fight that operator over it.
# The operator adds this finalizer to Components only, for its componentDeleted handler.
OPERATOR_FINALIZER = "oda.tmforum.org/component-operator"


# Run all the handlers of a change in one go, on the same version of the Component. By default kopf runs
# one handler at a time, each on the latest version, and then records the latest version as handled. A
# change that arrived in between never reached the handlers that had already run.
kopf.set_default_lifecycle(kopf.lifecycles.all_at_once)


@kopf.on.startup()
def configure(settings: kopf.OperatorSettings, **_):
    # try to recover from broken watchers https://github.com/nolar/kopf/issues/1036
    settings.watching.server_timeout = 1 * 60
    settings.persistence.finalizer = OPERATOR_FINALIZER


async def reconcileExposedAPIs(handler_name, segment, spec, old, body, namespace, name):
    """Create, update and delete the ExposedAPIs that one segment of a Component declares.

    Shared by the coreAPIs, managementAPIs and securityAPIs handlers.

    Args:
        * handler_name (String): The name of the calling handler, for logging
        * segment (String): coreFunction, managementFunction or securityFunction
        * spec (Dict): The Component spec (desired state)
        * old (Dict): The Component before this update, or None on create and resume
        * body (Dict): The entire Component
        * namespace (String): The namespace for the Component
        * name (String): The name of the Component

    Returns:
        None, so that nothing is stored in the Component status.

    :meta private:
    """
    logw = LogWrapper(handler_name=handler_name, function_name=handler_name)
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=quick_get_comp_name(body),
    )
    logw.debugInfo(f"{handler_name} handler called", body)
    try:
        await processExposedAPIs(
            logw, spec, safe_get({}, old or {}, "spec"), namespace, name, segment
        )
    except kopf.TemporaryError:
        raise  # allow the operator to retry
    except Exception as e:
        logw.error(f"Unhandled exception {e}: {traceback.format_exc()}")
    return None


async def reconcileDependentAPIs(
    handler_name, segment, spec, old, body, namespace, name
):
    """Create, update and delete the DependentAPIs that one segment of a Component declares.

    Shared by the coreDependentAPIs, managementDependentAPIs and securityDependentAPIs handlers.

    Args:
        * handler_name (String): The name of the calling handler, for logging
        * segment (String): coreFunction, managementFunction or securityFunction
        * spec (Dict): The Component spec (desired state)
        * old (Dict): The Component before this update, or None on create and resume
        * body (Dict): The entire Component
        * namespace (String): The namespace for the Component
        * name (String): The name of the Component

    Returns:
        None, so that nothing is stored in the Component status.

    :meta private:
    """
    logw = LogWrapper(handler_name=handler_name, function_name=handler_name)
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=quick_get_comp_name(body),
    )
    logw.debugInfo(f"{handler_name} handler called", body)
    try:
        await processDependentAPIs(
            logw, spec, safe_get({}, old or {}, "spec"), namespace, name, segment
        )
    except kopf.TemporaryError:
        raise  # allow the operator to retry
    except Exception as e:
        logw.error(f"Unhandled exception {e}: {traceback.format_exc()}")
    return None


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def coreAPIs(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **coreFunction.exposedAPIs** of new or updated components.

    Creates, updates and deletes the child ExposedAPI resources. Their status is not copied into the
    Component: see `updateDeploymentStatus <#componentOperator.componentOperator.updateDeploymentStatus>`_.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None

    :meta public:
    """
    return await reconcileExposedAPIs(
        "coreAPIs", "coreFunction", spec, old, body, namespace, name
    )


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def managementAPIs(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **managementFunction.exposedAPIs** of new or updated components.

    Creates, updates and deletes the child ExposedAPI resources.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None

    :meta public:
    """
    return await reconcileExposedAPIs(
        "managementAPIs", "managementFunction", spec, old, body, namespace, name
    )


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def securityAPIs(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **securityFunction.exposedAPIs** of new or updated components.

    Creates, updates and deletes the child ExposedAPI resources.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None

    :meta public:
    """
    return await reconcileExposedAPIs(
        "securityAPIs", "securityFunction", spec, old, body, namespace, name
    )


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def coreDependentAPIs(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **coreFunction.dependentAPIs** of new or updated components.

    Creates, updates and deletes the child DependentAPI resources.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None

    :meta public:
    """
    return await reconcileDependentAPIs(
        "coreDependentAPIs", "coreFunction", spec, old, body, namespace, name
    )


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def managementDependentAPIs(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **managementFunction.dependentAPIs** of new or updated components.

    Creates, updates and deletes the child DependentAPI resources.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None

    :meta public:
    """
    return await reconcileDependentAPIs(
        "managementDependentAPIs",
        "managementFunction",
        spec,
        old,
        body,
        namespace,
        name,
    )


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def securityDependentAPIs(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **securityFunction.dependentAPIs** of new or updated components.

    Creates, updates and deletes the child DependentAPI resources.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None

    :meta public:
    """
    return await reconcileDependentAPIs(
        "securityDependentAPIs", "securityFunction", spec, old, body, namespace, name
    )


# A Component without ExposedAPIs is at this stage before kopf has finished with its creation. kopf then
# sees no change of the status, so an update handler alone would never create the IdentityConfig.
@kopf.on.resume(
    GROUP,
    VERSION,
    COMPONENTS_PLURAL,
    field="status.summary/status.deployment_status",
    value="In-Progress-IDConfOp",
    retries=5,
)
@kopf.on.create(
    GROUP,
    VERSION,
    COMPONENTS_PLURAL,
    field="status.summary/status.deployment_status",
    value="In-Progress-IDConfOp",
    retries=5,
)
@kopf.on.update(
    GROUP,
    VERSION,
    COMPONENTS_PLURAL,
    field="status.summary/status.deployment_status",
    value="In-Progress-IDConfOp",
    retries=5,
)
async def identityConfig(
    meta, spec, status, body, namespace, labels, name, old, new, **kwargs
):  # temporarily changed name
    """Handler function for **identityConfig** part of new or updated components.

    Processes the **identityConfig** part of the component envelope and creates the child IdentityConfig resource.

    Args:
        * meta (Dict): The metadata from the yaml component envelope
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * status (Dict): The status from the yaml component envelope showing the actual state.
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * labels (Dict): The labels attached to the component. All ODA Components (and their children) should have a oda.tmforum.org/componentName label
        * name (String): The name of the component
        * old (Dict): The old component (for updates)
        * new (Dict): The new component (for updates)

    Returns:
        None, so that nothing is stored in the Component status. The IdentityConfig operator reports
        the result in the IdentityConfig's own status.
    """
    logw = LogWrapper(handler_name="identityconfig", function_name="identityconfig")
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=quick_get_comp_name(body),
    )
    logw.debugInfo("identityconfig handler called", body)

    # del unused-arguments for linting
    del meta, status, old, new, labels, kwargs
    if not safe_get(None, spec, "securityFunction", "canvasSystemRole"):
        logw.info(
            "The Component spec declares no securityFunction.canvasSystemRole: "
            "an IdentityConfig, if the component has one, is packaged in its Helm chart"
        )
        return None

    try:
        # check if the identityConfig resource already exists
        identityConfigName = name
        identityConfig = None

        custom_objects_api = kubernetes.client.CustomObjectsApi()
        try:
            identityConfig = custom_objects_api.get_namespaced_custom_object(
                group=IDENTITYCONFIG_GROUP,
                version=IDENTITYCONFIG_VERSION,
                namespace=namespace,
                plural=IDENTITYCONFIG_PLURAL,
                name=identityConfigName,
            )
            logw.info(f"IdentityConfig resource already exists")
            logw.debug(f"IdentityConfig resource {identityConfig}")
        except ApiException as e:
            if e.status == HTTP_NOT_FOUND:
                logw.info(f"IdentityConfig resource does not exist")
                logw.debug(f"Creating IdentityConfig {identityConfigName}")
            else:
                logw.error(
                    f"Exception when calling CustomObjectsApi->get_namespaced_custom_object {e}"
                )
                raise kopf.TemporaryError(e)

        if identityConfig:
            this_component = {
                "metadata": {
                    "ownerReferences": [
                        {
                            "kind": "Component",
                            "uid": safe_get(None, body, "metadata", "uid"),
                        }
                    ]
                }
            }
            if isStaleChild(identityConfig, this_component):
                raise kopf.TemporaryError(
                    f"IdentityConfig {identityConfigName} from an earlier Component is still being deleted.",
                    delay=CHILD_REPLACE_RETRY_DELAY_SECONDS,
                )
            if isPackagedSeparately(identityConfig):
                logw.info(
                    "IdentityConfig is packaged in the component's Helm chart: leaving it unchanged"
                )
                return None
            # compare existing identityConfig and Patch resource if it has changed
            resourceChanged = False
            if (
                identityConfig["spec"]["canvasSystemRole"]
                != spec["securityFunction"]["canvasSystemRole"]
            ):
                identityConfig["spec"]["canvasSystemRole"] = spec["securityFunction"][
                    "canvasSystemRole"
                ]
                resourceChanged = True
                logw.info(f"Updating canvasSystemRole")

            if "componentRole" in spec["securityFunction"]:
                if "componentRole" in identityConfig["spec"]:
                    if (
                        identityConfig["spec"]["componentRole"]
                        != spec["securityFunction"]["componentRole"]
                    ):
                        identityConfig["spec"]["componentRole"] = spec[
                            "securityFunction"
                        ]["componentRole"]
                        resourceChanged = True
                        logw.info(f"Updating componentRole")
                else:
                    identityConfig["spec"]["componentRole"] = spec["securityFunction"][
                        "componentRole"
                    ]
                    resourceChanged = True
                    logw.info(f"Adding componentRole")
            else:
                if "componentRole" in identityConfig["spec"]:
                    del identityConfig["spec"]["componentRole"]
                    resourceChanged = True
                    logw.info(f"Removing componentRole")

            if resourceChanged:
                try:
                    identityConfig = custom_objects_api.patch_namespaced_custom_object(
                        group=IDENTITYCONFIG_GROUP,
                        version=IDENTITYCONFIG_VERSION,
                        namespace=namespace,
                        plural=IDENTITYCONFIG_PLURAL,
                        name=identityConfigName,
                        body=identityConfig,
                    )
                    logw.info(f"IdentityConfig resource patched")
                    logw.debug(f"IdentityConfig resource {identityConfig}")
                except ApiException as e:
                    logw.error(
                        f"Exception when calling CustomObjectsApi->patch_namespaced_custom_object {e}"
                    )
                    raise kopf.TemporaryError(e)
                logw.info("IdentityConfig resource updated")
                return None
            else:
                logw.debug("IdentityConfig resource unchanged")
                return None

        else:  # identityConfig does not exist

            identityConfigResource = {
                "canvasSystemRole": spec["securityFunction"]["canvasSystemRole"]
            }
            if "componentRole" in spec["securityFunction"]:
                identityConfigResource["componentRole"] = spec["securityFunction"][
                    "componentRole"
                ]
                logw.info(f"Adding componentRole statically defined roles")

            # Normalize security exposed APIs so version-aware declarations are handled consistently
            raw_security_apis = safe_get([], spec, "securityFunction", "exposedAPIs")
            normalized_security_apis = normalize_apis(raw_security_apis, "exposed")

            # check if the component has a partyrole API
            partyRoleAPI = None
            for api in normalized_security_apis:
                api_name = (api.get("name") or "").lower()
                if "partyrole" in api_name:
                    partyRoleAPI = {
                        "implementation": api["implementation"],
                        "path": api["path"],
                        "port": api["port"],
                    }
                    break

            if partyRoleAPI:
                logw.info("Adding componentRole-PartyRole dynamically defined roles")
                identityConfigResource["partyRoleAPI"] = partyRoleAPI

            # check if the component has a userrolesandpermissions API
            permissionSpecificationSetAPI = None
            for api in normalized_security_apis:
                api_name = (api.get("name") or "").lower()
                if "userrolesandpermissions" in api_name:
                    permissionSpecificationSetAPI = {
                        "implementation": api["implementation"],
                        "path": api["path"],
                        "port": api["port"],
                    }
                    break
            if permissionSpecificationSetAPI:
                logw.info(
                    f"Adding componentRole-PermissionSpecificationSet dynamically defined roles"
                )
                # get the permissionSpecificationSet API and add to the identityConfig
                identityConfigResource["permissionSpecificationSetAPI"] = (
                    permissionSpecificationSetAPI
                )

            # create the identityConfig resource (or patch existing resource if it is present)
            logw.debugInfo(
                f"Calling createIdentityConfig {identityConfigName}",
                f"Calling createIdentityConfig with resource {identityConfigResource}",
            )

            resultStatus = await createIdentityConfigResource(
                logw, identityConfigResource, namespace
            )
            logw.info(f"createIdentityConfigResource returned {resultStatus}")

            logw.info("IdentityConfig resource created")
            return None
    except kopf.TemporaryError as e:
        raise e  # propagate
    except Exception as e:
        logw.error(f"Unhandled exception {e}: {traceback.format_exc()}")
        raise kopf.TemporaryError(e)  # allow the operator to retry


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def securitySecretsManagement(spec, body, namespace, name, old=None, **kwargs):
    """Handler for the **securityFunction.secretsManagement** part of new or updated components.

    Creates the child SecretsManagement resource when the Component requests secrets management, and
    deletes it when the request is removed from the Component.

    Args:
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * old (Dict): The component before this update (None on create and resume)

    Returns:
        None, so that nothing is stored in the Component status.

    :meta public:
    """
    logw = LogWrapper(
        handler_name="securitySecretsManagement",
        function_name="securitySecretsManagement",
    )
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=quick_get_comp_name(body),
    )
    logw.debugInfo("securitySecretsManagement handler called", body)

    try:
        oldSecretsManagement = safe_get(
            {}, old or {}, "spec", "securityFunction", "secretsManagement"
        )
        newSecretsManagement = safe_get(
            {}, spec, "securityFunction", "secretsManagement"
        )
        logw.debug(f"Old SecretsManagement {oldSecretsManagement}")
        logw.debug(f"New SecretsManagement {newSecretsManagement}")

        if newSecretsManagement:
            # TODO[FH] implement check for update: an existing SecretsManagement is left unchanged
            await applyChildResource(
                logw,
                SECRETSMANAGEMENT_PLURAL,
                SECRETSMANAGEMENT_VERSION,
                namespace,
                constructSecretsManagementResourcePayload(newSecretsManagement),
                update_existing=False,
            )
        elif oldSecretsManagement:
            await deleteSecretsManagement(
                logw, name, namespace, "securitySecretsManagement"
            )

    except kopf.TemporaryError as e:
        raise e  # propagate
    except Exception as e:
        logw.error(f"Unhandled exception {e}: {traceback.format_exc()}")
        raise kopf.TemporaryError(e)  # allow the operator to retry
    return None


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def publishedEvents(meta, spec, status, body, namespace, labels, name, **kwargs):
    """Handler function for **publishedEvents** part of new or updated components.

    Processes the **publishedEvents** part of the component envelope and creates the child API resources.

    Args:
        * meta (Dict): The metadata from the yaml component envelope
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * status (Dict): The status from the yaml component envelope showing the actual state.
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * labels (Dict): The labels attached to the component. All ODA Components (and their children) should have a oda.tmforum.org/componentName label
        * name (String): The name of the component

    Returns:
        None, so that nothing is stored in the Component status.

    :meta public:
    """
    logw = LogWrapper(handler_name="publishedEvents", function_name="publishedEvents")
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=quick_get_comp_name(body),
    )
    logw.debugInfo("publishedEvents handler called", body)

    try:

        # get securityFunction exposed APIS
        try:
            publishedEvents = spec["eventNotification"]["publishedEvents"]
            await asyncio.gather(
                *[
                    createPublishedNotificationResource(
                        logw, publishedEvent, namespace, name, "publishedEvents"
                    )
                    for publishedEvent in publishedEvents
                ]
            )
        except KeyError:
            logw.warning(f"component {name} has no publishedEvents property")

    except kopf.TemporaryError as e:
        raise kopf.TemporaryError(e)  # allow the operator to retry
    except Exception as e:
        logw.error(f"Unhandled exception {e}: {traceback.format_exc()}")

    return None


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def subscribedEvents(meta, spec, status, body, namespace, labels, name, **kwargs):
    """Handler function for **subscribedEvents** part of new or updated components.

    Processes the **subscribedEvents** part of the component envelope and creates the child API resources.

    Args:
        * meta (Dict): The metadata from the yaml component envelope
        * spec (Dict): The spec from the yaml component envelope showing the intent (or desired state)
        * status (Dict): The status from the yaml component envelope showing the actual state.
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * labels (Dict): The labels attached to the component. All ODA Components (and their children) should have a oda.tmforum.org/componentName label
        * name (String): The name of the component

    Returns:
        None, so that nothing is stored in the Component status.

    :meta public:
    """
    logw = LogWrapper(handler_name="subscribedEvents", function_name="subscribedEvents")
    logw.set(
        component_name=quick_get_comp_name(body),
        resource_name=quick_get_comp_name(body),
    )
    logw.debugInfo("subscribedEvents handler called", body)

    try:

        # get securityFunction exposed APIS
        try:
            subscribedEvents = spec["eventNotification"]["subscribedEvents"]
            await asyncio.gather(
                *[
                    createSubscribedNotificationResource(
                        logw, subscribedEvent, namespace, name, "subscribedEvents"
                    )
                    for subscribedEvent in subscribedEvents
                ]
            )
        except KeyError:
            logw.warning(f"component {name} has no subscribedEvents property")

    except kopf.TemporaryError as e:
        raise kopf.TemporaryError(e)  # allow the operator to retry
    except Exception as e:
        logw.error(f"Unhandled exception {e}: {traceback.format_exc()}")

    return None


# -------------------------------------------------- HELPER FUNCTIONS -------------------------------------------------- #


@logwrapper
async def deleteExposedAPI(
    logw: LogWrapper, deleteExposedAPIName, namespace, inHandler
):
    """Helper function to delete API Custom objects.

    Args:
        * deleteExposedAPIName (String): Name of the API Custom Object to delete
        * namespace (String): The namespace for the component
        * inHandler (String): The name of the handler that called this function

    Returns:
        No return value

    :meta private:
    """
    await deleteChildResource(
        logw, EXPOSEDAPIS_PLURAL, VERSION, namespace, deleteExposedAPIName
    )


@logwrapper
async def deleteDependentAPI(logw: LogWrapper, dependentAPIName, namespace, inHandler):
    """Helper function to delete DependentAPI Custom objects.

    Args:
        * dependentAPIName (String): Name of the DependentAPI Custom Resource to delete
        * namespace (String): The namespace for the component
        * inHandler (String): The name of the handler that called this function

    Returns:
        No return value

    :meta private:
    """
    await deleteChildResource(
        logw, DEPENDENTAPI_PLURAL, DEPENDENTAPI_VERSION, namespace, dependentAPIName
    )


@logwrapper
async def deleteSecretsManagement(
    logw: LogWrapper, secretsManagementName, namespace, inHandler
):
    """Helper function to delete SecretsManagement Custom objects.

    Args:
        * secretsManagementName (String): Name of the SecretsManagement Custom Resource to delete
        * namespace (String): The namespace for the component
        * inHandler (String): The name of the handler that called this function

    Returns:
        No return value

    :meta private:
    """
    await deleteChildResource(
        logw,
        SECRETSMANAGEMENT_PLURAL,
        SECRETSMANAGEMENT_VERSION,
        namespace,
        secretsManagementName,
    )


@logwrapper
async def deleteIdentityConfig(
    logw: LogWrapper, identityConfigName, namespace, inHandler
):
    """Helper function to delete IdentityConfig Custom objects.

    Args:
        * identityConfigName (String): Name of the IdentityConfig Custom Resource to delete
        * namespace (String): The namespace for the component
        * inHandler (String): The name of the handler that called this function

    Returns:
        No return value

    :meta private:
    """
    await deleteChildResource(
        logw,
        IDENTITYCONFIG_PLURAL,
        IDENTITYCONFIG_VERSION,
        namespace,
        identityConfigName,
    )


def infer_major_version_from_url(url: str, fallback: str | None = "v4") -> str:
    """
    Given an OAS URL, extract the major TMF API version.
    Examples:
       *_v4.0.0_*.json  -> v4
       *_v5.2.1_*.yaml  -> v5
       /v4/swagger.json -> v4
    """
    if not isinstance(url, str):
        return fallback

    # Pattern 1: *_v4.0.0_*  or *_v5.1.2_*
    match = re.search(r"_v(\d+)\.", url)
    if match:
        return f"v{match.group(1)}"

    # Pattern 2: /v4/ or /v5/
    match = re.search(r"/v(\d+)/", url)
    if match:
        return f"v{match.group(1)}"

    # Pattern 3: TMFxxxx-v4.0.* naming
    match = re.search(r"-v(\d+)\.", url)
    if match:
        return f"v{match.group(1)}"

    return fallback


def normalize_apis(api_list: list, api_type: str = "exposed") -> list:
    """
    Normalize exposedAPI or dependentAPI definitions into fully flattened,
    per-version API entries.

    This function implements the v1 Component schema behaviour, which allows
    multiple API versions to be declared inside the `specification[]` array
    (e.g., v4 and v5 of the same API).

    Behaviour:
    - If specification[] is missing, a default empty spec entry is assumed.
    - For each specification entry (v4, v5, etc.), a separate flattened API object
      is generated. This enables multi-version API support.
    - Fields defined at the root of the API object are used as defaults and are
      overridden by fields defined inside specification[].
    - The output does NOT preserve the specification[] array; instead, each
      versioned entry becomes its own fully flattened record.
    - A missing "version" is inferred from URL if possible.
    - Version is only set when explicitly declared or inferable from URL.
      No synthetic default version is added for naming purposes.
    - The returned structure is always a list of fully resolved per-version API
      items, ready to be used for generating version-specific Custom Resources.

    Returns:
        list[dict]: A list of per-version, fully merged API definitions.

    Example Output:
        [
            { "name": "...", "id": "...", {"specification": {"url": "...","version": "v4"}}, "path": "...", ... },
            { "name": "...", "id": "...", {"specification": {"url": "...","version": "v5"}}, "path": "...", ... }
        ]
    """

    if not isinstance(api_list, list):
        return []

    normalized_apis = []

    common_keys = [
        "apiType",
        "resources",
        "apiSDO",
    ]

    exposed_api_keys = common_keys + [
        "implementation",
        "gatewayConfiguration",
        "path",
        "developerUI",
        "port",
    ]

    # dependentAPIs can be marked optional with `required: false` (issue #663)
    dependent_api_keys = common_keys + ["required"]

    keys_to_flatten = exposed_api_keys if api_type == "exposed" else dependent_api_keys

    for api_obj in api_list:
        if not isinstance(api_obj, dict):
            continue

        name = api_obj.get("name")
        api_id = api_obj.get("id")

        root_fields = {k: api_obj.get(k) for k in keys_to_flatten if k in api_obj}
        # Also allow root-level url/version/specification as defaults
        root_url = api_obj.get("url")
        # Root-level version is optional and only used if explicitly present
        root_raw_version = api_obj.get("version", "")
        if root_raw_version:
            root_version_str = str(root_raw_version).lower().lstrip("v")
            root_major = root_version_str.split(".")[0]
            root_version = f"v{root_major}"
        elif root_url:
            try:
                root_version = infer_major_version_from_url(root_url, None)
            except Exception:
                root_version = None
        else:
            root_version = None

        specs = api_obj.get("specification", [])

        if not specs:
            specs = [{}]

        for spec in specs:
            if not isinstance(spec, dict):
                continue

            entry = {"name": name, "id": api_id}

            spec_url = spec.get("url") or root_url
            raw_version = spec.get("version", "")
            # Normalize version to only major version for building CRD name
            if raw_version:
                version_str = str(raw_version).lower().lstrip("v")
                major = version_str.split(".")[0]
                spec_version = f"v{major}"
            elif spec_url:
                try:
                    spec_version = infer_major_version_from_url(spec_url, None)
                except Exception:
                    spec_version = None
            else:
                spec_version = root_version

            if spec_version:
                entry["version"] = spec_version
            if spec_url:
                entry["url"] = spec_url

            for key in keys_to_flatten:
                if key in spec:
                    entry[key] = spec[key]
                elif key in root_fields:
                    entry[key] = root_fields[key]

            # Only include specification when there is actual specification data
            if spec_url or spec_version:
                spec_obj = {}
                if spec_url:
                    spec_obj["url"] = spec_url
                if spec_version:
                    spec_obj["version"] = spec_version
                entry["specification"] = spec_obj

            normalized_apis.append(entry)

    return normalized_apis


def is_dependentapi_required(api: dict) -> bool:
    """Return whether a dependent API is required.

    The ``required`` flag of a dependentAPI is optional in the Component CRD. When it is
    absent (or null) the dependent API is treated as required, so Components that don't
    set the flag keep the behaviour they had before optional dependencies were supported.

    Args:
        api (dict): A dependentAPI entry of the Component spec, or the spec of a DependentAPI resource.

    Returns:
        bool: False only when ``required`` is explicitly set to false.
    """
    if not isinstance(api, dict):
        return True
    return api.get("required") is not False


def safe_get(default_value, dictionary, *paths):
    """Get a value from nested dictionaries, or default_value if any key on the path is missing.

    Accepts any Mapping, not only dict: kopf passes ``body`` and ``spec`` as read-only Mapping views.
    """
    result = dictionary
    for path in paths:
        if not isinstance(result, Mapping) or path not in result:
            return default_value
        result = result[path]
    return result


def quick_get_comp_name(body):
    return safe_get(None, body, "metadata", "labels", componentname_label)


async def processExposedAPIs(
    logw: LogWrapper,
    spec: dict,
    old_spec: dict,
    namespace: str,
    name: str,
    segment: str,
) -> None:
    """Create, update and delete the ExposedAPIs of one segment (coreFunction, managementFunction or securityFunction).

    The ExposedAPIs that the previous spec declared and the new spec doesn't are deleted. Every
    ExposedAPI that the new spec declares is created, or patched if its spec has changed.
    ExposedAPIs that the Component spec never declared, such as ones packaged separately in the
    component's Helm chart, are left alone.

    Args:
        * logw (LogWrapper): The log wrapper instance for consistent logging
        * spec (Dict): The Component spec showing the intent (or desired state)
        * old_spec (Dict): The Component spec before this update ({} on create and resume)
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * segment (String): coreFunction, managementFunction or securityFunction

    :meta private:
    """
    desired = {
        build_exposedapi_name(name, api): api
        for api in normalize_apis(safe_get([], spec, segment, "exposedAPIs"), "exposed")
    }
    previous = {
        build_exposedapi_name(name, api)
        for api in normalize_apis(
            safe_get([], old_spec, segment, "exposedAPIs"), "exposed"
        )
    }
    logw.debug(f"Exposed API list {list(desired)}")

    for cr_name in sorted(previous - desired.keys()):
        logw.info(f"Deleting ExposedAPI {cr_name}")
        await deleteExposedAPI(logw, cr_name, namespace, segment)

    for cr_name, api in desired.items():
        await applyChildResource(
            logw,
            EXPOSEDAPIS_PLURAL,
            VERSION,
            namespace,
            constructAPIResourcePayload(api, name, segment),
        )


async def processDependentAPIs(
    logw: LogWrapper,
    spec: dict,
    old_spec: dict,
    namespace: str,
    name: str,
    segment: str,
) -> None:
    """Create, update and delete the DependentAPIs of one segment (coreFunction, managementFunction or securityFunction).

    The DependentAPIs that the previous spec declared and the new spec doesn't are deleted. Every
    DependentAPI that the new spec declares is created, or patched if it exists with a different spec.

    Args:
        * logw (LogWrapper): The log wrapper instance for consistent logging
        * spec (Dict): The Component spec showing the intent (or desired state)
        * old_spec (Dict): The Component spec before this update ({} on create and resume)
        * namespace (String): The namespace for the component
        * name (String): The name of the component
        * segment (String): coreFunction, managementFunction or securityFunction

    :meta private:
    """
    desired = {
        build_dependentapi_name(name, api): api
        for api in normalize_apis(
            safe_get([], spec, segment, "dependentAPIs"), "dependent"
        )
        if isinstance(api, dict) and api.get("name")
    }
    previous = {
        build_dependentapi_name(name, api)
        for api in normalize_apis(
            safe_get([], old_spec, segment, "dependentAPIs"), "dependent"
        )
        if isinstance(api, dict) and api.get("name")
    }
    logw.debug(f"Dependent API list {list(desired)}")

    for cr_name in sorted(previous - desired.keys()):
        logw.info(f"Deleting DependentAPI {cr_name} ({segment})")
        await deleteDependentAPI(logw, cr_name, namespace, segment)

    for cr_name, api in desired.items():
        await applyChildResource(
            logw,
            DEPENDENTAPI_PLURAL,
            DEPENDENTAPI_VERSION,
            namespace,
            constructDependentAPIResourcePayload(api, cr_name, segment),
            remove_old_fields=True,
        )


def labelChildResource(resource: dict, component_name: str) -> dict:
    """Label a child resource with the name of the Component it belongs to.

    The oda.tmforum.org/componentName label is how the Component operator finds the children of a
    Component, whether it created them or they were packaged separately in the component's Helm
    chart (ADR-0022).

    Args:
        * resource (Dict): The child resource
        * component_name (String): The name of the Component

    Returns:
        The same resource, labelled.

    :meta private:
    """
    resource["metadata"].setdefault("labels", {})[componentname_label] = component_name
    return resource


# How long applyChildResource waits for a child left over from an earlier Component with the same
# name to be deleted, before it hands back to kopf to retry. A component that is uninstalled and
# installed again straight away meets its old children, still being deleted, under the same names.
CHILD_REPLACE_WAIT_SECONDS = 30
CHILD_REPLACE_POLL_SECONDS = 2
CHILD_REPLACE_RETRY_DELAY_SECONDS = 10


def isStaleChild(existing: dict, resource: dict) -> bool:
    """Is an existing child left over from before, so that it must not be reused?

    It is if it is being deleted, or if it belongs to a different Component (an earlier Component
    with the same name, whose children the garbage collector is about to delete).

    Args:
        * existing (Dict): The child resource found in the cluster
        * resource (Dict): The child resource the Component wants, with its owner reference

    Returns:
        True if the existing child must be left to be deleted and created again.

    :meta private:
    """
    meta = existing.get("metadata") or {}
    if meta.get("deletionTimestamp"):
        return True
    wanted = componentOwnerUids(resource)
    current = componentOwnerUids(existing)
    return bool(wanted and current and not (wanted & current))


def componentOwnerUids(resource: dict) -> set:
    """The uids of the Components a resource has an owner reference to.

    A child that the Component operator created has one. A child packaged separately in the
    component's Helm chart (ADR-0022) has none: it belongs to its Component through its
    oda.tmforum.org/componentName label.

    :meta private:
    """
    return {
        owner.get("uid")
        for owner in safe_get([], resource, "metadata", "ownerReferences") or []
        if owner.get("kind") == "Component"
    }


async def getChildResource(logw: LogWrapper, plural, version, namespace, name):
    """Read a child Custom Resource of a Component, or None if it doesn't exist.

    :meta private:
    """
    try:
        return kubernetes.client.CustomObjectsApi().get_namespaced_custom_object(
            group=GROUP,
            version=version,
            namespace=namespace,
            plural=plural,
            name=name,
        )
    except ApiException as e:
        if e.status == HTTP_NOT_FOUND:
            return None
        logw.warning(f"Exception reading {plural}/{name}: {e}")
        raise kopf.TemporaryError(f"Exception reading {plural}/{name}.")


def withOldFieldsRemoved(existing_spec: dict, spec: dict) -> dict:
    """Build the merge patch that turns an existing spec into the wanted one.

    A merge patch leaves a field that it doesn't mention as it is, so a field that the wanted spec no
    longer has is set to None, which removes it.

    :meta private:
    """
    patch = dict.fromkeys(existing_spec.keys() - spec.keys())
    for key, value in spec.items():
        current = existing_spec.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            value = withOldFieldsRemoved(current, value)
        patch[key] = value
    return patch


async def applyChildResource(
    logw: LogWrapper,
    plural,
    version,
    namespace,
    resource,
    update_existing=True,
    remove_old_fields=False,
):
    """Create a child Custom Resource of a Component, or patch it if its spec has changed.

    A child with the same name that is being deleted, or that belongs to an earlier Component with
    the same name, is never reused: this waits for it to go and then creates the child again. Reusing
    it would leave the Component without the child once its deletion completes.

    Args:
        * logw (LogWrapper): The log wrapper instance for consistent logging
        * plural (String): The plural of the child resource type, e.g. exposedapis
        * version (String): The API version of the child resource type
        * namespace (String): The namespace for the Component and its children
        * resource (Dict): The child resource, as built by one of the construct...ResourcePayload helpers
        * update_existing (Boolean): Patch the spec of a child that already exists, if it has changed.
          A child that was packaged separately in the Helm chart is never patched.
        * remove_old_fields (Boolean): When patching, also remove the spec fields that resource doesn't have

    Returns:
        No return value. The child's status is not copied into the Component.

    :meta private:
    """
    resource_name = resource["metadata"]["name"]
    custom_objects_api = kubernetes.client.CustomObjectsApi()
    existing = await getChildResource(logw, plural, version, namespace, resource_name)

    waited = 0
    while existing is not None and isStaleChild(existing, resource):
        if waited >= CHILD_REPLACE_WAIT_SECONDS:
            raise kopf.TemporaryError(
                f"{plural}/{resource_name} from an earlier Component is still being deleted.",
                delay=CHILD_REPLACE_RETRY_DELAY_SECONDS,
            )
        logw.info(
            f"Waiting for {plural}/{resource_name} from an earlier Component to be deleted"
        )
        await asyncio.sleep(CHILD_REPLACE_POLL_SECONDS)
        waited += CHILD_REPLACE_POLL_SECONDS
        existing = await getChildResource(
            logw, plural, version, namespace, resource_name
        )

    try:
        if existing is None:
            logw.info(f"Creating {resource['kind']} {resource_name}")
            created = custom_objects_api.create_namespaced_custom_object(
                group=GROUP,
                version=version,
                namespace=namespace,
                plural=plural,
                body=resource,
            )
            logw.debugInfo(f"{resource['kind']} created {resource_name}", created)
        elif (
            update_existing
            and not isPackagedSeparately(existing)
            and existing.get("spec") != resource["spec"]
        ):
            if remove_old_fields:
                spec_patch = withOldFieldsRemoved(
                    existing.get("spec") or {}, resource["spec"]
                )
                resource = {**resource, "spec": spec_patch}
            logw.debug(f"Old {resource['kind']} spec {existing.get('spec')}")
            logw.debug(f"New {resource['kind']} spec {resource['spec']}")
            patched = custom_objects_api.patch_namespaced_custom_object(
                group=GROUP,
                version=version,
                namespace=namespace,
                plural=plural,
                name=resource_name,
                body=resource,
            )
            logw.debugInfo(f"{resource['kind']} patched {resource_name}", patched)
    except ApiException as e:
        logw.warning(f"Exception creating or patching {plural}/{resource_name}: {e}")
        raise kopf.TemporaryError(
            f"Exception creating or patching {plural}/{resource_name}."
        )


async def deleteChildResource(logw: LogWrapper, plural, version, namespace, name):
    """Delete a child Custom Resource of a Component. A child that is already gone is ignored.

    Args:
        * logw (LogWrapper): The log wrapper instance for consistent logging
        * plural (String): The plural of the child resource type, e.g. exposedapis
        * version (String): The API version of the child resource type
        * namespace (String): The namespace for the Component and its children
        * name (String): The name of the child resource

    :meta private:
    """
    logw.info(f"Deleting {plural}/{name}")
    try:
        api_response = (
            kubernetes.client.CustomObjectsApi().delete_namespaced_custom_object(
                group=GROUP,
                version=version,
                namespace=namespace,
                plural=plural,
                name=name,
            )
        )
        logw.debug(f"Delete response {api_response}")
    except ApiException as e:
        if e.status != HTTP_NOT_FOUND:
            logw.error(
                f"Exception when calling CustomObjectsApi->delete_namespaced_custom_object {e}"
            )


def build_exposedapi_name(component_name: str, api_entry: dict) -> str:
    """
    Build the expected Kubernetes resource name for an ExposedAPI CR.

    Naming convention:
        <componentReleaseName>-<apiName>[-<version>]

    Version suffix is appended only when version exists.

    Examples:
        rc-1-resourcecatalog + resourcecatalogmanagement + v4  ->
            rc-1-resourcecatalog-resourcecatalogmanagement-v4

        rc-1-resourcecatalog + productcatalog + v5  ->
            rc-1-resourcecatalog-productcatalog-v5

        rc-1-resourcecatalog + metrics (no version) ->
            rc-1-resourcecatalog-metrics

    Args:
        component_release_name (str): The Helm release name of the component.
        api_entry (dict): A normalized API entry containing:
            - name (str): The API name
            - version (str): Version like "v4" or "v5" or "None"

    Returns:
        str: Fully versioned CR name (lowercase).
    """
    api_name = api_entry.get("name", "").lower()
    version = api_entry.get("version")

    # Construct name
    if version:
        version = str(version).lower().replace(".", "-")
        cr_name = f"{component_name}-{api_name}-{version}"
    else:
        cr_name = f"{component_name}-{api_name}"

    return cr_name.lower()


def build_dependentapi_name(component_name: str, api: dict) -> str:
    """
    Build a deterministic DependentAPI CR name based on component, API name and version.

    Examples:
      component_name = "rc-1-resourcecatalog"
      api["name"]     = "serviceinventory"
      api["version"]  = "v4"

      -> "rc-1-resourcecatalog-serviceinventory-v4"
    """
    api_name = (api.get("name") or "").lower()
    version = api.get("version")

    if version:
        version = str(version).lower().replace(".", "-")
        return f"{component_name}-{api_name}-{version}".lower()

    return f"{component_name}-{api_name}".lower()


def constructAPIResourcePayload(inExposedAPI, component_name: str, segment=None):
    """Helper function to create payloads for API Custom objects.

    Args:
        * inExposedAPI (Dict): The API spec
        * component_name (str): The Helm release name of the component, used for building the API CR name
        * segment (str): The segment (coreFunction, managementFunction, or securityFunction)

    Returns:
        API Custom object (Dict)

    :meta private:
    """
    APIResource = {
        "apiVersion": GROUP + "/" + VERSION,
        "kind": EXPOSEDAPI_KIND,
        "metadata": {},
        "spec": {},
    }
    # Make it our child: assign the namespace, name, labels, owner references, etc.
    kopf.adopt(APIResource)
    labelChildResource(APIResource, component_name)

    APIResource["metadata"]["name"] = build_exposedapi_name(
        component_name, inExposedAPI
    )

    spec = {}
    # Standard fields copied from normalized API entry if present
    for key in (
        "name",
        "apiType",
        "implementation",
        "path",
        "port",
        "developerUI",
        "resources",
        "required",
        "apiSDO",
    ):
        if key in inExposedAPI and inExposedAPI[key] is not None:
            spec[key] = inExposedAPI[key]

    # Flatten gatewayConfiguration from Component spec shape into child CR spec
    gw_cfg = inExposedAPI.get("gatewayConfiguration") or {}
    if isinstance(gw_cfg, dict):
        for key in (
            "apiKeyVerification",
            "rateLimit",
            "quota",
            "OASValidation",
            "CORS",
            "template",
        ):
            if key in gw_cfg and gw_cfg[key] is not None:
                spec[key] = gw_cfg[key]

    # specification is now a single object, only include if present
    if "specification" in inExposedAPI and inExposedAPI["specification"] is not None:
        spec["specification"] = inExposedAPI["specification"]

    # Add segment to spec if provided
    if segment:
        spec["segment"] = segment

    APIResource["spec"] = spec
    return APIResource


def constructDependentAPIResourcePayload(inDependentAPI, cr_name, segment=None):
    """Helper function to create payloads for DependentAPI Custom objects.

    Args:
        * inDependentAPI (Dict): The DependentAPI spec
        * cr_name custom resource name of the dependent api
        * segment (str): The segment (coreFunction, managementFunction, or securityFunction)

    Returns:
        DependentAPI Custom object (Dict)

    :meta private:
    """
    DependentAPIResource = {
        "apiVersion": GROUP + "/" + DEPENDENTAPI_VERSION,
        "kind": DEPENDENTAPI_KIND,
        "metadata": {},
        "spec": {},
    }
    # Make it our child: assign the namespace, name, labels, owner references, etc.
    kopf.adopt(DependentAPIResource)
    labelChildResource(
        DependentAPIResource,
        DependentAPIResource["metadata"]["ownerReferences"][0]["name"],
    )
    DependentAPIResource["metadata"]["name"] = cr_name

    spec = {}
    # ----- REQUIRED FIELDS -----
    spec["name"] = inDependentAPI.get("name")
    spec["apiType"] = inDependentAPI.get("apiType", "openapi")

    # ----- OPTIONAL FIELDS -----
    if inDependentAPI.get("id") is not None:
        spec["id"] = inDependentAPI["id"]

    if "apiSDO" in inDependentAPI:
        spec["apiSDO"] = inDependentAPI["apiSDO"]

    if "resources" in inDependentAPI:
        spec["resources"] = inDependentAPI["resources"]

    # always state the required flag on the DependentAPI (default true)
    spec["required"] = is_dependentapi_required(inDependentAPI)

    spec["specification"] = inDependentAPI.get("specification")
    DependentAPIResource["spec"] = spec
    # DependentAPIResource["spec"] = inDependentAPI
    # Add segment to spec if provided
    if segment:
        DependentAPIResource["spec"]["segment"] = segment
    return DependentAPIResource


def constructSecretsManagementResourcePayload(inSecretsManagement):
    """Helper function to create payloads for SecretsManagement Custom objects.

    Args:
        * inSecretsManagement (Dict): The SecretsManagement spec

    Returns:
        SecretsManagement Custom object (Dict)

    :meta private:
    """
    SecretsManagementResource = {
        "apiVersion": GROUP + "/" + SECRETSMANAGEMENT_VERSION,
        "kind": SECRETSMANAGEMENT_KIND,
        "metadata": {},
        "spec": {},
    }
    # Make it our child: assign the namespace, name, labels, owner references, etc.
    kopf.adopt(SecretsManagementResource)
    newName = SecretsManagementResource["metadata"]["ownerReferences"][0]["name"]
    SecretsManagementResource["metadata"]["name"] = newName
    labelChildResource(SecretsManagementResource, newName)
    SecretsManagementResource["spec"] = inSecretsManagement
    return SecretsManagementResource


def constructIdentityConfigResourcePayload(inIdentityConfig):
    """Helper function to create payloads for IdentityConfig Custom objects.

    Args:
        * inIdentityConfig (Dict): The IdentityConfig spec

    Returns:
        IdentityConfig Custom object (Dict)

    :meta private:
    """
    IdentityConfigResource = {
        "apiVersion": GROUP + "/" + IDENTITYCONFIG_VERSION,
        "kind": IDENTITYCONFIG_KIND,
        "metadata": {},
        "spec": {},
    }
    # Make it our child: assign the namespace, name, labels, owner references, etc.
    kopf.adopt(IdentityConfigResource)
    newName = IdentityConfigResource["metadata"]["ownerReferences"][0]["name"]
    IdentityConfigResource["metadata"]["name"] = newName
    labelChildResource(IdentityConfigResource, newName)
    IdentityConfigResource["spec"] = inIdentityConfig
    return IdentityConfigResource


@logwrapper
async def createIdentityConfigResource(logw: LogWrapper, inIdentityConfig, namespace):
    """Helper function to create or update IdentityConfig Custom objects.

    Args:
        * inIdentityConfig (Dict): The IdentityConfig definition
        * namespace (String): The namespace for the Component and API
        * name (String): The name of the API resource

    Returns:
        Dict with IdentityConfig definition including uuid of the IdentityConfig resource and ready status.

    :meta private:
    """
    logw.debug(f"createIdentityConfigResource {inIdentityConfig} ")

    IdentityConfigResource = constructIdentityConfigResourcePayload(inIdentityConfig)

    identityConfigReadyStatus = False
    returnIdentityConfigObject = {}

    try:
        custom_objects_api = kubernetes.client.CustomObjectsApi()
        logw.info(f"Creating IdentityConfig Custom Object {IdentityConfigResource}")

        identityConfigObj = custom_objects_api.create_namespaced_custom_object(
            group=GROUP,
            version=IDENTITYCONFIG_VERSION,
            namespace=namespace,
            plural=IDENTITYCONFIG_PLURAL,
            body=IdentityConfigResource,
        )
        logw.debugInfo(
            f"IdentityConfig Resource created {IdentityConfigResource["metadata"]["name"]}",
            identityConfigObj,
        )

        returnIdentityConfigObject = {
            "name": IdentityConfigResource["metadata"]["name"],
            "uid": identityConfigObj["metadata"]["uid"],
            "ready": identityConfigReadyStatus,
        }

    except ApiException as e:
        logw.warning(f"IdentityConfig Exception creating {IdentityConfigResource}")
        logw.warning(f"IdentityConfig Exception creating {e}")

        raise kopf.TemporaryError("Exception creating IdentityConfig custom resource.")
    return returnIdentityConfigObject


# -------------------------------------------------------------------------------
# Make services, deployments, persistentvolumeclaims, jobs, cronjobs, statefulsets, configmap, secret, serviceaccount, role, rolebinding children of the component
# These are resources that we support in a component. There are resources that we don't support (that will generate a warning in the Level 1 CTK:
# ingress - A developer should express a components intent via APIs and not via ingress. The canvas should create any required ingress
# pod, replicaset - a developer should use deployments (for stateless microservices) or statefulsets (for stateful microservices)
# demonset - a component developer should have no need for creating a demonset
# clusterrole, clusterrolebinding - a component developer should have no need for creating a clusterrole, clusterrolebinding they should be using role, rolebinding


@kopf.on.resume("", "v1", "services", retries=5)
@kopf.on.create("", "v1", "services", retries=5)
async def adopt_service(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "service"
    )


@kopf.on.resume("apps", "v1", "deployments", retries=5)
@kopf.on.create("apps", "v1", "deployments", retries=5)
async def adopt_deployment(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "deployment"
    )


@kopf.on.resume("", "v1", "persistentvolumeclaims", retries=5)
@kopf.on.create("", "v1", "persistentvolumeclaims", retries=5)
async def adopt_persistentvolumeclaim(
    meta, spec, body, namespace, labels, name, **kwargs
):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "persistentvolumeclaim"
    )


@kopf.on.resume("batch", "v1", "jobs", retries=5)
@kopf.on.create("batch", "v1", "jobs", retries=5)
async def adopt_job(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(meta, spec, body, namespace, labels, name, "job")


@kopf.on.resume("batch", "v1", "cronjobs", retries=5)
@kopf.on.create("batch", "v1", "cronjobs", retries=5)
async def adopt_cronjob(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "cronjob"
    )


@kopf.on.resume("apps", "v1", "statefulsets", retries=5)
@kopf.on.create("apps", "v1", "statefulsets", retries=5)
async def adopt_statefulset(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "statefulset"
    )


@kopf.on.resume("", "v1", "configmap", retries=5)
@kopf.on.create("", "v1", "configmap", retries=5)
async def adopt_configmap(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "configmap"
    )


@kopf.on.resume("", "v1", "secret", retries=5)
@kopf.on.create("", "v1", "secret", retries=5)
async def adopt_secret(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(meta, spec, body, namespace, labels, name, "secret")


@kopf.on.resume("", "v1", "serviceaccount", retries=5)
@kopf.on.create("", "v1", "serviceaccount", retries=5)
async def adopt_serviceaccount(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "serviceaccount"
    )


@kopf.on.resume("rbac.authorization.k8s.io", "v1", "role", retries=5)
@kopf.on.create("rbac.authorization.k8s.io", "v1", "role", retries=5)
async def adopt_role(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(meta, spec, body, namespace, labels, name, "role")


@kopf.on.resume("rbac.authorization.k8s.io", "v1", "rolebinding", retries=5)
@kopf.on.create("rbac.authorization.k8s.io", "v1", "rolebinding", retries=5)
async def adopt_rolebinding(meta, spec, body, namespace, labels, name, **kwargs):
    # del unused-arguments for linting
    del kwargs

    return adopt_kubernetesResource(
        meta, spec, body, namespace, labels, name, "rolebinding"
    )


def adopt_kubernetesResource(meta, spec, body, namespace, labels, name, resourceType):
    """Helper function for adopting any kubernetes resource

    If the resource has an oda.tmforum.org/componentName label, it makes the resource a child of the named component.
    This can help with navigating around the different resources that belong to the component. It also ensures that the kubernetes garbage collection
    will delete these resources automatically if the component is deleted.

    Args:
        * meta (Dict): The metadata from the yaml resource definition
        * spec (Dict): The spec from the yaml resource definition showing the intent (or desired state)
        * body (Dict): The entire yaml resource definition
        * namespace (String): The namespace for the resource
        * labels (Dict): The labels attached to the resource. All ODA Components (and their children) should have a oda.tmforum.org/componentName label
        * name (String): The name of the resource
        * resourceType (String): The type of resource (e.g. service, deployment, persistentvolumeclaim, job, cronjob, statefulset, configmap, secret, serviceaccount, role, rolebinding)

    Returns:
        No return value.

    :meta public:
    """
    if "oda.tmforum.org/componentName" in labels.keys():

        # check if the resource already has a parent with kind Component
        # look in the metadata.ownerReferences for a reference to a Component
        # if it exists, then we don't need to adopt it again
        if "ownerReferences" in meta.keys():
            for owner in meta["ownerReferences"]:
                if owner["kind"] == "Component":
                    return

        component_name = labels["oda.tmforum.org/componentName"]
        logw = LogWrapper(
            handler_name="adopt_" + resourceType, function_name="adopt_" + resourceType
        )
        logw.set(
            component_name=quick_get_comp_name(body),
            resource_name=quick_get_comp_name(body),
        )
        logw.debugInfo("adopt_" + resourceType + " handler called", body)

        try:
            parent_component = (
                kubernetes.client.CustomObjectsApi().get_namespaced_custom_object(
                    GROUP, VERSION, namespace, COMPONENTS_PLURAL, component_name
                )
            )
        except ApiException as e:
            # Cant find parent component (if component in same chart as other kubernetes resources it may not be created yet)
            if e.status == HTTP_NOT_FOUND:
                raise kopf.TemporaryError(
                    "Cannot find parent component " + component_name
                )
            else:
                logw.debug(
                    f"Exception when calling custom_objects_api.get_namespaced_custom_object {e}"
                )

        newBody = dict(body)  # cast the service body to a dict
        kopf.append_owner_reference(newBody, owner=parent_component)
        try:
            if resourceType == "service":
                api_response = kubernetes.client.CoreV1Api().patch_namespaced_service(
                    newBody["metadata"]["name"],
                    newBody["metadata"]["namespace"],
                    newBody,
                )
            elif resourceType == "persistentvolumeclaim":
                api_response = kubernetes.client.CoreV1Api().patch_namespaced_persistent_volume_claim(
                    newBody["metadata"]["name"],
                    newBody["metadata"]["namespace"],
                    newBody,
                )
            elif resourceType == "deployment":
                api_response = (
                    kubernetes.client.AppsV1Api().patch_namespaced_deployment(
                        newBody["metadata"]["name"],
                        newBody["metadata"]["namespace"],
                        newBody,
                    )
                )
            elif resourceType == "configmap":
                api_response = (
                    kubernetes.client.CoreV1Api().patch_namespaced_config_map(
                        newBody["metadata"]["name"],
                        newBody["metadata"]["namespace"],
                        newBody,
                    )
                )
            elif resourceType == "secret":
                api_response = kubernetes.client.CoreV1Api().patch_namespaced_secret(
                    newBody["metadata"]["name"],
                    newBody["metadata"]["namespace"],
                    newBody,
                )
            elif resourceType == "job":
                api_response = kubernetes.client.BatchV1Api().patch_namespaced_job(
                    newBody["metadata"]["name"],
                    newBody["metadata"]["namespace"],
                    newBody,
                )
            elif resourceType == "cronjob":
                api_response = kubernetes.client.BatchV1Api().patch_namespaced_cron_job(
                    newBody["metadata"]["name"],
                    newBody["metadata"]["namespace"],
                    newBody,
                )
            elif resourceType == "statefulset":
                api_response = (
                    kubernetes.client.AppsV1Api().patch_namespaced_stateful_set(
                        newBody["metadata"]["name"],
                        newBody["metadata"]["namespace"],
                        newBody,
                    )
                )
            elif resourceType == "role":
                api_response = (
                    kubernetes.client.RbacAuthorizationV1Api().patch_namespaced_role(
                        newBody["metadata"]["name"],
                        newBody["metadata"]["namespace"],
                        newBody,
                    )
                )
            elif resourceType == "rolebinding":
                api_response = kubernetes.client.RbacAuthorizationV1Api().patch_namespaced_role_binding(
                    newBody["metadata"]["name"],
                    newBody["metadata"]["namespace"],
                    newBody,
                )
            elif resourceType == "serviceaccount":
                api_response = (
                    kubernetes.client.CoreV1Api().patch_namespaced_service_account(
                        newBody["metadata"]["name"],
                        newBody["metadata"]["namespace"],
                        newBody,
                    )
                )
            else:
                logw.error(f"Unsupported resource type {resourceType}")

                raise kopf.PermanentError(
                    "Error adopting - unsupported resource type " + resourceType
                )
            logw.debugInfo(
                f"Adding component as parent of {resourceType}", api_response
            )

        except ApiException as e:
            if e.status == HTTP_CONFLICT:  # Conflict = try again
                raise kopf.TemporaryError("Conflict updating " + resourceType + ".")
            else:
                logw.warning(f"Exception when calling patch {resourceType}")


# ------------------------------------------------- COMPONENT STATUS ------------------------------------------------- #
#
# The Component status holds only the overall deployment status: status.summary/status.deployment_status,
# and the number of optional DependentAPIs that aren't ready: status.summary/status.optionalDependentAPIsPending.
# Each child resource (ExposedAPI, IdentityConfig, SecretsManagement, DependentAPI) reports its own status,
# and the Component operator works out both from them whenever a child or the Component
# changes. Nothing else is copied into the Component status.


def implementationReady(child: dict) -> bool:
    """Readiness of an ExposedAPI, DependentAPI or SecretsManagement: status.implementation.ready is true.

    :meta private:
    """
    return safe_get(False, child, "status", "implementation", "ready") is True


def dependentAPIRequired(child: dict) -> bool:
    """Whether a DependentAPI resource is required: spec.required is not false (issue #663).

    :meta private:
    """
    return is_dependentapi_required(child.get("spec"))


def identityProviderSet(child: dict) -> bool:
    """Readiness of an IdentityConfig: the IdentityConfig operator has set status.identityConfig.identityProvider.

    :meta private:
    """
    provider = safe_get(None, child, "status", "identityConfig", "identityProvider")
    return bool(provider) and provider != IDENTITY_PROVIDER_NOT_SET


def expectedExposedAPIs(spec: dict, component_name: str) -> set:
    """The names of the ExposedAPIs that the Component spec declares, in all segments.

    :meta private:
    """
    return {
        build_exposedapi_name(component_name, api)
        for segment in SEGMENTS
        for api in normalize_apis(safe_get([], spec, segment, "exposedAPIs"), "exposed")
    }


def expectedDependentAPIs(spec: dict, component_name: str) -> set:
    """The names of the DependentAPIs that the Component spec declares, in all segments.

    :meta private:
    """
    return {
        build_dependentapi_name(component_name, api)
        for segment in SEGMENTS
        for api in normalize_apis(
            safe_get([], spec, segment, "dependentAPIs"), "dependent"
        )
        if api.get("name")
    }


def expectedIdentityConfigs(spec: dict, component_name: str) -> set:
    """A Component whose spec declares a canvasSystemRole has one IdentityConfig, named after the Component.

    The Component operator creates it from the spec. A component that packages its IdentityConfig
    separately in its Helm chart (ADR-0022) declares no securityFunction in its spec: its labelled
    IdentityConfig counts instead (see belongsToComponent).

    :meta private:
    """
    if safe_get(None, spec, "securityFunction", "canvasSystemRole"):
        return {component_name}
    return set()


def expectedSecretsManagements(spec: dict, component_name: str) -> set:
    """A Component that requests secrets management has one SecretsManagement, named after the Component.

    :meta private:
    """
    if safe_get({}, spec, "securityFunction", "secretsManagement"):
        return {component_name}
    return set()


@dataclass(frozen=True)
class ChildType:
    """How one type of child resource contributes to the deployment status of its Component.

    Attributes:
        * kind (String): The kind of the child resource
        * plural (String): The plural used in the Kubernetes API
        * version (String): The API version to read the child resource with
        * stage (String): The deployment_status of the Component while any child of this type is not ready
        * is_ready (Callable): Whether a child of this type is ready, from the child's own status
        * expected_names (Callable): The names of the children of this type that the Component spec declares
        * is_required (Callable): Whether a child of this type holds the Component at the stage until it is ready

    :meta private:
    """

    kind: str
    plural: str
    version: str
    stage: str
    is_ready: Callable[[dict], bool]
    expected_names: Callable[[dict, str], set]
    is_required: Callable[[dict], bool] = lambda child: True


# The deployment stages, in order. A Component is at the stage of the first child type that has a
# required child that isn't ready, or Complete when all required children are ready. The stage names must not change:
# the identityConfig handler is triggered by In-Progress-IDConfOp, and the Canvas portals, BDD tests
# and Resource Inventory read them.
CHILD_TYPES = (
    ChildType(
        EXPOSEDAPI_KIND,
        EXPOSEDAPIS_PLURAL,
        VERSION,
        "In-Progress-CompCon",
        implementationReady,
        expectedExposedAPIs,
    ),
    ChildType(
        IDENTITYCONFIG_KIND,
        IDENTITYCONFIG_PLURAL,
        IDENTITYCONFIG_VERSION,
        "In-Progress-IDConfOp",
        identityProviderSet,
        expectedIdentityConfigs,
    ),
    ChildType(
        SECRETSMANAGEMENT_KIND,
        SECRETSMANAGEMENT_PLURAL,
        SECRETSMANAGEMENT_VERSION,
        "In-Progress-SecretMan",
        implementationReady,
        expectedSecretsManagements,
    ),
    ChildType(
        DEPENDENTAPI_KIND,
        DEPENDENTAPI_PLURAL,
        DEPENDENTAPI_VERSION,
        "In-Progress-DepApi",
        implementationReady,
        expectedDependentAPIs,
        dependentAPIRequired,
    ),
)
DEPLOYMENT_COMPLETE = "Complete"
# The deployment_status of a Component that is being deleted, until all its children are deleted.
DEPLOYMENT_DELETING = "Deleting"
# How often a Component that is being deleted checks whether its children have been deleted.
CHILD_DELETE_POLL_SECONDS = 5


def belongsToComponent(child: dict, component: dict) -> bool:
    """Whether a child resource belongs to a Component.

    A child belongs to a Component if it has the oda.tmforum.org/componentName label with the
    Component's name, or an owner reference to the Component. The label lets children that are
    packaged separately in the component's Helm chart (ADR-0022) count towards its status.

    :meta private:
    """
    child_meta = child.get("metadata") or {}
    component_meta = component.get("metadata") or {}
    labels = child_meta.get("labels") or {}
    if labels.get(componentname_label) == component_meta.get("name"):
        return True
    return any(
        owner.get("kind") == "Component"
        and owner.get("uid") == component_meta.get("uid")
        for owner in child_meta.get("ownerReferences") or []
    )


def childrenOfComponent(component: dict, children: dict, kind: str) -> dict:
    """The children of one kind that belong to a Component, by name (see belongsToComponent).

    :meta private:
    """
    return {
        child["metadata"]["name"]: child
        for child in children.get(kind, [])
        if belongsToComponent(child, component)
    }


def calculateDeploymentStatus(component: dict, children: dict) -> str:
    """Work out the deployment status of a Component from the status of its children.

    For each child type in order, the Component's children are the ones the Component spec declares
    and the ones that belong to it (see belongsToComponent). A declared child that doesn't exist yet
    is not ready. An optional DependentAPI (required: false) doesn't need to be ready.

    Args:
        * component (Dict): The Component resource
        * children (Dict): For each child kind, the list of child resources of that kind in the
          Component's namespace. Children of other Components are ignored.

    Returns:
        String: In-Progress-CompCon, In-Progress-IDConfOp, In-Progress-SecretMan, In-Progress-DepApi or Complete

    :meta public:
    """
    component_name = component["metadata"]["name"]
    spec = component.get("spec") or {}
    for child_type in CHILD_TYPES:
        found = childrenOfComponent(component, children, child_type.kind)
        names = child_type.expected_names(spec, component_name) | found.keys()
        if not all(
            name in found
            and (
                child_type.is_ready(found[name])
                or not child_type.is_required(found[name])
            )
            for name in names
        ):
            return child_type.stage
    return DEPLOYMENT_COMPLETE


def countPendingOptionalDependentAPIs(component: dict, children: dict) -> int:
    """The number of optional DependentAPIs (required: false) of a Component that aren't ready (issue #663).

    They don't hold the Component at In-Progress-DepApi, so the Component status reports them separately.

    :meta public:
    """
    dependent_apis = childrenOfComponent(component, children, DEPENDENTAPI_KIND)
    return sum(
        not dependentAPIRequired(child) and not implementationReady(child)
        for child in dependent_apis.values()
    )


def buildStatusPatch(status: dict, deployment_status: str, optional_pending: int):
    """Build the merge patch that sets the deployment status of a Component.

    The patch also removes the status fields that earlier versions cached in the Component, so a
    Component deployed with an earlier Canvas is cleaned up the first time its status is calculated.

    Args:
        * status (Dict): The current Component status (may be None)
        * deployment_status (String): The deployment status from calculateDeploymentStatus
        * optional_pending (Integer): The number from countPendingOptionalDependentAPIs

    Returns:
        Dict: The merge patch, or None if the status doesn't need to change.

    :meta public:
    """
    status = status if isinstance(status, dict) else {}
    summary_status = status.get(SUMMARY_STATUS_KEY)
    summary_status = summary_status if isinstance(summary_status, dict) else {}

    wanted = {
        "deployment_status": deployment_status,
        "optionalDependentAPIsPending": optional_pending,
    }
    summary_patch = {key: None for key in summary_status if key not in wanted}
    summary_patch.update(
        {
            key: value
            for key, value in wanted.items()
            if summary_status.get(key) != value
        }
    )

    status_patch = {key: None for key in LEGACY_STATUS_KEYS if key in status}
    if summary_patch:
        status_patch[SUMMARY_STATUS_KEY] = summary_patch
    return {"status": status_patch} if status_patch else None


def listChildren(logw: LogWrapper, namespace: str) -> dict:
    """List the child resources of every type in a namespace.

    Returns:
        Dict: For each child kind, the list of resources of that kind in the namespace.

    :meta private:
    """
    custom_objects_api = kubernetes.client.CustomObjectsApi()
    children = {}
    for child_type in CHILD_TYPES:
        try:
            children[child_type.kind] = (
                custom_objects_api.list_namespaced_custom_object(
                    group=GROUP,
                    version=child_type.version,
                    namespace=namespace,
                    plural=child_type.plural,
                ).get("items", [])
            )
        except ApiException as e:
            if e.status != HTTP_NOT_FOUND:
                raise kopf.TemporaryError(
                    f"Exception listing {child_type.plural} in {namespace}: {e}"
                )
            logw.debug(f"{child_type.plural} are not installed in this Canvas")
            children[child_type.kind] = []
    return children


# Set on a child that the Component operator adopted rather than created: a child packaged separately
# in the component's Helm chart (ADR-0022). The value is the name of the Component.
ADOPTED_BY_ANNOTATION = "oda.tmforum.org/adoptedByComponent"


def isPackagedSeparately(child: dict) -> bool:
    """Whether a child was packaged separately in the component's Helm chart, rather than created by
    the Component operator from the Component spec: it has no Component owner reference yet, or the
    Component operator adopted it.

    :meta private:
    """
    annotations = safe_get({}, child, "metadata", "annotations") or {}
    return ADOPTED_BY_ANNOTATION in annotations or not componentOwnerUids(child)


def adoptionPatch(child: dict, component: dict):
    """Build the merge patch that makes a Component the owner of a child packaged separately (ADR-0022).

    The children that the Component operator creates from the Component spec get their owner reference
    when they are created. A child packaged separately in the component's Helm chart belongs to its
    Component through its oda.tmforum.org/componentName label, and is adopted here. The owner reference
    lets Kubernetes delete the child with its Component and shows the relationship to tools.

    Args:
        * child (Dict): The child resource
        * component (Dict): The Component resource

    Returns:
        Dict: The merge patch, or None if the child doesn't need adopting: it isn't labelled for this
        Component, is being deleted, or already has a Component owner (possibly an earlier Component
        with the same name, which is being deleted).

    :meta public:
    """
    meta = child.get("metadata") or {}
    labels = meta.get("labels") or {}
    if labels.get(componentname_label) != component["metadata"]["name"]:
        return None
    if meta.get("deletionTimestamp") or componentOwnerUids(child):
        return None
    owners = list(meta.get("ownerReferences") or [])
    has_controller = any(owner.get("controller") for owner in owners)
    owners.append(
        dict(kopf.build_owner_reference(component, controller=not has_controller))
    )
    return {
        "metadata": {
            # the resourceVersion makes the patch fail with 409 Conflict rather than overwrite a
            # change that another operator made since the child was read
            "resourceVersion": meta.get("resourceVersion"),
            "ownerReferences": owners,
            "annotations": {ADOPTED_BY_ANNOTATION: component["metadata"]["name"]},
        }
    }


def adoptChildren(logw: LogWrapper, component: dict, children: dict):
    """Adopt the children of a Component that are packaged separately in its Helm chart (see adoptionPatch).

    A child that can't be adopted now is adopted the next time the deployment status is calculated:
    a 409 Conflict means the child changed, and that change is an event that triggers it.

    :meta private:
    """
    custom_objects_api = kubernetes.client.CustomObjectsApi()
    namespace = component["metadata"]["namespace"]
    for child_type in CHILD_TYPES:
        for child in children.get(child_type.kind, []):
            patch = adoptionPatch(child, component)
            if not patch:
                continue
            child_name = child["metadata"]["name"]
            try:
                custom_objects_api.patch_namespaced_custom_object(
                    GROUP,
                    child_type.version,
                    namespace,
                    child_type.plural,
                    child_name,
                    patch,
                )
                # keep the listed child in step, so a second adoption isn't attempted
                child["metadata"]["ownerReferences"] = patch["metadata"][
                    "ownerReferences"
                ]
                logw.info(f"Adopted {child_type.kind} {child_name}")
            except ApiException as e:
                if e.status in (HTTP_NOT_FOUND, HTTP_CONFLICT):
                    logw.debug(
                        f"{child_type.kind} {child_name} not adopted yet: {e.status}"
                    )
                else:
                    logw.warning(f"Could not adopt {child_type.kind} {child_name}: {e}")


# One lock per Component, so that two child events can't patch the Component status out of order.
_deployment_status_locks: dict = {}


async def updateDeploymentStatus(logw: LogWrapper, namespace: str, component_name: str):
    """Recalculate the deployment status of a Component from its children, and patch it if it changed.

    Args:
        * logw (LogWrapper): The log wrapper instance for consistent logging
        * namespace (String): The namespace of the Component
        * component_name (String): The name of the Component

    Returns:
        String: The deployment status, or None if the Component doesn't exist or is being deleted.

    :meta public:
    """
    lock = _deployment_status_locks.setdefault(
        (namespace, component_name), asyncio.Lock()
    )
    async with lock:
        custom_objects_api = kubernetes.client.CustomObjectsApi()
        try:
            component = custom_objects_api.get_namespaced_custom_object(
                GROUP, VERSION, namespace, COMPONENTS_PLURAL, component_name
            )
        except ApiException as e:
            if e.status == HTTP_NOT_FOUND:
                _deployment_status_locks.pop((namespace, component_name), None)
                return None
            raise kopf.TemporaryError(f"Exception reading component: {e}")
        if component["metadata"].get("deletionTimestamp"):
            return None

        children = listChildren(logw, namespace)
        adoptChildren(logw, component, children)
        deployment_status = calculateDeploymentStatus(component, children)
        patch = buildStatusPatch(
            component.get("status"),
            deployment_status,
            countPendingOptionalDependentAPIs(component, children),
        )
        if patch:
            try:
                custom_objects_api.patch_namespaced_custom_object(
                    GROUP, VERSION, namespace, COMPONENTS_PLURAL, component_name, patch
                )
            except ApiException as e:
                if e.status == HTTP_NOT_FOUND:
                    return None
                raise kopf.TemporaryError(f"Exception patching component status: {e}")
            logw.info(f"Deployment status {deployment_status}")
        return deployment_status


def componentNameOfChild(body: dict):
    """The name of the Component a child resource belongs to: its oda.tmforum.org/componentName label,
    or else its owner reference to a Component.

    :meta private:
    """
    meta = body.get("metadata") or {}
    name = (meta.get("labels") or {}).get(componentname_label)
    if name:
        return name
    for owner in meta.get("ownerReferences") or []:
        if owner.get("kind") == "Component":
            return owner.get("name")
    return None


@kopf.on.resume(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.create(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
@kopf.on.update(GROUP, VERSION, COMPONENTS_PLURAL, retries=5)
async def deploymentStatus(body, namespace, name, **kwargs):
    """Handler that sets the deployment status of a new or updated Component.

    Registered after the handlers that create the child resources, so it runs once they have been
    created, updated or deleted.

    Args:
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component

    Returns:
        None, so that kopf stores nothing more in the Component status.

    :meta public:
    """
    logw = LogWrapper(handler_name="deploymentStatus", function_name="deploymentStatus")
    logw.set(component_name=quick_get_comp_name(body), resource_name=name)
    await updateDeploymentStatus(logw, namespace, name)
    return None


@kopf.on.event(GROUP, VERSION, EXPOSEDAPIS_PLURAL)
@kopf.on.event(GROUP, IDENTITYCONFIG_VERSION, IDENTITYCONFIG_PLURAL)
@kopf.on.event(GROUP, SECRETSMANAGEMENT_VERSION, SECRETSMANAGEMENT_PLURAL)
@kopf.on.event(GROUP, DEPENDENTAPI_VERSION, DEPENDENTAPI_PLURAL)
async def childChanged(body, namespace, name, **kwargs):
    """Handler for any change to an ExposedAPI, IdentityConfig, SecretsManagement or DependentAPI.

    Recalculates the deployment status of the Component the child belongs to. kopf.on.event stores
    nothing on the child, so this doesn't interfere with the operator that manages the child.

    Args:
        * body (Dict): The child resource
        * namespace (String): The namespace of the child resource
        * name (String): The name of the child resource

    Returns:
        No return value.

    :meta public:
    """
    component_name = componentNameOfChild(body)
    if not component_name:
        return
    logw = LogWrapper(handler_name="childChanged", function_name="childChanged")
    logw.set(component_name=component_name, resource_name=f"{body.get('kind')}/{name}")
    try:
        await updateDeploymentStatus(logw, namespace, component_name)
    except kopf.TemporaryError as e:
        # event handlers are not retried: the next change to a child or the Component tries again
        logw.warning(f"Could not update the deployment status: {e}")


@logwrapper
async def createPublishedNotificationResource(
    logw: LogWrapper, definition, namespace, name, inHandler
):
    """Helper function to create or update PublishedNotification Custom objects.

    Args:
        * definition (Dict): The PublishedNotification definition
        * namespace (String): The namespace for the PublishedNotification
        * name (String): The name of the PublishedNotification resource
        * inHandler (String): The name of the handler calling this function

    Returns:
        Dict with PublishedNotification definition

    :meta private:
    """
    logw.info(f"createPublishedNotificationResource {definition} ")

    PublishedNotificationResource = {
        "apiVersion": GROUP + "/" + VERSION,
        "kind": "PublishedNotification",
        "metadata": {},
        "spec": {},
    }

    # Make it our child: assign the namespace, name, labels, owner references, etc.
    kopf.adopt(PublishedNotificationResource)

    newName = (
        PublishedNotificationResource["metadata"]["ownerReferences"][0]["name"]
        + "-"
        + definition["name"]
    ).lower()

    PublishedNotificationResource["metadata"]["name"] = newName
    PublishedNotificationResource["spec"] = definition

    returnPublishedNotificationObject = {}

    try:
        custom_objects_api = kubernetes.client.CustomObjectsApi()

        try:
            custom_objects_api.get_namespaced_custom_object(
                group=GROUP,
                version=VERSION,
                namespace=namespace,
                plural=PUBLISHEDNOTIFICATIONS_PLURAL,
                name=newName,
            )
        except ApiException as e:
            if e.status == HTTP_NOT_FOUND:
                apiObj = custom_objects_api.create_namespaced_custom_object(
                    group=GROUP,
                    version=VERSION,
                    namespace=namespace,
                    plural=PUBLISHEDNOTIFICATIONS_PLURAL,
                    body=PublishedNotificationResource,
                )

                logw.info(f"PublishedNotification created {name}")
                custom_objects_api.patch_namespaced_custom_object_status(
                    group=GROUP,
                    version=VERSION,
                    namespace=namespace,
                    plural=PUBLISHEDNOTIFICATIONS_PLURAL,
                    name=newName,
                    field_manager="componentOperator",
                    body={"status": {"uid": "", "status": "initializing", "error": ""}},
                )

                returnPublishedNotificationObject = {
                    "name": PublishedNotificationResource["metadata"]["name"],
                    "uid": apiObj["metadata"]["uid"],
                }
            else:
                logw.warning(
                    f"Exception creating PublishedNotification custom resource - will retry"
                )
                raise kopf.TemporaryError(
                    "Exception creating PublishedNotification custom resource."
                )
    except ApiException as e:
        logw.error(f"PublishedNotification Exception creating {e}")

        raise kopf.TemporaryError(
            "Exception creating PublishedNotification custom resource."
        )
    return returnPublishedNotificationObject


@logwrapper
async def createSubscribedNotificationResource(
    logw: LogWrapper, definition, namespace, name, inHandler
):
    """Helper function to create or update SubscribedNotification Custom objects.

    Args:
        * definition (Dict): The SubscribedNotification definition
        * namespace (String): The namespace for the SubscribedNotification
        * name (String): The name of the SubscribedNotification resource
        * inHandler (String): The name of the handler calling this function

    Returns:
        Dict with SubscribedNotification definition

    :meta private:
    """
    logw.info(f"createSubscribedNotificationResource {definition} ")

    SubscribedNotificationResource = {
        "apiVersion": GROUP + "/" + VERSION,
        "kind": "SubscribedNotification",
        "metadata": {},
        "spec": {},
    }
    # Make it our child: assign the namespace, name, labels, owner references, etc.
    kopf.adopt(SubscribedNotificationResource)

    newName = (
        SubscribedNotificationResource["metadata"]["ownerReferences"][0]["name"]
        + "-"
        + definition["name"]
    ).lower()

    SubscribedNotificationResource["metadata"]["name"] = newName
    SubscribedNotificationResource["spec"] = definition

    returnSubscribedNotificationObject = {}

    try:
        custom_objects_api = kubernetes.client.CustomObjectsApi()

        try:
            custom_objects_api.get_namespaced_custom_object(
                group=GROUP,
                version=VERSION,
                namespace=namespace,
                plural=SUBSCRIBEDNOTIFICATIONS_PLURAL,
                name=newName,
            )
        except ApiException as e:
            if e.status == HTTP_NOT_FOUND:
                apiObj = custom_objects_api.create_namespaced_custom_object(
                    group=GROUP,
                    version=VERSION,
                    namespace=namespace,
                    plural=SUBSCRIBEDNOTIFICATIONS_PLURAL,
                    body=SubscribedNotificationResource,
                )

                custom_objects_api.patch_namespaced_custom_object_status(
                    group=GROUP,
                    version=VERSION,
                    namespace=namespace,
                    plural=SUBSCRIBEDNOTIFICATIONS_PLURAL,
                    name=newName,
                    field_manager="componentOperator",
                    body={"status": {"uid": "", "status": "initializing", "error": ""}},
                )
                logw.info(
                    f"SubscribedNotification created {SubscribedNotificationResource["metadata"]["name"]}"
                )

                returnSubscribedNotificationObject = {
                    "name": SubscribedNotificationResource["metadata"]["name"],
                    "uid": apiObj["metadata"]["uid"],
                }
            else:
                raise kopf.TemporaryError(
                    "Exception creating SubscribedNotification custom resource."
                )
    except ApiException as e:
        logw.error(f"SubscribedNotification Exception creating {e}")

        raise kopf.TemporaryError(
            "Exception creating SubscribedNotification custom resource."
        )

    return returnSubscribedNotificationObject


@kopf.on.delete(GROUP, VERSION, COMPONENTS_PLURAL)
async def componentDeleted(body, namespace, name, **kwargs):
    """Handler that keeps a deleted Component until all its children have been deleted.

    It sets the deployment_status of the Component to Deleting, deletes each child that belongs to
    the Component (see belongsToComponent): the children the Component operator created from the
    Component spec and the children packaged separately in the component's Helm chart. Each child's
    own operator then cleans up (API gateway routes, identity platform clients, dependencies, secrets)
    before the child goes. The handler retries until no child is left, and only then does kopf remove
    the operator's finalizer, so the Component disappears only when its clean-up is complete. A child
    whose clean-up fails holds the Component in Deleting, which shows that something needs fixing.

    Without this, Kubernetes would delete the Component straight away and its children afterwards
    (background cascading deletion), so the Component would be gone before its clean-up was done.

    Args:
        * body (Dict): The entire yaml component envelope
        * namespace (String): The namespace for the component
        * name (String): The name of the component

    Returns:
        None, once all the children have been deleted.

    Raises:
        kopf.TemporaryError: while any child remains, so that kopf calls the handler again.

    :meta public:
    """
    logw = LogWrapper(handler_name="componentDeleted", function_name="componentDeleted")
    logw.set(component_name=quick_get_comp_name(body), resource_name=name)
    custom_objects_api = kubernetes.client.CustomObjectsApi()
    _deployment_status_locks.pop((namespace, name), None)

    if (
        safe_get(None, body, "status", SUMMARY_STATUS_KEY, "deployment_status")
        != DEPLOYMENT_DELETING
    ):
        try:
            custom_objects_api.patch_namespaced_custom_object(
                GROUP,
                VERSION,
                namespace,
                COMPONENTS_PLURAL,
                name,
                {
                    "status": {
                        SUMMARY_STATUS_KEY: {"deployment_status": DEPLOYMENT_DELETING}
                    }
                },
            )
            logw.info(f"Deployment status {DEPLOYMENT_DELETING}")
        except ApiException as e:
            if e.status == HTTP_NOT_FOUND:
                return None
            logw.warning(f"Could not set the deployment status to Deleting: {e}")

    children = listChildren(logw, namespace)
    remaining = []
    for child_type in CHILD_TYPES:
        for child in children.get(child_type.kind, []):
            if not belongsToComponent(child, body):
                continue
            child_name = child["metadata"]["name"]
            remaining.append(f"{child_type.kind}/{child_name}")
            if not safe_get(None, child, "metadata", "deletionTimestamp"):
                await deleteChildResource(
                    logw, child_type.plural, child_type.version, namespace, child_name
                )
    if remaining:
        raise kopf.TemporaryError(
            f"Waiting for {len(remaining)} children to be deleted: {', '.join(remaining)}",
            delay=CHILD_DELETE_POLL_SECONDS,
        )
    logw.info("All children deleted")
    return None
