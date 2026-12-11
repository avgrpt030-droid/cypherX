import tempfile
from pathlib import Path
from unittest.mock import patch
import pytest
from app import agent

def diff(path):
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+new\n"

def test_target_monorepo_and_standalone():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sub = root / "target-app"
        sub.mkdir()
        for name in ("app.py", "test_app.py"):
            (sub / name).write_text("pass\n")
        assert agent.target_files(root) == (sub / "app.py", sub / "test_app.py")
        assert agent.read_target_source(root) == ("pass\n", "pass\n")
        for name in ("app.py", "test_app.py"):
            (root / name).write_text("pass\n")
        assert agent.target_files(root) == (root / "app.py", root / "test_app.py")

def test_patch_only_selected_file():
    target = "target-app/app.py"
    agent.validate_patch_paths(diff(target), target)
    with pytest.raises(RuntimeError):
        agent.validate_patch_paths(diff("app.py"), target)
    with pytest.raises(RuntimeError):
        agent.validate_patch_paths(diff(target) + diff("target-app/test_app.py"), target)
    with pytest.raises(RuntimeError):
        agent.validate_patch_paths(diff(target).replace("+++ b/" + target, "+++ /dev/null"), target)
    with pytest.raises(RuntimeError):
        agent.validate_patch_paths(diff(target).replace("--- a/", "new mode 100755\n--- a/"), target)

def test_symlink_is_not_a_target():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sub = root / "target-app"
        sub.mkdir()
        (sub / "test_app.py").write_text("pass\n")
        (sub / "app.py").symlink_to(sub / "test_app.py")
        with pytest.raises(RuntimeError):
            agent.target_files(root)

def test_runner_missing_fails_closed():
    with patch.object(agent, "_run") as run:
        run.return_value.returncode = 1
        with pytest.raises(RuntimeError):
            agent.verify_isolated_runner()
        run.assert_called_once()
