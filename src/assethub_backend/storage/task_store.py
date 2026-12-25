"""MySQL task storage with a SQLite fallback for isolated tests and legacy installs."""
import re
import sqlite3
from pathlib import Path

import pymysql
from assethub_backend.storage import resources_local as resources
from assethub_backend.storage import runtime_paths as runtime

MARKER = 'mysql-state-v1'
DOMAINS = {
    'native-jobs': {n: 'ah_task_'+n for n in (
        'jobs','vectors','runs','dirs','items','import_log','schedules','scan_frontier',
        'scan_files','leaf_cache','scanned_dirs')},
    'usage': {'calls':'ah_billing_calls'},
    'ingest-events': {'events':'ah_ingest_events'},
    'model-rate': {'calls':'ah_rate_calls','cooldown':'ah_rate_cooldown'},
    'preview-fingerprints': {'canonical':'ah_preview_canonical'},
}
ERRORS = (sqlite3.Error, pymysql.Error)


def enabled(path):
    return Path(path).parent == runtime.AI and (runtime.AI / MARKER).is_file()


def connect(path):
    path = Path(path)
    if enabled(path):
        return MySQLStore(path.stem)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    return db


class Row:
    def __init__(self, values):
        self.values = values

    def keys(self):
        return self.values.keys()

    def __getitem__(self, key):
        return tuple(self.values.values())[key] if isinstance(key, int) else self.values[key]

    def __iter__(self):
        return iter(self.values.values())


class Result:
    def __init__(self, cursor):
        self.rows = iter(Row(row) for row in (cursor.fetchall() if cursor.description else ()))
        self.lastrowid = getattr(cursor,'lastrowid',None)
        self.rowcount = cursor.rowcount

    def __iter__(self):
        return self.rows

    def fetchone(self):
        return next(self.rows, None)

    def fetchall(self):
        return list(self.rows)


class MySQLStore:
    """Preserve the task code's transaction boundaries while using pooled connections."""
    mysql = True

    def __init__(self, domain):
        self.domain = domain
        self.tables = DOMAINS[domain]
        self.connection = None
        self.transaction = False

    def __enter__(self):
        self.transaction = True
        return self

    def __exit__(self, typ, value, traceback):
        self.transaction = False
        try:
            if self.connection:
                if typ is None:self.connection.commit()
                else:self.connection.rollback()
        finally:
            self.close()

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def query(self, sql, args, many=False):
        if self.connection is None:
            self.connection = resources.checkout()
        try:
            with self.connection.cursor() as cursor:
                if many:cursor.executemany(sql,args)
                else:cursor.execute(sql,args)
                return Result(cursor)
        finally:
            if not self.transaction:self.close()

    def compile(self, sql):
        # Translate only the existing task statements. All application values
        # are still bound by PyMySQL.
        sql = re.sub(r'\b(FROM|JOIN|INTO|UPDATE)\s+([a-z_]+)\b',
                     lambda m: m[1]+' '+self.tables.get(m[2],m[2]),sql,flags=re.I)
        sql = re.sub(r'\bkey\b','`key`',sql)
        sql = sql.replace('%','%%').replace('?','%s')
        return sql.replace('INSERT OR IGNORE','INSERT IGNORE').replace('INSERT OR REPLACE','REPLACE')

    def execute(self, sql, args=()):
        if sql == 'BEGIN IMMEDIATE':
            if not self.transaction:raise RuntimeError('Write lock requires a transaction')
            return self.query('SELECT name FROM ah_state_lock WHERE name=%s FOR UPDATE',(self.domain,))
        return self.query(self.compile(sql),args)

    def executemany(self, sql, args):
        return self.query(self.compile(sql),list(args),many=True)
