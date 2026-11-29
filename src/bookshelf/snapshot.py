import fnmatch
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from .config import load_config
from .registry import get_or_create_project, now_iso, save_metadata
from .paths import data_dir

DEFAULT_EXCLUDES = [".git/", ".venv/", "__pycache__/", "node_modules/", "*.pyc", ".bookshelf/"]

def _patterns(source: Path, defaults: bool) -> list[str]:
    patterns = DEFAULT_EXCLUDES.copy() if defaults else []
    ignore = source / ".bsignore"
    if ignore.exists():
        patterns.extend(
            line.strip() for line in ignore.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )
    return patterns

def _excluded(rel: str, is_dir: bool, patterns: list[str]) -> bool:
    candidate = rel.replace("\\", "/")
    for pattern in patterns:
        p = pattern.rstrip("/")
        if fnmatch.fnmatch(candidate, pattern) or fnmatch.fnmatch(candidate, p):
            return True
        if pattern.endswith("/") and (candidate == p or candidate.startswith(p + "/")):
            return True
        if "/" not in p and any(fnmatch.fnmatch(part, p) for part in candidate.split("/")):
            return True
    return False

def collect_files(source: Path, defaults: bool = True) -> list[Path]:
    patterns = _patterns(source, defaults)
    result = []
    for current, dirs, names in os.walk(source, followlinks=False):
        current_path = Path(current)
        kept = []
        for dirname in dirs:
            full = current_path / dirname
            rel = full.relative_to(source).as_posix()
            if full.is_symlink() or _excluded(rel, True, patterns):
                continue
            try:
                if full.resolve().is_relative_to(data_dir().resolve()):
                    continue
            except (OSError, ValueError):
                pass
            kept.append(dirname)
        dirs[:] = kept
        for name in names:
            full = current_path / name
            rel = full.relative_to(source).as_posix()
            if full.is_symlink() or not full.is_file() or _excluded(rel, False, patterns):
                continue
            try:
                if full.resolve().is_relative_to(data_dir().resolve()):
                    continue
            except (OSError, ValueError):
                pass
            result.append(full)
    return sorted(result)

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def build_manifest(base: Path, files: list[Path]) -> dict:
    entries = {}
    total = 0
    for file in files:
        rel = file.relative_to(base).as_posix()
        entries[rel] = {"sha256": sha256_file(file), "size": file.stat().st_size}
        total += file.stat().st_size
    canonical = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    return {
        "algorithm": "sha256",
        "files": entries,
        "manifest_sha256": hashlib.sha256(canonical).hexdigest(),
        "total_size": total
    }

def _zip_directory(source_dir: Path, archive: Path, method: str, level: int) -> None:
    compression = zipfile.ZIP_DEFLATED if method == "deflate" else zipfile.ZIP_STORED
    with zipfile.ZipFile(archive, "w", compression=compression, compresslevel=level if compression == zipfile.ZIP_DEFLATED else None) as zf:
        for path in sorted(source_dir.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(source_dir).as_posix())

def create_backup(source: Path, message: str = "") -> dict:
    source = source.resolve()
    if not source.is_dir():
        raise ValueError(f"Not a directory: {source}")
    config = load_config()
    root, metadata = get_or_create_project(source)
    number = int(metadata["latest_version"]) + 1
    versions_dir = root / "versions"
    versions_dir.mkdir(parents=True, exist_ok=True)
    use_zip = config["compression_mode"] == "automatic" or config["storage_format"] == "zip"
    suffix = ".zip" if use_zip else ""
    final = versions_dir / f"#{number}{suffix}"
    temp = versions_dir / f".tmp-{number}"
    if temp.exists():
        shutil.rmtree(temp)
    temp.mkdir()
    try:
        files = collect_files(source, config["exclude_defaults"])
        for file in files:
            rel = file.relative_to(source)
            target = temp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, target)
        manifest = build_manifest(temp, [temp / f.relative_to(source) for f in files])
        (temp / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        original_size = manifest["total_size"]
        if use_zip:
            archive_tmp = versions_dir / f".tmp-{number}.zip"
            _zip_directory(temp, archive_tmp, config["compression_method"], config["compression_level"])
            with zipfile.ZipFile(archive_tmp, "r") as zf:
                bad = zf.testzip()
                if bad:
                    raise RuntimeError(f"ZIP validation failed: {bad}")
            archive_tmp.replace(final)
            shutil.rmtree(temp)
            stored_size = final.stat().st_size
            fmt = "zip"
        else:
            temp.replace(final)
            stored_size = sum(p.stat().st_size for p in final.rglob("*") if p.is_file())
            fmt = "directory"
        version = {
            "number": number,
            "created_at": now_iso(),
            "message": message,
            "format": fmt,
            "compression": config["compression_method"] if use_zip else "none",
            "compression_level": config["compression_level"] if use_zip else None,
            "files": len(files),
            "original_size": original_size,
            "stored_size": stored_size,
            "manifest_sha256": manifest["manifest_sha256"]
        }
        metadata["latest_version"] = number
        metadata["versions"].append(version)
        save_metadata(root, metadata)
        return version
    except Exception:
        if temp.exists():
            shutil.rmtree(temp, ignore_errors=True)
        archive_tmp = versions_dir / f".tmp-{number}.zip"
        if archive_tmp.exists():
            archive_tmp.unlink()
        if final.exists():
            if final.is_dir():
                shutil.rmtree(final, ignore_errors=True)
            else:
                final.unlink(missing_ok=True)
        raise

def version_path(root: Path, version: dict) -> Path:
    base = root / "versions" / f"#{version['number']}"
    return base.with_suffix(".zip") if version["format"] == "zip" else base

def unpack_version(root: Path, version: dict, destination: Path) -> None:
    source = version_path(root, version)
    destination.mkdir(parents=True, exist_ok=False)
    if version["format"] == "directory":
        shutil.copytree(source, destination, dirs_exist_ok=True)
    elif version["format"] == "zip":
        with zipfile.ZipFile(source, "r") as zf:
            for info in zf.infolist():
                target = (destination / info.filename).resolve()
                if not target.is_relative_to(destination.resolve()):
                    raise ValueError("Unsafe path found in snapshot archive.")
            zf.extractall(destination)
    else:
        raise ValueError(f"Unsupported snapshot format: {version['format']}")

def read_manifest(root: Path, version: dict) -> dict:
    source = version_path(root, version)
    if version["format"] == "directory":
        return json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    with zipfile.ZipFile(source, "r") as zf:
        return json.loads(zf.read("manifest.json").decode("utf-8"))

def verify_version(root: Path, version: dict) -> tuple[bool, list[str]]:
    errors = []
    try:
        manifest = read_manifest(root, version)
        entries = manifest["files"]
        canonical = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
        if hashlib.sha256(canonical).hexdigest() != manifest["manifest_sha256"]:
            errors.append("Manifest SHA-256 does not match.")
        with tempfile.TemporaryDirectory(prefix="bookshelf-verify-") as tmp:
            extracted = Path(tmp) / "snapshot"
            unpack_version(root, version, extracted)
            actual_files = {
                path.relative_to(extracted).as_posix()
                for path in extracted.rglob("*")
                if path.is_file() and path.name != "manifest.json"
            }
            expected_files = set(entries)
            for rel in sorted(expected_files - actual_files):
                errors.append(f"Missing file: {rel}")
            for rel in sorted(actual_files - expected_files):
                errors.append(f"Unexpected file: {rel}")
            for rel, info in entries.items():
                path = extracted / rel
                if path.is_file() and (path.stat().st_size != info["size"] or sha256_file(path) != info["sha256"]):
                    errors.append(f"Integrity mismatch: {rel}")
    except Exception as exc:
        errors.append(str(exc))
    return not errors, errors
