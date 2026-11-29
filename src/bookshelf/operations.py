import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from .registry import project_root, load_metadata, save_metadata
from .snapshot import version_path, unpack_version, verify_version, _zip_directory
from .config import load_config
from .registry import now_iso

def find_project(source: Path) -> tuple[Path, dict]:
    root = project_root(source.resolve())
    if not (root / "metadata.json").exists():
        raise ValueError("This directory has no Bookshelf history. Create a backup first with 'bs bk'.")
    return root, load_metadata(root)

def find_version(metadata: dict, number: int) -> dict:
    for version in metadata["versions"]:
        if int(version["number"]) == number:
            return version
    raise ValueError(f"Version #{number} does not exist.")

def compress_version(root: Path, metadata: dict, version: dict) -> None:
    if version["format"] == "zip":
        return
    ok, errors = verify_version(root, version)
    if not ok:
        raise RuntimeError("Cannot compress an invalid snapshot: " + "; ".join(errors[:3]))
    source = version_path(root, version)
    target = source.with_suffix(".zip")
    temp = target.with_name(".tmp-compress.zip")
    cfg = load_config()
    _zip_directory(source, temp, cfg["compression_method"], cfg["compression_level"])
    with zipfile.ZipFile(temp, "r") as zf:
        bad = zf.testzip()
        if bad:
            temp.unlink(missing_ok=True)
            raise RuntimeError(f"Compressed archive validation failed: {bad}")
    temp.replace(target)
    shutil.rmtree(source)
    version["format"] = "zip"
    version["compression"] = cfg["compression_method"]
    version["compression_level"] = cfg["compression_level"]
    version["stored_size"] = target.stat().st_size
    version["compressed_at"] = now_iso()
    save_metadata(root, metadata)

def restore_version(root: Path, metadata: dict, version: dict, mode: str, output: Path | None = None) -> Path:
    ok, errors = verify_version(root, version)
    if not ok:
        raise RuntimeError("Snapshot verification failed: " + "; ".join(errors[:5]))
    source = Path(metadata["source"]).resolve()
    destination = (output or source).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging_parent = destination.parent
    with tempfile.TemporaryDirectory(prefix=".bookshelf-restore-", dir=staging_parent) as tmp:
        stage = Path(tmp) / "restored"
        unpack_version(root, version, stage)
        if mode == "copy":
            destination.mkdir(parents=True, exist_ok=True)
            for item in stage.iterdir():
                target = destination / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, target)
            return destination
        if mode != "replace":
            raise ValueError("Restore mode must be 'copy' or 'replace'.")
        if destination.exists():
            safety = destination.with_name(destination.name + ".bookshelf-before-restore")
            counter = 1
            while safety.exists():
                safety = destination.with_name(destination.name + f".bookshelf-before-restore-{counter}")
                counter += 1
            destination.rename(safety)
        stage.rename(destination)
        return destination

def export_version(root: Path, version: dict, output: Path, as_zip: bool = False) -> Path:
    ok, errors = verify_version(root, version)
    if not ok:
        raise RuntimeError("Snapshot verification failed: " + "; ".join(errors[:5]))
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bookshelf-export-") as tmp:
        stage = Path(tmp) / "content"
        unpack_version(root, version, stage)
        if as_zip:
            target = output if output.suffix.lower() == ".zip" else output.with_suffix(".zip")
            temp_zip = target.with_name(target.name + ".tmp")
            _zip_directory(stage, temp_zip, "deflate", 6)
            temp_zip.replace(target)
            return target
        if output.exists():
            raise FileExistsError(f"Export destination already exists: {output}")
        shutil.copytree(stage, output)
        return output

def delete_version(root: Path, metadata: dict, version: dict) -> None:
    path = version_path(root, version)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
    metadata["versions"] = [v for v in metadata["versions"] if v["number"] != version["number"]]
    save_metadata(root, metadata)
