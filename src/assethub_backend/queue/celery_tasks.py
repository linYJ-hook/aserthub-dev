"""Separate Celery queues. SQL records the durable stage state, not broker results."""
from contextlib import closing,contextmanager
from pathlib import Path
import errno, os,time,logging
if os.name == 'nt':
    import msvcrt
else:
    import fcntl
from celery import Celery
from celery.signals import heartbeat_sent
import redis
from assethub_backend.queue import job_service as s
from assethub_backend.index import vectors
from assethub_backend.operations import throughput
from assethub_backend.providers import bailian
ROOT=s.ROOT
socket='/run/assethub-broker/redis.sock'
if os.name == 'nt':
    password = (ROOT / 'redis-password').read_text().strip()
    port = int(os.getenv('AH_REDIS_PORT','16379'))
    broker_url = f'redis://:{password}@127.0.0.1:{port}/0'
else:
    broker_url = 'redis+socket://' + socket + '?virtual_host=0'
app=Celery('assethub',broker=broker_url)
app.conf.update(task_serializer='json',accept_content=['json'],task_ignore_result=True,
    worker_prefetch_multiplier=1,task_acks_late=True,task_reject_on_worker_lost=True,
    broker_connection_retry_on_startup=True,broker_transport_options={'visibility_timeout':1800},
    task_default_queue='control',task_routes={'ah.analyse':{'queue':'analysis'},'ah.vector':{'queue':'index'},
    'ah.reconcile':{'queue':'index'}},beat_schedule={
    'dispatch':{'task':'ah.dispatch','schedule':1.0,'options':{'expires':10}},
    'catalog':{'task':'ah.reconcile','schedule':300.0,'options':{'expires':300}}})
log=logging.getLogger(__name__)
def broker():
    if os.name == 'nt':
        return redis.Redis.from_url(broker_url, socket_timeout=3)
    return redis.Redis(unix_socket_path=socket,socket_timeout=3)
@heartbeat_sent.connect
def heartbeat(sender,**kw):
    who=sender.eventer.hostname.split('@')[0]
    if who in ('analysis','index','control','importer'):
        broker().set('alive:'+who,'1',ex=45)

@contextmanager
def lock(name):
    directory=ROOT/'leases'
    directory.mkdir(exist_ok=True)
    with (directory/name).open('a+b') as h:
        try:
            if os.name == 'nt':
                h.seek(0)
                msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(h.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            yield False
            return
        yield True

def enqueue(stage,ref):
    key=f'sent:{stage}:{ref}'
    if broker().set(key,'1',nx=True,ex=60):
        try:
            (analyse if stage=='jobs' else vector).apply_async(args=[ref])
        except Exception:
            broker().delete(key)
            raise

def run(stage,ref):
    from assethub_backend.operations import preferences
    preferences.reload()
    if type(ref)!=int or ref<1:raise ValueError('invalid ID')
    with lock(f'{stage}-{ref}') as acquired:
        if not acquired:return
        # Only the exclusive holder can recover an interrupted execution.
        with closing(s.connect()) as db,db:
            db.execute(f"UPDATE {stage} SET status='queued' WHERE ref=? AND status='running'",(ref,))
        try:
            bailian.engine()
            if stage=='jobs':
                if s.once(target=ref):
                    with closing(s.connect()) as db:
                        if db.execute("SELECT 1 FROM vectors WHERE ref=? AND status='queued'",(ref,)).fetchone():
                            enqueue('vectors',ref)
            else:vectors.once(s.connect,ROOT,target=ref)
        finally:broker().delete(f'sent:{stage}:{ref}')

@app.task(name='ah.analyse')
def analyse(ref):
    with throughput.slot('analysis'):run('jobs',ref)

@app.task(name='ah.vector')
def vector(ref):
    with throughput.slot('index'):run('vectors',ref)

@app.task(name='ah.dispatch')
def dispatch():
    from assethub_backend.operations import preferences
    preferences.reload()
    broker().set('alive:beat','1',ex=45)
    if broker().get('paused'):return
    s.outbox()
    sync_changes()
    from assethub_backend.queue import batches
    batches.schedule()
    try:bailian.engine()
    except bailian.ConfigurationError:return
    with closing(s.connect()) as db:
        for stage in ('jobs','vectors'):
            rows=db.execute(f"""SELECT ref,status FROM {stage} WHERE
              (status IN ('queued','retry') AND due<=?) OR status='running'
              ORDER BY due,ref LIMIT 64""",(time.time(),)).fetchall()
            for row in rows:
                ref=row['ref']
                with lock(f'{stage}-{ref}') as acquired:
                    if acquired:enqueue(stage,ref)

@app.task(name='ah.reconcile')
def reconcile():
    with throughput.slot('index'),lock('catalog') as acquired:
        if acquired:vectors.reconcile(s.connect)

@app.task(name='ah.probe')
def probe(key):
    import re
    if re.fullmatch('[a-f0-9]{32}',key):broker().set('probe:'+key,'ok',ex=30)

def sync_changes():
    from assethub_backend.catalog import native
    last=int(broker().get('last-change') or 0)
    with native.db() as c:
        c.execute('SELECT seq FROM changes WHERE seq>%s ORDER BY seq DESC LIMIT 1',(last,))
        row=c.fetchone()
    if row:
        reconcile.delay()
        broker().set('last-change',row['seq'])

@app.task(name='ah.import')
def import_one(i):
    from assethub_backend.operations import preferences
    preferences.reload()
    from assethub_backend.queue import batches
    try:
        with throughput.slot('importer'),lock('import-'+str(i)) as acquired:
            if acquired:batches.handle(i)
    finally:broker().delete('item:'+str(i))

@app.task(name='ah.walk')
def walk(rid):
    from assethub_backend.queue import batches
    try:
        with lock('scan-'+str(rid)) as acquired:
            if acquired:batches.walk_dirs(rid)
    finally:broker().delete('scan:'+str(rid))
