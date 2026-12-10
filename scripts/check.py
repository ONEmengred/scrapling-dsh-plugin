"""Static release checks for package metadata and allowlisted inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))


def package_files() -> list[Path]:
    result = []
    for entry in PACKAGE.get("files", []):
        if entry == "locale/*.json":
            result.extend(sorted((ROOT / "locale").glob("*.json")))
        elif "*" in entry:
            raise SystemExit(f"Unsupported manifest glob: {entry}")
        else:
            result.append(ROOT / entry)
    return result


def verify_archive(archive: Path) -> None:
    files = package_files()
    expected = {"package/" + path.relative_to(ROOT).as_posix(): path for path in files}
    with tarfile.open(archive, "r:gz") as packed:
        members = packed.getmembers()
        if len(members) != len(expected) or {item.name for item in members} != set(expected):
            raise SystemExit("Archive paths do not exactly match the manifest allowlist")
        for item in members:
            if not item.isfile():
                raise SystemExit(f"Archive entry is not a regular file: {item.name}")
            stream = packed.extractfile(item)
            if stream is None or stream.read() != expected[item.name].read_bytes():
                raise SystemExit(f"Archive bytes differ from source: {item.name}")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum = archive.with_name("SHA256SUMS").read_text(encoding="utf-8").strip()
    if checksum != f"{digest}  {archive.name}":
        raise SystemExit("SHA256SUMS does not match the archive")
    print(f"Archive verified: {len(expected)} files match source; SHA-256 {digest}.")


def main() -> int:
    version = PACKAGE.get("version", "")
    core = version.split("+", 1)[0].split("-", 1)[0]
    parts = core.split(".")
    if len(parts) != 3 or any(not part.isdigit() or (len(part) > 1 and part.startswith("0")) for part in parts):
        raise SystemExit("package.json version core is not valid SemVer")
    if not PACKAGE.get("name") or not PACKAGE.get("dsh", {}).get("bundle", {}).get("patch"):
        raise SystemExit("package metadata or DSH patch declaration is missing")
    files = package_files()
    if len(files) != len(set(files)):
        raise SystemExit("package.json files list resolves duplicate paths")
    for path in files:
        if not path.is_file() or not path.resolve().is_relative_to(ROOT.resolve()):
            raise SystemExit(f"Manifest file is missing or outside package root: {path}")
        rel = path.relative_to(ROOT).as_posix().lower()
        if rel == "agents.md" or rel.startswith((".git/", ".dsh/", "node_modules/", ".venv/", "venv/", "dist/")):
            raise SystemExit(f"Forbidden package entry: {rel}")
        if rel.endswith((".pem", ".key")) or rel in {"credentials.json", "secrets.json"} or ".env" in path.name.lower():
            raise SystemExit(f"Potential secret file in package manifest: {rel}")
        if path.suffix.lower() in {".md", ".json", ".js", ".mjs", ".py", ".yml", ".txt"}:
            text = path.read_text(encoding="utf-8").casefold().replace(chr(92), "/")
            if re.search(r"\b[a-z]:/[^/\s\"']+/", text) or ("/" + "users/") in text:
                raise SystemExit(f"Workspace-specific absolute path in packaged text: {rel}")
    required = {"package.json", "index.js", "worker.py", "platform_extract.py", "product_extract.py", "cordis.patch.yml", "icon.svg", "README.md", "CHANGELOG.md", "docs/platform-verification.md", "docs/releasing.md", "scripts/check.py", "scripts/release.mjs"}
    listed = {path.relative_to(ROOT).as_posix() for path in files}
    missing = sorted(required - listed)
    if missing:
        raise SystemExit("Required release files not listed in package.json: " + ", ".join(missing))
    print(f"Release checks passed: {len(files)} allowlisted files for {PACKAGE['name']} {version}.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Verify archive bytes against source and SHA256SUMS")
    args = parser.parse_args()
    main()
    if args.archive:
        verify_archive(args.archive.resolve())
