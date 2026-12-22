# Simple Dependency Management Operator

## Overview

The Simple Dependency Management Operator is a component of the ODA Canvas that resolves API dependencies between ODA Components at runtime. It is built using the Kopf Kubernetes operator framework to manage DependentAPI custom resources. When a component declares an API dependency, this operator discovers matching ExposedAPI resources and wires the connection automatically.

This is a reference implementation suitable for testing and development. Production deployments will typically replace this with an implementation specific to the Service Provider's processes and policies for granting API access.

## Key Features

- **Dependency Resolution**: Automatically discovers and connects ODA Components to the APIs they depend on by matching DependentAPI resources to ExposedAPI resources on other components. A DependentAPI never connects to an ExposedAPI of its own component.
- **Event Driven**: If no other component provides the API yet, the DependentAPI waits. A `kopf.on.event` handler on ExposedAPIs connects it as soon as a matching one becomes ready, so components can be installed in any order. ExposedAPIs in another Canvas, found through an upstream Component Registry, raise no event here: they are only looked up when the DependentAPI is created or changed, or the operator restarts.
- **Disconnects**: When the connected ExposedAPI is removed, isn't ready any more, or gets another specification, the same event handler makes the operator look for another provider. If there is none, the DependentAPI loses its url and its Service Inventory entry, isn't ready, and waits. It connects again when a matching ExposedAPI becomes ready. At start the operator also checks the existing connections, for changes that it missed. Connections to another Canvas are only checked then, and when the DependentAPI changes.
- **Uses the ExposedAPI Resources of its own Canvas**: The Component Registry is only used to find ExposedAPIs in other Canvases. It learns about changes in this Canvas a little later, so it could still offer an ExposedAPI that was just removed.
- **Follows Specification Changes**: When the specification of a connected DependentAPI changes, the operator looks for a provider again. If there is none, the DependentAPI is disconnected and waits.
- **Service Inventory Integration**: Queries the Canvas Service Inventory to locate available API endpoints.
- **Lifecycle Management**: Responds to creation, update, and deletion of DependentAPI resources using Kopf event handlers.

## Usage

This operator should be deployed within Kubernetes clusters running the ODA Canvas. It watches for DependentAPI custom resources and resolves them against available ExposedAPI resources.

A resolved DependentAPI becomes ready once the operator has registered it in the canvas info service. If the registration fails, the operator writes the url and the cause to `status.depapiStatus` (`svcInvSync: failed` and `svcInvSyncMessage`), keeps the DependentAPI not ready and retries. See [UC007](../../../../usecase-library/UC007-Configure-Dependent-APIs.md#canvas-info-service-availability).

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `CANVAS_INFO_ENDPOINT` | `http://info.canvas.svc.cluster.local` | Canvas info service (TMF638 Service Inventory). An empty value disables the registration: resolved DependentAPIs become ready straight away (`svcInvSync: disabled`). The chart sets it from `canvasInfoEndpoint`. |
| `CANVAS_INFO_TIMEOUT_SECONDS` | `10` | Timeout of each request to the canvas info service. |
| `SVCINV_RETRY_INTERVAL_SECONDS` | `30` | Interval between retries of a failed registration. |
| `COMPONENT_REGISTRY_URL` | not set | Component Registry that the operator searches if no ExposedAPI resource in its own Canvas matches. When not set, it only searches its own Canvas. |
| `LOGGING` | `20` (INFO) | Python log level. |

## Build and Release

The build and release process for docker images is described in [work-with-dockerimages.md](../../../../docs/developer/work-with-dockerimages.md).

## Testing KOPF module from workstation

It uses the config file present in `$HOME/.kube/config` to run from a local workstation.

Run: `kopf run docker/src/dependentApiSimpleOperator.py`
