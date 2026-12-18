# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC007         # tagged as use case 7
@UC007-F005    # tagged as use feature 5 within use case 7
Feature: UC007-F005 Dependent APIs: Connect a Dependent API when another component starts to provide the API

    Scenario: Install the component that provides the API after the component that depends on it
        # Only a product inventory component provides the API of the downstreamproductinventory DependentAPI
        Given the release 'inv' is not installed
        And the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        And I install the 'productordercaptureandvalidation-v1' package as release 'poc'
        And I should see the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component
        And the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component should not be ready
        # The DependentAPI connects when the ExposedAPI of the new component becomes ready
        When I install the 'productinventory-v1' package as release 'inv'
        Then I should see the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component with a ready status
        And the 'downstreamproductinventory' DependentAPI resource on the 'poc-productordercaptureandvalidation' component should be connected to another component
        And the release 'poc' is uninstalled
        And the release 'inv' is uninstalled
