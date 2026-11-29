# Bookshelf

Bookshelf is a local directory snapshot manager. It creates numbered versions,
keeps them in a central user data directory, supports directory and ZIP storage,
exports standalone copies, and restores snapshots.

## Quick start

Run these commands from the directory you want to back up:

```bash
bs bk -m "Initial backup"
bs ls
bs verify 1
bs export 1 --output ../mygame-export
bs restore 1
```

Restore asks whether to overlay files into a destination or replace the original
project directory. Replacement first moves the current directory to a sibling
safety folder; it does not silently delete it.

## Compression

```bash
bs config set compression_mode automatic
bs config set compression_mode manual
bs config set compression_level 9
bs config set storage_format zip
bs compress 1
```

`storage_format` controls new backups when compression mode is manual.
In automatic mode, new backups are stored as ZIP archives.


## Notes

- Version numbers are sequential and are not reused after deletion.
- SHA-256 manifests are generated for regular files.
- Symbolic links are skipped in this initial release.
- Snapshots are complete copies; content-addressed deduplication is a future feature.
- Test the restore workflow on disposable data before relying on it for important files.