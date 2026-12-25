"""CNY micro-units. Reservations survive interrupted requests."""
from assethub_backend.storage import task_store
from assethub_backend.operations import ingest_events as ev
import os
import time
from contextlib import closing
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ZONE=ZoneInfo("Asia/Shanghai")
HOLD=20000
DAY=int(os.getenv('AH_DAY_CNY','5'))*1000000
MONTH=int(os.getenv('AH_MONTH_CNY','100'))*1000000


class BudgetLimit(Exception):
    pass


def reserve(root,ref,model,frames):
    now=datetime.now(ZONE)
    day=now.date().isoformat()
    with closing(task_store.connect(root/'usage.db')) as db, db:
        if not getattr(db,'mysql',False):
            db.execute("""CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY, created TEXT, ref INTEGER, model TEXT, frames INTEGER,
            inputs INTEGER, outputs INTEGER, micros INTEGER, state TEXT)""")
        db.execute('BEGIN IMMEDIATE')
        daily,monthly=db.execute('SELECT coalesce(sum(case when substr(created,1,10)=? then micros else 0 end),0),coalesce(sum(micros),0) FROM calls WHERE substr(created,1,7)=?',(day,day[:7])).fetchone()
        if daily+HOLD>DAY or monthly+HOLD>MONTH:
            raise BudgetLimit()
        ticket=db.execute("INSERT INTO calls(created,ref,model,frames,micros,state) VALUES(?,?,?,?,?,'reserved')",
                          (now.isoformat(),ref,model,frames,HOLD)).lastrowid
        ev.event('model','reserved',ticket=ticket,model=model,frames=frames)
        return ticket


def record(root,ticket,usage,model='',region='cn-beijing'):
    if model=='qwen3-vl-embedding':
        a,b=usage.get('input_tokens'),usage.get('image_tokens',0)
        rates=(700,1800)
    elif model=='qwen3.8-omni-flash':
        a,b=usage.get('prompt_tokens'),usage.get('completion_tokens')
        rates=(800,2700) if region=='cn-beijing' else (1094,3427)
    else:
        a,b=usage.get('prompt_tokens'),usage.get('completion_tokens')
        rates=(400,3200)
    if type(a) is not int or type(b) is not int or min(a,b)<0:
        return
    micros=(a*rates[0]+b*rates[1]+999)//1000
    if model=='qwen3-vl-embedding':
        a,b=a+b,0
    with closing(task_store.connect(root/'usage.db')) as db, db:
        db.execute("UPDATE calls SET inputs=?,outputs=?,micros=?,state='estimated' WHERE id=?",(a,b,micros,ticket))


    ev.event('model','estimated',ticket=ticket,model=model,inputs=a,outputs=b,micros=micros)

def next_day():
    return (datetime.now(ZONE)+timedelta(days=1)).replace(hour=0,minute=0,second=5,microsecond=0).timestamp()
