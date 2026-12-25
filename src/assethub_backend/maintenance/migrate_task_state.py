"""Copy stopped AssetHub workers' SQLite state to MySQL and verify before cutover."""
import argparse
import json
import os
import pymysql
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

from assethub_backend.storage import resources_local as resources
from assethub_backend.storage import runtime_paths as runtime
from assethub_backend.storage.task_store import DOMAINS, MARKER


def snapshot():
    root = runtime.AI / ('sqlite-backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    root.mkdir()
    for domain in DOMAINS:
        source = runtime.AI / (domain+'.db')
        if not source.exists():
            continue
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as db, \
             closing(sqlite3.connect(root/source.name)) as copy:
            db.backup(copy)
            if copy.execute('PRAGMA quick_check').fetchone()[0]!='ok':
                raise ValueError('SQLite snapshot failed integrity check: '+domain)
    return root


def migration_connection():
    config=json.loads(runtime.CONFIG.read_text())
    if config.get('host') in ('localhost','127.0.0.1') and os.getenv('MYSQL_ROOT_PASSWORD'):
        config.update(user='root',password=os.environ['MYSQL_ROOT_PASSWORD'])
    return pymysql.connect(**config,charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor)


def migrate(backup):
    with resources.db() as cursor:
        cursor.execute('SELECT CURRENT_USER() account,DATABASE() db')
        identity=cursor.fetchone()
    user,host=identity['account'].rsplit('@',1)
    database='`'+identity['db'].replace('`','``')+'`'
    with closing(migration_connection()) as connection:
        copy_state(connection,backup)
        if connection.user.decode()!=user:
            with connection.cursor() as cursor:
                for target in ('ah_state_lock',*(t for tables in DOMAINS.values() for t in tables.values())):
                    cursor.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON {database}.`{target}` TO %s@%s',(user,host))


def copy_state(connection,backup):
    schema = Path(__file__).with_name('task_schema.sql').read_text(encoding='utf8')
    with connection.cursor() as cursor:
        for statement in schema.split(';'):
            if statement.strip():cursor.execute(statement)
    with connection.cursor() as cursor:
        cursor.executemany('INSERT IGNORE INTO ah_state_lock VALUES(%s)',[(s,) for s in DOMAINS])
        cursor.execute("SELECT name FROM ah_state_lock WHERE name='native-jobs' FOR UPDATE")
        cursor.execute('SELECT version FROM ah_state_migration WHERE version=1')
        if cursor.fetchone():raise RuntimeError('MySQL state was already initialized')
        for domain,tables in DOMAINS.items():
            path=backup/(domain+'.db')
            if not path.exists():continue
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as old:
                for table,target in tables.items():
                    if not old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        continue
                    rows=old.execute(f'SELECT * FROM "{table}"')
                    cols=','.join('`'+col[0]+'`' for col in rows.description)
                    marks=','.join(['%s']*len(rows.description))
                    expected=Counter()
                    cursor.execute(f'SELECT COUNT(*) AS n FROM {target}')
                    if cursor.fetchone()['n']:raise RuntimeError('Target already contains data: '+target)
                    while batch:=rows.fetchmany(500):
                        cursor.executemany(f'INSERT INTO {target} ({cols}) VALUES ({marks})',batch)
                        expected.update(batch)
                    cursor.execute(f'SELECT {cols} FROM {target}')
                    actual=Counter(tuple(row.values()) for row in cursor.fetchall())
                    if actual!=expected:raise RuntimeError('Row verification failed: '+target)
                    print(f'{domain}.{table} -> {target}: {actual.total()} verified')
        cursor.execute('INSERT INTO ah_state_migration(version) VALUES(1)')
    connection.commit()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers-stopped',action='store_true',required=True)
    args=parser.parse_args()
    if (runtime.AI / MARKER).exists():raise RuntimeError('MySQL state is already active')
    backup=snapshot()
    print('Backup:',backup)
    migrate(backup)
    print('MySQL data verified. Activate only after the runtime smoke test.')


if __name__=='__main__':
    main()
