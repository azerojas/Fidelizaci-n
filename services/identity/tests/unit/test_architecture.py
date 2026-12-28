import ast
from pathlib import Path

import identity

ROOT = Path(identity.__file__).parent
FORBIDDEN = {"fastapi", "sqlalchemy", "httpx", "google", "service_kit", "pydantic", "starlette"}


def imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {item.name for item in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_domain_and_application_do_not_depend_on_infrastructure() -> None:
    files = [*(ROOT / "domain").rglob("*.py"), *(ROOT / "application").rglob("*.py")]
    assert len(files) > 10
    for path in files:
        for name in imports(path):
            assert name.split(".")[0] not in FORBIDDEN, f"{path}: {name}"
            assert not name.startswith("identity.adapters"), f"{path}: {name}"


def test_domain_does_not_depend_on_application() -> None:
    for path in (ROOT / "domain").rglob("*.py"):
        assert not any(name.startswith("identity.application") for name in imports(path))
