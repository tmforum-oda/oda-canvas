# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC007         # tagged as use case 7
@UC007-F003    # tagged as use feature 3 within use case 7
Feature: UC007-F003 Dependent APIs: Optional Dependent APIs

    # A dependent API with required: false is optional. Only required dependent APIs (the default)
    # hold a Component at In-Progress-DepApi. The Component reports the optional dependent APIs that
    # are not yet resolved in status['summary/status'].optionalDependentAPIsPending.
    #
    # The test charts install only the Component resource, with no ExposedAPIs and no workload: only the
    # gating rule is under test, and a component without pods fits on the single-node CI cluster whatever
    # other features have left there. Each scenario removes the opt and req releases first, in case an
    # earlier run left them behind, and uninstalls its own release at the end.

    Scenario: A Component with an unresolvable optional dependent API reaches Complete
        Given the release 'opt' is not installed
        And the 'opt' release has finished uninstalling
        And the release 'req' is not installed
        And the 'req' release has finished uninstalling
        When I install the 'productordercaptureandvalidation-optional-dependent-API-v1' package as release 'opt'
        Then I should see the 'optionalresourcecatalog' DependentAPI resource on the 'opt-productordercaptureandvalidation' component
        And the 'opt-productordercaptureandvalidation' component has a deployment status of 'Complete'
        And the 'opt-productordercaptureandvalidation' component reports '1' pending optional DependentAPIs
        And the release 'opt' is uninstalled
        And the 'opt' release has finished uninstalling

    Scenario: A Component with an unresolvable required dependent API stays at In-Progress-DepApi
        Given the release 'opt' is not installed
        And the 'opt' release has finished uninstalling
        And the release 'req' is not installed
        And the 'req' release has finished uninstalling
        When I install the 'productordercaptureandvalidation-unresolved-dependent-API-v1' package as release 'req'
        Then I should see the 'unresolvedresourcecatalog' DependentAPI resource on the 'req-productordercaptureandvalidation' component
        And the 'req-productordercaptureandvalidation' component has a deployment status of 'In-Progress-DepApi'
        And the 'req-productordercaptureandvalidation' component keeps a deployment status of 'In-Progress-DepApi' for '60' seconds
        And the 'req-productordercaptureandvalidation' component reports '0' pending optional DependentAPIs
        And the release 'req' is uninstalled
        And the 'req' release has finished uninstalling
