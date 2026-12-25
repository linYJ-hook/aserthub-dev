"""Synchronous model operations invoked by the main API."""
import hashlib
import logging

from assethub_backend.analysis import merch
from assethub_backend.index import vectors
from assethub_backend.operations import billing, ingest_events, preferences
from assethub_backend.storage import runtime_paths

log = logging.getLogger(__name__)


class InferenceUnavailable(Exception):
    pass


def admit(raw: bytes):
    try:
        preferences.reload()
        with ingest_events.trace(runtime_paths.AI, 0, 'admission', hashlib.sha256(raw).hexdigest()):
            result = merch.review(runtime_paths.AI, raw)
            ingest_events.event('decision', result['decision'])
        return {'decision': result['decision'], 'reason': result.get('reason')}
    except billing.BudgetLimit:
        raise
    except Exception as exc:
        log.warning('Admission unavailable: %s', type(exc).__name__)
        raise InferenceUnavailable from exc


def rank(request: dict):
    try:
        preferences.reload()
        return vectors.rank(runtime_paths.AI, request)
    except (billing.BudgetLimit, LookupError):
        raise
    except Exception as exc:
        log.warning('Vector query unavailable: %s', type(exc).__name__)
        raise InferenceUnavailable from exc
