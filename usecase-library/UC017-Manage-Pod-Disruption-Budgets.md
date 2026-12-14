# Manage Pod Disruption Budgets use case

## Overview

This use case describes how the ODA Canvas automatically protects **ODA Component** workload availability during voluntary disruptions?such as node drains, cluster upgrades, and autoscaling events?by managing Kubernetes `PodDisruptionBudget` (PDB) resources. Rather than requiring operations teams to hand-craft and maintain individual PDB manifests for every workload, the PDB Management **operators** reconcile `Deployment` annotations and cluster-wide or namespace-scoped `AvailabilityPolicy` custom resources into appropriately sized PDBs.

The operator supports both developer-level deployment annotations and centralized platform governance through `AvailabilityPolicy` enforcement modes (`strict`, `flexible`, and `advisory`), automatic availability upgrades for **securityFunction** workloads, maintenance-window annotation parsing and policy validation (with automatic PDB suspension reserved for future implementation), and validating admission webhooks that reject invalid policy configurations before persistence.

This use case is realized by the TMFOP010 Disruption Budget Management operator (`pdb-management`) in the ODA Canvas.

## Assumptions

Uses assumptions:

- The ODA Canvas is installed in a Kubernetes cluster with the PDB Management operator running in the `canvas` namespace and the `AvailabilityPolicy` CRD registered.
- Target ODA Component workloads run as Kubernetes `Deployment` resources with two or more replicas (`replicas >= 2`), as single-replica or zero-replica deployments cannot maintain availability during pod eviction.
- When admission webhook validation is enabled, `cert-manager` (or equivalent TLS certificate provisioning) is installed to secure the `ValidatingWebhookConfiguration`.

## Annotation-Based PDB Management

Component teams declare availability requirements directly on a `Deployment` via `oda.tmforum.org/*` annotations, and the PDB Management operator creates, updates, and deletes the corresponding `<deployment>-pdb` `PodDisruptionBudget`.

![uc017-pdb-annotation-management-sequence](./pumlFiles/uc017-pdb-annotation-management.svg)

[plantUML code](pumlFiles/uc017-pdb-annotation-management.puml)

### Process Flow

The Annotation-Based PDB Management process follows these steps:

1. **Annotate Deployment**: A component vendor or deployer creates a multi-replica `Deployment` annotated with `oda.tmforum.org/availability-class` (`non-critical`, `standard`, `high-availability`, or `mission-critical`), and optionally `oda.tmforum.org/component-function`, `oda.tmforum.org/componentName`, or `oda.tmforum.org/maintenance-window`.
2. **Classify and Compute Minimum Availability**: The PDB Management operator validates the replica count and annotations:
   - Maps the availability class to a `minAvailable` threshold (`non-critical`: `20%`, `standard`: `50%`, `high-availability`: `75%`, `mission-critical`: `90%`).
   - Automatically upgrades `standard` security workloads (`oda.tmforum.org/component-function: security`) to `high-availability` (`75%`).
   - Skips PDB creation when `replicas < 2` (single-replica or zero-replica deployments) or when the availability class is invalid or malformed.
3. **Reconcile `PodDisruptionBudget`**: The operator creates or updates `<deployment>-pdb` in the deployment's namespace, and updates `minAvailable` dynamically when annotations or scale counts change (such as scaling from 1 to multiple replicas). Although `oda.tmforum.org/maintenance-window` is read during reconciliation, automatic PDB suspension is not yet wired up, so the PDB keeps its resolved `minAvailable` value.
4. **Remove on Deletion**: When the `Deployment` is deleted, the operator ensures `<deployment>-pdb` is cleaned up without leaving orphaned resources.

### Expected Outcome

Upon successful completion:

- A `PodDisruptionBudget` named `<deployment>-pdb` exists with the computed `minAvailable` percentage for every valid multi-replica `Deployment`.
- Security workloads receive upgraded availability protection automatically, and single-replica or invalidly annotated deployments are safely skipped with diagnostic logs.

## Policy-Based Management and Webhook Validation

Platform administrators define `AvailabilityPolicy` resources to enforce organizational availability baselines across namespaces, labels, or component functions, while admission webhooks validate policy syntax and constraints on creation and update.

![uc017-pdb-policy-and-webhook-sequence](./pumlFiles/uc017-pdb-policy-and-webhook.svg)

[plantUML code](pumlFiles/uc017-pdb-policy-and-webhook.puml)

### Process Flow

The Policy-Based Management and Webhook Validation process follows these steps:

1. **Validate Policy via Admission Webhook**: When a platform administrator creates or updates an `AvailabilityPolicy`, the operator's validating webhook checks:
   - `availabilityClass` and `enforcement` contain supported values (`strict`, `flexible`, or `advisory`).
   - `priority` falls within `0` to `1000` (defaulting to `50` when omitted, while `enforcement` defaults to `advisory`).
   - At least one selection criterion is configured, `maintenanceWindow` matches the expected format, `minimumClass` does not exceed `availabilityClass` under `flexible` enforcement, and `custom` PDB configs do not set both `minAvailable` and `maxUnavailable`.
   - Policy updates emit warnings highlighting changes to existing enforcement rules.
2. **Resolve Policy Precedence**: When multiple `AvailabilityPolicy` resources match a `Deployment`, the operator selects the policy with the highest `priority` value.
3. **Apply Enforcement Mode**:
   - **`strict`**: The policy's `availabilityClass` (or `custom` `minAvailable` count) always overrides `Deployment` annotations.
   - **`flexible`**: `Deployment` annotations are honored if they meet or exceed `minimumClass`; otherwise `minimumClass` is enforced.
   - **`advisory`**: `Deployment` annotations take precedence over the policy baseline, logging `oda.tmforum.org/override-reason` when required by the policy.

### Expected Outcome

Upon successful completion:

- Invalid `AvailabilityPolicy` manifests are rejected at admission time with actionable error messages, while valid policies receive documented defaults.
- Multi-replica deployments matching an `AvailabilityPolicy` receive a `PodDisruptionBudget` reflecting the resolved policy priority and enforcement mode.

## Error Scenarios

### Invalid or Malformed Availability Annotations

**Condition**: A `Deployment` specifies an unsupported `oda.tmforum.org/availability-class` value or malformed annotation payload.

**Status**: No `PodDisruptionBudget` is created for the deployment, and the operator logs a validation or parsing warning.

**Resolution**: Update `oda.tmforum.org/availability-class` to one of `non-critical`, `standard`, `high-availability`, or `mission-critical`.

### Single-Replica or Zero-Replica Deployment

**Condition**: A `Deployment` is created with `0` or `1` replica.

**Status**: PDB creation is skipped and logged so voluntary node drains are not deadlocked by an unsatisfiable disruption budget.

**Resolution**: Scale the `Deployment` to `2` or more replicas; the operator automatically reconciles and creates `<deployment>-pdb` upon scale-up.

### Invalid `AvailabilityPolicy` Admission Rejection

**Condition**: An `AvailabilityPolicy` specifies an out-of-range priority, missing selector, invalid enforcement/class value, `minimumClass` higher than `availabilityClass`, or conflicting `minAvailable` and `maxUnavailable` settings.

**Status**: The validating admission webhook rejects the request immediately with a descriptive error message.

**Resolution**: Correct the offending field in the `AvailabilityPolicy` manifest and re-apply.

## Status Progression

The `PodDisruptionBudget` managed for an eligible `Deployment` progresses through the following lifecycle states:

1. **Skipped**: The `Deployment` has fewer than 2 replicas or lacks valid availability annotations/matching policies; no PDB is created.
2. **Active**: A `<deployment>-pdb` resource is created and maintained with `minAvailable` matching the resolved availability class or custom policy target.
3. **Removed**: Upon `Deployment` or namespace deletion, the managed PDB is deleted cleanly.

## Implementation Notes

### Operator Responsibilities

- **PDB Management**: Watches `Deployment` and `AvailabilityPolicy` resources, resolves policy priority and enforcement modes, reconciles `PodDisruptionBudget` objects, exposes admission webhooks, and recovers existing PDB state across operator restarts.
- **Maintenance Windows**: The operator reads `oda.tmforum.org/maintenance-window` on deployments and the webhook validates `maintenanceWindow` formats on `AvailabilityPolicy` resources, but temporary PDB suspension during active maintenance windows is not yet enabled (the PDB retains its resolved `minAvailable`, e.g. `75%` for `high-availability`).

### Custom Resources

This use case involves the following custom resources:

- `AvailabilityPolicy` (`availability.oda.tmforum.org/v1alpha1`): Defines target `availabilityClass`, `enforcement` mode (`strict`, `flexible`, `advisory`), `priority`, `componentSelector`, `maintenanceWindows`, and optional `customPDBConfig`.
- `PodDisruptionBudget` (`policy/v1`): Native Kubernetes disruption budget created and reconciled as `<deployment>-pdb` for each eligible `Deployment`.

## Related Use Cases

- [UC002: Manage Components](UC002-Manage-Components.md) - Deploys and scales the ODA Component `Deployment` workloads protected by PDBs.
- [UC013: Upgrade Canvas](UC013-Upgrade-Canvas.md) - Coordinates seamless in-life platform upgrades where PDBs safeguard component availability.

## BDD Feature Tests

This use case is tested by the following Behaviour-Driven Development features:

- **UC017-F001**: [PDB Management - Annotation Based](../feature-definition-and-test-kit/features/UC017-F001-PDB-Management-Annotation-Based.feature)
  - Tests annotation-driven PDB creation across availability classes, security component auto-upgrades, updates, deletions, maintenance-window annotations, and single-replica or invalid-class skipping.
- **UC017-F002**: [PDB Management - Policy Based](../feature-definition-and-test-kit/features/UC017-F002-PDB-Management-Policy-Based.feature)
  - Tests `AvailabilityPolicy` `strict`, `flexible`, and `advisory` enforcement modes, priority resolution, custom PDB values, and override reasons.
- **UC017-F003**: [PDB Management - Webhook Validation](../feature-definition-and-test-kit/features/UC017-F003-PDB-Management-Webhook-Validation.feature)
  - Tests admission webhook validation rules, default field values, range and selector checks, and update warnings for `AvailabilityPolicy`.
- **UC017-F004**: [PDB Management - Edge Cases and Error Handling](../feature-definition-and-test-kit/features/UC017-F004-PDB-Management-Edge-Cases.feature)
  - Tests replica scaling transitions, rapid annotation updates, operator restart recovery, namespace deletion, malformed annotations, and boundary replica counts.

For information about running these tests, see [Executing Tests](../feature-definition-and-test-kit/Executing-tests.md).

## Standards and Specifications

This use case aligns with:

- **ODA Component Specification**: Component function classification (**coreFunction**, **securityFunction**, **managementFunction**) and operational metadata annotations
- **Kubernetes PodDisruptionBudget (`policy/v1`)**: Voluntary disruption protection for replicated workloads
- **Kubernetes Operator Pattern**: [operatorhub.io](https://operatorhub.io/what-is-an-operator)

## References

- [Canvas Design](../Canvas-design.md)
- [Use Case Library](README.md)
- [Use-Case Naming Conventions](use-case-naming-conventions.md)
- [TMFOP010 Disruption Budget Management Operators](../source/operators/TMFOP010-Disruption-Budget-Management/README.md)
- [PDB Management Operator](../source/operators/TMFOP010-Disruption-Budget-Management/pdb-management/README.md)
