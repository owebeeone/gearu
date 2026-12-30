"""Tag an already prepared commit without another working copy."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from gearu.cli import build_parser
from gearu.errors import GearuError
from gearu.models import (
    CommandSpec,
    FileChange,
    GearuConfig,
    ProjectConfig,
    ReleaseConfig,
    ReleasePlan,
)
from gearu.release import ReleaseManager, ReleaseOptions


@pytest.fixture
def manager():
    check = CommandSpec(("check",))
    config = GearuConfig(ProjectConfig("example"), ReleaseConfig(checks=(check,)))
    manager = ReleaseManager(Path.cwd(), config)
    manager.plan = Mock(
        return_value=ReleasePlan(
            "example", "1.0.0", "v1.0.0", "main", "abc", (), (), (check,)
        )
    )
    manager.git = Mock()
    manager._candidate = Mock(side_effect=AssertionError("unexpected worktree"))
    manager._verify_existing_release = Mock()
    manager._run_commands = Mock()
    return manager


def test_current_commit_runs_both_checks(manager):
    assert build_parser().parse_args(["release", "1.0.0", "--tag-current"]).tag_current
    outcome = manager.release("1.0.0", ReleaseOptions(tag_current=True))
    assert not outcome.created_commit
    manager._run_commands.assert_called_once()
    manager._verify_existing_release.assert_called_once()
    manager.git.fast_forward_branch.assert_called_once_with(
        "main", "abc", expected_head="abc"
    )
    manager.git.ensure_tag.assert_called_once_with("v1.0.0", "abc")


@pytest.mark.parametrize("reason", ["changes", "source", "checks", "dirty", "moved"])
def test_unsafe_current_commit_never_publishes(manager, reason):
    if reason == "changes":
        change = FileChange(Path("manifest"), "0.9.0", "1.0.0", "version")
        manager.plan.return_value = replace(
            manager.plan.return_value, changes=(change,)
        )
    elif reason == "source":
        manager.config = replace(
            manager.config, project=ProjectConfig("example", source_branch="dev")
        )
    elif reason == "checks":
        manager._run_commands.side_effect = GearuError("check failed")
    elif reason == "dirty":
        manager.git.require_clean.side_effect = GearuError("dirty")
    else:
        manager.git.fast_forward_branch.side_effect = GearuError("moved")
    with pytest.raises(GearuError):
        manager.release("1.0.0", ReleaseOptions(tag_current=True, push=True))
    if reason == "source":
        manager.plan.assert_not_called()
    manager.git.ensure_tag.assert_not_called()
    manager.git.push_release.assert_not_called()
