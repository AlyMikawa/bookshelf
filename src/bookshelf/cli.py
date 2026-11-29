import argparse
import json
import sys
from pathlib import Path
from . import __version__
from .config import load_config, set_value
from .snapshot import create_backup, verify_version
from .operations import (
    find_project, find_version, compress_version, restore_version,
    export_version, delete_version
)
from .registry import save_metadata

def _size(value: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    amount = float(value)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return f"{amount:.1f} {unit}"
        amount /= 1024

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bs", description="Bookshelf local snapshot manager")
    parser.add_argument("--version", action="version", version=f"Bookshelf {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    bk = sub.add_parser("bk", help="Create a snapshot of the current directory")
    bk.add_argument("-m", "--message", default="", help="Description for this version")

    sub.add_parser("ls", help="List versions for the current directory")

    restore = sub.add_parser("restore", help="Restore a version")
    restore.add_argument("version", type=int)
    restore.add_argument("--mode", choices=["copy", "replace"])
    restore.add_argument("--output", type=Path, help="Restore to a different destination")

    export = sub.add_parser("export", help="Export a version outside Bookshelf")
    export.add_argument("version", type=int)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--zip", action="store_true", help="Export as a ZIP archive")

    compress = sub.add_parser("compress", help="Compress a directory snapshot into ZIP")
    compress.add_argument("version", type=int, nargs="?")

    verify = sub.add_parser("verify", help="Verify snapshot integrity")
    verify.add_argument("version", type=int)

    remove = sub.add_parser("rm", help="Delete a version")
    remove.add_argument("version", type=int)
    remove.add_argument("--yes", action="store_true", help="Skip confirmation")

    config = sub.add_parser("config", help="View or change configuration")
    config_sub = config.add_subparsers(dest="config_command")
    config_sub.add_parser("show", help="Show configuration")
    set_cmd = config_sub.add_parser("set", help="Set a configuration value")
    set_cmd.add_argument("key")
    set_cmd.add_argument("value")

    return parser

def _project():
    return find_project(Path.cwd())

def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "bk":
            version = create_backup(Path.cwd(), args.message)
            print(f"Backup completed: #{version['number']}")
            print(f"Files: {version['files']}")
            print(f"Original size: {_size(version['original_size'])}")
            print(f"Stored size: {_size(version['stored_size'])}")
            print(f"Format: {version['format']}")
        elif args.command == "ls":
            _, metadata = _project()
            print(f"Bookshelf - {metadata['name']} ({metadata['source']})")
            if not metadata["versions"]:
                print("No versions found.")
            for v in metadata["versions"]:
                message = f" — {v['message']}" if v.get("message") else ""
                print(f"#{v['number']:<5} {v['created_at']}  {v['format']:<9} {_size(v['stored_size'])}{message}")
        elif args.command == "restore":
            root, metadata = _project()
            version = find_version(metadata, args.version)
            mode = args.mode
            if mode is None:
                print("Restore options:")
                print("  1. Copy files into destination (existing unrelated files are kept)")
                print("  2. Replace destination directory (current directory is moved to a safety folder)")
                choice = input("Choose [1/2]: ").strip()
                mode = {"1": "copy", "2": "replace"}.get(choice)
                if mode is None:
                    print("Restore cancelled.")
                    return
            if mode == "replace" and args.output is None:
                expected = Path(metadata["source"]).resolve()
                if Path.cwd().resolve() != expected:
                    raise ValueError("For safety, replacement without --output must run from the original project directory.")
                confirmation = input(f"This replaces {expected}. Continue? [y/N]: ").strip().lower()
                if confirmation != "y":
                    print("Restore cancelled.")
                    return
            destination = restore_version(root, metadata, version, mode, args.output)
            print(f"Restored version #{args.version} to {destination}")
        elif args.command == "export":
            root, metadata = _project()
            version = find_version(metadata, args.version)
            output = export_version(root, version, args.output, args.zip)
            print(f"Exported version #{args.version} to {output}")
        elif args.command == "compress":
            root, metadata = _project()
            targets = metadata["versions"] if args.version is None else [find_version(metadata, args.version)]
            count = 0
            for version in targets:
                if version["format"] == "directory":
                    compress_version(root, metadata, version)
                    count += 1
                    print(f"Compressed #{version['number']}")
                else:
                    print(f"Skipped #{version['number']}: already compressed")
            print(f"Compression complete. {count} version(s) compressed.")
        elif args.command == "verify":
            root, metadata = _project()
            version = find_version(metadata, args.version)
            ok, errors = verify_version(root, version)
            if ok:
                print(f"[OK] Version #{args.version}: integrity verified.")
            else:
                print(f"[ERROR] Version #{args.version}: verification failed.")
                for error in errors:
                    print(f"  - {error}")
                raise SystemExit(1)
        elif args.command == "rm":
            root, metadata = _project()
            version = find_version(metadata, args.version)
            if not args.yes:
                answer = input(f"Delete version #{args.version}? [y/N]: ").strip().lower()
                if answer != "y":
                    print("Deletion cancelled.")
                    return
            delete_version(root, metadata, version)
            print(f"Deleted version #{args.version}.")
        elif args.command == "config":
            if args.config_command == "set":
                config = set_value(args.key, args.value)
            else:
                config = load_config()
            print(json.dumps(config, indent=2))
    except (ValueError, RuntimeError, OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"Bookshelf error: {exc}", file=sys.stderr)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
