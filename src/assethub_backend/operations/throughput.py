"""Live Celery admission limits and a process-shared outbound request clock."""
from contextlib import contextmanager,closing
from threading import Condition
import json
from assethub_backend.storage import task_store
import time

from assethub_backend.storage.runtime_paths import AI

DEFAULTS=dict(importer=4,analysis=3,index=3,rpm=60)
MAXIMUM=dict(importer=8,analysis=8,index=8,rpm=600)


def validate(values):
    result={}
    for k,high in MAXIMUM.items():
        v=values.get(k,DEFAULTS[k])
        if type(v) is not int or not 1<=v<=high:
            raise ValueError(f'{k} 必须是 1 到 {high} 之间的整数')
        result[k]=v
    return result


def limits():
    path=AI/'analysis.json'
    if not path.exists():return DEFAULTS.copy()
    return validate(json.loads(path.read_text(encoding='utf8')))


# One Windows worker per queue. Waiting tasks remain queued in the durable
# stage tables until they acquire capacity. Reductions never cancel work.
condition=Condition()
active={name:0 for name in ('importer','analysis','index')}


@contextmanager
def slot(queue):
    with condition:
        while active[queue]>=limits()[queue]:
            condition.wait(timeout=.5)
        active[queue]+=1
    try:
        yield
    finally:
        with condition:
            active[queue]-=1
            condition.notify_all()


def clock_db():
    c=task_store.connect(AI/'model-rate.db')
    if getattr(c,'mysql',False):return c
    c.execute('CREATE TABLE IF NOT EXISTS calls(at REAL)')
    c.execute('CREATE TABLE IF NOT EXISTS cooldown(id INTEGER PRIMARY KEY,until_at REAL)')
    return c


def reserve(c,now,rpm):
    c.execute('DELETE FROM calls WHERE at<=?',(now-60,))
    count,last=c.execute('SELECT count(*),max(at) FROM calls').fetchone()
    cooldown=c.execute('SELECT max(until_at) FROM cooldown').fetchone()[0] or 0
    due=max(cooldown,last+60/rpm if last is not None else now)
    if count>=rpm:
        expiry=c.execute('SELECT at FROM calls ORDER BY at LIMIT 1 OFFSET ?',(count-rpm,)).fetchone()[0]+60
        due=max(due,expiry)
    if due>now:return due-now
    c.execute('INSERT INTO calls VALUES(?)',(now,))
    return 0


def acquire():
    with closing(clock_db()) as db:
        while True:
            with db:
                db.execute('BEGIN IMMEDIATE')
                wait=reserve(db,time.time(),limits()['rpm'])
            if not wait:return
            time.sleep(min(1,wait))


def cooldown(seconds):
    with closing(clock_db()) as db,db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT until_at FROM cooldown WHERE id=1').fetchone()
        until=max(previous[0] if previous else 0,time.time()+max(1,seconds))
        if previous:db.execute('UPDATE cooldown SET until_at=? WHERE id=1',(until,))
        else:db.execute('INSERT INTO cooldown VALUES(1,?)',(until,))


def usage():
    now=time.time()
    with closing(clock_db()) as db:
        calls=db.execute('SELECT count(*) FROM calls WHERE at>?',(now-60,)).fetchone()[0]
        until=db.execute('SELECT max(until_at) FROM cooldown').fetchone()[0] or 0
    return dict(calls=calls,cooldown=max(0,round(until-now)))
