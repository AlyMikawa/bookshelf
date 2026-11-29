import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from .paths import data_dir

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def project_id(source: Path) -> str:
    digest = hashlib.sha256(str(source.resolve()).encode("utf-8")).hexdigest()[:12]
    safe_name = "".join(c.lower() if c.isalnum() else "-" for c in source.name).strip("-") or "project"
    return f"{safe_name[:32]}-{digest}"

def project_root(source: Path) -> Path:
    return data_dir() / "projects" / project_id(source)

def load_metadata(root: Path) -> dict:
    path = root / "metadata.json"
    return json.loads(path.read_text(encoding="utf-8"))

def save_metadata(root: Path, metadata: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "metadata.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)

def get_or_create_project(source: Path) -> tuple[Path, dict]:
    source = source.resolve()
    root = project_root(source)
    path = root / "metadata.json"
    if path.exists():
        metadata = load_metadata(root)
        if Path(metadata["source"]).resolve() != source:
            raise RuntimeError("Project identity collision detected.")
        return root, metadata
    metadata = {
        "schema_version": 1,
        "id": project_id(source),
        "name": source.name,
        "source": str(source),
        "created_at": now_iso(),
        "latest_version": 0,
        "versions": []
    }
    save_metadata(root, metadata)
    return root, metadata
