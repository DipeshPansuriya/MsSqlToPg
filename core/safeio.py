"""Safe in-place rewrite of a user's source file.

The converters edit real project files, so a crash, a full disk or a hostile
symlink must never leave a truncated file or write somewhere else:

  * the new content is encoded first (an unencodable char fails before any write),
  * it goes to a temp file in the same folder, then `os.replace()` swaps it in
    atomically -- the original is whole until the instant it is replaced,
  * a backup of the version being replaced is made on EVERY run: `x.cs.bak`,
    then `x.cs.bak.1`, `x.cs.bak.2` ... (created exclusively, so a pre-planted
    file or symlink at a backup name is never written through),
  * a symlinked source is refused.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

BACKUP_SUFFIX = ".bak"
MAX_BACKUPS = 1000


def _make_backup(path: Path) -> Path:
    """Copy `path` to the first free backup name. O_EXCL ("x") fails on any
    existing entry, symlinks (even dangling ones) included, so we never write
    through one."""
    for n in range(MAX_BACKUPS):
        suffix = BACKUP_SUFFIX if n == 0 else f"{BACKUP_SUFFIX}.{n}"
        backup = path.with_name(path.name + suffix)
        try:
            with open(path, "rb") as src, open(backup, "xb") as dst:
                shutil.copyfileobj(src, dst)
        except FileExistsError:
            continue
        try:
            shutil.copystat(path, backup)
        except OSError:
            pass
        return backup
    raise OSError(f"too many backups beside {path.name}")


def rewrite_with_backup(path: Path, text: str, encoding: str) -> Path:
    """Replace `path` with `text` (no newline translation) after backing it up.
    Returns the backup path. Raises OSError / UnicodeEncodeError; on any
    failure the original file is unchanged and no temp file or new backup is
    left behind."""
    path = Path(path)
    if path.is_symlink():
        raise OSError(f"refusing to rewrite a symlink: {path.name}")
    data = text.encode(encoding)            # may raise UnicodeEncodeError: nothing touched yet

    backup = _make_backup(path)
    tmp_name = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            shutil.copymode(path, tmp_name)
        except OSError:
            pass
        os.replace(tmp_name, path)
        tmp_name = None
    except BaseException:
        if tmp_name:
            Path(tmp_name).unlink(missing_ok=True)
        backup.unlink(missing_ok=True)      # the file is unchanged, so the copy is just noise
        raise
    return backup
