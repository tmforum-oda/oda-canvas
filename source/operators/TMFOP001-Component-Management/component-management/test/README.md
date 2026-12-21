# Component operator unit tests

[`componentOperatorTest_STATUS.py`](componentOperatorTest_STATUS.py) tests the handlers and helper functions in
[`componentOperator.py`](../componentOperator.py), and
[`componentOperatorTest_SUMMARY.py`](componentOperatorTest_SUMMARY.py) tests optional dependent APIs
(`required: false`). The tests replace the Kubernetes API with mocks, so they need no
cluster or kubeconfig, change nothing outside the test process, and finish in a few seconds.

## Run the tests

From the root of the repository, install the operator's dependencies and pytest. Use a virtual environment if you
want to keep them apart from your other Python packages.

```bash
pip install -r source/operators/requirements.txt pytest
```

Then run the tests from this folder:

```bash
cd source/operators/TMFOP001-Component-Management/component-management/test
pytest componentOperatorTest_STATUS.py componentOperatorTest_SUMMARY.py
```

Name the files, as above. Their names don't match pytest's default `test_*.py` pattern, so `pytest` on its own finds
no tests.

Some useful variations:

```bash
# Only the tests with "deleting" in their name
pytest componentOperatorTest_STATUS.py -k deleting

# List the tests without running them
pytest componentOperatorTest_STATUS.py --collect-only -q

# Show which lines of the operator no test runs (needs: pip install coverage)
coverage run --include="*componentOperator.py" -m pytest componentOperatorTest_STATUS.py
coverage report -m
```

No CI workflow runs these tests yet, so run them yourself before you push a change to the operator.

## What they test

The sections of the test file follow this order:

| Section | What it checks |
|---|---|
| Stage transitions | The `deployment_status` for each combination of child resources, from `In-Progress-CompCon` to `Complete`, and back when a child stops being ready |
| Which children count | Children are matched by label or owner, and children of other Components are ignored |
| Status patch, `updateDeploymentStatus` | The Component is patched only when its status changes, and old copies of child status are removed |
| Spec changes | Resources removed from the Component spec are deleted, and an unchanged spec deletes nothing |
| Secrets management | The SecretsManagement resource is created and deleted with its entry in the Component spec |
| Reinstalling a component | Children left over from an earlier Component with the same name are waited for, not reused. DependentAPI updates are here too |
| Sub-resources packaged separately | Components whose ExposedAPIs, IdentityConfig and so on are separate files in the Helm chart |
| Adopting sub-resources | Separately packaged sub-resources get the Component as an owner, once |
| Deleting a Component | The status is `Deleting`, and the Component stays until all its children are gone |

### What they don't test

- Adopting standard Kubernetes resources, such as Deployments and Services (`adopt_kubernetesResource`)
- Building the ExposedAPI and IdentityConfig resources from the Component spec
- Published and subscribed event notifications

The [BDD features](../../../../../feature-definition-and-test-kit/features) test the operator together with the rest of
the Canvas, on a real cluster.

## Add a test

Put the test in the section it belongs to, and build its input with the helpers at the top of the file:

- `make_component()` returns a Component with one core API, one metrics API and one dependent API.
- `all_ready_children()` returns the child resources of that Component, all ready.
- `child()` and `identity_config()` return a single child resource, ready or not.

For example, this test makes one API not ready, and checks the status that the operator calculates:

```python
def test_metrics_api_not_ready_holds_compcon():
    children = all_ready_children()
    children["ExposedAPI"] = [child(CORE_API), child(METRICS_API, ready=False)]
    result, api = run_update(make_component(), children)
    assert result == "In-Progress-CompCon"
```

`run_update()` calls the operator with a mocked Kubernetes API and returns that mock as `api`, so a test can also check
which calls the operator made. The handlers are `async`: call them with `asyncio.run(...)`, as the existing tests do.
