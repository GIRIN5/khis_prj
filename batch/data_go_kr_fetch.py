"""
공공데이터포털(data.go.kr) Open API 조회 도구

사용 전
  pip install requests openpyxl
  set DATA_GO_KR_KEY=발급받은_인증키        (Windows CMD)
  $env:DATA_GO_KR_KEY="발급받은_인증키"     (PowerShell)
  ※ 인증키는 '일반 인증키(Decoding)' 쪽을 넣으세요. Encoding 키를 넣어도 자동으로 풀어서 씁니다.

예시
  1) 일반 Open API (XML/JSON 모두 처리, 페이지 자동 순회)
     python data_go_kr_fetch.py --url "https://apis.data.go.kr/B551182/hospInfoServicev2/getHospBasisList" ^
         --param sidoCd=210000 --rows 100 --max-pages 5 --out 병원목록.xlsx

  2) 파일데이터 API (api.odcloud.kr, 활용신청 화면의 'uddi:...' 주소)
     python data_go_kr_fetch.py --url "https://api.odcloud.kr/api/15xxxxxx/v1/uddi:xxxxxxxx" --odcloud --out 결과.csv

  3) 응답 구조만 먼저 보고 싶을 때
     python data_go_kr_fetch.py --url "..." --rows 3 --max-pages 1 --raw
"""
import argparse, csv, json, os, sys, time
import defusedxml.ElementTree as ET  # 외부 XML 안전하게 읽기 (시큐어코딩 12/22)
from urllib.parse import unquote

import requests


def get_key(cli_key):
    key = cli_key or os.environ.get("DATA_GO_KR_KEY")
    if not key:
        sys.exit("인증키가 없습니다. --key 로 넣거나 DATA_GO_KR_KEY 환경변수를 설정하세요.")
    # Encoding 키(%2B 등 포함)를 넣었으면 풀어서 사용 → requests가 다시 한 번만 인코딩
    return unquote(key) if "%" in key else key


# ---------- 응답 해석 ----------
def _xml_items(text):
    root = ET.fromstring(text)
    code = root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
    msg = root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg")
    if code and code not in ("00", "0", "000", "INFO-000"):
        raise RuntimeError(f"API 오류 {code}: {msg}")
    total = root.findtext(".//totalCount")
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    return items, int(total) if total and total.isdigit() else None


def _json_items(obj):
    # 일반 Open API: response.header / response.body.items.item
    if "response" in obj:
        hdr = obj["response"].get("header", {})
        code = str(hdr.get("resultCode", "00"))
        if code not in ("00", "0", "000"):
            raise RuntimeError(f"API 오류 {code}: {hdr.get('resultMsg')}")
        body = obj["response"].get("body", {}) or {}
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item", [])
        if isinstance(items, dict):
            items = [items]
        return items, body.get("totalCount")
    # 파일데이터(odcloud): data / totalCount
    if "data" in obj:
        return obj["data"], obj.get("totalCount") or obj.get("matchCount")
    # 그 외 형태: 리스트가 처음 나오는 곳을 사용
    for v in obj.values():
        if isinstance(v, list):
            return v, None
    return [obj], 1


def parse(resp):
    text = resp.text.strip()
    if text.startswith("<"):
        if "SERVICE_KEY_IS_NOT_REGISTERED" in text or "SERVICE KEY IS NOT REGISTERED" in text:
            raise RuntimeError("등록되지 않은 인증키입니다. (활용신청 승인 후 1~2시간 뒤 반영되는 경우가 많습니다)")
        return _xml_items(text)
    return _json_items(resp.json())


# ---------- 조회 ----------
def fetch(url, key, params, rows, max_pages, odcloud, sleep):
    s = requests.Session()
    out, page = [], 1
    while True:
        p = dict(params)
        p["serviceKey"] = key
        if odcloud:
            p.update(page=page, perPage=rows, returnType="JSON")
        else:
            p.setdefault("_type", "json")          # JSON 지원 API는 JSON으로, 아니면 XML로 와도 처리
            p.setdefault("type", "json")
            p.update(pageNo=page, numOfRows=rows)
        for attempt in range(3):
            try:
                r = s.get(url, params=p, timeout=30)
                if 400 <= r.status_code < 500:
                    # 4xx는 재시도해도 같음 → 서버가 준 사유를 그대로 보여주고 종료
                    sys.exit(
                        f"요청 거절 HTTP {r.status_code}\n----- 응답 원문 -----\n{r.text[:800]}\n"
                        "-----\n403/401이면 대부분: ①이 API를 활용신청하지 않았거나 ②승인 직후라 아직 반영 전(1~2시간)"
                        " ③요청주소(End Point)가 신청한 API와 다름"
                    )
                r.raise_for_status()
                break
            except requests.RequestException as e:
                if attempt == 2:
                    raise
                print(f"  재시도 {attempt + 1}: {e}")
                time.sleep(2)
        items, total = parse(r)
        out.extend(items)
        print(f"  {page}페이지: {len(items)}건 (누적 {len(out)} / 전체 {total if total is not None else '?'})")
        if not items or len(items) < rows:
            break
        if total is not None and len(out) >= int(total):
            break
        if max_pages and page >= max_pages:
            break
        page += 1
        time.sleep(sleep)
    return out, r


# ---------- 저장 ----------
def save(rows, path):
    if not rows:
        print("저장할 데이터가 없습니다.")
        return
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    if path.lower().endswith(".xlsx"):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(cols)
        for r in rows:
            ws.append([("" if r.get(c) is None else str(r.get(c))) for c in cols])
        wb.save(path)
    elif path.lower().endswith(".json"):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
    else:  # csv (엑셀에서 한글 안 깨지게 utf-8-sig)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    print(f"저장: {path} ({len(rows)}건, {len(cols)}개 항목)")


def main():
    ap = argparse.ArgumentParser(description="공공데이터포털 Open API 조회")
    ap.add_argument("--url", required=True, help="요청주소 (활용신청 상세의 End Point + 오퍼레이션)")
    ap.add_argument("--key", help="인증키 (없으면 DATA_GO_KR_KEY 환경변수)")
    ap.add_argument("--param", action="append", default=[], help="추가 요청변수 이름=값 (여러 번 가능)")
    ap.add_argument("--rows", type=int, default=100, help="한 페이지 건수 (기본 100)")
    ap.add_argument("--max-pages", type=int, default=0, help="최대 페이지 수 (0 = 끝까지)")
    ap.add_argument("--odcloud", action="store_true", help="파일데이터 API(api.odcloud.kr) 방식")
    ap.add_argument("--sleep", type=float, default=0.2, help="페이지 사이 대기 초")
    ap.add_argument("--out", default="result.csv", help="저장 파일 (.csv / .xlsx / .json)")
    ap.add_argument("--raw", action="store_true", help="마지막 응답 원문 앞부분 출력")
    a = ap.parse_args()

    params = {}
    for kv in a.param:
        k, _, v = kv.partition("=")
        params[k] = v
    if "odcloud.kr" in a.url:
        a.odcloud = True

    rows, last = fetch(a.url, get_key(a.key), params, a.rows, a.max_pages, a.odcloud, a.sleep)
    if a.raw:
        print("----- 응답 원문(앞 1500자) -----")
        print(last.text[:1500])
    save(rows, a.out)


if __name__ == "__main__":
    main()
