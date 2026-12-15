# The 'business stakeholders' for the canvas Behaviour Driven Design are the Engineering teams
# from the Vendor of a component, from a Systems Integrator who may be integrating and deploying
# a component, or a Service Provider's Operations team who may be supporting a component.

@UC007         # tagged as use case 7
@UC007-F003    # tagged as use feature 3 within use case 7
Feature: UC007-F003 Dependent APIs: Optional Dependent APIs

    # A dependent API with required: false is optional. Only required dependent APIs (the default)
    # hold a Component at In-Progress-DepApi. The Component reports the optional dependent APIs that
    # are not yet resolved in status['summary/status'].optionalDependentAPIsPending.

    Scenario: A Component with an unresolvable optional dependent API reaches Complete
        # Free the single CI node first: UC007-F002 leaves r-cat, inv and poc installed, and an earlier
        # F003 scenario may have left opt or req behind. Each is a full component, and the node runs out
        # of CPU with four of them. No later feature uses r-cat, inv or poc: UC013-F001 resolves its
        # catalog dependency through ctk.
        Given the release 'r-cat' is not installed
        And the 'r-cat' release has finished uninstalling
        And the release 'inv' is not installed
        And the 'inv' release has finished uninstalling
        And the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        And the release 'opt' is not installed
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
        # Free the single CI node first: UC007-F002 leaves r-cat, inv and poc installed, and an earlier
        # F003 scenario may have left opt or req behind. Each is a full component, and the node runs out
        # of CPU with four of them. No later feature uses r-cat, inv or poc: UC013-F001 resolves its
        # catalog dependency through ctk.
        Given the release 'r-cat' is not installed
        And the 'r-cat' release has finished uninstalling
        And the release 'inv' is not installed
        And the 'inv' release has finished uninstalling
        And the release 'poc' is not installed
        And the 'poc' release has finished uninstalling
        And the release 'opt' is not installed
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
