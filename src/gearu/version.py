"""Explicit release-version parsing and bump selection."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Literal

from .errors import GearuError

BumpLevel = Literal["major", "minor", "patch", "final"]
PrereleaseKind = Literal["alpha", "rc"]
PrereleaseStyle = Literal["semver", "pep440"]

PRERELEASE_KINDS: tuple[PrereleaseKind, ...] = ("alpha", "rc")
PRERELEASE_STYLES: tuple[PrereleaseStyle, ...] = ("semver", "pep440")
BUMP_LEVELS: tuple[BumpLevel, ...] = ("major", "minor", "patch", "final")

_NUMBER = r"(?:0|[1-9][0-9]*)"
_PRE_NUMBER = r"[1-9][0-9]*"
# Accept both the SemVer spelling (1.2.3-alpha.1, 1.2.3-rc.1) and the
# PEP 440 spelling (1.2.3a1, 1.2.3rc1); they name the same release.
_VERSION = re.compile(
    rf"(?P<major>{_NUMBER})\.(?P<minor>{_NUMBER})\.(?P<patch>{_NUMBER})"
    rf"(?:-(?P<semver_kind>alpha|rc)\.(?P<semver_number>{_PRE_NUMBER})"
    rf"|(?P<pep_kind>a|rc)(?P<pep_number>{_PRE_NUMBER}))?"
)
_PEP440_KIND = {"alpha": "a", "rc": "rc"}
_KIND_FROM_PEP440 = {"a": "alpha", "rc": "rc"}


@dataclass(frozen=True)
class Prerelease:
    kind: PrereleaseKind
    number: int


@dataclass(frozen=True)
class ReleaseVersion:
    """A release version, its pre-release state, and its configured Git tag."""

    major: int
    minor: int
    patch: int
    prerelease: Prerelease | None = None
    tag_prefix: str = "v"
    style: PrereleaseStyle = "semver"

    @classmethod
    def parse(
        cls,
        value: str,
        *,
        tag_prefix: str,
        style: PrereleaseStyle = "semver",
    ) -> ReleaseVersion:
        text = (
            value[len(tag_prefix) :]
            if tag_prefix and value.startswith(tag_prefix)
            else value
        )
        match = _VERSION.fullmatch(text)
        if match is None:
            raise GearuError(
                "version must look like X.Y.Z, X.Y.Z-alpha.N, or X.Y.Z-rc.N "
                "without leading zeroes"
            )
        prerelease: Prerelease | None = None
        if match["semver_kind"] is not None:
            prerelease = Prerelease(match["semver_kind"], int(match["semver_number"]))
        elif match["pep_kind"] is not None:
            prerelease = Prerelease(
                _KIND_FROM_PEP440[match["pep_kind"]],  # type: ignore[arg-type]
                int(match["pep_number"]),
            )
        return cls(
            int(match["major"]),
            int(match["minor"]),
            int(match["patch"]),
            prerelease,
            tag_prefix=tag_prefix,
            style=style,
        )

    @property
    def core(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"

    @property
    def is_prerelease(self) -> bool:
        return self.prerelease is not None

    @property
    def semver_text(self) -> str:
        if self.prerelease is None:
            return self.core
        return f"{self.core}-{self.prerelease.kind}.{self.prerelease.number}"

    @property
    def python_text(self) -> str:
        if self.prerelease is None:
            return self.core
        return (
            f"{self.core}{_PEP440_KIND[self.prerelease.kind]}{self.prerelease.number}"
        )

    @property
    def text(self) -> str:
        """The version as spelled in the configured release tag."""
        return self.python_text if self.style == "pep440" else self.semver_text

    @property
    def tag(self) -> str:
        return f"{self.tag_prefix}{self.text}"

    @property
    def sort_key(self) -> tuple[int, int, int, int, int, int]:
        if self.prerelease is None:
            return (self.major, self.minor, self.patch, 1, 0, 0)
        return (
            self.major,
            self.minor,
            self.patch,
            0,
            PRERELEASE_KINDS.index(self.prerelease.kind),
            self.prerelease.number,
        )

    def with_parts(
        self,
        major: int,
        minor: int,
        patch: int,
        prerelease: Prerelease | None,
    ) -> ReleaseVersion:
        return ReleaseVersion(
            major,
            minor,
            patch,
            prerelease,
            tag_prefix=self.tag_prefix,
            style=self.style,
        )


@dataclass(frozen=True)
class BumpSelection:
    version: ReleaseVersion
    base_version: str


def _configured(
    value: str, *, tag_prefix: str, style: PrereleaseStyle
) -> ReleaseVersion:
    try:
        version = ReleaseVersion.parse(value, tag_prefix="", style=style)
    except GearuError as error:
        raise GearuError(
            f"cannot bump from invalid configured version {value!r}"
        ) from error
    return replace(version, tag_prefix=tag_prefix)


def select_bumped_version(
    *,
    bump: BumpLevel | None,
    pre: PrereleaseKind | None = None,
    tag_prefix: str,
    tags: tuple[str, ...],
    configured_versions: tuple[str, ...],
    style: PrereleaseStyle = "semver",
) -> BumpSelection:
    if bump is not None and bump not in BUMP_LEVELS:
        raise GearuError("bump must be major, minor, patch, or final")
    if pre is not None and pre not in PRERELEASE_KINDS:
        raise GearuError("pre-release kind must be alpha or rc")
    if bump is None and pre is None:
        raise GearuError("provide a bump level, a pre-release kind, or both")
    if bump == "final" and pre is not None:
        raise GearuError("--bump final releases the current pre-release; omit --pre")

    configured = [
        _configured(value, tag_prefix=tag_prefix, style=style)
        for value in configured_versions
    ]
    if len({version.sort_key for version in configured}) > 1:
        versions = ", ".join(sorted(configured_versions))
        raise GearuError(f"configured versions disagree; cannot bump: {versions}")

    candidates = list(configured)
    for tag in tags:
        if tag_prefix and not tag.startswith(tag_prefix):
            continue
        try:
            candidates.append(
                ReleaseVersion.parse(tag, tag_prefix=tag_prefix, style=style)
            )
        except GearuError:
            continue

    base = max(
        candidates,
        key=lambda version: version.sort_key,
        default=ReleaseVersion(0, 0, 0, tag_prefix=tag_prefix, style=style),
    )
    base_text = base.text

    if bump in ("major", "minor", "patch"):
        if pre is None and base.is_prerelease:
            raise GearuError(
                f"highest version {base_text} is a pre-release; use --bump final "
                "to release it or --pre KIND to continue the pre-release line"
            )
        if bump == "major":
            parts = (base.major + 1, 0, 0)
        elif bump == "minor":
            parts = (base.major, base.minor + 1, 0)
        else:
            parts = (base.major, base.minor, base.patch + 1)
        prerelease = Prerelease(pre, 1) if pre is not None else None
        target = base.with_parts(*parts, prerelease)
    elif bump == "final":
        if base.prerelease is None:
            raise GearuError(
                f"highest version {base_text} is not a pre-release; "
                "--bump final has nothing to release"
            )
        target = base.with_parts(base.major, base.minor, base.patch, None)
    else:
        assert pre is not None
        current = base.prerelease
        if current is None:
            raise GearuError(
                f"highest version {base_text} is not a pre-release; "
                "combine --pre with --bump major, minor, or patch"
            )
        current_rank = PRERELEASE_KINDS.index(current.kind)
        requested_rank = PRERELEASE_KINDS.index(pre)
        if requested_rank < current_rank:
            raise GearuError(
                f"cannot go back from {current.kind} to {pre} for {base.core}"
            )
        number = current.number + 1 if requested_rank == current_rank else 1
        target = base.with_parts(
            base.major, base.minor, base.patch, Prerelease(pre, number)
        )

    return BumpSelection(version=target, base_version=base_text)
