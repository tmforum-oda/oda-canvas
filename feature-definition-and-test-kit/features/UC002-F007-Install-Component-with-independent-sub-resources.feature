# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.
#
# A component can package its sub-resources (ExposedAPIs, DependentAPIs, IdentityConfig) as separate
# resources in its Helm chart, instead of declaring them in the Component spec. Each one carries the
# oda.tmforum.org/componentName label of its Component. The Canvas configures them in the same way,
# adopts them as children of the Component, as it does the sub-resources it creates from the Component
# spec, and works out the deployment status of the Component from their status. See ADR-0022:
# https://github.com/tmforum-oda/oda-ca-docs/blob/main/Decision-Log/0022-modular-independent-operators.md

@UC002         # tagged as use case 2
@UC002-F007    # tagged as feature 7 within use case 2
Feature: UC002-F007 Install a component with its sub-resources packaged as separate resources

    Scenario: The component is complete when its separately packaged sub-resources are ready
        # Earlier features leave the 'poc' release installed. This feature runs two product catalogs, and
        # the CI cluster doesn't have enough CPU for all of them at the same time
        Given the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        # The downstream product catalog that the component's DependentAPI connects to: a component
        # never connects to its own ExposedAPIs
        And I install the 'productcatalog-v1' package as release 'd-cat'
        And the 'd-cat-productcatalogmanagement' component has a deployment status of 'Complete'
        And the release 'ind' is not installed
        When I install the 'productcatalog-independent-subresources-v1' package as release 'ind'
        Then the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'

    Scenario Outline: Configure each separately packaged ExposedAPI
        Given the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        Then I should see the '<ExposedAPIName>' ExposedAPI resource on the 'ind-productcatalogmanagement' component with an implementation ready status on the Service Mesh or Gateway
        And I should see the '<ExposedAPIName>' ExposedAPI resource on the 'ind-productcatalogmanagement' component with a url on the Service Mesh or Gateway

    Examples:
    | ExposedAPIName           | Segment            |
    | productcatalogmanagement | coreFunction       |
    | metrics                  | managementFunction |
    | userrolesandpermissions  | securityFunction   |

    Scenario: Configure the separately packaged DependentAPI
        Given the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        Then I should see the 'downstreamproductcatalog' DependentAPI resource on the 'ind-productcatalogmanagement' component with a ready status
        And the 'downstreamproductcatalog' DependentAPI resource on the 'ind-productcatalogmanagement' component should be connected to another component

    Scenario: Configure the separately packaged IdentityConfig in the identity platform
        Given the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        Then I should see the 'ind-productcatalogmanagement' client in the Identity Platform

    Scenario: The component adopts its separately packaged sub-resources
        Given the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        Then the sub-resources of the 'ind-productcatalogmanagement' component should be owned by the component

    Scenario: The component status holds only its overall deployment status
        Given the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        Then the 'ind-productcatalogmanagement' component status should not repeat the status of its sub-resources

    Scenario: Upgrading the component adds a separately packaged ExposedAPI
        Given a baseline 'productcatalog-independent-subresources-v1' package installed as release 'ind'
        When I upgrade the 'productcatalog-independent-subresources-enhanced-v1' package as release 'ind'
        Then I should see the 'promotionmanagement' ExposedAPI resource on the 'ind-productcatalogmanagement' component with an implementation ready status on the Service Mesh or Gateway
        And the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        And the sub-resources of the 'ind-productcatalogmanagement' component should be owned by the component

    Scenario: Upgrading the component removes a separately packaged ExposedAPI
        Given a baseline 'productcatalog-independent-subresources-enhanced-v1' package installed as release 'ind'
        When I upgrade the 'productcatalog-independent-subresources-v1' package as release 'ind'
        Then I should not see the 'promotionmanagement' ExposedAPI resource on the 'ind-productcatalogmanagement' component
        And the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'

    Scenario: Uninstalling the component removes its separately packaged sub-resources
        Given the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        When I uninstall the release 'ind'
        Then I should not see the 'productcatalogmanagement' ExposedAPI resource on the 'ind-productcatalogmanagement' component
        And I should not see the 'metrics' ExposedAPI resource on the 'ind-productcatalogmanagement' component
        And I should not see the 'userrolesandpermissions' ExposedAPI resource on the 'ind-productcatalogmanagement' component
        And I should not see the 'downstreamproductcatalog' DependentAPI resource on the 'ind-productcatalogmanagement' component
        And the client 'ind-productcatalogmanagement' should be removed from the Identity Platform
        And I should not see the 'ind-productcatalogmanagement' component after 'ind' release uninstall

    Scenario: Deleting the component keeps it until its sub-resources are deleted
        Given the release 'ind' is not installed
        And I install the 'productcatalog-independent-subresources-v1' package as release 'ind'
        And the 'ind-productcatalogmanagement' component has a deployment status of 'Complete'
        When I delete the 'ind-productcatalogmanagement' component
        Then the 'ind-productcatalogmanagement' component should have a deployment status of 'Deleting' until its sub-resources are deleted
        And the client 'ind-productcatalogmanagement' should be removed from the Identity Platform
        And the release 'ind' is uninstalled
        And the release 'd-cat' is uninstalled
