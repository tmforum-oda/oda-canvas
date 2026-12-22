# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC007         # tagged as use case 7
@UC007-F006    # tagged as use feature 6 within use case 7
Feature: UC007-F006 Dependent APIs: Update a Dependent API when the component changes it

    Scenario: A component is complete when the Dependent APIs of all its segments are ready
        # Other features leave a product catalog installed as 'ctk', which could provide the updated API
        Given the release 'ctk' is not installed
        And the release 'dep' is not installed
        And I install the 'productcatalog-v1' package as release 'd-cat'
        When I install the 'dependent-apis-v1' package as release 'dep'
        Then the 'dep-dependentapitest' component has a deployment status of 'Complete'

    Scenario Outline: Connect the Dependent API of each segment
        Then I should see the '<DependentAPIName>' DependentAPI resource on the 'dep-dependentapitest' component with a ready status
        And the '<DependentAPIName>' DependentAPI resource on the 'dep-dependentapitest' component should be connected to another component

    Examples:
    | DependentAPIName         | Segment            |
    | downstreamproductcatalog | coreFunction       |
    | managementroles          | managementFunction |
    | securityroles            | securityFunction   |

    Scenario: A changed specification disconnects the Dependent API from its old provider
        Given the 'dep-dependentapitest' component has a deployment status of 'Complete'
        When I upgrade the 'dependent-apis-updated-v1' package as release 'dep'
        Then I should see the 'downstreamproductcatalog' DependentAPI resource on the 'dep-dependentapitest' component with specification 'https://raw.githubusercontent.com/tmforum-apis/TMF620_ProductCatalog/master/TMF620-ProductCatalog-v4.0.1.swagger.json'
        And the 'dep-dependentapitest' component has a deployment status of 'In-Progress-DepApi'
        And the 'downstreamproductcatalog' DependentAPI resource on the 'dep-dependentapitest' component should not be ready

    Scenario: The Dependent API connects when a component provides the changed specification
        When I upgrade the 'productcatalog-updated-v1' package as release 'd-cat'
        Then I should see the 'downstreamproductcatalog' DependentAPI resource on the 'dep-dependentapitest' component with a ready status
        And the 'downstreamproductcatalog' DependentAPI resource on the 'dep-dependentapitest' component should be connected to another component
        And the 'dep-dependentapitest' component has a deployment status of 'Complete'
        And the release 'dep' is uninstalled
        And the release 'd-cat' is uninstalled
