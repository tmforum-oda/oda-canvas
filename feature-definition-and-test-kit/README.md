# ODA Canvas Features and Test Kit

The ODA Canvas takes a Behaviour-Driven Development (BDD) approach to define the features of the canvas. BDD allows you to specify the desired behavior of software through examples in plain language that both business stakeholders and technical teams can understand. These examples are written in a format known as Gherkin, which uses Given-When-Then syntax to describe test scenarios.

* **Given:** This part of the syntax sets the scene for the scenario. It describes the initial context or the pre-conditions of the system before the key action is performed. 
Example: "Given the user is logged into their account"
* **When:**
This section describes the event or the action that triggers the scenario. It is the key action that the user performs or the event that occurs within the system.
Example: "When the user clicks on the delete account button"
* **Then:**
This final part specifies the expected outcome or the post-conditions following the action described in the When section. It clearly defines what success (or sometimes failure) looks like.
Example: "Then the user's account is deactivated and the user is redirected to the homepage"

By defining the desired behavior of the software through examples, you can then implement automated tests to verify that the software behaves as expected. This approach helps to ensure that the software meets the requirements of the business and that it continues to do so as it evolves over time. The automated tests are written in step definitions that map the plain language examples to code that interacts with the software under test.

## Linkage to Use Cases

Each BDD feature is linked to the respective use case in the [use case library](../usecase-library/README.md). The use case provides the context and details for the feature. This linkage ensures that the features and are aligned with the overall design of the ODA Canvas and that the tests are verifying the correct behavior.

## Work breakdown

For contributors contributing new features to the ODA Canvas, the expectation is that the contributor will define the features alongside implementing the software. Instead of having separate design, development and test teams, the approach is to separate work into different features and have the same contributor (or small team) work on the feature from design to implementation to testing. This approach is known as feature-driven development and is a key part of the agile methodology.



## List of BDD Features

The list below shows the features organized by use case, with their current test status indicated. ✅ indicates the corresponding test is ready, ⏳ indicates the test has yet to be defined.

### UC002 - Manage Components

- ✅ [F001 - Install Component](features/UC002-F001-Install-Component.feature)
- ✅ [F002 - Upgrade Component](features/UC002-F002-Upgrade-Component.feature)
- ✅ [F003 - Install Component from Reference Examples](features/UC002-F003-Install-Component-from-reference-examples.feature)
- ✅ [F004 - Uninstall Component from Reference Examples](features/UC002-F004-Uninstall-Component-from-reference-examples.feature)
- ✅ [F005 - Install Component into Other Namespace](features/UC002-F005-Install-Component-into-other-namespace.feature)
- ✅ [F006 - Uninstall Component from Other Namespace](features/UC002-F006-Uninstall-Component-from-other-namespace.feature)
- ✅ [F007 - Install a component with its sub-resources packaged as separate resources](features/UC002-F007-Install-Component-with-independent-sub-resources.feature)

### UC003 - Expose APIs for Component

- ✅ [F001 - Create API Resource](features/UC003-F001-Expose-APIs-Create-API-Resource.feature)
- ✅ [F002 - Publish API Resource URL](features/UC003-F002-Expose-APIs-Publish-API-Resource-URL.feature)
- ✅ [F003 - Verify API implementation is ready](features/UC003-F003-Expose-APIs-Verify-API-implementation-is-ready.feature)
- ✅ [F004 - Upgrade component with additional API](features/UC003-F004-Expose-APIs-Upgrade-component-with-additional-API.feature)
- ✅ [F005 - Upgrade component with removed API](features/UC003-F005-Expose-APIs-Upgrade-component-with-removed-API.feature)
- ⏳ [F006 - Component Specified Rate Limiting and Throttling of API Requests](features/UC003-F006-Expose-APIs-Component-Specified-Rate-Limiting-and-Throttling-of-API-Requests.feature)
- ✅ [F007 - An Exposed API is only ready while its implementation is running](features/UC003-F007-Expose-APIs-Follow-the-readiness-of-the-implementation.feature)

### UC005 - Configure Clients and Roles

- ✅ [F001 - Apply Standard Defined Role to Canvas Admin client](features/UC005-F001-Bootstrap-Apply-Standard-Defined-Role-to-Canvas-Admin-client.feature)
- ✅ [F002 - Add Permission Specification Sets in Component to Identity Platform](features/UC005-F002-Bootstrap-Add-Permission-Specification-Sets-in-Component-to-Identity-Platform.feature)
- ✅ [F003 - Add Static Roles From Component to Identity Platform](features/UC005-F003-Bootstrap-Add-Static-Roles-From-Component-to-Identity-Platform.feature)

### UC007 - Dependent APIs

- ✅ [F001 - Create Dependent API Resource](features/UC007-F001-Dependent-APIs-Create-Dependent-API-Resource.feature)
- ✅ [F002 - Configure Dependent APIs to a downstream Product Catalog and Product Inventory](features/UC007-F002-Dependent-APIs-Configure-Dependent-APIs-Catalog-and-Inventory.feature)
- ✅ [F003 - Optional Dependent APIs](features/UC007-F003-Dependent-APIs-Optional-Dependent-APIs.feature)
- ✅ [F004 - Canvas info service availability](features/UC007-F004-Dependent-APIs-Canvas-Info-Availability.feature)
- ✅ [F005 - Connect a Dependent API when another component starts to provide the API](features/UC007-F005-Dependent-APIs-Connect-When-Provider-Becomes-Ready.feature)
- ✅ [F006 - Update a Dependent API when the component changes it](features/UC007-F006-Dependent-APIs-Update-Dependent-API.feature)
- ✅ [F007 - Disconnect a Dependent API when the component that provides the API goes away](features/UC007-F007-Dependent-APIs-Disconnect-When-Provider-Goes-Away.feature)

### UC010 - Authentication External

- ⏳ [F001 - Logging and Monitoring of Authentication Activity](features/UC010-F001-External-Authentication-Logging-and-Monitoring-of-Authentication-Activity.feature)

### UC012 - View Business Observability

- ✅ [F001 - Observability OpenTelemetry configuration](features/UC012-F001-Observability-OpenTelemetry-configuration.feature)
- ✅ [F002 - Configure Open-Metrics collection](features/UC012-F002-Observability-OpenMetrics-configuration.feature)

### UC013 - Seamless upgrade

- ✅ [F001 - Installing components using prev version](features/UC013-F001-Seamless-upgrades-Installing-components-using-prev-version.feature)
- ✅ [F002 - Canvas Operators using prev version](features/UC013-F002-Seamless-upgrades-Canvas-Operators-using-prev-version.feature)

### UC015 - Configure API Gateway

- ✅ [F001 - Create ApisixApiGateway Route](features/UC015-F001-Create-ApisixApiGateway-Route.feature)
- ✅ [F002 - Create KongApiGateway Route](features/UC015-F002-Create-KongApiGateway-Route.feature)
- ✅ [F003 - Create ApisixApiGateway Plugin](features/UC015-F003-Create-ApisixApiGateway-Plugin.feature)
- ✅ [F004 - Create Kong Api Gateway Plugin](features/UC015-F004-Create-KongApiGateway-Plugin.feature)

### UC016 - ODA Component and API Registry

- ✅ [F001 - Component Registry Management](features/UC016-F001-Component-Registry-Management.feature)

### UC017 - Manage Pod Disruption Budgets

- ✅ [F001 - PDB Management - Annotation Based](features/UC017-F001-PDB-Management-Annotation-Based.feature)
- ✅ [F002 - PDB Management - Policy Based](features/UC017-F002-PDB-Management-Policy-Based.feature)
- ✅ [F003 - PDB Management - Webhook Validation](features/UC017-F003-PDB-Management-Webhook-Validation.feature)
- ✅ [F004 - PDB Management - Edge Cases and Error Handling](features/UC017-F004-PDB-Management-Edge-Cases.feature)

### Use Cases Without BDD Features Yet

The following use cases in the [use case library](../usecase-library/README.md) do not have BDD feature files yet and are open for contributions:

- [UC001 - Install Canvas](../usecase-library/UC001-Install-Canvas.md)
- [UC004 - Configure Published Events](../usecase-library/UC004-Configure-Published-Events.md)
- [UC006 - Configure Observability](../usecase-library/UC006-Configure-Observability.md)
- [UC008 - Configure Subscribed Events](../usecase-library/UC008-Configure-Subscribed-Events.md)
- [UC009 - Internal Authentication](../usecase-library/UC009-Internal-Authentication.md)
- [UC011 - View Technical Observability](../usecase-library/UC011-View-Technical-Observability.md)
- [UC014 - Secrets Management JWT-based](../usecase-library/UC014-Secrets-Management-JWT-based.md)

## Executing the BDD tests

Follow the instructions in [executing tests](Executing-tests.md) to run the BDD tests.

In CI, each pull request runs only the BDD features its changes affect, as mapped in [test-selection.yaml](test-selection.yaml). A comment on the pull request shows the selection. [Executing tests](Executing-tests.md) explains the selection and how to run the full suite.

## Test charts

The features install the Helm charts in [testData](testData) as the ODA Components they test. Each one is a component from [reference-example-components](https://github.com/tmforum-oda/reference-example-components), using its published `tmforumodacanvas` images, with only the changes its scenarios need. [testData/README.md](testData/README.md) lists every chart and the features that use it, and explains how to add one.

When you run the tests, the test results are reported in the console and in a HTML report. The console output is shown below:

![CTK Console Output](images/CTK-console-output.png)

And the cucumber report will look like this:

![CTK Cucumber report](images/CTK-cucumber-report.png)

## Test Implementation

The BDD tests in this kit are designed with a layered architecture that separates test logic from implementation-specific details, ensuring the tests remain portable and maintainable across different Canvas implementations.

### Step Definitions

The heart of the test execution lies in the step definition files, located in the `features/step-definition/` directory. These files contain JavaScript functions that map the natural language steps in the Gherkin feature files to executable code. Each step definition:

- **Parses Gherkin syntax**: Converts "Given", "When", and "Then" statements into actionable test code
- **Maintains test state**: Manages context and data flow between test steps
- **Calls utility functions**: Delegates implementation-specific operations to utility modules
- **Performs assertions**: Validates expected outcomes against actual results

The step definitions act as a translation layer between the business-readable feature descriptions and the technical test implementation, ensuring that the test logic remains clear and focused on the Canvas behavior being verified.

### Implementation Agnostic Design

The test framework is deliberately designed to be implementation agnostic, meaning the same test suite can validate different Canvas implementations (e.g., different Kubernetes distributions, cloud providers, or deployment configurations). This is achieved through:

- **Abstracted interactions**: Step definitions use high-level function calls rather than direct API calls
- **Configurable endpoints**: Test targets are defined through configuration rather than hard-coded values
- **Standardized interfaces**: All Canvas implementations must expose the same ODA-compliant interfaces

### Utilities Layer

The implementation-specific code resides in utility files within the `utilities/` directory. These utilities handle:

- **Environment setup**: Configuring test environments and prerequisites
- **API interactions**: Making HTTP requests to Canvas endpoints and Kubernetes APIs
- **Resource management**: Creating, updating, and cleaning up test resources
- **Data parsing**: Processing responses and extracting relevant information
- **Configuration handling**: Managing environment-specific settings and credentials

By isolating implementation details in the utilities layer, the test framework can be easily adapted to different Canvas deployments by simply updating the utility functions while keeping the core test logic unchanged.

### Test Execution Flow

1. **Feature parsing**: Cucumber reads the `.feature` files and identifies scenarios to execute
2. **Step matching**: Each Gherkin step is matched to its corresponding step definition function
3. **Utility delegation**: Step definitions call appropriate utility functions for implementation-specific operations
4. **Result validation**: Assertions verify that the Canvas behavior matches the expected outcomes
5. **Reporting**: Results are aggregated and presented in both console output and HTML reports

This architecture ensures that the test kit can serve as a comprehensive compliance validation tool for any ODA Canvas implementation while maintaining readability and maintainability of the test suite.


