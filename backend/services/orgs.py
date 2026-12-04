"""기관 확인 관문 (11/27) — 기관명이 DB 에 들어오는 모든 경로(관리자 등록 · 엑셀 적재 · Agent)가 거치는 곳

원칙
  - 화면 이름 = cmm.organization.org_nm (표기명, 기관당 1개)
  - 그 기관을 부르는 모든 이름 = cmm.org_name (표기 · 공식 · 줄임말 · 표기변형 · 옛이름 · 영문). 같은 글자는 DB 전체에 한 줄만 (UNIQUE)
      표기 = org_nm 과 같은 줄 (공식 목록 이름과 다를 때)  /  공식 = 공식 목록(행정표준코드·심평원·대학알리미·KCI)에 적힌 이름
      org_nm 이 공식 목록 이름과 같으면 그 줄 하나가 '공식' — 따로 '표기' 줄을 두지 않음
  - 자동 연결은 '이름 표와 같은 이름'일 때만 (띄어쓰기·법인 종류 표기 차이만 무시 — batch.org_std.match_key)
  - 그 밖은 '미확정' 기관(confirmed_dt 비어 있음)으로 만들고 관리자 화면에서 확인: 기존 기관에 합치기 / 새 기관으로 확정
  - 비슷한 이름 · 공식 목록 후보는 '보여 주기'에만 씀 (자동 연결하지 않음)
"""
import re
from datetime import date
from pathlib import Path

from psycopg.types.json import Jsonb

from batch.org_std import KIND_ONLY, match_key, norm

SRC = ["행정", "심평원", "대학", "KCI", "사람 판단"]
NAME_TYPES = ["표기", "공식", "줄임말", "표기변형", "옛이름", "영문"]
_IDX = {"mtime": None, "idx": {}, "code": {}}
_CAP = {}


class OrgError(ValueError):
    pass


# ------------------------------------------------------------------ 준비 상태 (마이그레이션 적용 여부)
def ready(conn):
    """V0002~V0005(공식 출처 칸 · '표기' 유형 · 칸 이름) 적용 여부 — 적용 전에도 기존 기능이 깨지지 않게"""
    if "v" not in _CAP:
        v2 = conn.execute("""SELECT 1 FROM information_schema.columns WHERE table_schema='cmm' AND table_name='organization'
                             AND column_name='official_src_cd'""").fetchone() is not None
        v3 = conn.execute("""SELECT 1 FROM pg_constraint WHERE conname='org_name_name_type_cd_check'
                             AND pg_get_constraintdef(oid) LIKE '%%표기''%%'""").fetchone() is not None
        _CAP["v"] = (v2, v3)
    return _CAP["v"]


def _need(conn):
    v2, v3 = ready(conn)
    if not (v2 and v3):
        raise OrgError("DB 변경(V0002~V0005)이 아직 적용되지 않았습니다 — python -m batch.db_migrate up")


def _audit(conn, entity_id, field, action, before, after, reason, user, entity="cmm.organization"):
    conn.execute("""INSERT INTO cmm.audit_log (entity_nm, entity_id, field_nm, action_cd, before_json, after_json, reason_txt, changed_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (entity, entity_id, field, action, Jsonb(before) if before is not None else None,
                  Jsonb(after) if after is not None else None, reason, user or "관리자"))


# ------------------------------------------------------------------ 찾기
def _names(conn):
    return conn.execute("""SELECT o.org_id, o.org_nm name FROM cmm.organization o WHERE o.is_active
                           UNION SELECT n.org_id, n.org_nm FROM cmm.org_name n JOIN cmm.organization o USING (org_id) WHERE o.is_active""").fetchall()


def find_exact(conn, name):
    name = (name or "").strip()
    if not name:
        return None
    r = conn.execute("""SELECT o.org_id FROM cmm.organization o WHERE o.org_nm=%s AND o.is_active
                        UNION ALL SELECT n.org_id FROM cmm.org_name n JOIN cmm.organization o USING (org_id) WHERE n.org_nm=%s AND o.is_active
                        LIMIT 1""", (name, name)).fetchone()
    if r:
        return r["org_id"]
    r = conn.execute("""SELECT s.org_id FROM cmm.org_name n JOIN cmm.organization o USING (org_id)
                        JOIN cmm.organization s ON s.org_id = o.successor_org_id AND s.is_active
                        WHERE n.org_nm=%s LIMIT 1""", (name,)).fetchone()     # 합쳐진 기관의 이름 → 이어지는 기관 (그냥 '사용 안 함'인 기관은 연결 안 함)
    return r["org_id"] if r else None


def find_key(conn, name):
    """띄어쓰기 · 법인 종류 표기만 다른 이름 → 그 기관 (서로 다른 기관이 둘 이상 걸리면 None — 자동 연결 안 함)"""
    k = match_key(name)
    hit = {r["org_id"] for r in _names(conn) if match_key(r["name"]) == k} if k else set()
    return hit.pop() if len(hit) == 1 else None


def resolve(conn, name, org_type=None, user="시스템", source=None):
    """기관명 → org_id. ① 같은 이름 ② 띄어쓰기·법인 표기만 다른 이름(그 표기를 별칭으로 남김) ③ 없으면 미확정 기관 새로 만듦"""
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name:
        return None
    oid = find_exact(conn, name)
    if oid:
        return oid
    oid = find_key(conn, name)
    if oid:
        conn.execute("""INSERT INTO cmm.org_name (org_id, org_nm, name_type_cd, is_search) VALUES (%s,%s,'표기변형',TRUE)
                        ON CONFLICT (org_nm) DO NOTHING""", (oid, name))
        _audit(conn, oid, "org_name", "등록", None, {"name": name, "type": "표기변형"}, "띄어쓰기·법인 표기만 다른 이름 — 자동 연결", user)
        return oid
    if not org_type:
        org_type = "공공기관" if re.search(
            r"보건의료정보원|중앙암등록|통계청|국가데이터처|심사평가원|심평원|공단|질병관리청", name) else "의료기관"   # 미확정 기관의 임시 유형 — 확정 때 관리자가 정함
    oid = conn.execute("INSERT INTO cmm.organization (org_nm, org_type_cd, created_by) VALUES (%s,%s,%s) RETURNING org_id",
                       (name, org_type, user)).fetchone()["org_id"]
    typ = "표기" if ready(conn)[1] else "공식"
    conn.execute("INSERT INTO cmm.org_name (org_id, org_nm, name_type_cd) VALUES (%s,%s,%s)", (oid, name, typ))
    _audit(conn, oid, None, "등록", None, {"org_nm": name, "source": source}, "처음 보는 기관명 — 미확정 (관리자 확인 필요)", user)
    return oid


# ------------------------------------------------------------------ 후보 (보여 주기만)
def _has_registry(conn):
    if "reg" not in _CAP:
        _CAP["reg"] = conn.execute("SELECT to_regclass('cmm.org_registry') t").fetchone()["t"] is not None
    return _CAP["reg"]


def _index(conn):
    """공식 기관 목록(cmm.org_registry) → 후보 찾기 색인. 목록이 바뀌면(행 수 · 마지막 변경 시각) 다시 만듦"""
    if not _has_registry(conn):
        return {}
    v = conn.execute("SELECT count(*) n, max(updated_at) m FROM cmm.org_registry").fetchone()
    key = (v["n"], v["m"])
    if _IDX["mtime"] != key:
        from batch.org_index import build_index
        recs = conn.execute("""SELECT src_cd, src_key, official_nm, full_nm, parent_nm, region_nm, kind_nm, basis_url, basis_file_nm,
                                      is_current, close_dt FROM cmm.org_registry""").fetchall()
        _IDX.update(mtime=key, idx=build_index(recs))
    return _IDX["idx"]


def official_record(conn, src, code):
    """공식 자료의 한 기록 (출처 · 코드). 공식 이름은 여기서만 가져옴 (관리자가 입력하지 않음)"""
    if not _has_registry(conn):
        return None
    return conn.execute("SELECT * FROM cmm.org_registry WHERE src_cd=%s AND src_key=%s", (src, (code or "").strip())).fetchone()


def official_candidates(conn, name, limit=8):
    from batch.org_index import candidates
    rows, how = candidates(_index(conn), name)
    out = []
    for r in rows[:limit]:
        out.append({"how": how, "src": r["출처"], "code": r["코드"], "official_nm": r["원래이름"], "suggest_nm": r["표준명"],
                    "aliases": [a for a in r["별칭"].split(";") if a], "region": r["지역"], "kind": r["종별"],
                    "basis_url": r["근거URL"], "basis_file_nm": r["기준파일"], "current": r["현재"],
                    "close_dt": str(r["폐지일"]) if r["폐지일"] else None})
    return out


def our_candidates(conn, names, exclude=None, limit=8):
    """우리 기관 중 비슷한 이름 (표준 규칙으로 다듬은 뒤 같거나 한쪽이 다른 쪽을 포함). names: 이 기관의 이름 하나 또는 여러 개"""
    keys = {k for k in (norm(n) for n in ([names] if isinstance(names, str) else names)) if len(k) >= 2}
    if not keys:
        return []
    best = {}
    for r in _names(conn):
        if r["org_id"] == exclude:
            continue
        kk = norm(r["name"])
        if not kk:
            continue
        score = max((3 if kk == k else 2 if (k in kk or kk in k) and min(len(k), len(kk)) >= 3 else 0) for k in keys)
        if score and score > best.get(r["org_id"], (0,))[0]:
            best[r["org_id"]] = (score, r["name"])
    if not best:
        return []
    rows = conn.execute("""SELECT org_id, org_nm, org_type_cd, (confirmed_dt IS NOT NULL) confirmed FROM cmm.organization
                           WHERE org_id = ANY(%s)""" if ready(conn)[0] else
                        "SELECT org_id, org_nm, org_type_cd, FALSE confirmed FROM cmm.organization WHERE org_id = ANY(%s)",
                        (list(best),)).fetchall()
    for r in rows:
        r["matched_nm"] = best[r["org_id"]][1]
        r["score"] = best[r["org_id"]][0]
    return sorted(rows, key=lambda r: (-r["score"], r["org_nm"]))[:limit]


def lookup(conn, q, limit=10):
    """등록 화면 '제공 기관' 칸 — 입력하는 동안 우리 기관(이름 일부 일치) + 공식 목록 후보"""
    q = (q or "").strip()
    if not q:
        return {"ours": [], "official": []}
    p = re.sub(r"\s", "", q).lower()
    ours = {}
    for r in _names(conn):
        if p in re.sub(r"\s", "", r["name"]).lower() and r["org_id"] not in ours:
            ours[r["org_id"]] = r["name"]
    rows = []
    if ours:
        rows = conn.execute(f"""SELECT org_id, org_nm, org_type_cd, {'(confirmed_dt IS NOT NULL)' if ready(conn)[0] else 'FALSE'} confirmed
                                FROM cmm.organization WHERE org_id = ANY(%s) ORDER BY length(org_nm), org_nm LIMIT %s""",
                            (list(ours), limit)).fetchall()
        for r in rows:
            r["matched_nm"] = ours[r["org_id"]]
    exact = find_exact(conn, q) or find_key(conn, q)
    return {"ours": rows, "exact_org_id": exact, "official": [] if exact else official_candidates(conn, q, 6)}


# ------------------------------------------------------------------ 목록 · 상세
def _ds_counts(conn):
    return {r["org_id"]: r["n"] for r in conn.execute("""SELECT v.provider_org_id org_id, count(DISTINCT v.dataset_id) n
                                                          FROM meta.dataset_version v WHERE v.provider_org_id IS NOT NULL GROUP BY 1""")}


def list_orgs(conn, status="", q=""):
    _need(conn)
    rows = conn.execute("""SELECT o.org_id, o.org_cd, o.org_nm, o.org_type_cd, o.found_type_cd, o.parent_org_id, p.org_nm parent_nm, o.official_src_cd, o.official_src_key,
                                  o.confirmed_by, o.confirmed_dt, o.is_active, o.successor_org_id, s.org_nm successor_nm,
                                  coalesce((SELECT array_agg(n.org_nm || '|' || n.name_type_cd ORDER BY n.name_type_cd, n.org_nm)
                                            FROM cmm.org_name n WHERE n.org_id = o.org_id AND n.org_nm <> o.org_nm), '{}') names,
                                  (SELECT name_type_cd FROM cmm.org_name n WHERE n.org_id = o.org_id AND n.org_nm = o.org_nm) own_type
                           FROM cmm.organization o LEFT JOIN cmm.organization p ON p.org_id = o.parent_org_id
                           LEFT JOIN cmm.organization s ON s.org_id = o.successor_org_id
                           ORDER BY (o.confirmed_dt IS NULL AND o.is_active) DESC, o.org_cd""").fetchall()
    cnt = _ds_counts(conn)
    reg = {}
    if _has_registry(conn):
        reg = {(x["src_cd"], x["src_key"]): x for x in conn.execute(
            """SELECT g.src_cd, g.src_key, g.is_current, g.close_dt, g.official_nm FROM cmm.org_registry g
               JOIN cmm.organization o ON o.official_src_cd = g.src_cd AND o.official_src_key = g.src_key""").fetchall()}
    out = []
    for r in rows:
        g = reg.get((r["official_src_cd"], r["official_src_key"]))
        r["registry"] = None if not g else {"current": g["is_current"], "close_dt": str(g["close_dt"]) if g["close_dt"] else None,
                                            "official_nm": g["official_nm"]}
        r["datasets"] = cnt.get(r["org_id"], 0)
        r["status"] = ("합쳐짐" if r["successor_org_id"] else "사용 안 함") if not r["is_active"] else "확정" if r["confirmed_dt"] else "미확정"
        r["names"] = [dict(zip(("name", "type"), x.split("|", 1))) for x in r["names"]]
        if status and r["status"] != status:
            continue
        if q and q.replace(" ", "").lower() not in (r["org_nm"] + " ".join(x["name"] for x in r["names"])).replace(" ", "").lower():
            continue
        out.append(r)
    return out


def detail(conn, org_id):
    _need(conn)
    r = next((x for x in list_orgs(conn) if x["org_id"] == org_id), None)
    if not r:
        return None
    r["all_names"] = conn.execute("""SELECT org_name_id, org_nm name, name_type_cd type, is_search FROM cmm.org_name WHERE org_id=%s
                                     ORDER BY array_position(%s::text[], name_type_cd::text), org_nm""", (org_id, NAME_TYPES)).fetchall()
    r["basis"] = conn.execute("SELECT basis_url, basis_file_nm FROM cmm.organization WHERE org_id=%s", (org_id,)).fetchone()
    r["dataset_list"] = conn.execute("""SELECT DISTINCT ON (d.dataset_id) d.dataset_id, d.dataset_cd, coalesce(s.title, d.dataset_cd) title
                                        FROM meta.dataset_version v JOIN meta.dataset d USING (dataset_id)
                                        LEFT JOIN LATERAL (SELECT title FROM srch.search_doc x WHERE x.dataset_id=d.dataset_id LIMIT 1) s ON TRUE
                                        WHERE v.provider_org_id=%s ORDER BY d.dataset_id LIMIT 50""", (org_id,)).fetchall()
    names = [r["org_nm"]] + [x["name"] for x in r["all_names"] if x["name"] != r["org_nm"]]
    seen, off = {}, []
    for n in names:                              # 이 기관의 이름마다 찾고, 같은 기록이 여러 이름으로 걸리면 '같은 이름'을 우선 표시
        for c in official_candidates(conn, n, 5):
            k = (c["src"], c["code"])
            if k not in seen:
                seen[k] = c; off.append(c)
            elif c["how"] == "같은 이름":
                seen[k]["how"] = "같은 이름"
    off.sort(key=lambda c: (c["how"] != "같은 이름", not c["current"]))
    r["candidates"] = {"ours": our_candidates(conn, names, exclude=org_id), "official": off[:8]}
    return r


def pending_count(conn):
    v2, _ = ready(conn)
    if not v2:
        return None
    return conn.execute("SELECT count(*) n FROM cmm.organization WHERE is_active AND confirmed_dt IS NULL").fetchone()["n"]


def datasets_of(conn, org_ids):
    return [r["dataset_id"] for r in conn.execute(
        """SELECT DISTINCT dataset_id FROM meta.dataset_version WHERE provider_org_id = ANY(%s)
           UNION SELECT DISTINCT v.dataset_id FROM meta.metadata_value m JOIN meta.dataset_version v USING (dataset_version_id)
           WHERE m.org_id = ANY(%s)""", (org_ids, org_ids))]


# ------------------------------------------------------------------ 확정 · 합치기 · 새로 등록
def _set_name(conn, org_id, name, typ):
    """이 기관에 이름 한 줄 (있으면 유형만 바꿈). 다른 기관이 쓰는 이름이면 오류"""
    r = conn.execute("SELECT org_id, name_type_cd FROM cmm.org_name WHERE org_nm=%s", (name,)).fetchone()
    if r and r["org_id"] != org_id:
        other = conn.execute("SELECT org_nm FROM cmm.organization WHERE org_id=%s", (r["org_id"],)).fetchone()["org_nm"]
        raise OrgError(f"'{name}' 은 이미 다른 기관('{other}', #{r['org_id']})의 이름입니다 — 같은 기관이면 '합치기'를 쓰세요")
    if r:
        if r["name_type_cd"] != typ:
            conn.execute("UPDATE cmm.org_name SET name_type_cd=%s WHERE org_nm=%s", (typ, name))
    else:
        conn.execute("INSERT INTO cmm.org_name (org_id, org_nm, name_type_cd, is_search) VALUES (%s,%s,%s,TRUE)", (org_id, name, typ))


def _free_name(conn, name, keep_id, user):
    """화면 이름(org_nm)은 DB 전체에서 하나뿐(UNIQUE). 합쳐졌거나 사용 안 함인 기관이 그 이름을 쥐고 있으면 그 기관 이름 뒤에 표시를 붙여 비켜 줌
    (그 기관의 이름 표 줄은 이미 이어지는 기관으로 옮겨졌거나 검색 제외 — 변경 이력에 남김)"""
    r = conn.execute("SELECT org_id, org_nm, successor_org_id FROM cmm.organization WHERE org_nm=%s AND NOT is_active AND org_id<>%s",
                     (name, keep_id)).fetchone()
    if r:
        new = f"{r['org_nm']} (#{r['org_id']} " + (f"→ #{r['successor_org_id']} 합침)" if r["successor_org_id"] else "사용 안 함)")
        conn.execute("UPDATE cmm.organization SET org_nm=%s, updated_at=now(), updated_by=%s WHERE org_id=%s", (new, user, r["org_id"]))
        _audit(conn, r["org_id"], "org_nm", "수정", {"org_nm": r["org_nm"]}, {"org_nm": new}, f"이름 '{name}'을 기관 #{keep_id} 표기명으로 쓰기 위해 비켜 줌", user)


FOUND = ["공공", "민간 비영리", "민간 영리"]


def found_of(conn, org_type, parent_id, given):
    """설립 구분 (12/3): 상위 기관이 있으면 상위 값 · 공공기관 → 공공 · 산업체 → 민간 영리 · 그 밖에는 관리자가 고른 값 (컨소시엄은 비워도 됨)"""
    if parent_id:
        p = conn.execute("SELECT found_type_cd FROM cmm.organization WHERE org_id=%s", (parent_id,)).fetchone()
        if p and p["found_type_cd"]:
            return p["found_type_cd"]
    if org_type == "공공기관":
        return "공공"
    if org_type == "산업체":
        return "민간 영리"
    given = (given or "").strip() or None
    if given and given not in FOUND:
        raise OrgError("설립 구분이 올바르지 않습니다")
    if not given and org_type != "컨소시엄":
        raise OrgError("설립 구분을 고르세요 (공공 / 민간 비영리 / 민간 영리)")
    return given


def confirm(conn, org_id, b, user="관리자"):
    """표기명 · 공식명 · 근거를 정하고 '확정'. b: display_nm, official_nm, official_src_cd, official_src_key, basis_url, basis_file_nm,
       org_type_cd, found_type_cd, parent_org_id, aliases [{name, type}]"""
    _need(conn)
    o = conn.execute("SELECT * FROM cmm.organization WHERE org_id=%s", (org_id,)).fetchone()
    if not o or not o["is_active"]:
        raise OrgError("사용 중인 기관이 아닙니다")
    disp = re.sub(r"\s+", " ", b.get("display_nm") or "").strip()
    src = b.get("official_src_cd") or "사람 판단"
    if not disp:
        raise OrgError("표기명을 입력하세요")
    if src not in SRC:
        raise OrgError("기준 출처가 올바르지 않습니다")
    off, rec = "", None
    if src == "사람 판단":                      # 공식 자료에 없음 → 공식 이름 없음, 근거 URL 필수
        b = dict(b, official_src_key=None, basis_file_nm=None)
        if not (b.get("basis_url") or "").strip():
            raise OrgError("공식 자료에 없는 기관은 근거 URL 이 필요합니다")
    else:                                       # 공식 이름은 공식 자료 기록에서만 — 관리자가 입력·수정하지 않음
        rec = official_record(conn, src, b.get("official_src_key"))
        if not rec:
            raise OrgError("공식 자료에서 이 기록(출처 · 코드)을 찾을 수 없습니다 — 공식 목록 후보에서 고르세요")
        off = rec["official_nm"]
        if rec["src_cd"] == "행정" and rec.get("full_nm") and re.fullmatch(KIND_ONLY, off):
            off = rec["full_nm"]     # R0-a: 행정 기관명이 종류 말뿐('의료원')이면 같은 기록의 전체기관명('대구가톨릭대학교 의료원')을 공식 이름 줄로 — '의료원' 한 단어가 이 기관에 붙지 않게
        b = dict(b, basis_file_nm=rec["basis_file_nm"], basis_url=(b.get("basis_url") or "").strip() or rec["basis_url"])
    other = find_exact(conn, disp)
    if other and other != org_id:
        raise OrgError(f"표기명 '{disp}' 은 이미 다른 기관(#{other})의 이름입니다 — 같은 기관이면 '합치기'를 쓰세요")
    old = o["org_nm"]
    _free_name(conn, disp, org_id, user)
    # 이름 정리: 예전 '공식' 줄이 새로 고른 공식 기록이 아니면 지움 (잘못 고른 공식 기록 — 이 기관의 공식 이름이 아님. 지금 표기명이던 줄은 표기변형으로 남김)
    conn.execute("""DELETE FROM cmm.org_name WHERE org_id=%s AND name_type_cd='공식' AND org_nm <> ALL(%s)""", (org_id, [disp, off, old]))
    conn.execute("""UPDATE cmm.org_name SET name_type_cd='표기변형' WHERE org_id=%s AND name_type_cd IN ('표기','공식')
                    AND org_nm <> ALL(%s)""", (org_id, [disp, off]))
    _set_name(conn, org_id, disp, "공식" if disp == off else "표기")
    if off and off != disp:
        _set_name(conn, org_id, off, "공식")
    if old not in (disp, off):
        _set_name(conn, org_id, old, "표기변형")
    for a in b.get("aliases") or []:
        n = re.sub(r"\s+", " ", (a.get("name") if isinstance(a, dict) else a) or "").strip()
        t = (a.get("type") if isinstance(a, dict) else None) or "표기변형"
        if n and n not in (disp, off) and t in NAME_TYPES[2:]:
            r = conn.execute("SELECT org_id FROM cmm.org_name WHERE org_nm=%s", (n,)).fetchone()
            if not r:
                conn.execute("INSERT INTO cmm.org_name (org_id, org_nm, name_type_cd, is_search) VALUES (%s,%s,%s,TRUE)", (org_id, n, t))
    par = b.get("parent_org_id") or None
    if par and int(par) == org_id:
        raise OrgError("자기 자신을 상위 기관으로 둘 수 없습니다")
    typ = b.get("org_type_cd") or o["org_type_cd"]
    after = dict(org_nm=disp, org_type_cd=typ, found_type_cd=found_of(conn, typ, int(par) if par else None, b.get("found_type_cd") or o.get("found_type_cd")),
                 parent_org_id=int(par) if par else None,
                 official_src_cd=src, official_src_key=(b.get("official_src_key") or "").strip() or None, basis_url=(b.get("basis_url") or "").strip() or None,
                 basis_file_nm=(b.get("basis_file_nm") or "").strip() or None, confirmed_by=user, confirmed_dt=date.today())
    conn.execute("""UPDATE cmm.organization SET org_nm=%(org_nm)s, org_type_cd=%(org_type_cd)s, found_type_cd=%(found_type_cd)s, parent_org_id=%(parent_org_id)s,
                    official_src_cd=%(official_src_cd)s, official_src_key=%(official_src_key)s, basis_url=%(basis_url)s, basis_file_nm=%(basis_file_nm)s,
                    confirmed_by=%(confirmed_by)s, confirmed_dt=%(confirmed_dt)s, updated_at=now(), updated_by=%(confirmed_by)s
                    WHERE org_id=%(id)s""", dict(after, id=org_id))
    before = {k: (str(o[k]) if o.get(k) is not None else None) for k in after}
    _audit(conn, org_id, "confirmed_dt", "수정", before, {k: (str(v) if v is not None else None) for k, v in after.items()},
           "기관 확정 (표기명 · 공식명 · 근거)", user)
    return {"org_id": org_id, "renamed": old != disp, "old_nm": old}


def merge(conn, src_id, dst_id, user="관리자", reason=""):
    """src 기관을 dst 기관으로 합침: src 를 가리키던 모든 행 → dst, src 이름들 → dst 의 표기변형, src 는 사용 안 함 (지우지 않음)"""
    if src_id == dst_id:
        raise OrgError("같은 기관입니다")
    a = conn.execute("SELECT org_id, org_nm, is_active FROM cmm.organization WHERE org_id = ANY(%s)", ([src_id, dst_id],)).fetchall()
    a = {r["org_id"]: r for r in a}
    if src_id not in a or dst_id not in a or not a[src_id]["is_active"] or not a[dst_id]["is_active"]:
        raise OrgError("사용 중인 두 기관이어야 합니다")
    fks = conn.execute("""SELECT conrelid::regclass::text t, a.attname col FROM pg_constraint k
                          JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY(k.conkey)
                          WHERE k.contype = 'f' AND k.confrelid = 'cmm.organization'::regclass
                          AND conrelid <> 'cmm.org_name'::regclass""").fetchall()
    ds = datasets_of(conn, [src_id])
    moved = {}
    for f in fks:
        extra = " AND org_id <> %s" if f["t"] == "cmm.organization" else ""      # 남는 기관 자신의 상위·이어짐이 자기 자신이 되지 않게
        args = (dst_id, src_id, dst_id) if extra else (dst_id, src_id)
        k = conn.execute(f"UPDATE {f['t']} SET {f['col']} = %s WHERE {f['col']} = %s{extra}", args).rowcount
        if k:
            moved[f"{f['t']}.{f['col']}"] = k
    conn.execute("""UPDATE cmm.org_name SET org_id=%s, name_type_cd = CASE WHEN name_type_cd IN ('표기','공식') THEN '표기변형' ELSE name_type_cd END
                    WHERE org_id=%s""", (dst_id, src_id))
    conn.execute("UPDATE cmm.organization SET is_active=FALSE, successor_org_id=%s, updated_at=now(), updated_by=%s WHERE org_id=%s",
                 (dst_id, user, src_id))
    _audit(conn, src_id, "successor_org_id", "상태변경", {"org_nm": a[src_id]["org_nm"], "is_active": True},
           {"successor": a[dst_id]["org_nm"], "successor_id": dst_id, "moved": moved}, reason or "같은 기관 — 합침", user)
    return {"moved": moved, "datasets": ds}


def create(conn, b, user="관리자"):
    """등록 화면에서 '새 기관으로 등록' — 처음부터 확정 상태로 만듦"""
    _need(conn)
    disp = re.sub(r"\s+", " ", b.get("display_nm") or "").strip()
    if not disp:
        raise OrgError("표기명을 입력하세요")
    if find_exact(conn, disp):
        raise OrgError(f"'{disp}' 은 이미 있는 기관 이름입니다 — 목록에서 고르세요")
    oid = conn.execute("INSERT INTO cmm.organization (org_nm, org_type_cd, created_by) VALUES (%s,%s,%s) RETURNING org_id",
                       (disp, b.get("org_type_cd") or "의료기관", user)).fetchone()["org_id"]
    _audit(conn, oid, None, "등록", None, {"org_nm": disp}, "새 기관 등록 (등록 화면)", user)
    raw = re.sub(r"\s+", " ", b.get("raw_nm") or "").strip()
    al = list(b.get("aliases") or [])
    if raw and raw != disp:
        al.append({"name": raw, "type": "표기변형"})
    confirm(conn, oid, dict(b, aliases=al), user)
    return oid
