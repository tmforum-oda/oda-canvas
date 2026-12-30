"""Tests for the Helm tools, with the Helm command mocked. They don't need Helm or a cluster."""

import json

import pytest

import helm_api
import resource_inventory_mcp_server as server

RELEASE = {
    "name": "catalog",
    "namespace": "components",
    "revision": "1",
    "updated": "2026-12-28 10:00:00",
    "status": "deployed",
    "chart": "productcatalog-1.0.0",
    "app_version": "1.0.0",
}
REPOSITORY = ["example", "https://example.com/charts"]


class FakeHelm:
    """Stands in for the helm process: records each command and returns a canned result."""

    def __init__(self):
        self.commands = []
        self.releases = [RELEASE]
        self.repositories = []
        self.failure = None  # Leading words of the command that should fail, as a tuple
        self.error = "helm said no"
        self.output = None  # Replaces the output of successful commands

    async def run(self, _binary, *command, **_kwargs):
        # Like the real function, this rejects None in the command
        assert all(isinstance(part, str) for part in command), command
        self.commands.append(list(command))
        return FakeProcess(*self.respond(command))

    def respond(self, command):
        if self.failure and command[: len(self.failure)] == self.failure:
            return 1, "", self.error
        if self.output is not None:
            return 0, self.output, ""
        if command[0] == "list":
            return 0, json.dumps(self.releases), ""
        if command[0] == "status":
            return 0, json.dumps({"name": command[1]}), ""
        if command[:2] == ("repo", "list"):
            return 0, json.dumps(self.repositories), ""
        return 0, "", ""


class FakeProcess:
    def __init__(self, returncode, stdout, stderr):
        self.returncode = returncode
        self.output = stdout.encode(), stderr.encode()

    async def communicate(self):
        return self.output


@pytest.fixture
def helm(monkeypatch):
    fake = FakeHelm()
    monkeypatch.setattr(helm_api.asyncio, "create_subprocess_exec", fake.run)
    monkeypatch.setattr(helm_api, "HELM_COMMAND_DELAY", 0)
    return fake


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{}, {"namespace": None}])
async def test_list_uses_the_default_namespace(helm, arguments):
    result = await server.list_component_releases(**arguments)

    assert helm.commands == [["list", "-o", "json", "-n", "components"]]
    assert result["count"] == 1
    assert result["namespace"] == "components"


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{}, {"namespace": None, "repository": None}])
async def test_upgrade_uses_the_default_namespace_and_repository(helm, arguments):
    result = await server.upgrade_component("catalog", "productcatalog", **arguments)

    assert helm.commands[-1] == [
        "upgrade", "catalog", "oda-components/productcatalog", "-n", "components",
    ]
    assert result["status"] == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "chart_name, repository, expected",
    [
        ("productcatalog", "other", "other/productcatalog"),
        ("other/productcatalog", None, "other/productcatalog"),
        ("oci://example.com/productcatalog", None, "oci://example.com/productcatalog"),
    ],
)
async def test_upgrade_keeps_an_explicit_repository(helm, chart_name, repository, expected):
    await server.upgrade_component("catalog", chart_name, repository=repository)

    assert helm.commands[-1][2] == expected


def test_upgrade_requires_a_chart_name():
    tool = server.mcp._tool_manager.get_tool("upgrade_component")

    assert tool.parameters["required"] == ["release_name", "chart_name"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, arguments, failure",
    [
        (server.install_component, ["new", "productcatalog"], ("install",)),
        (server.upgrade_component, ["catalog", "productcatalog"], ("upgrade",)),
        (server.uninstall_component, ["catalog"], ("uninstall",)),
        (server.get_component_release_status, ["catalog"], ("status",)),
        (server.helm_manage_repositories, ["add", *REPOSITORY], ("repo", "add")),
        (server.helm_manage_repositories, ["update"], ("repo", "update")),
        (server.helm_manage_repositories, ["remove", "example"], ("repo", "remove")),
    ],
)
async def test_helm_failure_is_returned_as_an_error(helm, tool, arguments, failure):
    helm.failure = failure

    result = await tool(*arguments)

    assert list(result) == ["error"]
    assert "helm said no" in result["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, arguments, failure",
    [
        (server.list_component_releases, [], ("list",)),
        (server.search_component_repositories, ["productcatalog"], ("search",)),
        (server.helm_manage_repositories, ["list"], ("repo", "list")),
        (server.helm_manage_repositories, ["add", *REPOSITORY], ("repo", "list")),
        # These check the installed releases first
        (server.install_component, ["new", "productcatalog"], ("list",)),
        (server.upgrade_component, ["catalog", "productcatalog"], ("list",)),
        (server.uninstall_component, ["catalog"], ("list",)),
    ],
)
async def test_failed_lookup_is_returned_as_an_error(helm, tool, arguments, failure):
    helm.failure = failure

    result = await tool(*arguments)

    assert list(result) == ["error"]
    assert "helm said no" in result["error"]
    # Nothing is changed when the check before it fails
    assert [tuple(command[: len(failure)]) for command in helm.commands] == [failure]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, arguments",
    [
        (server.list_component_releases, []),
        (server.search_component_repositories, ["productcatalog"]),
        (server.helm_manage_repositories, ["list"]),
    ],
)
async def test_unreadable_output_is_returned_as_an_error(helm, tool, arguments):
    helm.output = "not json"

    result = await tool(*arguments)

    assert list(result) == ["error"]


@pytest.mark.asyncio
async def test_no_configured_repositories_is_an_empty_list(helm):
    helm.failure = ("repo", "list")
    helm.error = "Error: no repositories to show"

    listed = await server.helm_manage_repositories("list")
    added = await server.helm_manage_repositories("add", *REPOSITORY)

    assert listed == {"action": "list", "repositories": [], "count": 0}
    assert helm.commands[-1] == ["repo", "add", *REPOSITORY]
    assert added["status"] == "success"


@pytest.mark.asyncio
async def test_empty_results_are_not_errors(helm):
    helm.output = "[]"

    releases = await server.list_component_releases()
    charts = await server.search_component_repositories("missing")

    assert (releases["count"], charts["count"]) == (0, 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, arguments, message",
    [
        (server.install_component, ["catalog", "productcatalog"], "already exists"),
        (server.upgrade_component, ["missing", "productcatalog"], "not found"),
        (server.uninstall_component, ["missing"], "not found"),
    ],
)
async def test_wrong_release_is_returned_as_an_error(helm, tool, arguments, message):
    result = await tool(*arguments)

    assert list(result) == ["error"]
    assert message in result["error"]
    assert [command[0] for command in helm.commands] == ["list"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments, expected",
    [
        (["add", *REPOSITORY], ["repo", "add", *REPOSITORY]),
        (["update"], ["repo", "update"]),
        (["remove", "example"], ["repo", "remove", "example"]),
    ],
)
async def test_manage_repositories(helm, arguments, expected):
    result = await server.helm_manage_repositories(*arguments)

    assert helm.commands[-1] == expected
    assert result["status"] == "success"


def test_default_repository_is_added(helm):
    server.add_default_repository()

    assert helm.commands[-1] == [
        "repo", "add", helm_api.DEFAULT_HELM_REPO_NAME, helm_api.DEFAULT_HELM_REPO_URL,
    ]


def test_startup_survives_a_repository_failure(helm, caplog):
    helm.failure = ("repo", "add")

    server.add_default_repository()

    assert "Could not add the oda-components Helm repository" in caplog.text


def test_main_adds_the_default_repository(monkeypatch):
    started = []

    class FakeThread:
        def __init__(self, target, daemon):
            self.target, self.daemon = target, daemon

        def start(self):
            started.append((self.target, self.daemon))

    monkeypatch.setattr(server.sys, "argv", ["server"])
    monkeypatch.setattr(server.threading, "Thread", FakeThread)
    monkeypatch.setattr(server.mcp, "run", lambda: started.append("run"))

    server.main()

    assert started == [(server.add_default_repository, True), "run"]
