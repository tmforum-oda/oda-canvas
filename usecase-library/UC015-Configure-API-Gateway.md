# Configure API Gateway use case

## Overview

This use case describes how the ODA Canvas configures concrete API gateway routes and non-functional gateway policies for an **ODA Component**'s exposed APIs. When an ODA Component is installed, upgraded, or uninstalled, the Component Management **operators** decompose its `exposedAPIs` declarations into `ExposedAPI` custom resources, and the active API Management operator translates each `ExposedAPI` specification into gateway-native routing and policy resources.

By decoupling component declarations from gateway-specific configuration, component vendors declare routing paths and policy requirements (such as rate limiting and API key authentication) once in the component manifest while platform teams select the underlying gateway implementation (such as Apache APISIX or Kong) without granting elevated cluster privileges to component workloads.

This use case is implementation-agnostic at the `ExposedAPI` contract level and is realized by gateway-specific API Management operators in the ODA Canvas.

## Assumptions

Uses assumptions:

- The ODA Canvas is installed in a Kubernetes cluster with one active API Management operator (for example, Apache APISIX or Kong) and its required Custom Resource Definitions (`ExposedAPI` and gateway-specific CRDs).
- The ODA Component conforms to the ODA Component Specification and declares its APIs under **coreFunction**, **securityFunction**, or **managementFunction** in `exposedAPIs`.
- ODA Component workloads do not have permissions to configure the API gateway directly; all gateway resources are reconciled by the API Management operator.
- Optional traffic and security policies are declared under `gatewayConfiguration` on the component's `exposedAPIs` entries.

## Create and Delete Gateway Route

When an ODA Component exposes an API, the API Management operator provisions a gateway route mapping the external API path to the component's backend `Service` and removes that route when the component is uninstalled.

![uc015-configure-api-gateway-route-sequence](./pumlFiles/uc015-configure-api-gateway-route.svg)

[plantUML code](pumlFiles/uc015-configure-api-gateway-route.puml)

### Process Flow

The Create and Delete Gateway Route process follows these steps:

1. **Expose API Resource**: During ODA Component installation (`v1beta3` or `v1`), Component Management creates an `ExposedAPI` resource for each declared API in the component's **coreFunction**, **securityFunction**, or **managementFunction** segment.
   - The `ExposedAPI` captures the target `path`, backend `implementation` `Service`, `port`, and optional `gatewayConfiguration`.
2. **Provision Gateway Route**: The active API Management operator reconciles the `ExposedAPI` resource and creates the corresponding gateway route resource:
   - **Apache APISIX operator**: Creates an `ApisixRoute` resource routing traffic for the `ExposedAPI` on the component.
   - **Kong operator**: Creates a Kubernetes Gateway API `HTTPRoute` resource routing traffic for the `ExposedAPI` on the component.
3. **Publish URL and Readiness**: Once the gateway route is configured and the backend implementation passes readiness checks, the API Management operator updates `apiStatus.url` and `implementation.ready` on the `ExposedAPI` status.
4. **Clean Up on Deletion**: When the ODA Component package is uninstalled or the API is removed, Component Management deletes the `ExposedAPI` resource and the API Management operator removes the corresponding `ApisixRoute` or `HTTPRoute`.

### Expected Outcome

Upon successful completion:

- An `ExposedAPI` resource exists for each exposed API declared by the ODA Component.
- A corresponding `ApisixRoute` (APISIX) or `HTTPRoute` (Kong) is created on installation and deleted when the component is uninstalled.
- The `ExposedAPI` status reports the external endpoint URL and readiness state.

## Configure and Remove Gateway Policies

When an `ExposedAPI` includes `gatewayConfiguration` settings for rate limiting or API authentication, the API Management operator creates gateway-native plugin resources, attaches them to the API route, and cleans them up when the API is deleted.

![uc015-configure-api-gateway-policies-sequence](./pumlFiles/uc015-configure-api-gateway-policies.svg)

[plantUML code](pumlFiles/uc015-configure-api-gateway-policies.puml)

### Process Flow

The Configure and Remove Gateway Policies process follows these steps:

1. **Declare Gateway Policies**: The ODA Component specifies policy settings under `gatewayConfiguration` (such as `rateLimit` and `apiKeyVerification`), which Component Management copies onto the `ExposedAPI` resource.
2. **Create Gateway Plugin Resources**: The API Management operator translates enabled policies into gateway-specific plugin resources:
   - **Apache APISIX operator**: Creates an `ApisixPluginConfig` containing the `limit-req` plugin for rate limiting and the `key-auth` plugin for API key authentication, and binds it to the `ApisixRoute`.
   - **Kong operator**: Creates `KongPlugin` resources for rate limiting (`rate-limit` / `rate-limiting`) and authentication (`apiauthentication` / `jwt`), and attaches them to the `HTTPRoute`.
3. **Remove Policies on Deletion**: When the ODA Component package is deleted, the API Management operator removes both the plugin resources (`ApisixPluginConfig` or `KongPlugin` instances) and the associated route.

### Expected Outcome

Upon successful completion:

- Rate-limiting and authentication plugins are provisioned in the configured API gateway and bound to the exposed API route.
- Uninstalling the ODA Component removes all associated gateway plugin and route resources with no orphaned configuration.

## Error Scenarios

### Unsupported Policy in Selected Gateway Operator

**Condition**: An ODA Component declares a `gatewayConfiguration` policy (such as `OASValidation` or `quota`) that is not implemented by the active API Management operator.

**Status**: Supported policies are applied to the route while unsupported fields are ignored or logged by the operator (for example, `OASValidation` logs an error in the APISIX operator because it requires a commercial extension).

**Resolution**: Consult the [API exposure and gateway policies](../source/operators/TMFOP002-API-Management/API-exposure-and-gateway-policies.md) compatibility matrix and select an API Management operator that supports the required policies.

### Missing Backend Implementation Readiness

**Condition**: The `ExposedAPI` points to a backend `Service` or pod that is not yet ready to serve traffic.

**Status**: The `ExposedAPI` remains not ready (`implementation.ready: false`), keeping the parent `Component` in `In-Progress` state until the backend responds.

**Resolution**: Verify that the backend `Deployment` pods are healthy and listening on the port declared in `exposedAPIs`.

## Implementation Notes

### Operator Responsibilities

- **Component Management**: Decomposes `exposedAPIs` from `Component` manifests into `ExposedAPI` custom resources and deletes them on component removal.
- **API Management**: Watches `ExposedAPI` resources and reconciles gateway routes (`ApisixRoute`, `HTTPRoute`) and gateway policy plugins (`ApisixPluginConfig`, `KongPlugin`).

### Custom Resources

This use case involves the following custom resources:

- `Component`: Declares exposed APIs and `gatewayConfiguration` requirements in `coreFunction`, `securityFunction`, or `managementFunction`.
- `ExposedAPI`: Vendor-neutral ODA Canvas resource representing a single exposed API version and its gateway policy configuration.
- `ApisixRoute` and `ApisixPluginConfig`: Apache APISIX custom resources managing routing and plugin chains (`limit-req`, `key-auth`).
- `HTTPRoute` and `KongPlugin`: Kubernetes Gateway API and Kong custom resources managing routing and plugin enforcement (`rate-limit`, `apiauthentication`).

## Related Use Cases

- [UC002: Manage Components](UC002-Manage-Components.md) - Creates and deletes `ExposedAPI` sub-resources during component lifecycle operations.
- [UC003: Configure Exposed APIs](UC003-Configure-Exposed-APIs.md) - Defines the vendor-neutral `ExposedAPI` exposure workflow across Service Mesh and API Gateways.
- [UC010: External Authentication](UC010-External-Authentication.md) - Integrates external API authentication with the ODA Canvas Identity Management platform.

## BDD Feature Tests

This use case is tested by the following Behaviour-Driven Development features:

- **UC015-F001**: [Create ApisixApiGateway Route](../feature-definition-and-test-kit/features/UC015-F001-Create-ApisixApiGateway-Route.feature)
  - Verifies `ApisixRoute` creation on component installation and removal on component deletion.
- **UC015-F002**: [Create KongApiGateway Route](../feature-definition-and-test-kit/features/UC015-F002-Create-KongApiGateway-Route.feature)
  - Verifies `HTTPRoute` creation on component installation and removal on component deletion.
- **UC015-F003**: [Create ApisixApiGateway Plugin](../feature-definition-and-test-kit/features/UC015-F003-Create-ApisixApiGateway-Plugin.feature)
  - Verifies `ApisixPluginConfig` creation (`limit-req` and `key-auth`) and cleanup for an `ExposedAPI`.
- **UC015-F004**: [Create KongApiGateway Plugin](../feature-definition-and-test-kit/features/UC015-F004-Create-KongApiGateway-Plugin.feature)
  - Verifies `KongPlugin` creation (`rate-limit` and `apiauthentication`) and cleanup for an `ExposedAPI`.

For information about running these tests, see [Executing Tests](../feature-definition-and-test-kit/Executing-tests.md).

## Standards and Specifications

This use case aligns with:

- **ODA Component Specification**: `v1beta3` and `v1` `exposedAPIs` and `gatewayConfiguration` schema
- **Kubernetes Gateway API**: `HTTPRoute` specification for gateway routing
- **Kubernetes Operator Pattern**: [operatorhub.io](https://operatorhub.io/what-is-an-operator)

## References

- [Canvas Design](../Canvas-design.md)
- [Use Case Library](README.md)
- [Use-Case Naming Conventions](use-case-naming-conventions.md)
- [API Exposure and Gateway Policies](../source/operators/TMFOP002-API-Management/API-exposure-and-gateway-policies.md)
- [TMFOP002 API Management Operators](../source/operators/TMFOP002-API-Management/README.md)
