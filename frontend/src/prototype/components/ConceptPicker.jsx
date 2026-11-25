// 표준 개념 검색 선택기: 한글명·영문명·동의어·원천코드(KCD/LOINC/ATC)로 찾고, 병원 보유 현황을 함께 보여준다
import { useEffect, useRef, useState } from "react";
import { api, DOMAIN_KOR } from "../../api";

const ALL = ["Condition", "Measurement", "Drug", "Procedure", "Visit"];

export default function ConceptPicker({ value, concepts = [], domains = ALL, onPick, placeholder = "진단 · 검사 · 약품 · 처치 (이름 또는 코드)", autoOpen }) {
  const [open, setOpen] = useState(!!autoOpen);
  const [q, setQ] = useState("");
  const [dom, setDom] = useState("");
  const [res, setRes] = useState([]);
  const [hi, setHi] = useState(0);
  const box = useRef(null);
  const cur = value?.concept_id ? concepts.find((c) => c.concept_id === value.concept_id) : null;

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => {
      const params = new URLSearchParams({ q, domains: (dom ? [dom] : domains).join(","), limit: 40 });
      api(`/api/concepts/search?${params}`, { quiet: true }).then((r) => { setRes(r); setHi(0); }).catch(() => {});
    }, 180);
    return () => clearTimeout(t);
  }, [q, dom, open]); // eslint-disable-line
  useEffect(() => {
    if (!open) return;
    const off = (e) => box.current && !box.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", off);
    return () => document.removeEventListener("mousedown", off);
  }, [open]);

  const pick = (c) => { onPick(c); setOpen(false); setQ(""); };
  const key = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setHi((h) => Math.min(res.length - 1, h + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(0, h - 1)); }
    else if (e.key === "Enter" && res[hi]) { e.preventDefault(); pick(res[hi]); }
    else if (e.key === "Escape") setOpen(false);
  };

  return (
    <div className="cpick" ref={box}>
      {!open ? (
        <button type="button" className="sel" onClick={() => setOpen(true)}>
          {cur ? <><span className={`dom ${cur.domain_id}`}>{DOMAIN_KOR[cur.domain_id]}</span><span className="nm">{cur.concept_kor}</span>
            <span className="muted">{cur.concept_code}</span></> : <span className="ph">{placeholder}</span>}
        </button>
      ) : (
        <input className="q" autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={key} placeholder={placeholder} />
      )}
      {open && (
        <div className="dd">
          {domains.length > 1 && (
            <div className="flt">
              <button type="button" className={!dom ? "on" : ""} onClick={() => setDom("")}>전체</button>
              {domains.map((d) => <button type="button" key={d} className={dom === d ? "on" : ""} onClick={() => setDom(d)}>{DOMAIN_KOR[d]}</button>)}
            </div>
          )}
          {res.length ? res.map((c, i) => (
            <div key={c.concept_id} className={`opt ${i === hi ? "hi" : ""}`} onMouseEnter={() => setHi(i)} onMouseDown={(e) => { e.preventDefault(); pick(c); }}>
              <span className={`dom ${c.domain_id}`}>{DOMAIN_KOR[c.domain_id]}</span>
              <div>
                <div className="nm">{c.concept_kor}{c.concept_class === "계열" && <span className="badge info" style={{ marginLeft: 6 }}>계열 · 하위 {c.child_cnt}개</span>}
                  {c.concept_class !== "계열" && c.child_cnt > 0 && <span className="badge" style={{ marginLeft: 6 }}>하위 {c.child_cnt}개</span>}</div>
                <div className="sub">{c.concept_name} · {c.vocabulary_id} {(c.source_codes || []).filter((x) => x !== c.concept_code).concat(c.concept_code).filter(Boolean).slice(0, 2).join(" / ")}
                  {c.parent_kor && ` · 상위: ${c.parent_kor}`}{c.unit && ` · ${c.unit}`}</div>
              </div>
              <div className={`av ${c.avail.org_cnt ? "" : "none"}`}>{c.avail.org_cnt ? <>{c.avail.org_cnt}개 병원<div className="muted">약 {c.avail.persons.toLocaleString()}명</div></> : "병원 데이터 없음"}</div>
            </div>
          )) : <div className="empty">{q ? "찾는 개념이 없습니다. 다른 이름·코드로 검색해 보세요" : "불러오는 중…"}</div>}
        </div>
      )}
    </div>
  );
}
