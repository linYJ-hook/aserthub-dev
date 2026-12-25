"""Directory registration and scan schedules. IDs 2 and 3 denote uploaded files."""
from pathlib import Path
import os
import time
from assethub_backend.catalog import native
from assethub_backend.storage import runtime_paths


def initialize(c):
    c.execute("""CREATE TABLE IF NOT EXISTS schedules(
        storage INTEGER PRIMARY KEY, minutes INTEGER DEFAULT 0, due REAL DEFAULT 0,
        enabled INTEGER DEFAULT 1, error TEXT DEFAULT '')""")
    for table,columns in {
        'runs': {'checkpoint':'INTEGER DEFAULT 0','quick':'INTEGER DEFAULT 0','cached_dirs':'INTEGER DEFAULT 0','storage':'INTEGER DEFAULT 1','preview':'INTEGER DEFAULT 0', 'duplicates':'INTEGER DEFAULT 0'},
        'items': {'storage':'INTEGER DEFAULT 1','digest':'TEXT','source_path':'TEXT'}
    }.items():
        existing={row[1] for row in c.execute('PRAGMA table_info('+table+')')}
        for key,definition in columns.items():
            if key not in existing:
                c.execute(f'ALTER TABLE {table} ADD COLUMN {key} {definition}')
    c.execute("""CREATE TABLE IF NOT EXISTS scan_frontier(
        id INTEGER PRIMARY KEY, storage INTEGER, scope TEXT, path TEXT,
        visited INTEGER NOT NULL DEFAULT 0, UNIQUE(storage,scope,path))""")
    c.execute("""CREATE TABLE IF NOT EXISTS scan_files(
        id INTEGER PRIMARY KEY, storage INTEGER, scope TEXT, path TEXT, size INTEGER,
        mtime INTEGER, source_path TEXT, item INTEGER, UNIQUE(storage,scope,path))""")
    c.execute("CREATE INDEX IF NOT EXISTS scan_frontier_pending ON scan_frontier(storage,scope,visited,id)")
    c.execute("CREATE INDEX IF NOT EXISTS scan_files_pending ON scan_files(storage,scope,item,id)")
    c.execute('CREATE INDEX IF NOT EXISTS by_storage ON items(storage,path,id)')
    c.execute('CREATE INDEX IF NOT EXISTS run_digest ON items(run,digest)')
    c.execute('CREATE INDEX IF NOT EXISTS source_history ON items(source_path,id)')
    # Resolve legacy records against the registered root without walking the NAS.
    for row in c.execute('SELECT DISTINCT storage FROM items WHERE source_path IS NULL').fetchall():
        storage=row[0]
        record=native.storage(storage)
        if not record:
            continue
        base=Path(record['mount_root'])
        rows=c.execute('SELECT id,path FROM items WHERE storage=? AND source_path IS NULL',(storage,))
        while chunk:=rows.fetchmany(1000):
            c.executemany('UPDATE items SET source_path=? WHERE id=?',
                          [(os.path.normcase(str(base/item['path'])),item['id']) for item in chunk])


def root(storage):
    record=native.storage(storage)
    if not record or storage in (2,3):
        raise ValueError('素材目录不存在')
    return Path(record['mount_root'])


def register(path):
    if not runtime_paths.WINDOWS:
        raise ValueError('请由主机管理员挂载只读目录')
    directory=Path(path.strip())
    if not directory.is_absolute() or str(directory).startswith(('\\\\?\\','\\\\.\\')):
        raise ValueError('请输入本机绝对路径或 UNC 共享路径')
    if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
        raise ValueError('目录不可访问或为链接')
    directory=directory.resolve(strict=True)
    if directory.is_relative_to(runtime_paths.DATA) or runtime_paths.DATA.is_relative_to(directory):
        raise ValueError('请排除 AssetHub 运行数据目录')
    with os.scandir(directory) as entries:
        next(entries,None)
    with native.db() as cursor:
        cursor.execute('SELECT id,mount_root FROM asset_storage ORDER BY id FOR UPDATE')
        rows=cursor.fetchall()
        if any(Path(r['mount_root'])==directory for r in rows):
            raise ValueError('目录已添加，请在列表中调整扫描频率')
        storage=max([3]+[r['id'] for r in rows])+1
        cursor.execute('INSERT INTO asset_storage(id,unc_root,mount_root) VALUES(%s,%s,%s)',
                       (storage,str(directory),str(directory)))
    return storage


def listing(c, check=False):
    with native.db() as cursor:
        cursor.execute("""SELECT d.id,d.mount_root AS path,COUNT(DISTINCT a.id) AS assets
            FROM asset_storage d LEFT JOIN asset_source s ON s.storage_id=d.id AND s.status='available'
            LEFT JOIN asset a ON a.id=s.asset_id AND a.deleted IS NULL
            WHERE d.id NOT IN (2,3) GROUP BY d.id,d.mount_root ORDER BY d.id""")
        rows=cursor.fetchall()
    for row in rows:
        schedule=c.execute('SELECT * FROM schedules WHERE storage=?',(row['id'],)).fetchone()
        row.update(dict(schedule) if schedule else dict(enabled=1,minutes=0,due=0,error=''))
        if check:
            try:
                with os.scandir(row['path']) as entries:
                    next(entries,None)
                row['online']=True
            except OSError:
                row['online']=False
    return dict(directories=rows)


def configure(c,data):
    minutes=int(data.get('minutes',0))
    if minutes not in (0,15,30,60,360,1440):
        raise ValueError('扫描间隔无效')
    if minutes and data.get('confirmed') is not True:
        raise ValueError('请确认自动扫描')
    if data['op']=='add':
        storage=register(data['path'])
    else:
        storage=int(data['storage'])
        root(storage)
    enabled=int(bool(data.get('enabled',True)))
    if not enabled and c.execute("SELECT 1 FROM runs WHERE storage=? AND status IN ('running','paused')",(storage,)).fetchone():
        raise ValueError('请先结束此目录的任务')
    c.execute("""INSERT OR REPLACE INTO schedules(storage,minutes,due,enabled)
        VALUES(?,?,?,?)""",(storage,minutes,time.time()+minutes*60,enabled))
    return dict(storage=storage)


def due(c):
    if c.execute("SELECT 1 FROM runs WHERE status IN ('running','paused')").fetchone():
        return
    now=time.time()
    row=c.execute("""SELECT * FROM schedules WHERE enabled=1 AND minutes>0 AND due<=?
        ORDER BY due LIMIT 1""",(now,)).fetchone()
    if row:
        c.execute("UPDATE schedules SET due=?,error='' WHERE storage=?",
                  (now+row['minutes']*60,row['storage']))
        return row['storage']


def retire_moved(storage, directory, path, digest):
    # Only retire a previous path after a verified matching import and a readable parent.
    retired=[]
    with native.db() as cursor:
        cursor.execute("""SELECT source_id,relative_path FROM asset_source
            WHERE storage_id=%s AND sha256=%s AND status='available'""",(storage,digest))
        for row in cursor.fetchall():
            old=row['relative_path']
            if old==path:
                continue
            previous=directory/old
            try:
                previous.lstat()
            except FileNotFoundError:
                if previous.parent.is_dir():
                    cursor.execute("UPDATE asset_source SET status='moved' WHERE source_id=%s AND status='available'",
                                   (row['source_id'],))
                    retired.append(old)
            except OSError:
                continue
    return retired
