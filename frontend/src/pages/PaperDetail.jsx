// 논문 상세 (11/26) — 검색·데이터셋 상세·AI 답변에서 논문을 누르면 이 화면으로 이동. API: GET /api/v2/papers/{id}
// 구성은 PubMed 상세와 같게: 제목 → 저자(이름 버튼 · 소속 펼치기) → 서지(학술지·권호·ID) → 초록 → 키워드 · 이해상충 · 저작권 → 논문 종류 · MeSH
// (PubMed 의 비슷한 논문·인용·참고문헌 같은 연관 목록은 넣지 않음)
import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../router";
import { Badge, Empty, Icon, Spinner } from "../components/ui";
import { KCI_URL, isKci } from "../components/Catalog";

/** 초록: 'OBJECTIVES: …' 처럼 소제목이 붙은 줄은 소제목을 굵게 */
function Abstract({ text }) {
  if (!text) return <span className="muted">초록 없음</span>;
  return text.split("\n").filter((x) => x.trim()).map((line, i) => {
    const m = line.match(/^([A-Z][A-Za-z &/,-]{2,40}):\s+(.*)$/s);
    return <p key={i} className="abs-p">{m ? <><b>{m[1].charAt(0) + m[1].slice(1).toLowerCase()}:</b> {m[2]}</> : line}</p>;
  });
}

export default function PaperDetail({ route }) {
  const id = decodeURIComponent(route.parts[1] || "");
  const [a, setA] = useState(null);
  const [affOpen, setAffOpen] = useState(false);
  const [pick, setPick] = useState(null);        // 이름 버튼을 누른 저자 → 그 저자 소속만 강조
  useEffect(() => { setA(null); setAffOpen(false); setPick(null); api(`/api/v2/papers/${encodeURIComponent(id)}`).then(setA).catch(() => setA({ error: true })); }, [id]);
  if (!a) return <div className="content"><Empty><Spinner /> 불러오는 중…</Empty></div>;
  if (a.error) return <div className="content"><Empty title="논문을 찾을 수 없습니다" /></div>;
  const kci = isKci(a);
  // 소속 번호 매기기 (PubMed 처럼 같은 소속은 같은 번호)
  const affs = [];
  const au = (a.authors || []).map((x) => {
    const nums = (x.affiliations || []).filter(Boolean).map((f) => { let k = affs.indexOf(f); if (k < 0) { affs.push(f); k = affs.length - 1; } return k + 1; });
    return { ...x, nums };
  });
  const mine = pick != null ? new Set(au.find((x) => x.seq === pick)?.nums || []) : null;
  const bib = [a.volume && `${a.volume}권`, a.issue && `${a.issue}호`, a.pages].filter(Boolean).join(" ");
  const ids = [!kci && ["PMID", a.pmid], kci && ["KCI", a.pmid], a.pmcid && ["PMCID", a.pmcid], a.doi && ["DOI", a.doi]].filter(Boolean);
  const mesh = a.mesh || [];
  return (
    <>
      <section className="dhero"><div className="dhero-in">
        <div className="crumbs"><a onClick={() => go("/home")}>홈</a> › <a onClick={() => history.back()}>검색</a> › 논문 상세</div>
        <div className="row"><Badge tone="info">{kci ? "KCI" : "PubMed"}</Badge></div>
        <div className="paper-cite">{a.journal}{a.pub_date || a.pub_year ? ` · ${a.pub_date || a.pub_year}` : ""}{bib ? ` · ${bib}` : ""}</div>
        <h1 className="paper-h">{a.title}</h1>
        {a.title_en && a.title_en !== a.title && <div className="muted" style={{ fontSize: 16 }}>{a.title_en}</div>}
        {au.length > 0 && <div className="au-row">
          {au.map((x) => (
            <button key={x.seq} type="button" className={`au-btn ${pick === x.seq ? "on" : ""}`}
              onClick={() => { setPick(pick === x.seq ? null : x.seq); setAffOpen(true); }}>
              {x.name}{x.equal_contrib ? " #" : ""}{x.nums.length > 0 && <sup>{x.nums.join(" ")}</sup>}
            </button>))}
        </div>}
        {affs.length > 0 && <div className="aff-box">
          <a className="aff-tog" onClick={() => { setAffOpen(!affOpen); if (affOpen) setPick(null); }}>소속 {affOpen ? "접기 ▴" : `펼치기 ▾ (${affs.length})`}</a>
          {affOpen && <ol className="aff-list">{affs.map((f, i) => <li key={i} className={mine && !mine.has(i + 1) ? "dim" : ""}>{f}</li>)}</ol>}
          {affOpen && au.some((x) => x.equal_contrib) && <div className="muted small"># 동등 기여 저자</div>}
        </div>}
        <div className="paper-ids">{ids.map(([k, v]) => <span key={k}><b>{k}</b> {v}</span>)}</div>
      </div></section>

      <div className="content">
        <div className="dlayout d2">
          <div>
            <div className="card"><h3>초록</h3><div className="abs"><Abstract text={a.abstract} /></div>
              {(a.keywords || []).length > 0 && <div className="mt"><b>Keywords:</b> {a.keywords.join("; ")}</div>}
              {a.copyright && <div className="muted small mt">{a.copyright}</div>}
            </div>
            {a.coi && <div className="card"><h3>이해상충 고지</h3><div>{a.coi}</div></div>}
            {((a.pub_types || []).length > 0 || mesh.length > 0) && <div className="card"><h3>분류</h3>
              {(a.pub_types || []).length > 0 && <><h4>논문 종류</h4>{a.pub_types.map((t) => <span key={t} className="tagchip">{t}</span>)}</>}
              {mesh.length > 0 && <><h4>MeSH 주제어 <span className="muted small">* 핵심 주제 · / 세부 주제</span></h4>
                <ul className="mesh-list">{mesh.flatMap((m) => (m.qualifiers?.length ? [...m.qualifiers].sort() : [null]).map((q) => (
                  <li key={m.descriptor + (q || "")}>{m.descriptor}{m.major ? "*" : ""}{q ? ` / ${q}` : ""}</li>)))}</ul></>}
            </div>}
          </div>
          <div className="sticky-side">
            <div className="side-card"><h4>원문 보기</h4>
              <div style={{ display: "grid", gap: 8 }}>
                {kci ? <a className="btn w100" href={KCI_URL(a.pmid)} target="_blank" rel="noreferrer"><Icon n="ext" />KCI에서 보기</a>
                  : <a className="btn w100" href={`https://pubmed.ncbi.nlm.nih.gov/${a.pmid}/`} target="_blank" rel="noreferrer"><Icon n="ext" />PubMed에서 보기</a>}
                {a.pmcid && <a className="btn w100" href={`https://pmc.ncbi.nlm.nih.gov/articles/${a.pmcid}/`} target="_blank" rel="noreferrer"><Icon n="ext" />전문 무료 보기 (PMC)</a>}
                {a.doi && <a className="btn w100" href={`https://doi.org/${a.doi}`} target="_blank" rel="noreferrer"><Icon n="link" />출판사 원문 (DOI)</a>}
              </div>
            </div>
            <div className="side-card"><h4>이 논문이 사용한 포털 데이터</h4>
              {a.datasets.length ? a.datasets.map((d) => <div key={d.dataset_id} className="vi"><a onClick={() => go(`/dataset/${d.dataset_id}`)}>{d.title}</a><span className="muted small"> {d.org_name}</span></div>)
                : <div className="muted small">-</div>}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
