# Manage Components use case

This use-case describes the Lifecycle Management when an ODA Component is Installed, Updated or Uninstalled.

It uses the following assumptions:

* The ODA Component describes the requirements (for its Core Function, Management and Security) in a machine-readible specification conforming to the [Component Design Guidelines](https://github.com/tmforum-oda/oda-ca-docs/blob/master/ODAComponentDesignGuidelines.md).
* The ODA Component conforms to the latest [ODA Component API Specification](https://github.com/tmforum-oda/oda-canvas/blob/main/charts/oda-crds/templates/oda-component-crd.yaml) or the previous (N-1) or (N-2) version.
* The Component Operator decomposes the ODA Component resource into multiple sub-resources (for Exposed APIs, Dependent APIs, Published Events, Subscribed Events, Observability, Identity etc). These sub-resources are processed by their corresponding operators.
* Alternatively, the component's package can include its sub-resources as separate resources, each labelled with the `oda.tmforum.org/componentName` of its Component, instead of declaring them in the Component resource ([ADR-0022](https://github.com/tmforum-oda/oda-ca-docs/blob/main/Decision-Log/0022-modular-independent-operators.md)). They are processed by the same operators.
* Each sub-resource reports its own status. The Component Operator works out the overall status of the ODA Component from the status of its sub-resources, wherever they were declared, and keeps only that overall status on the Component. The component will have a status of 'In-Progress' until all the sub-resource updates are complete. The component will then have a status of 'Complete'. 

## Install component

![manage-components-install](./pumlFiles/manage-components-install.svg)
[plantUML code](pumlFiles/manage-components-install.puml)

### Sub-resources packaged separately

A component can package some or all of its sub-resources (Exposed APIs, Dependent APIs, Identity Config, Secrets Management) as separate resources alongside its Component resource. When the package is installed:

* Each sub-resource is configured by its operator, exactly as if the Component Operator had created it from the Component resource.
* The Component Operator adopts each sub-resource as a child of the Component (an owner reference), as it does the sub-resources it creates, so Kubernetes deletes them with the Component.
* The component has a status of 'In-Progress' until every sub-resource labelled for it is ready, and then 'Complete'.
* Uninstalling the package removes the separate sub-resources with the component.

## Upgrade component

The upgrade could include new, updated or deleted Exposed APIs, Dependent APIs, Published Events or Subscribed Events.
It can also include updates to the Observability, Identity or Secrets metadata etc.

![manage-components-update](./pumlFiles/manage-components-update.svg)
[plantUML code](pumlFiles/manage-components-update.puml)

## Delete component

The component deletion should clean-up all the resources created during the installation of the component. If any of the clean-up processes fail, the component deletion should be cancelled.

When the Component resource is deleted, the Component Operator sets its status to 'Deleting' and deletes each of its sub-resources, whether it created them from the Component resource or they were packaged separately. Each sub-resource's operator cleans up (API gateway routes, identity platform clients, dependencies, secrets). The Component is kept until all of its sub-resources have been deleted, so it disappears only when the clean-up is complete. A sub-resource whose clean-up fails holds the Component in 'Deleting'.

![manage-components-uninstall](./pumlFiles/manage-components-uninstall.svg)
[plantUML code](pumlFiles/manage-components-uninstall.puml)

## Error scenarios

The component only creates the sub-resources and retrieves status updates from them. The component will have a status of 'In-Progress' until all the sub-resource updates are complete. The component will then have a status of 'Complete'. 
For troubleshooting, you need to check each of the sub-resources. The sub-resources will also have an 'In-Progress' and 'Complete' statuses. The sub-resources may also implement a 'In-Progress-Retry-Backoff' state if it has failed multiple times. This state reflexts that it is retrying more infrequently and that there is likely an issue that needs to be resolved.

