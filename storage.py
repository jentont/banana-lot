"""SQLite storage for local launches and the BotHost persistent volume."""
from pathlib import Path
from datetime import datetime, timezone
import os
import sqlite3

ROOT = Path(__file__).resolve().parent
NAME = 'banana.sqlite3'


def snapshot(source, target):
    """Use SQLite's online backup API, including committed WAL pages."""
    tmp = target.with_suffix('.partial')
    source_db = sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        dest = sqlite3.connect(tmp)
        try:
            source_db.backup(dest)
            if dest.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise RuntimeError('SQLite backup validation failed')
        finally:
            dest.close()
    finally:
        source_db.close()
    tmp.replace(target)


def backup(path):
    folder = path.parent / 'backups'
    folder.mkdir(exist_ok=True)
    today = datetime.now(timezone.utc).date().isoformat()
    dest = folder / f'banana-{today}.sqlite3'
    if not dest.exists():
        snapshot(path, dest)
    for old in sorted(folder.glob('banana-????-??-??.sqlite3'))[:-7]:
        old.unlink()


def database_path(root=ROOT):
    configured = os.environ.get('DATA_DIR', '').strip()
    folder = Path(configured) if configured else root / 'data' if root == Path('/app') else root
    if not folder.is_absolute():
        folder = root / folder
    if root == Path('/app') and not folder.is_dir():
        raise RuntimeError('Persistent DATA_DIR not found. Check BotHost volume before starting.')
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / NAME
    legacy = root / NAME
    if path.exists() and not path.stat().st_size:
        raise RuntimeError(f'Empty database: {path}. Restore the backup before startup.')
    if not path.exists():
        if any((folder / 'backups').glob('banana-????-??-??.sqlite3')) or (folder / '.banana-initialized').exists():
            raise RuntimeError(f'Missing database: {path}. Restore the correct backup before startup.')
        if legacy.is_file() and legacy.stat().st_size and path != legacy:
            snapshot(legacy, path)
            print('Migrated existing SQLite database to', path)
    if path.is_file():
        backup(path)
    print('SQLite:', path, flush=True)
    return path


async def periodic_backup(path):
    import asyncio
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(backup, path)
        except (OSError, sqlite3.Error, RuntimeError) as error:
            print('Backup failed:', type(error).__name__, flush=True)
