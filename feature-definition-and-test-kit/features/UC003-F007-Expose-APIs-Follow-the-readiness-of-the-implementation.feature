# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC003         # tagged as use case 3
@UC003-F007    # tagged as feature 7 within use case 3
Feature: UC003-F007 Expose APIs: An Exposed API is only ready while its implementation is running

    Scenario: The Exposed API is ready when its implementation is running
        Given the release 'inv' is not installed
        When I install the 'productinventory-v1' package as release 'inv'
        Then the 'productinventorymanagement' ExposedAPI resource on the 'inv-productinventory' component should be 'ready'
        And the 'inv-productinventory' component has a deployment status of 'Complete'

    Scenario: The Exposed API isn't ready any more when all pods of its implementation are gone
        When the implementation of the 'productinventorymanagement' ExposedAPI on the 'inv-productinventory' component is stopped
        Then the 'productinventorymanagement' ExposedAPI resource on the 'inv-productinventory' component should be 'not ready'
        And the 'metrics' ExposedAPI resource on the 'inv-productinventory' component should be 'ready'
        And the 'inv-productinventory' component has a deployment status of 'In-Progress-CompCon'

    Scenario: The Exposed API is ready again when its implementation is running again
        When the implementation of the 'productinventorymanagement' ExposedAPI on the 'inv-productinventory' component is started
        Then the 'productinventorymanagement' ExposedAPI resource on the 'inv-productinventory' component should be 'ready'
        And the 'inv-productinventory' component has a deployment status of 'Complete'
        And the release 'inv' is uninstalled
