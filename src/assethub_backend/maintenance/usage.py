"""Read-only local usage totals. Never reads any credentials."""
from assethub_backend.storage import runtime_paths as runtime
from datetime import datetime
from assethub_backend.storage import task_store
from assethub_backend.operations.billing import ZONE, DAY, MONTH

db=task_store.connect(runtime.AI / 'usage.db')
day=datetime.now(ZONE).date().isoformat()
for period,limit in ((day,DAY),(day[:7],MONTH)):
    calls,frames,inputs,outputs,estimated,held=db.execute("""
        SELECT count(*),sum(frames),sum(inputs),sum(outputs),
        sum(CASE WHEN state='estimated' THEN micros ELSE 0 END),
        sum(CASE WHEN state='reserved' THEN micros ELSE 0 END)
        FROM calls WHERE created LIKE ?""",(period+'%',)).fetchone()
    print(f'{period}  calls={calls}  frames={frames or 0}  input={inputs or 0}  output={outputs or 0}  CNY={(estimated or 0)/1e6:.6f}  held={(held or 0)/1e6:.6f}  default_limit={limit/1e6:g}')

db.close()
