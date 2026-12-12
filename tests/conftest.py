"""Use inherited-ACL local test directories on Windows sandbox runners."""
from pathlib import Path
import os
import shutil
import uuid
import pytest


@pytest.fixture(scope="session")
def tmp_path_factory():
    root = Path(os.environ.get("LAB_TEST_ROOT", Path(__file__).resolve().parents[1] / "workspace" / "test-runs")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    created = []

    class Factory:
        def mktemp(self, name, numbered=True):
            safe = "".join(c for c in name if c.isalnum() or c in "-_")[:60]
            path = root / (safe + "-" + uuid.uuid4().hex)
            path.mkdir()
            created.append(path)
            return path

    yield Factory()
    for path in created:
        if path.resolve().parent == root and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name)
