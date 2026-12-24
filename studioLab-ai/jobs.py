"""Local operator status and retry helper; run as www-data."""
import argparse
import json
from pathlib import Path
from urllib import request, error

p=argparse.ArgumentParser()
p.add_argument('ref',type=int)
p.add_argument('--retry',action='store_true')
args=p.parse_args()
token=Path('/var/lib/assethub-ingest/ai/token').read_text().strip()
url=f'http://127.0.0.1:8787/jobs/{args.ref}'
r=request.Request(url+('/retry' if args.retry else ''),method='POST' if args.retry else 'GET',
                  headers={'Authorization':'Bearer '+token})
try:
    with request.build_opener(request.ProxyHandler({})).open(r,timeout=5) as resp:
        print(json.dumps(json.load(resp),ensure_ascii=False))
except error.HTTPError as exc:
    raise SystemExit(f'HTTP {exc.code} (404: unknown job, 409: only failed jobs can retry)')
