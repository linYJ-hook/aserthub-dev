"""HTTP adapters for job and upload operations."""
from fastapi import APIRouter, HTTPException

from assethub_backend.operations import billing, inference, ingest_events, preferences
from assethub_backend.providers import bailian
from assethub_backend.queue import batches, job_service
from assethub_backend.storage import runtime_paths

router = APIRouter()


def worker_states():
    from assethub_backend.queue.celery_tasks import broker

    names = ('control', 'analysis', 'index', 'importer', 'beat')
    flags = broker().mget(['alive:' + name for name in names])
    return dict(zip(names, map(bool, flags)))


@router.get('/api/v1/health/workers')
def worker_health():
    try:
        workers = worker_states()
    except Exception:
        raise HTTPException(503, 'Broker unavailable') from None
    if not all(workers.values()):
        raise HTTPException(503, {'workers': workers})
    preferences.reload()
    try:
        engine = bailian.engine()
    except bailian.ConfigurationError:
        engine = bailian.ENGINE
        status = 'waiting_for_key' if not bailian.KEY else 'invalid_configuration'
    else:
        status = 'ok'
    return dict(status=status, workers=workers, engine=engine, model=bailian.MODEL,
                embedding_model=bailian.EMBED, dimensions=bailian.DIM,
                region=bailian.REGION, collection=bailian.COLLECTION)


def rank_vectors(payload):
    try:
        return inference.rank(payload)
    except billing.BudgetLimit:
        raise HTTPException(429, 'Embedding budget reached') from None
    except LookupError:
        raise HTTPException(409, 'Reference frame is not indexed') from None
    except inference.InferenceUnavailable:
        raise HTTPException(503, 'Vector service unavailable') from None


def admit_image(raw):
    try:
        return inference.admit(raw)
    except billing.BudgetLimit:
        raise HTTPException(429, 'Budget reached') from None
    except inference.InferenceUnavailable:
        raise HTTPException(503, 'Admission unavailable') from None


def job_events(ref):
    return {'id': ref, 'events': ingest_events.history(runtime_paths.AI, ref)}


def job_status(ref):
    return job_service.status(ref) or {}


def retry_job(ref):
    result = job_service.retry(ref)
    if result is None:
        raise HTTPException(409, 'Only failed jobs can retry')
    return result


def batch_request(payload):
    preferences.reload()
    result = batches.request(payload)
    if 'monitor' in result:
        try:
            result['monitor']['workers'] = worker_states()
        except Exception:
            result['monitor']['workers'] = {}
    return result
