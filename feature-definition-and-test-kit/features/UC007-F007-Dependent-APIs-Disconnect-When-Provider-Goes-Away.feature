# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC007         # tagged as use case 7
@UC007-F007    # tagged as use feature 7 within use case 7
Feature: UC007-F007 Dependent APIs: Disconnect a Dependent API when the component that provides the API goes away

    Scenario: A Dependent API is connected to another component
        # Only a product inventory component provides the API of the downstreamproductinventory DependentAPI
        Given the release 'inv' is not installed
        And the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        And I install the 'productinventory-v1' package as release 'inv'
        When I install the 'productordercaptureandvalidation-v1' package as release 'poc'
        Then I should see the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component with a ready status
        And the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component should be connected to another component
        And the service inventory should have an entry for the 'downstreamproductinventory' DependentAPI on the 'poc-productordercaptureandvalidation' component

    Scenario: The Dependent API disconnects when the Exposed API is no longer ready
        When the implementation of the 'productinventorymanagement' ExposedAPI on the 'inv-productinventory' component is stopped
        Then the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component should be disconnected
        And the service inventory should not have an entry for the 'downstreamproductinventory' DependentAPI on the 'poc-productordercaptureandvalidation' component
        And the 'poc-productordercaptureandvalidation' component has a deployment status of 'In-Progress-DepApi'

    Scenario: The Dependent API connects again when the Exposed API is ready again
        When the implementation of the 'productinventorymanagement' ExposedAPI on the 'inv-productinventory' component is started
        Then I should see the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component with a ready status
        And the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component should be connected to another component
        And the service inventory should have an entry for the 'downstreamproductinventory' DependentAPI on the 'poc-productordercaptureandvalidation' component

    Scenario: The Dependent API disconnects when the component that provides the API is uninstalled
        When the release 'inv' is uninstalled
        Then the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component should be disconnected
        And the service inventory should not have an entry for the 'downstreamproductinventory' DependentAPI on the 'poc-productordercaptureandvalidation' component
        And the release 'poc' is uninstalled
