"""检查发布清单、包元数据与归档完整性。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from admissions_deps import WHEELS, verify

PACKAGE = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))


def package_files() -> list[Path]:
    entries = PACKAGE.get("files")
    if not isinstance(entries, list) or any(not isinstance(name, str) for name in entries):
        raise SystemExit("package.json 的 files 必须为文件名列表")
    required = {
        "package.json", "index.js", "worker.py", "platform_extract.py", "product_extract.py", "douyin_images.py",
        "requirements.txt", "requirements-ocr.txt", "cordis.patch.yml", "locale/zh.json", "locale/en.json", "icon.svg",
        "README.md", "CHANGELOG.md", "docs/platform-verification.md", "docs/releasing.md",
        "docs/release-notes-0.4.0.md", "docs/release-notes-0.4.1.md", "docs/release-notes-0.5.0.md", "docs/release-notes-0.5.1.md",
        "docs/release-notes-0.5.2.md", "docs/release-notes-0.5.3.md", "docs/release-notes-0.5.4.md",
        f"docs/release-notes-{PACKAGE['version']}.md", "test_worker.py", "test_platform_extract.py",
        "admissions.py", "admissions_national.py", "admissions_deps.py", "admissions_documents.py", "admissions_extract.py", "test_admissions.py",
        *("vendor/" + name for name in WHEELS),
        "test_product_extract.py", "test_douyin_images.py", "test_index.mjs", "scripts/check.py", "scripts/release.mjs",
    }
    if len(entries) != len(required) or set(entries) != required:
        raise SystemExit("清单含重复、缺失或未经审查的发布路径：" + ", ".join(sorted(required ^ set(entries))))
    return [ROOT / name for name in entries]


def verify_archive(archive: Path) -> None:
    files = package_files()
    expected = {"package/" + path.relative_to(ROOT).as_posix(): path for path in files}
    with tarfile.open(archive, "r:gz") as packed:
        members = packed.getmembers()
        if len(members) != len(expected) or {item.name for item in members} != set(expected):
            raise SystemExit("归档路径与 manifest 白名单不完全一致")
        for item in members:
            if not item.isfile():
                raise SystemExit(f"归档条目不是普通文件：{item.name}")
            stream = packed.extractfile(item)
            if stream is None or stream.read() != expected[item.name].read_bytes():
                raise SystemExit(f"归档字节与源文件不一致：{item.name}")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum = archive.with_name("SHA256SUMS").read_text(encoding="utf-8").strip()
    if checksum != f"{digest}  {archive.name}":
        raise SystemExit("SHA256SUMS 与归档校验值不一致")
    print(f"归档核验通过：{len(expected)} 个文件与源文件一致；SHA-256 {digest}。")


def main() -> int:
    version = PACKAGE.get("version", "")
    if not isinstance(version, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:[.](?:0|[1-9][0-9]*)){2}", version):
        raise SystemExit("正式发布需要有效的三段式 SemVer 版本号")
    if (PACKAGE.get("name") != "@local/scrapling-dsh" or PACKAGE.get("exports", {}).get(".") != "./index.js"
            or PACKAGE.get("dsh", {}).get("bundle", {}).get("patch") != "./cordis.patch.yml"
            or PACKAGE.get("repository", {}).get("url") != "https://github.com/ONEmengred/scrapling-dsh-plugin.git"):
        raise SystemExit("包名、Host 入口、DSH patch 或目标仓库声明不一致")
    files = package_files()
    for path in files:
        if not path.is_file() or path.resolve() != path or not path.resolve().is_relative_to(ROOT):
            raise SystemExit(f"manifest 文件缺失或位于包根目录之外：{path}")
        rel = path.relative_to(ROOT).as_posix().lower()
        if rel == "agents.md" or rel.startswith((".git/", ".dsh/", "node_modules/", ".venv/", "venv/", "dist/")):
            raise SystemExit(f"禁止打包的文件：{rel}")
        if rel.endswith((".pem", ".key")) or rel in {"credentials.json", "secrets.json"} or ".env" in path.name.lower():
            raise SystemExit(f"manifest 中疑似包含密钥文件：{rel}")
        if path.suffix.lower() in {".md", ".json", ".js", ".mjs", ".py", ".yml", ".txt", ".svg"}:
            text = path.read_text(encoding="utf-8").casefold().replace(chr(92), "/")
            if re.search(r"\b[a-z]:/+[^/\s\"']+/", text) or ("/" + "users/") in text:
                raise SystemExit(f"打包文本包含工作区专属绝对路径：{rel}")
    verify(ROOT / 'vendor')
    for language in ("zh", "en"):
        locale = json.loads((ROOT / "locale" / f"{language}.json").read_text(encoding="utf-8"))
        meta = locale.get("meta", {})
        if not all(isinstance(meta.get(key), str) and re.search(r"[一-鿿]", meta[key]) for key in ("title", "description")):
            raise SystemExit(f"{language} 缺少中文介绍")
    print(f"发布检查通过：{len(files)} 个白名单文件，包 {PACKAGE['name']} {version}。")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="核对归档与源文件的字节及 SHA256SUMS 校验值")
    args = parser.parse_args()
    main()
    if args.archive:
        verify_archive(args.archive.resolve())
