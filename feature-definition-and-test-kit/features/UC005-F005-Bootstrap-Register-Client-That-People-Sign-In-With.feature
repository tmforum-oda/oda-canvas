# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC005         # tagged as use case 5
@UC005-F005    # tagged as use feature 5 within use case 5
Feature: UC005-F005 Bootstrap: Register a client that people sign in with

    Scenario: A client is registered for the redirect address that was asked for
        Given an IdentityConfig 'signin-test' that asks for sign-in with the redirect address 'https://signin-test.example.com/callback'
        Then the client 'signin-test' in the Identity Platform should only accept the redirect address 'https://signin-test.example.com/callback'
        And the 'signin-test' component should have identity settings with the following keys:
            | key                    |
            | sign_in_issuer         |
            | authorization_endpoint |
            | end_session_endpoint   |
            | token_endpoint         |

    Scenario: The client and its settings are removed with the IdentityConfig
        Given an IdentityConfig 'signin-test' that asks for sign-in with the redirect address 'https://signin-test.example.com/callback'
        And the client 'signin-test' in the Identity Platform should only accept the redirect address 'https://signin-test.example.com/callback'
        When I delete the IdentityConfig 'signin-test'
        Then the client 'signin-test' should be removed from the Identity Platform
        And the 'signin-test' component should have no identity settings
