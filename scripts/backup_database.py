import os
import sqlite3
from datetime import datetime
from pathlib import Path


root = Path(__file__).resolve().parent.parent
source = Path(os.environ.get("DATABASE_PATH", root / "reputation_mvp.db"))
backup_dir = Path(os.environ.get("BACKUP_DIR", root / "backups"))
backup_dir.mkdir(parents=True, exist_ok=True)
target = backup_dir / f"reputation_mvp_{datetime.now():%Y%m%d_%H%M%S}.db"

with sqlite3.connect(source) as source_db, sqlite3.connect(target) as target_db:
    source_db.backup(target_db)

print(target)
