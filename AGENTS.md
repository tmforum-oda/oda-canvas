# AGENTS.md

Instructions for AI coding agents working in the ODA Canvas repository.

## Project Overview

The TM Forum Open Digital Architecture (ODA) Canvas is an execution environment for ODA Components that follows the Kubernetes Operator Pattern. This repository contains the Reference Implementation, open-source code, use cases, and test kit for an ODA Canvas implementation.

## Key Concepts and Terminology

- **ODA Canvas**: An execution environment that supports ODA Components by providing access to cloud-native services required by the components (API Gateway, Service Mesh, Observability services, Identity Management, etc.).
- **ODA Component**: Software components that follow the ODA Component Specification, which the Canvas reads as metadata to execute lifecycle processes.
- **Operators**: Management-plane functions that manage ODA Components by reading the Component's requirements and executing lifecycle processes. Operators follow the Kubernetes Operator Pattern.
- **Webhooks**: Used to integrate with the Kubernetes Control Plane, supporting multiple versions of the ODA Component Standard.
- **BDD (Behaviour-Driven Development)**: The approach used to document and test Canvas behaviors through features and scenarios.

## Modular Architecture

The ODA Canvas implements a modular architecture with independent operators:

- **Component Management**: Manages the lifecycle of each component and handles decomposition into ExposedAPIs, IdentityConfigs, and other sub-resources.
- **API Management**: Manages API Gateway and/or Service Mesh to provide security, throttling, and other non-functional services.
- **Identity Config**: Configures Identity Management Services.
- **Secrets Management**: Optional operator for configuring secrets.
- **Dependency Management**: Allows Components to discover API dependencies.

## Do

- Use the Kubernetes Operator Pattern with kopf for Python operators
- Follow the v1 CRD schema for component specifications
- Write BDD features that are implementation-agnostic
- Use PlantUML for sequence diagrams in use cases
- Default to small, focused diffs
- Follow BDD approach: create use cases first, then BDD scenarios, then implementation
- Support every served version of the ODA Component Standard (currently v1, v1beta4, v1beta3, and the deprecated v1beta2)
- Include comprehensive docstrings in source code
- Follow existing code conventions and patterns in each language
- Create tests for all new functionality
- Follow the code-of-conduct and contribution guidelines in CONTRIBUTING.md
- Document design decisions in the Architecture Decision Log
- Use GitHub issues for tracking work

## Don't

- Do not hard-code namespace references; use Helm template variables
- Do not add new CRD fields without updating the webhook conversion logic
- Do not write BDD steps that reference specific operator implementations
- Do not modify CRD schemas without considering backward compatibility across all served versions

## Development Commands

### BDD Tests (Feature Definition and Test Kit)
```bash
cd feature-definition-and-test-kit
npm install
npm start                    # Run BDD tests and publish results
npm run start:tags          # Run BDD tests with specific tags
npm run check:selection     # Check the CI test-selection map and the test charts
npm run chart-inventory     # Update the test chart inventory in testData/README.md
```

### Canvas Portal (Vue.js Frontend)
```bash
cd canvas-portal/portal-web
npm install
npm run dev                  # Development server
npm run build               # Production build
npm run lint                # Lint code
npm run format              # Format code with Prettier
```

### Java Components (Spring Boot)
```bash
cd canvas-portal
mvn clean install          # Build all Java modules
mvn spring-boot:run         # Run Spring Boot applications
```

### Python Operators (KOPF Framework)
```bash
cd source/operators
pip install -r requirements.txt     # Install the shared Python dependencies
cd TMFOP001-Component-Management/component-management
kopf run --namespace=components componentOperator.py   # Run the component operator against your kubeconfig's cluster
```

Each operator lives in `source/operators/TMFOPnnn-Name/<implementation>/`; see `source/operators/AGENTS.md`.

### TMF Services

#### Node.js Services (TMF639 Resource Inventory)
```bash
cd source/tmf-services/TMF639_Resource_Inventory
npm install
npm start                   # Start TMF639 service
```

#### Python Services (MCP Resource Inventory)
```bash
cd source/tmf-services/MCP_Resource_Inventory
# Using UV package manager
uv sync                     # Install dependencies
uv run pytest              # Run tests
uv run python resource_inventory_mcp_server.py  # Start server

# Alternative with pip
pip install -e .
pytest                      # Run tests
python -m resource_inventory_mcp_server  # Start server
```

### Kubernetes Commands
```bash
# Check Canvas version
kubectl get crd components.oda.tmforum.org -o jsonpath='{.spec.versions[?(@.served==true)].name}'

# Deploy Canvas using Helm
helm install oda-canvas charts/canvas-oda

# View components
kubectl get components
kubectl get exposedapis
```

### Helm Chart Validation
```bash
helm lint charts/canvas-oda
```

### Component YAML Validation
```bash
kubectl apply --dry-run=client -f path/to/component.yaml
```

### Webhook (CRD version conversion)
```bash
cd source/webhooks/implementation
npm install
node app.js test            # Run the webhook in test mode (HTTP on port 8002)

cd source/webhooks/command-line
node convert.js             # Convert a component locally between API versions
```

More in `source/AGENTS.md`.

## Project Structure

- `charts/`: Helm charts for deploying the Canvas: the `canvas-oda` umbrella chart, `oda-crds`, `oda-webhook`, and one chart per operator and service
- `canvas-portal/`: Spring Boot + Vue.js web portal for Canvas management (the original portal)
- `canvas-portal-v2/`: Canvas Portal v2: React + Vite frontend and a FastAPI backend, with its Helm chart in `canvas-portal-v2/helm/`
- `docs/`: Additional documentation for developers
- `feature-definition-and-test-kit/`: BDD tests and utilities for Canvas validation
- `installation/`: Installation guides and deployment scripts
- `source/`: Core Canvas implementation
  - `operators/`: Kubernetes operators in `TMFOPnnn-Name/` groups (Python/KOPF, plus the Go/kubebuilder disruption budget operator); each is packaged as a chart under `charts/`
  - `services/`: Canvas services, such as the `ComponentRegistry`
  - `webhooks/`: Kubernetes admission webhooks
  - `utilities/`: Development and troubleshooting tools
  - `tmf-services/`: TMF API implementations
- `skills/`: Agent skills (`SKILL.md` folders) for AI coding assistants working in this repository
- `usecase-library/`: Use cases documenting component-canvas interactions

## Technology Stack

- **Backend**: Python (KOPF framework, FastAPI), Go (kubebuilder, for the disruption budget operator), Java (Spring Boot), Node.js
- **Frontend**: Vue.js 3, Element Plus UI, Vite (`canvas-portal/`); React, Vite (`canvas-portal-v2/`)
- **Container**: Docker, Kubernetes
- **Deployment**: Helm charts
- **Testing**: Cucumber.js (BDD), JUnit (Java), pytest (Python), `go test` (Go)
- **Package Management**: Maven (Java), npm (Node.js), uv/pip (Python)

## Testing

### BDD Feature Tests
Run the comprehensive test suite that validates Canvas compliance:
```bash
cd feature-definition-and-test-kit
npm start
```

BDD features and scenarios are used to create executable tests. The test kit validates Canvas implementations. Components are tested against the standard ODA Component Specification. Tests are automated to ensure compliance with security principles.

### Unit Tests
- Python: `pytest` in an operator's `test/` directory (see "Testing operators" below)
- Go: `make test` in `source/operators/TMFOP010-Disruption-Budget-Management/pdb-management/`
- Java: `mvn test` in Java modules
- Node.js: `npm test` in service directories

### Testing operators

- Python operator tests live in each operator's `test/` folder (for example
  `source/operators/TMFOP001-Component-Management/component-management/test/componentOperatorTest_STATUS.py`),
  some with fixtures in `test/testdata_*` folders. There is no shared pytest config or conftest.
- Run one test file from its `test/` folder, after installing `source/operators/requirements.txt`:
  `pytest componentOperatorTest_STATUS.py`. The tests import the operator from the parent folder.
- The Component operator tests need no cluster. Some other operators' tests load your kubeconfig and talk to that
  cluster (`HTTPS_PROXY` is used if set), and may create or update resources. Run those against a disposable test
  cluster only.
- Set `LOGGING` to change the log level.

## Charts and images

- `charts/` holds one chart per operator or service (for example `component-operator`, `api-operator-istio`,
  `identityconfig-operator-keycloak`, `pdb-management-operator`, `resource-inventory`), plus `oda-crds`
  (the CRDs), `oda-webhook` (the conversion webhook) and the `canvas-oda` umbrella chart that installs them.
- Each chart's `values.yaml` names its image, version and prerelease suffix (for example
  `compopImage: tmforumodacanvas/component-operator`, `compopVersion`, `compopPrereleaseSuffix`).
- Validate a chart with `helm lint charts/<chart>`.
- Before a PR to `main`, remove every prerelease suffix from chart and image versions. CI rejects the PR
  otherwise (see below).

## CI

- `.github/workflows/` has a pair of workflows per image:
  - `dockerbuild-prerelease-<image>.yml` builds a prerelease image on pushes to `feature/*` and `odaa-*` branches;
  - `dockerbuild-release-<image>.yml` builds the release image on pushes to `main`.

  Each pair runs only when files under that image's source folder change.
- Name a branch that changes an operator or service `feature/<issue>-<description>` (or `odaa-*`). On any other
  branch name no prerelease image is built, so the BDD tests on the PR fail with `ErrImagePull` for the new
  `<version>-<prereleaseSuffix>` tag. If the branch already has another name, build the image by hand:
  `gh workflow run dockerbuild-prerelease-<image>.yml --ref <branch>`, then re-run the tests once it is
  published.
- `check-no-prerelease-suffixes-in-PR.yml` fails any PR to `main` that leaves a prerelease suffix in
  `charts/canvas-oda/values.yaml`, or in the other values and `version.yaml` files it lists (for example
  `charts/credentialsmanagement-operator/values.yaml`).
- `trigger_tests.yml` runs the Canvas tests on every PR to `main` (add `[skip tests]` to the PR title to skip
  them). `lint-python-code.yml` lints the Python code.
- Dockerfiles are named `<operator>-dockerfile` in the older operator layout, or `docker/Dockerfile` in the
  newer one.

## Component Specification Versions

The Canvas supports multiple versions of the ODA Component Standard. The CRDs in `charts/oda-crds` serve all of
them, and the conversion webhook (`source/webhooks/implementation/app.js`, `supportedAPIVersions`) converts between
them:
- **v1**: Current stable version (the storage version)
- **v1beta4**: Previous version, still supported
- **v1beta3**: Older version, still supported
- **v1beta2**: Oldest version, still served but marked deprecated in the CRD

Always check version compatibility when working with CRDs and webhook conversions.

## Important Files and Documentation

- `Canvas-design.md`: Overall Canvas design documentation
- `README.md`: Main project introduction
- `SecurityPrinciples.md`: Security principles and guidelines
- `Authentication-design.md`: Authentication design patterns
- `Event-based-integration-design.md`: Event-based integration design
- `Observability-design.md`: Observability design patterns
- `charts/canvas-oda/values.yaml`: Main Canvas configuration
- `source/operators/requirements.txt`: Python operator dependencies
- `CONTRIBUTING.md`: Contribution guidelines and code of conduct

## Safety and Permissions

### Allowed without prompt
- Read files, list directories, search codebase
- Run lint, dry-run validation, helm lint
- Run individual BDD scenarios
- Run unit tests (pytest, mvn test, npm test)

### Ask first
- Modifying CRD schemas
- Changing Helm chart default values
- Adding new dependencies to requirements.txt, package.json, or pom.xml
- Pushing to any branch
- Deleting files

## Good and Bad Examples

- Preferred operator pattern: see `source/operators/TMFOP001-Component-Management/component-management/`
- Preferred BDD style: see feature files following TAC-353 style guide in `feature-definition-and-test-kit/features/`
- Preferred use case format: see `usecase-library/UC003-Configure-Exposed-APIs.md`
- Preferred Helm chart structure: see `charts/canvas-oda/`
