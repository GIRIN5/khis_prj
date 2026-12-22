// 데이터셋·논문 공통 카드 (검색 결과 · 상세 · AI 답변 · 문서 작성 추천에서 함께 씀)
import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../router";
import { useCart } from "../store";
import { Badge, Btn, Empty, Icon, Overlay, Pager, safeUrl } from "./ui";
import { on, SOON } from "../features";

export const fmtN = (v) => (v === null || v === undefined || v === "" ? "-" : Number(v).toLocaleString());
export const period = (s, e) => (s ? `${String(s).slice(0, 4)} ~ ${e ? String(e).slice(0, 4) : ""}` : "-");

export const dsLink = (d) => `/dataset/${d.dataset_id}${d.offering_id ? `?o=${d.offering_id}` : ""}`;

/** 검색 API v1 카드(API-01) → 화면 카드가 쓰는 이름 (DatasetCard 는 AI 답변·문서 추천 등 v2 화면과 같이 씀, 11/24) */
export const fromV1 = (x) => ({
  ...x, org_name: x.organization, catalog_title: x.catalog, keywords: x.keywords || [],
  temporal_start: x.period?.start_year, temporal_end: x.period?.end_year, period_txt: x.period?.text,
  same_data_cnt: x.same_data_count, table_cnt: x.table_count, paper_cnt: x.paper_count, paper_reviewed_cnt: x.paper_reviewed_count, view_cnt: x.view_count,
  updated_norm: x.updated, access_type: x.apply_type,
});

/** 제공 창구 코드 → 화면 이름 — 12/21부터 1차 화면은 API channel_name(코드표 APPLY_CHANNEL)을 씀. 이 표는 1차 밖 화면(포털 소개 · 데이터 맵)에만 남음 */
export const CHANNEL_KO = { 의데중: "의료데이터 중심병원", 보빅: "보건의료 빅데이터 플랫폼", 공공직접: "공공기관 직접 제공", "K-CURE": "K-CURE", Agent: "협력 병원(CDM)" };
/** 키워드 칩 (12/1): 누르면 그 키워드로 데이터셋 검색(API-01 q). 카드 · 상세 공용 — 카드 클릭(상세 이동)과 겹치지 않게 전파 막음 */
export function KwChip({ k }) {
  const run = (e) => { e.stopPropagation(); go(`/search?tab=dataset&q=${encodeURIComponent(k)}`); };
  return <a className="tagchip kwlink" role="button" tabIndex={0} title={`'${k}' 데이터셋 검색`} onClick={run}
    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); run(e); } }}>#{k}</a>;
}
const kwOf = (d) => (Array.isArray(d.keywords) ? d.keywords : String(d.keywords || "").split(",")).map((x) => x.trim()).filter((x) => x && x !== d.title).slice(0, 4);

/** 검색 결과 카드 (의정원 프로토타입 카드 구성: 구분·기관 / 제목 / 기관·수집기간 / 키워드 / 창구·논문·갱신 + 오른쪽 버튼) */
/** 표형 결과 (11/30) — 의정원 프로토타입 '표로 보기'와 같은 열: 데이터셋명 · 기관명 · 수집기간 · 최종 업데이트 · 키워드 · 신청 */
export function DatasetTable({ items }) {
  return (
    <div className="ds-table"><table>
      <thead><tr><th>데이터셋명</th><th>기관명</th><th>수집기간</th><th>최종 업데이트</th><th>키워드</th><th>신청</th></tr></thead>
      <tbody>{items.map((d) => {
        const kws = kwOf(d);
        return (
          <tr key={d.offering_id || d.dataset_id} onClick={() => go(dsLink(d))}>
            <td className="t"><a>{d.title}</a></td>
            <td className="nowrap">{d.org_name || "-"}</td>
            <td className="nowrap">{period(d.temporal_start, d.temporal_end)}</td>
            <td className="nowrap">{d.updated_norm || "-"}</td>
            <td className="kw"><span title={kws.join(", ")}>{kws.length ? kws.slice(0, 4).join(", ") : "-"}</span></td>
            <td onClick={(e) => e.stopPropagation()}><Btn size="sm" icon="doc" onClick={() => go(dsLink(d))}>신청안내</Btn></td>
          </tr>);
      })}</tbody>
    </table></div>
  );
}

export function DatasetCard({ d }) {
  const { has, toggle } = useCart();
  const inCart = has(d.dataset_id);
  const kws = kwOf(d);
  return (
    <div className="dcard dcard2 dcard3" onClick={() => go(dsLink(d))}>
      <div className="body">
        <div className="top">
          {d.provider_type && <Badge>{d.provider_type}</Badge>}   {/* 12/18 제공 유형(단독 · 결합 · 공통) */}
          {(d.categories?.length ? d.categories : [d.category]).map((c) => <Badge key={c} tone={`cat-${c}`}>{c}</Badge>)}
          {(d.badges || []).map((b) => <Badge key={b} tone="new">{b}</Badge>)}   {/* 12/21 신규 배지 (API-01 badges) */}
        </div>
        <div className="ttl">{d.title}</div>
        <div className="sub"><Icon n="hub" />{d.org_name || "-"} · 수집 기간 {period(d.temporal_start, d.temporal_end)}{d.persons ? ` · 대상자 ${fmtN(d.persons)}명` : ""}</div>
        {kws.length > 0 && <div className="kws">{kws.map((k) => <KwChip key={k} k={k} />)}</div>}
        {d.summary && <div className="dsum">{d.summary}</div>}
      </div>
      {/* 아래 줄은 가는 선으로 나눔 (12/9) · 관련 논문 수는 카드에서 뺌 — 카드의 중심은 데이터셋 (12/9) */}
      <div className="dc-foot">
        <div className="meta2">
          <span>조회 <b>{fmtN(d.view_cnt || 0)}</b></span>
          {/* 업데이트 날짜는 카드에서 뺌 (12/1: 원천 값에 갱신일 · 수집 종료일 · 작성 기준일이 섞여 있어 오해 소지, 상세에만 참고로 둠) */}
          {d.channel_name && <span className="ch">신청 창구 <b>{d.channel_name}</b></span>}
        </div>
        <div className="dc-side" onClick={(e) => e.stopPropagation()}>
          {on("apply") ? <Btn size="sm" icon={inCart ? "check" : "cart"} onClick={() => toggle({ dataset_id: d.dataset_id, title: d.title, org_nm: d.org_name })}>{inCart ? "담음" : "담기"}</Btn>
            : <Btn size="sm" icon="cart" className="soon" disabled title={SOON}>담기</Btn>}
        </div>
      </div>
    </div>
  );
}

/** 연구자 카드 / 칩 / 상세 창 */
export function ResearcherCard({ r, onOpen }) {
  return (
    <div className="rs-card" onClick={() => onOpen?.(r.researcher_id)}>
      <div className="row"><b>{r.name}</b><span className="spacer" /><span className="n">{r.n}<small>편</small></span></div>
      <div className="muted small">{r.org || "-"}</div>
      {r.datasets?.length > 0 && <div className="small mt">사용 데이터 {r.datasets.map((d) => <span key={d.dataset_id} className="ds">{d.title}</span>)}</div>}
    </div>
  );
}

export function ResearcherChips({ rows, onOpen }) {
  return <div className="rs-chips">{rows.map((r) => (
    <a key={r.researcher_id} onClick={() => onOpen?.(r.researcher_id)}><b>{r.name}</b>{r.org && <span>{r.org}</span>}<em>{r.n}편</em></a>))}</div>;
}

/** 연구자 팝업 (12/1): 이 연구자가 이 포털 데이터로 연구했다고 판정된 논문 — 각 논문은 연구정보 결과와 같은 칸(제목 → 원문, 저자 → 그 연구자) */
export function ResearcherDrawer({ id, onClose }) {
  const [cur, setCur] = useState(id);
  const [r, setR] = useState(null);
  useEffect(() => { setCur(id); }, [id]);
  useEffect(() => { setR(null); api(`/api/v2/researchers/${cur}`).then(setR).catch(() => setR({ error: true })); }, [cur]);
  return (
    <Overlay onClose={onClose} center>
      <div className="rs-pop">
        <button className="x-btn" onClick={onClose}>✕</button>
        {!r ? <Empty>불러오는 중…</Empty> : r.error ? <Empty>연구자를 찾을 수 없습니다</Empty> : (
          <>
            <div className="rs-name">{r.name}{r.orcid && <a className="orcid" href={`https://orcid.org/${r.orcid}`} target="_blank" rel="noreferrer">ORCID</a>}</div>
            <div className="muted">{(r.orgs || []).slice(0, 3).join(" · ") || "소속 정보 없음"}</div>
            <div className="rs-stat"><b>{r.linked_cnt}</b>편 · 이 포털 데이터로 연구했다고 판정된 논문</div>
            {r.datasets.length > 0 && <><h4>연구에 쓴 데이터</h4><div className="rs-ds">{r.datasets.map((d) => (
              <a key={d.dataset_id} onClick={() => { onClose(); go(`/dataset/${d.dataset_id}`); }}>{d.title}</a>))}{/* 12/21 편수 뺌 — 논문 하나가 여러 데이터를 써서 합이 총 편수와 안 맞음. 많이 쓴 순서는 그대로 */}</div></>}
            <h4>논문 {r.linked_cnt > r.papers.length ? `(최근 ${r.papers.length}편)` : `${r.papers.length}편`}</h4>
            <div className="plist2">{r.papers.map((p) => <PaperCard key={`${p.source}-${p.pmid}`} p={p} onAuthor={(x) => x !== cur && setCur(x)} />)}</div>
            <div className="muted small mt">논문에 적힌 이름 · 소속 · ORCID로 묶은 결과라 동명이인이 섞이거나 한 사람이 나뉠 수 있습니다.</div>
          </>
        )}
      </div>
    </Overlay>
  );
}

/** 데이터셋 관련 연구 팝업 (12/21 대화형 AI '관련 연구 n편'): 이 데이터로 연구했다고 판정된 논문 전체 — 10편씩, 주요 연구자 · 저자를 누르면 연구자 팝업 */
export function DatasetPapersPop({ d, onClose, onWho }) {
  const [page, setPage] = useState(1);
  const [r, setR] = useState(null);
  useEffect(() => { setR(null); api(`/api/v2/datasets/${d.dataset_id}/papers?offset=${(page - 1) * 10}&limit=10`).then(setR).catch(() => setR({ error: true })); }, [d.dataset_id, page]);
  const total = r?.counts?.total ?? d.paper_total ?? 0;
  return (
    <Overlay onClose={onClose} center>
      <div className="rs-pop ds-pop">
        <button className="x-btn" onClick={onClose}>✕</button>
        <div className="ds-pop-k">관련 연구</div>
        <div className="rs-name">{d.title}</div>
        {d.org_name && <div className="muted">{d.org_name}</div>}
        <div className="rs-stat"><b>{Number(total).toLocaleString()}</b>편 · 이 데이터로 연구했다고 판정된 논문</div>
        {d.researchers?.length > 0 && <><h4>주요 연구자</h4><div className="rs-ds">{d.researchers.map((x) => (
          <a key={x.researcher_id} title={x.org || ""} onClick={() => onWho(x.researcher_id)}>{x.name} <span>{x.n}편</span></a>))}</div></>}
        <h4>논문</h4>
        {!r ? <Empty>불러오는 중…</Empty> : r.error ? <Empty>논문을 불러오지 못했습니다</Empty> : (
          <div className="plist2">{r.items.map((p) => <PaperCard key={`${p.source}-${p.pmid}`} p={p} self={d.dataset_id} onAuthor={onWho} />)}</div>)}
        <Pager page={page} total={total} size={10} onGo={(n) => { setPage(n); document.querySelector(".ds-pop")?.scrollTo({ top: 0, behavior: "smooth" }); }} />
        <div className="ds-pop-f"><a onClick={() => { onClose(); go(`/dataset/${d.dataset_id}`); }}>데이터셋 상세 보기 →</a></div>
      </div>
    </Overlay>
  );
}

/** 논문 출처 링크: PubMed(PMID) / KCI(논문 ID 'ART…') */
export const KCI_URL = (id) => `https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=${id}`;
export const isKci = (p) => p.source === "KCI" || String(p.pmid || "").startsWith("ART");
function SourceLink({ p }) {
  return isKci(p)
    ? <a href={KCI_URL(p.pmid)} target="_blank" rel="noreferrer">KCI</a>
    : <a href={`https://pubmed.ncbi.nlm.nih.gov/${p.pmid}/`} target="_blank" rel="noreferrer">PubMed</a>;   // PubMed·KCI 같은 방식으로 — PMID 번호는 표시 안 함 (11/30)
}

/** 데이터셋 ↔ 논문 연결 표시 (11/19): 담당자가 승인한 것 '검수 완료', 나머지 '자동 분류' + 판정 근거 */
function LinkMark({ p }) {
  if (p.checked === undefined) return null;
  return (
    <div className="pm">
      {p.checked
        ? <Badge tone="info" title="담당자가 확인한 연결">검수 완료</Badge>
        : <Badge title="검색식·규칙·AI로 자동 분류한 연결 — 틀릴 수 있음">자동 분류</Badge>}
      {p.reason && <details style={{ display: "inline-block", marginLeft: 6 }}><summary className="muted" style={{ cursor: "pointer" }}>판정 근거</summary>
        <div className="muted" style={{ whiteSpace: "pre-wrap", fontSize: 12.5 }}>{p.reason}</div></details>}
    </div>
  );
}

/** 논문 원문 주소 (12/1): 논문 상세 화면은 잠시 끄고 원문(PubMed · KCI)으로 바로 연결 */
export const paperUrl = (p) => {
  const id = typeof p === "object" ? p.pmid : p;
  return (typeof p === "object" && safeUrl(p.url)) || (String(id || "").startsWith("ART") ? KCI_URL(id) : `https://pubmed.ncbi.nlm.nih.gov/${id}/`);
};
export const openPaperUrl = (p) => window.open(paperUrl(p), "_blank", "noopener");

/** 저자 소속: 표준 기관명(org) 우선, 없으면 소속 원문에서 기관 이름 부분만 */
const affShort = (a) => {
  if (a.org) return a.org;
  const parts = (a.aff || "").split(/[,/;]/).map((t) => t.trim()).filter(Boolean);
  return (parts.find((t) => /universit|hospital|institut|center|centre|college|agency|대학|병원|센터|연구원|청$/i.test(t)) || parts[0] || "").slice(0, 40);
};

/** 저자 줄 (12/1, 의정원 프로토타입 방식): "제1저자 (소속), 제2저자, et al." — 이름을 누르면 그 연구자의 포털 데이터 활용 논문 */
export function AuthorLine({ p, onAuthor, n = 2 }) {
  const au = (p.authors || []).slice(0, n);
  if (!au.length) return null;
  const more = (p.author_cnt || 0) > au.length;
  const name = (a, i) => {
    const label = <>{a.name}{i === 0 && affShort(a) && <span className="aff"> ({affShort(a)})</span>}</>;
    return a.rid && onAuthor
      ? <a key={i} className="au-link" title="이 연구자의 논문 보기" onClick={(e) => { e.stopPropagation(); onAuthor(a.rid); }}>{label}</a>
      : <span key={i}>{label}</span>;
  };
  return <span className="au">{au.map((a, i) => <span key={i}>{i > 0 && ", "}{name(a, i)}</span>)}{more && ", et al."}</span>;
}

/** 논문 한 편 (12/7 통일 — 연구정보 · 데이터셋 상세 같은 모양)
 *  제목(원문 새 창) + 출처 글자 배지 / 국문·영문 제목 / AI 요약 / 저자 · 학술지 · 연도 / 사용 데이터(상세에서는 self 를 빼고 '함께 쓴 데이터') */
export function PaperCard({ p, onAuthor, right, self }) {
  const all = p.datasets || [];
  const ds = self != null ? all.filter((d) => String(d.dataset_id) !== String(self)) : all;
  const label = self != null ? "함께 쓴 데이터" : "사용 데이터";
  return (
    <div className="pcard pcard2">
      <div className="pt"><a href={paperUrl(p)} target="_blank" rel="noreferrer">{p.title}</a></div>
      {p.title_en && p.title_en !== p.title && <div className="pt2">{p.title_en}</div>}
      {p.ai_summary && <div className="ps"><span className="ai-tag">AI 요약</span>{p.ai_summary}</div>}
      <div className="pfoot">{/* 저자 · 학술지 · 사용 데이터는 가는 선 아래로 (12/9) */}
      <div className="pm"><AuthorLine p={p} onAuthor={onAuthor} />{(p.authors || []).length > 0 && " · "}{[p.journal, p.pub_year].filter(Boolean).join(" · ")}
        <span className="src">{isKci(p) ? "KCI" : "PubMed"}</span></div>{/* 12/21 출처 배지: 제목 끝 → 학술지 · 연도 오른쪽 */}
      {(ds.length > 0 || (self == null && p.dataset_title)) && <div className="pd">{label} {ds.slice(0, 3).map((d, i) => (
        <span key={d.dataset_id}>{i > 0 && ", "}<a className="ds" onClick={() => go(`/dataset/${d.dataset_id}`)}>{d.title}</a></span>))}
        {ds.length > 3 && <span className="muted"> 외 {ds.length - 3}</span>}{self == null && p.dataset_title && <span className="ds">{p.dataset_title}</span>}</div>}
      </div>
      {right}
    </div>
  );
}

/** 관리자 화면(논문 연결 검수)에서만 씀 — 이용자 화면의 논문 상세는 /paper/{id} 화면 (11/26) */
export function PaperDrawer({ pmid, onClose }) {
  const [a, setA] = useState(null);
  useEffect(() => { setA(null); api(`/api/v2/papers/${pmid}`).then(setA).catch(() => setA({ error: true })); }, [pmid]);
  return (
    <Overlay onClose={onClose}>
      <div className="drawer" style={{ width: 640 }}>
        <button className="x-btn" onClick={onClose}>✕</button>
        {!a ? <Empty>불러오는 중…</Empty> : a.error ? <Empty>논문을 찾을 수 없습니다</Empty> : (
          <>
            <div className="row"><Badge tone="info">{isKci(a) ? "KCI" : "PubMed"}</Badge>{(a.pub_types || []).slice(0, 2).map((t) => <Badge key={t}>{t}</Badge>)}</div>
            <h3 style={{ margin: "10px 0 6px", lineHeight: 1.4 }}>{a.title}</h3>
            {a.title_en && <div className="muted" style={{ marginBottom: 6 }}>{a.title_en}</div>}
            <div className="muted">{a.journal} · {a.pub_date || a.pub_year}{a.doi ? ` · DOI ${a.doi}` : ""}</div>
            <div className="mt" style={{ fontSize: 13 }}>
              {a.authors.slice(0, 8).map((x) => <span key={x.seq} className="tagchip" title={(x.affiliations || [])[0]}>{x.name}{x.orcid ? " · ORCID" : ""}</span>)}
              {a.authors.length > 8 && <span className="muted"> 외 {a.authors.length - 8}명</span>}
            </div>
            {a.datasets.length > 0 && (
              <div className="callout mt"><b>이 논문이 사용한 포털 데이터</b>
                {a.datasets.map((d) => <div key={d.dataset_id}><a onClick={() => { onClose(); go(`/dataset/${d.dataset_id}`); }}>{d.title} ({d.org_name})</a></div>)}
              </div>
            )}
            <h4>초록</h4>
            <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.7, fontSize: 13.5 }}>{a.abstract || "초록 없음"}</div>
            {(a.mesh || []).length > 0 && <><h4>MeSH</h4>{a.mesh.slice(0, 20).map((m) => <span key={m.descriptor || m} className="tagchip">{m.descriptor || m}</span>)}</>}
            <div className="row mt2">
              {isKci(a)
                ? <a className="btn sm" href={KCI_URL(a.pmid)} target="_blank" rel="noreferrer"><Icon n="ext" />KCI에서 보기</a>
                : <a className="btn sm" href={`https://pubmed.ncbi.nlm.nih.gov/${a.pmid}/`} target="_blank" rel="noreferrer"><Icon n="ext" />PubMed에서 보기</a>}
              {a.doi && <a className="btn sm" href={`https://doi.org/${a.doi}`} target="_blank" rel="noreferrer"><Icon n="link" />원문(DOI)</a>}
            </div>
          </>
        )}
      </div>
    </Overlay>
  );
}

export function YearBars({ rows }) {
  if (!rows?.length) return null;
  const max = Math.max(...rows.map((r) => r.n));
  return (
    <div>
      <div className="ybars">{rows.map((r) => <div key={r.y} title={`${r.y}년 ${r.n}편`} style={{ height: `${(r.n / max) * 100}%` }} />)}</div>
      <div className="ybars-l">{rows.map((r) => <span key={r.y}>{String(r.y).slice(2)}</span>)}</div>
    </div>
  );
}

/** AI 답변 속 이름에 링크: 등록된 데이터셋명·논문 제목과 글자가 정확히 같을 때만 (의정원 설명서 A-08) */
export function Linkified({ text, datasets = [], papers = [], onPaper }) {
  if (!text) return null;
  const items = [...datasets.map((d) => ({ s: d.title, ds: d })), ...papers.map((p) => ({ s: p.title, p }))]
    .filter((x) => x.s && x.s.length >= 4).sort((a, b) => b.s.length - a.s.length);
  let parts = [text];
  items.forEach((it) => {
    parts = parts.flatMap((part) => {
      if (typeof part !== "string" || !part.includes(it.s)) return [part];
      const seg = part.split(it.s);
      return seg.flatMap((x, i) => (i < seg.length - 1 ? [x, it] : [x]));
    });
  });
  return parts.map((p, i) => {
    if (typeof p === "string") return <span key={i}>{p}</span>;
    if (p.ds) return <a key={i} onClick={() => go(`/dataset/${p.ds.dataset_id}`)}>{p.s}</a>;
    return <a key={i} onClick={() => onPaper?.(p.p.pmid)}>{p.s}</a>;
  });
}
