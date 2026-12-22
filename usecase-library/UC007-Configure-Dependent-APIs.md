# Configure dependent APIs use case

This use-case describes how a component discovers the url and credentials for a dependent API. The use case uses the following assumptions:

* The API Dependency is an explicit part of the ODA Component definition. The TM Forum component specifications, published in [TMForum-ODA-Ready-for-publication](https://github.com/tmforum-rand/TMForum-ODA-Ready-for-publication), include this dependency as part of their definition and the dependency can also be tested by the Component CTK. The dependent APIs can be part of the **core function**, **security function** or **management function** part of the component definition.

* The ODA Components are **not** given raised privileges to query the Canvas to find their dependencies; Instead, the component must call an API Service at a fixed url `info.canvas.svc.cluster.local`. The service implements the [Service Inventory API](https://www.tmforum.org/resources/standard/tmf638-service-inventory-api-user-guide-v5-0-0/) API and should return to each component just the dependent APIs that the component has been authorized to call.

* A dependency is always on **another** component. The Canvas never connects a dependent API to an API that the same component exposes, even when that API has the specification the component depends on. For example, a federated product catalog that exposes TMF620 and depends on a downstream TMF620 needs a second product catalog component. Until another component provides the API, the dependent API isn't ready and the component stays at `In-Progress-DepApi`, unless the dependent API is [optional](#optional-dependent-apis). The components can be installed in any order: the dependent API connects as soon as a matching API on another component becomes ready.
* When the API that a dependent API is connected to is removed, isn't ready any more, or gets another specification, the Canvas connects the dependent API to another component that provides it. If there is none, the Canvas removes the url and the entry in the Service Inventory, and the dependent API isn't ready until a component provides the API again.
* When a component changes the specification of a dependent API, the Canvas updates the dependent API and looks for a provider of the new specification. Until there is one, the dependent API isn't ready.

The use case below shows a **Product Inventory** with a dependency on a downstream **Product Catalog**. In the use case there are two product catalog APIs provided for a **Retail Catalog** and a **Wholesale Catalog**. 

![discoverDependentAPI](./pumlFiles/discover-dependent-API.svg)
[plantUML code](pumlFiles/discover-dependent-API.puml)


The Service Inventory payload for a dependent API with name `downstreamproductcatalog` will look like the example below:

``` JSON
{
	"serviceType": "API",
	"name": "Acme partner catalog",
	"description": "Implementation of TMF620 Product Catalog Management Open API",
	"state": "active",
	"serviceCharacteristic": [
		{
			"name": "componentName",
			"valueType": "string",
			"value": "acme-productinventory",
			"@type": "StringCharacteristic"
		},
		{
			"name": "dependencyName",
			"valueType": "string",
			"value": "downstreamproductcatalog",
			"@type": "StringCharacteristic"
		},
		{
			"name": "url",
			"valueType": "string",
			"value": "http://localhost/acme-productcatalogmanagement/tmf-api/productCatalogManagement/v4",
			"@type": "StringCharacteristic"
		},
		{
			"name": "OAS Specification",
			"valueType": "string",
			"value": "https://raw.githubusercontent.com/tmforum-apis/TMF620_ProductCatalog/master/TMF620-ProductCatalog-v4.0.0.swagger.json",
			"@type": "StringCharacteristic"
		}
	],
	"serviceSpecification": {
		"id": "1",
		"name": "API",
		"version": "1.0.0",
		"@type": "ServiceSpecification",
		"specCharacteristic": [
			{
				"name": "componentName",
				"valueType": "string",
				"description": "The name of the component which wants to consume the API service. The component name is normally available in the environment vaiable COMPONENT_NAME",
				"@type": "StringCharacteristic"
			},
			{
				"name": "dependencyName",
				"valueType": "string",
				"description": "The dependency name that this API service matches. The dependency name is set in the Component Specification",
				"@type": "StringCharacteristic"
			},
			{
				"name": "url",
				"valueType": "string",
				"description": "The url the the API root endpoint",
				"@type": "StringCharacteristic"
			},
			{
				"name": "OAS Specification",
				"valueType": "string",
				"description": "The url to the Open API Speciofication for this API",
				"@type": "StringCharacteristic"
			}
		]
	},
	"@type": "Service"
}
```

## Optional dependent APIs

A component specification can mark a dependent API as optional. For example, the TMFC012 Resource Inventory component lists TMF669, TMF632 and TMF673/674/675 as optional dependent APIs. The component works without them and uses them when they are available.

To declare an optional dependent API, set `required: false` on the `dependentAPIs` entry of the Component:

```yaml
  coreFunction:
    dependentAPIs:
    - name: downstreamgeographicaddress
      apiType: openapi
      id: TMF673
      required: false
      specification:
      - url: https://raw.githubusercontent.com/tmforum-apis/TMF673_GeographicAddress/master/TMF673-GeographicAddress-v4.0.0.swagger.json
```

The `required` flag is optional and defaults to `true`, so a dependent API without the flag is required. The Canvas handles the two kinds of dependent API as follows:

* The Component Operator creates a DependentAPI resource for every dependent API, required or optional, and sets its `spec.required` from the `required` flag, also when the flag changes later. The dependency operator resolves an optional dependent API in the same way as a required one.
* Only the **required** dependent APIs hold the Component at the `In-Progress-DepApi` deployment status. Once every required dependent API is ready, the Component moves to `Complete`, even if some optional dependent APIs are not resolved.
* The Component reports the optional dependent APIs that are not yet resolved in `status['summary/status'].optionalDependentAPIsPending`. A Component at `Complete` with a non-zero count is running without some of its optional dependencies.
* Each DependentAPI carries the `required` flag in its `spec`, and reports whether it is ready in `status.implementation.ready`.

The component must handle a missing optional dependency. When the Service Inventory at `info.canvas.svc.cluster.local` returns no entry for an optional dependent API, the component runs without the functionality that depends on it.

The [UC007-F003 Optional Dependent APIs](../feature-definition-and-test-kit/features/UC007-F003-Dependent-APIs-Optional-Dependent-APIs.feature) BDD feature tests this behaviour.

## Canvas info service availability

Components can't read the DependentAPI resources, so the canvas info service is the only place where a component finds the url of a dependency. The Dependency Management operator therefore marks a DependentAPI as ready only after it has registered the dependency in the Service Inventory. A dependency the Canvas has resolved but not registered isn't usable by the component yet.

The `status.depapiStatus` of a DependentAPI resource shows the outcome of the registration in the `svcInvSync` field:

| `svcInvSync` | `implementation.ready` | Meaning |
|---|---|---|
| `ok` | `true` | The dependency is registered; `svcInvID` holds the id of its Service Inventory entry. |
| `failed` | `false` | The operator found the url (in `url`) but couldn't register it. `svcInvSyncMessage` gives the cause, for example a connection error. |
| `disabled` | `true` | The canvas info service isn't installed, so there is nothing to wait for. |

The operator writes the url and the failure as soon as it knows them, so `kubectl get dependentapi -o yaml` shows why a dependency isn't ready without reading the operator log. It retries a failed registration every 30 seconds (the `SVCINV_RETRY_INTERVAL_SECONDS` environment variable of the operator) until it succeeds, and the DependentAPI then becomes ready. An unhealthy canvas info service, such as the database connection failure described in [issue 597](https://github.com/tmforum-oda/oda-canvas/issues/597), shows up this way.

To install the Canvas without the canvas info service, set both values of the `canvas-oda` chart:

```yaml
canvas-info-service:
  enabled: false
dependentapi-simple-operator:
  canvasInfoEndpoint: ""
```

With an empty `canvasInfoEndpoint`, the operator marks each resolved DependentAPI as ready without registering it. Components must then get the url of their dependencies another way. If you install the canvas info service later and set `canvasInfoEndpoint` back, the operator restarts and registers the DependentAPIs that became ready while it was disabled.

Deleting a component never waits for the canvas info service. If the service can't be reached, the operator logs the id of the Service Inventory entry it couldn't delete, and the DependentAPI is removed.

Disconnecting a dependent API doesn't wait either: it loses its url and isn't ready, whether or not the service can be reached. It keeps the id of its Service Inventory entry in `svcInvID` until the operator has deleted the entry. The operator tries that five times, a minute apart, and again when it restarts or the DependentAPI changes. Until then, the entry still has the old url. If another component provides the API first, the operator updates the same entry with the new url.

The [UC007-F004 Canvas Info Service Availability](../feature-definition-and-test-kit/features/UC007-F004-Dependent-APIs-Canvas-Info-Availability.feature) BDD feature tests this behaviour.
