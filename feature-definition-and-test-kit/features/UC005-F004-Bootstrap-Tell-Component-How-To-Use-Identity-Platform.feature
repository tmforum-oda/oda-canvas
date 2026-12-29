# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC005         # tagged as use case 5
@UC005-F004    # tagged as use feature 4 within use case 5
Feature: UC005-F004 Bootstrap: Tell the Component how to use the Identity Platform

    Scenario: The Component gets the settings for its client
        Given a baseline 'productcatalog-static-roles-v1' package installed as release 'static'
        When the 'static-productcatalogmanagement' component has a deployment status of 'Complete'
        Then the 'static-productcatalogmanagement' component should have identity settings with the following keys:
            | key         |
            | issuer      |
            | client_id   |
            | audience    |
            | roles_claim |

    Scenario: The settings are removed with the Component
        Given a baseline 'productcatalog-static-roles-v1' package installed as release 'static'
        And the 'static-productcatalogmanagement' component has a deployment status of 'Complete'
        When I uninstall the release 'static'
        Then the 'static-productcatalogmanagement' component should have no identity settings
