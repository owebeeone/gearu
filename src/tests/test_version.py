from __future__ import annotations

import pytest

from gearu.errors import GearuError
from gearu.version import ReleaseVersion, select_bumped_version


@pytest.mark.parametrize("value", ["1.2.3", "v1.2.3"])
def test_release_version_accepts_plain_or_tagged_version(value: str) -> None:
    version = ReleaseVersion.parse(value, tag_prefix="v")

    assert version.text == "1.2.3"
    assert version.tag == "v1.2.3"
    assert version.python_text == "1.2.3"


def test_release_version_normalizes_release_candidate_for_python() -> None:
    version = ReleaseVersion.parse("v1.2.3-rc.4", tag_prefix="v")

    assert version.text == "1.2.3-rc.4"
    assert version.python_text == "1.2.3rc4"


@pytest.mark.parametrize(
    "value",
    ["", "1.2", "01.2.3", "1.02.3", "1.2.03", "1.2.3-rc.0", "release-1.2.3"],
)
def test_release_version_rejects_ambiguous_versions(value: str) -> None:
    with pytest.raises(GearuError):
        ReleaseVersion.parse(value, tag_prefix="v")


def test_bump_uses_configured_version_when_it_is_newest() -> None:
    selection = select_bumped_version(
        bump="minor",
        tag_prefix="v",
        tags=("v1.1.0",),
        configured_versions=("1.2.3",),
    )

    assert selection.version.text == "1.3.0"
    assert selection.base_version == "1.2.3"


def test_bump_uses_highest_local_or_remote_release_tag() -> None:
    selection = select_bumped_version(
        bump="patch",
        tag_prefix="v",
        tags=("not-a-release", "9.0.0", "v1.9.0", "v2.0.0"),
        configured_versions=("1.2.3",),
    )

    assert selection.version.tag == "v2.0.1"
    assert selection.base_version == "2.0.0"


def test_bump_starts_from_zero_without_versions_or_tags() -> None:
    selection = select_bumped_version(
        bump="minor",
        tag_prefix="v",
        tags=(),
        configured_versions=(),
    )

    assert selection.version.tag == "v0.1.0"
    assert selection.base_version == "0.0.0"


def test_bump_accepts_python_normalized_release_candidate_version() -> None:
    selection = select_bumped_version(
        bump="final",
        tag_prefix="v",
        tags=(),
        configured_versions=("1.2.3rc4",),
    )

    assert selection.version.tag == "v1.2.3"


def test_bump_rejects_disagreeing_configured_versions() -> None:
    with pytest.raises(GearuError, match="configured versions disagree"):
        select_bumped_version(
            bump="patch",
            tag_prefix="v",
            tags=(),
            configured_versions=("1.2.3", "2.0.0"),
        )


def test_bump_rejects_unknown_level_for_programmatic_callers() -> None:
    with pytest.raises(GearuError, match="bump must be major, minor, patch, or final"):
        select_bumped_version(
            bump="banana",  # type: ignore[arg-type]
            tag_prefix="v",
            tags=(),
            configured_versions=("1.2.3",),
        )


@pytest.mark.parametrize(
    "value", ["1.2.3-alpha.2", "v1.2.3-alpha.2", "1.2.3a2", "v1.2.3a2"]
)
def test_alpha_defaults_to_semver_spelling(value: str) -> None:
    version = ReleaseVersion.parse(value, tag_prefix="v")

    assert version.text == "1.2.3-alpha.2"
    assert version.tag == "v1.2.3-alpha.2"
    assert version.semver_text == "1.2.3-alpha.2"
    assert version.python_text == "1.2.3a2"
    assert version.is_prerelease is True


def test_release_candidate_accepts_python_spelling() -> None:
    version = ReleaseVersion.parse("1.2.3rc4", tag_prefix="v")

    assert version.tag == "v1.2.3-rc.4"
    assert version.python_text == "1.2.3rc4"


def test_pep440_style_uses_compact_tags() -> None:
    alpha = ReleaseVersion.parse("1.2.3-alpha.1", tag_prefix="v", style="pep440")
    rc = ReleaseVersion.parse("v1.2.3rc2", tag_prefix="v", style="pep440")

    assert alpha.tag == "v1.2.3a1"
    assert alpha.semver_text == "1.2.3-alpha.1"
    assert rc.tag == "v1.2.3rc2"
    assert rc.semver_text == "1.2.3-rc.2"


def test_final_release_is_not_prerelease() -> None:
    version = ReleaseVersion.parse("1.2.3", tag_prefix="v")

    assert version.is_prerelease is False
    assert version.semver_text == "1.2.3"


@pytest.mark.parametrize(
    "value", ["1.2.3-alpha.0", "1.2.3a0", "1.2.3-alpha", "1.2.3-beta.1", "1.2.3a01"]
)
def test_rejects_invalid_prereleases(value: str) -> None:
    with pytest.raises(GearuError):
        ReleaseVersion.parse(value, tag_prefix="v")


def test_prerelease_ordering() -> None:
    def parse(value: str) -> ReleaseVersion:
        return ReleaseVersion.parse(value, tag_prefix="v")

    ordered = [
        "1.2.2",
        "1.2.3a1",
        "1.2.3a2",
        "1.2.3a10",
        "1.2.3rc1",
        "1.2.3",
        "1.3.0a1",
    ]
    keys = [parse(value).sort_key for value in ordered]
    assert keys == sorted(keys)
    assert parse("1.2.3a1").sort_key == parse("1.2.3-alpha.1").sort_key


def bump(
    level: str | None = None,
    pre: str | None = None,
    *,
    tags: tuple[str, ...] = (),
    configured: tuple[str, ...] = (),
    style: str = "semver",
):
    return select_bumped_version(
        bump=level,  # type: ignore[arg-type]
        pre=pre,  # type: ignore[arg-type]
        tag_prefix="v",
        tags=tags,
        configured_versions=configured,
        style=style,  # type: ignore[arg-type]
    )


def test_bump_level_with_pre_starts_alpha_line() -> None:
    selection = bump("minor", "alpha", tags=("v1.2.3",))

    assert selection.version.tag == "v1.3.0-alpha.1"
    assert selection.base_version == "1.2.3"


def test_bump_level_with_pre_uses_configured_style() -> None:
    selection = bump("patch", "alpha", tags=("v1.2.3",), style="pep440")

    assert selection.version.tag == "v1.2.4a1"


def test_pre_alone_increments_same_kind() -> None:
    selection = bump(pre="alpha", tags=("v1.2.3", "v1.3.0-alpha.1", "v1.3.0a2"))

    assert selection.version.tag == "v1.3.0-alpha.3"
    assert selection.base_version == "1.3.0-alpha.2"


def test_pre_alone_advances_alpha_to_release_candidate() -> None:
    selection = bump(pre="rc", tags=("v1.3.0-alpha.4",))

    assert selection.version.tag == "v1.3.0-rc.1"


def test_pre_alone_refuses_to_go_back_from_rc_to_alpha() -> None:
    with pytest.raises(GearuError, match="cannot go back"):
        bump(pre="alpha", tags=("v1.3.0-rc.1",))


def test_pre_alone_requires_prerelease_base() -> None:
    with pytest.raises(GearuError, match="not a pre-release"):
        bump(pre="alpha", tags=("v1.3.0",))


def test_final_releases_highest_prerelease() -> None:
    selection = bump("final", tags=("v1.2.3", "v1.3.0-rc.2"))

    assert selection.version.tag == "v1.3.0"
    assert selection.base_version == "1.3.0-rc.2"


def test_final_requires_prerelease_base() -> None:
    with pytest.raises(GearuError, match="not a pre-release"):
        bump("final", tags=("v1.3.0",))


def test_final_rejects_pre() -> None:
    with pytest.raises(GearuError, match="final"):
        bump("final", "alpha", tags=("v1.3.0-rc.2",))


def test_level_bump_refuses_to_skip_pending_prerelease() -> None:
    with pytest.raises(GearuError, match="--bump final"):
        bump("patch", tags=("v1.2.3", "v1.3.0-alpha.1"))


def test_bump_requires_level_or_pre() -> None:
    with pytest.raises(GearuError):
        bump()


def test_bump_accepts_mixed_spelling_configured_versions() -> None:
    selection = bump(pre="alpha", configured=("1.3.0a1", "1.3.0-alpha.1"))

    assert selection.version.text == "1.3.0-alpha.2"


def test_bump_rejects_unknown_pre_kind() -> None:
    with pytest.raises(GearuError, match="pre-release"):
        bump("minor", "beta", tags=("v1.2.3",))
