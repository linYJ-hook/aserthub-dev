"""Idempotent migration for existing local catalogs. Keep DDL out of normal requests."""
import json
import os
from pathlib import Path
import pymysql
from assethub_backend.catalog import native
from assethub_backend.storage import runtime_paths


def migrate():
    indexes={'source_path':'storage_id,relative_path(180),status','source_digest':'sha256,storage_id,status'}
    with native.db() as c:
        c.execute('SHOW INDEX FROM asset_source')
        for row in c.fetchall():
            indexes.pop(row['Key_name'],None)
        c.execute("SHOW INDEX FROM changes WHERE Key_name='change_action'")
        needs_action_index=not c.fetchone()
        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
        tables={next(iter(row.values())) for row in c.fetchall()}
    required={'asset_search','asset_shot','asset_tag','asset_object'}
    if required<=tables and not indexes and not needs_action_index:
        return
    config=json.loads(runtime_paths.CONFIG.read_text())
    if config.get('host') in ('localhost','127.0.0.1') and os.getenv('MYSQL_ROOT_PASSWORD'):
        config.update(user='root',password=os.environ['MYSQL_ROOT_PASSWORD'])
    sql=Path(__file__).with_name('schema.sql').read_text(encoding='utf8')
    with pymysql.connect(**config,charset='utf8mb4') as connection, connection.cursor() as c:
        for statement in sql.split(';'):
            if statement.strip().split(' (')[0].split(' ')[-1] in required:
                c.execute(statement)
        if needs_action_index:
            c.execute('CREATE INDEX change_action ON changes(action,seq)')
        for name,columns in indexes.items():
            c.execute(f'CREATE INDEX {name} ON asset_source ({columns})')


if __name__=='__main__':
    migrate()
