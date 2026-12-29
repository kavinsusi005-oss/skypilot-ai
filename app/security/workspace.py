"""Workspace isolation guard preventing unauthorized filesystem access."""

from __future__ import annotations

from pathlib import Path


class WorkspaceViolationError(PermissionError):
    """Raised when an agent attempts to access a path outside allowed workspaces."""


class WorkspaceGuard:
    """Validates all filesystem paths against an explicit allowlist of workspace roots."""

    def __init__(self, allowed_roots: list[str | Path]) -> None:
        self._roots: list[Path] = []
        self.set_allowed_roots(allowed_roots)

    @property
    def allowed_roots(self) -> list[Path]:
        return list(self._roots)

    def set_allowed_roots(self, roots: list[str | Path]) -> None:
        resolved: list[Path] = []
        for root in roots:
            if not str(root).strip():
                continue
            p = Path(root).expanduser().resolve()
            resolved.append(p)
        if not resolved:
            raise ValueError("At least one allowed workspace directory is required.")
        self._roots = resolved

    def primary_root(self) -> Path:
        root = self._roots[0]
        root.mkdir(parents=True, exist_ok=True)
        return root

    def is_allowed(self, target: str | Path) -> bool:
        try:
            self.resolve_safe(target)
            return True
        except WorkspaceViolationError:
            return False

    def resolve_safe(self, target: str | Path, *, base: Path | None = None) -> Path:
        raw = Path(target).expanduser()
        if not raw.is_absolute():
            anchor = (base or self.primary_root()).resolve()
            candidate = (anchor / raw).resolve()
        else:
            candidate = raw.resolve()

        for root in self._roots:
            try:
                candidate.relative_to(root)
                return candidate
            except ValueError:
                continue

        roots_str = ", ".join(str(r) for r in self._roots)
        raise WorkspaceViolationError(
            f"Access denied: '{candidate}' is outside approved workspaces ({roots_str})."
        )
