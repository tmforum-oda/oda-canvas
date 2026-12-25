"""Optional MCP tool arguments must accept an explicit null.

These tests only validate arguments. They don't call the Resource Inventory API or Helm.
"""

import pytest
from pydantic import ValidationError

from resource_inventory_mcp_server import mcp

SAMPLE_VALUES = {"string": "example", "integer": 1, "object": {}}


def nullable_default_arguments():
    """Yield each tool argument whose advertised default is null."""
    for tool in mcp._tool_manager.list_tools():
        for name, spec in tool.parameters["properties"].items():
            if "default" in spec and spec["default"] is None:
                yield pytest.param(tool, name, id=f"{tool.name}.{name}")


@pytest.mark.parametrize("tool, argument", nullable_default_arguments())
def test_optional_argument_accepts_null(tool, argument):
    schema = tool.parameters
    arguments = {
        name: SAMPLE_VALUES[schema["properties"][name]["type"]]
        for name in schema.get("required", [])
    }
    arguments[argument] = None

    try:
        tool.fn_metadata.arg_model.model_validate(arguments)
    except ValidationError as error:
        pytest.fail(f"{tool.name} rejects {argument}=null: {error}")
