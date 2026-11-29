import json
from pathlib import Path
from .paths import config_file, data_dir

DEFAULTS = {
    "storage_format": "directory",
    "compression_mode": "manual",
    "compression_method": "deflate",
    "compression_level": 6,
    "exclude_defaults": True
}

def load_config() -> dict:
    path = config_file()
    if not path.exists():
        return DEFAULTS.copy()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return DEFAULTS.copy()
    return {**DEFAULTS, **data}

def save_config(config: dict) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(config, indent=2), encoding="utf-8")
    temp.replace(path)

def set_value(key: str, value: str) -> dict:
    config = load_config()
    if key not in DEFAULTS:
        raise ValueError(f"Unknown configuration key: {key}")
    if key == "storage_format" and value not in {"directory", "zip"}:
        raise ValueError("storage_format must be 'directory' or 'zip'")
    if key == "compression_mode" and value not in {"manual", "automatic"}:
        raise ValueError("compression_mode must be 'manual' or 'automatic'")
    if key == "compression_method" and value not in {"deflate", "stored"}:
        raise ValueError("compression_method must be 'deflate' or 'stored'")
    if key == "compression_level":
        value = int(value)
        if not 0 <= value <= 9:
            raise ValueError("compression_level must be between 0 and 9")
    if key == "exclude_defaults":
        if value.lower() not in {"true", "false"}:
            raise ValueError("exclude_defaults must be true or false")
        value = value.lower() == "true"
    config[key] = value
    save_config(config)
    return config
