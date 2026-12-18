# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

# Components find their dependencies only through the canvas info service (TMF638 Service
# Inventory), so a resolved DependentAPI becomes ready once it is registered there. These
# scenarios stop the canvas info service, or disable it in the Dependency Management operator.
# An After hook (APIManagementSteps.js) puts the Canvas back after each scenario.
#
# They use the same components as UC007-F002: the product order component (release poc) depends
# on the downstream product catalog (release r-cat) and product inventory (release inv).

@UC007         # tagged as use case 7
@UC007-F004    # tagged as use feature 4 within use case 7
Feature: UC007-F004 Dependent APIs: Canvas info service availability

    Scenario: A resolved DependentAPI waits for the canvas info service and becomes ready when it returns
        # Install the downstream components (an upgrade if UC007-F002 left them installed)
        Given I install the 'productcatalog-depapitest-v1' package as release 'r-cat'
        And the 'r-cat-productcatalogmanagement' component has a deployment status of 'Complete'
        And I install the 'productinventory-v1' package as release 'inv'
        And the 'inv-productinventory' component has a deployment status of 'Complete'
        And the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        And the canvas info service is stopped
        When I install the 'productordercaptureandvalidation-v1' package as release 'poc'
        # The operator writes the url it found and the cause of the failure, and keeps the DependentAPI not ready
        Then the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component has a url and a service inventory sync of 'failed'
        And the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component is not ready
        And the 'poc-productordercaptureandvalidation' component has a deployment status of 'In-Progress-DepApi'
        # The operator retries the registration once the canvas info service is back
        When the canvas info service is started
        Then the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component has a url and a service inventory sync of 'ok'
        And I should see the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component with a ready status
        And the Service Inventory has an entry for the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component
        And the 'poc-productordercaptureandvalidation' component has a deployment status of 'Complete'

    Scenario: Deleting a component does not wait for the canvas info service
        Given the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component has a url and a service inventory sync of 'ok'
        And the canvas info service is stopped
        When the release 'poc' is uninstalled
        Then I should not see the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component
        And I should not see the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component

    Scenario: A resolved DependentAPI is ready straight away when the canvas info service is disabled
        # Uninstall poc in case the previous scenario stopped before it did
        Given the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        And the Dependency Management operator has the canvas info service disabled
        When I install the 'productordercaptureandvalidation-v1' package as release 'poc'
        Then the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component has a url and a service inventory sync of 'disabled'
        And I should see the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component with a ready status
        And the 'poc-productordercaptureandvalidation' component has a deployment status of 'Complete'
        When the release 'poc' is uninstalled
        Then I should not see the 'downstreamproductcatalog' DependentAPI resource on the 'poc-productordercaptureandvalidation' component
        And the Dependency Management operator uses the canvas info service again
        And the 'poc' release has finished uninstalling
