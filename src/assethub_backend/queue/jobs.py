"""Inspect or retry an analysis job from the local service account."""
import argparse
import json

from assethub_backend.queue import job_service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ref', type=int)
    parser.add_argument('--retry', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.ref <= 2147483647:
        parser.error('Invalid job reference')
    if args.retry:
        record = job_service.retry(args.ref)
        missing = 'Only failed jobs can retry'
    else:
        record = job_service.status(args.ref)
        missing = 'Unknown job'
    if record is None:
        raise SystemExit(missing)
    print(json.dumps(record, ensure_ascii=False))


if __name__ == '__main__':
    main()
