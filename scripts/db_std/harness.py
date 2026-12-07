"""백엔드 GET API 를 전부 불러 보고 결과 모양 · SQL 오류를 기록 (V0011 전후 비교용, 12/7)
사용: python harness.py <repo 경로> <DB 이름> <출력.json>
"""
import os, sys, json, re, traceback
repo, db, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.environ.update(PGHOST=os.getenv('TEST_PGHOST', '/tmp'), PGPORT=os.getenv('TEST_PGPORT', '5440'), PGUSER='postgres', PGPASSWORD=os.getenv('TEST_PGPASSWORD', ''), PORTAL_DB=db, APP_ENV='dev', FEATURES='all',
                  BATCH_IN_APP='0', PORTAL_READ_DB=db)
sys.path.insert(0, repo)
os.chdir(repo)
import psycopg
SQLLOG = []
_orig_exec = psycopg.Cursor.execute


def _exec(self, query, params=None, *a, **k):
    try:
        r = _orig_exec(self, query, params, *a, **k)
        return r
    except Exception as e:
        q = query if isinstance(query, str) else str(query)
        SQLLOG.append({'sql': q[:3000], 'err': str(e).split('\n')[0][:300]})
        raise


psycopg.Cursor.execute = _exec
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app, raise_server_exceptions=False)
SAMPLE = {'dataset_id': '1', 'offering_id': '1', 'version_id': '1', 'pmid': '1', 'researcher_id': '1', 'org_id': '1', 'id': '1',
          'appl_id': '1', 'doc_id': '1', 'case_cd': 'case_c0', 'model_id': 'model_0', 'code_set_id': '1', 'catalog_id': '1',
          'query_id': '1', 'design_id': '1', 'agent_id': '1', 'attr_id': '1', 'paper_id': '1', 'document_id': '1', 'code': 'x',
          'cd': 'x', 'src': '행정', 'key': 'x', 'name': 'x', 'batch_id': '1', 'stamp': 'x', 'template_id': 'x', 'dataset_code': 'datase0'}
QS = ['', '?q=당뇨', '?q=코호트&page=1']


def shape(x, d=0):
    if d > 4:
        return '…'
    if isinstance(x, dict):
        return {k: shape(v, d + 1) for k, v in sorted(x.items())}
    if isinstance(x, list):
        return [shape(x[0], d + 1)] if x else []
    return type(x).__name__


res = {}
paths = [pth for pth, ops in app.openapi()['paths'].items() if 'get' in ops]
for path in paths:
    if any(s in path for s in ('/docs', '/openapi', '/redoc', 'stream')):
        continue
    p = re.sub(r'\{(\w+)(:[^}]*)?\}', lambda m: SAMPLE.get(m.group(1), '1'), path)
    for qs in QS:
        n0 = len(SQLLOG)
        try:
            resp = client.get(p + qs)
            try:
                body = resp.json()
            except Exception:
                body = resp.text[:200]
            res[path + qs] = {'status': resp.status_code, 'shape': shape(body), 'sqlerr': SQLLOG[n0:]}
        except Exception as e:
            res[path + qs] = {'status': 'EXC', 'err': repr(e)[:300], 'sqlerr': SQLLOG[n0:]}
json.dump(res, open(out, 'w'), ensure_ascii=False, indent=1, default=str)
print(len(res), 'calls;', sum(1 for v in res.values() if v.get('sqlerr')), 'with sql errors;',
      sum(1 for v in res.values() if v.get('status') not in (200, 404, 422, 503, 409)), 'non-ok')
