from __future__ import annotations

import hashlib
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = PROJECT_ROOT / "docs" / "PROJECT_MANIFEST.sha256"
_EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "dist", "htmlcov", "coverage",
}
_EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def is_packaged_file(path: Path) -> bool:
    relative = path.relative_to(PROJECT_ROOT)
    parts = {part.casefold() for part in relative.parts}
    name = path.name.casefold()
    if parts.intersection(_EXCLUDED_DIRS) or path.suffix.casefold() in _EXCLUDED_SUFFIXES:
        return False
    if name in {".env", ".coverage"} or (name.startswith(".env.") and name not in {".env.example"}):
        return False
    if relative.parts[:2] == ("backend", "data"):
        # Keep the bundled demo CSV, but omit runtime DBs, model files, indexes and tracking events.
        if len(relative.parts) > 2 and relative.parts[2].casefold() in {"models", "vector_store", "ml_tracking"}:
            return name == ".gitkeep"
        if name != "demo_financials.csv" and name != ".gitkeep":
            return False
    if relative.parts[:2] == ("backend", "uploads") and name != ".gitkeep":
        return False
    return True


def main() -> int:
    if not MANIFEST.is_file():
        print(f"Manifest not found: {MANIFEST}")
        return 2

    checked = 0
    failures: list[str] = []
    declared: set[str] = set()
    for line_number, line in enumerate(MANIFEST.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            expected, relative = line.split("  ", 1)
        except ValueError:
            failures.append(f"line {line_number}: malformed manifest entry")
            continue
        rel_path = Path(relative)
        if rel_path.is_absolute() or ".." in rel_path.parts or relative in declared:
            failures.append(f"line {line_number}: unsafe or duplicate path")
            continue
        declared.add(relative)
        candidate = (PROJECT_ROOT / rel_path).resolve()
        if PROJECT_ROOT.resolve() not in candidate.parents:
            failures.append(f"line {line_number}: path escapes project root")
            continue
        if not candidate.is_file():
            failures.append(f"missing: {relative}")
            continue
        actual = sha256_file(candidate)
        checked += 1
        if actual.lower() != expected.lower():
            failures.append(f"checksum mismatch: {relative}")

    actual_paths = {
        path.relative_to(PROJECT_ROOT).as_posix()
        for path in PROJECT_ROOT.rglob("*")
        if path.is_file() and path != MANIFEST and is_packaged_file(path)
    }
    for relative in sorted(actual_paths - declared):
        failures.append(f"unlisted project file: {relative}")
    for relative in sorted(declared - actual_paths):
        failures.append(f"manifest file is not part of the package: {relative}")

    if failures:
        print("PACKAGE VERIFICATION FAILED")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print(f"PACKAGE VERIFICATION PASSED: {checked} files matched SHA-256 checksums; no unlisted project files found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
