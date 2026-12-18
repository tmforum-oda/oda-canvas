# Configure Exposed APIs use-case

This use-case describes how each Exposed APIs is configured in the API Gateway and/or Service Mesh. The Exposed API resources are created by the Component Operator When a component is deployed, updated or deleted. This use-case describes how the Canvas integrates with the Service Mesh and/or API Gateway to configure and expose the API Endpoints. The use case uses the following assumptions:

* The APIs to be exposed are an explicit part of the ODA Component definition. The TM Forum component specifications, published in [TMForum-ODA-Ready-for-publication](https://github.com/tmforum-rand/TMForum-ODA-Ready-for-publication), include this as part of their definition and the API exposure can also be tested by the Component CTK. The exposed APIs can be part of the **coreFunction**, **security** or **management** part of the component definition.
* The ODA Components are **not** given raised privileges to expose their APIs directly; Instead, the API Management operator in the Canvas reads the Exposed API definition and configure the Service Mesh and/or API Gateway on behalf of the component. This model allows the component vendor to express their requirement for exposing APIs in the component definition, and allows the SRE (Site Reliability Team) to determine how the APIs are exposed. 
* This Canvas reference implementation will provide a number of `API Management Operators`; We anticipate a large number of different organisations will implementent their own API Management Operator to configure their chosen API Gateway and/or Service Mesh. This could be hyperscale cloud providers building operators for their API Management services, API Gateway vendors developing operators for their own API Gateway, or open-source communities building operators for their open srouce API Gateways. The Exposed API resource provides a standard vendor-neutral way to express their API requirements.

* An Exposed API is ready while at least one pod of its implementation is ready. When there is none left, for example during an outage, the API operator sets it back to not ready. The component then goes back to `In-Progress-CompCon`, and the dependent APIs of other components that use the API are disconnected. They connect again when the API is ready again.

## Create Exposed API

![exposed-API-create](./pumlFiles/exposed-API-create.svg)
[plantUML code](pumlFiles/exposed-API-create.puml)

## Update Exposed API

![exposed-API-update](./pumlFiles/exposed-API-update.svg)
[plantUML code](pumlFiles/exposed-API-update.puml)

## Delete Exposed API 

![exposed-API-delete](./pumlFiles/exposed-API-delete.svg)
[plantUML code](pumlFiles/exposed-API-delete.puml)


## Gateway policies

A component can ask for policies, such as rate limiting or API key verification, in the `gatewayConfiguration` of each exposed API. Which of them take effect depends on the API operator: see [API exposure and gateway policies](../source/operators/TMFOP002-API-Management/API-exposure-and-gateway-policies.md).
