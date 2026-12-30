import ast
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("layer", "allowed"),
    [
        ("domain", {"domain"}),
        ("application", {"application", "domain"}),
        ("api", {"api", "application", "domain"}),
    ],
)
def test_dependencies_point_inward(layer, allowed):
    for path in Path("app", layer).glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                assert node.module and not node.level
                modules = [node.module]
            elif isinstance(node, ast.Import):
                modules = [item.name for item in node.names]
            else:
                continue
            for module in modules:
                root = module.split(".")[0]
                if root == "app":
                    assert module.split(".")[1] in allowed, path
                elif layer != "api":
                    assert root in sys.stdlib_module_names, path
                else:
                    assert root in sys.stdlib_module_names | {"fastapi", "pydantic"}, (
                        path
                    )


def test_database_boundaries():
    for path in Path("app").rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                assert getattr(node.func, "attr", None) not in {"commit", "rollback"}, (
                    path
                )
                if getattr(node.func, "attr", None) in {"execute", "scalar", "scalars"}:
                    assert path.name == "repositories.py"
