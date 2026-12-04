// 신청 문서 편집기 (연구계획서 · 심의신청서 공통)
//  왼쪽: 섹션 목차·상태 / 가운데: 섹션별 AI 작성·고쳐쓰기·편집 / 오른쪽: 참고 문헌·추천·근거 자료·버전
import { useEffect, useRef, useState } from "react";
import { api, dt, errText, fmt } from "../../api";
import { AiBadge, Badge, Btn, Checks, Empty, FixedBlock, Icon, Overlay, SourceBtn, Spinner, toast } from "../../components/ui";

const LEVEL_RANK = { error: 3, warn: 2, blank: 1 };
const worst = (s) => (s.checks || []).filter((c) => (s.content || "").trim() || c.level !== "error").reduce((a, c) => Math.max(a, LEVEL_RANK[c.level] || 0), 0);

export default function DocEditor({ applId, docType, readOnly, onChanged }) {
  const [doc, setDoc] = useState(null);
  const [active, setActive] = useState(null);
  const [gen, setGen] = useState({});            // key → true (생성 중)
  const [batch, setBatch] = useState(null);      // {done, total}
  const [instrOpen, setInstrOpen] = useState({});
  const [instr, setInstr] = useState({});
  const [rec, setRec] = useState(null);
  const [preview, setPreview] = useState(false);
  const [cons, setCons] = useState(null);        // 일관성 점검 결과
  const [showBasis, setShowBasis] = useState(() => { try { return localStorage.getItem("hdp.showBasis") !== "0"; } catch { return true; } });
  const flipBasis = () => setShowBasis((v) => { try { localStorage.setItem("hdp.showBasis", v ? "0" : "1"); } catch { /* 무시 */ } return !v; });
  const stop = useRef(false);

  const load = async () => {
    const d = await api(`/api/research/applications/${applId}/docs/${encodeURIComponent(docType)}`, { method: "POST" });
    setDoc(d); setActive((a) => a || d.sections[0]?.key);
  };
  useEffect(() => { setDoc(null); setRec(null); load(); return () => { stop.current = true; }; }, [applId, docType]); // eslint-disable-line
  if (!doc) return <Empty>문서를 여는 중…</Empty>;

  const putSec = (sec) => setDoc((d) => ({ ...d, sections: d.sections.map((s) => (s.key === sec.key ? { ...s, ...sec } : s)) }));
  const generate = async (key, instruction, inBatch) => {
    setGen((g) => ({ ...g, [key]: true }));
    try {
      const sec = await api(`/api/research/docs/${doc.doc_id}/sections/${key}/generate`, { method: "POST", body: { instruction }, quiet: true });
      putSec(sec);
      if (!inBatch) load();   // 다른 섹션의 '근거'·'다른 섹션 바뀜' 표시 갱신
      if (instruction) { setInstr((x) => ({ ...x, [key]: "" })); setInstrOpen((x) => ({ ...x, [key]: false })); }
      onChanged?.();
      return true;
    } catch (e) {
      toast(errText(e), "error");
      return false;
    } finally { setGen((g) => ({ ...g, [key]: false })); }
  };
  const generateAll = async (onlyEmpty) => {
    const targets = doc.sections.filter((s) => !onlyEmpty || !(s.content || "").trim());
    if (!targets.length) { toast("빈 섹션이 없습니다", "ok"); return; }
    stop.current = false;
    setBatch({ done: 0, total: targets.length });
    for (let i = 0; i < targets.length; i++) {
      if (stop.current) break;
      setActive(targets[i].key);
      document.getElementById(`sec-${targets[i].key}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      const ok = await generate(targets[i].key, undefined, true);
      setBatch({ done: i + 1, total: targets.length });
      if (!ok) break;
    }
    setBatch(null);
    load();
  };
  const saveContent = async (s, content) => {
    if (content === s._saved) return;
    const sec = await api(`/api/research/docs/${doc.doc_id}/sections/${s.key}`, { method: "PUT", body: { content } });
    putSec({ ...sec, _saved: content });
    onChanged?.();
    load();
  };
  const checkConsistency = async () => {
    setCons({ loading: true });
    try { setCons(await api(`/api/research/applications/${applId}/consistency`, { method: "POST", quiet: true })); }
    catch (e) { setCons(null); toast(errText(e), "error"); }
  };
  const goSec = (key) => { setActive(key); document.getElementById(`sec-${key}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  const saveVersion = async () => {
    const r = await api(`/api/research/docs/${doc.doc_id}/versions`, { method: "POST", body: { memo: "임시저장" } });
    toast(`v${r.version}로 저장했습니다. 고친 내용은 다음 작성 때 AI 예시로 쓰입니다.`, "ok");
    load();
  };
  const loadRec = async (q) => {
    setRec((r) => ({ ...(r || {}), loading: true }));
    setRec(await api(`/api/research/docs/${doc.doc_id}/recommend${q ? `?q=${encodeURIComponent(q)}` : ""}`));
  };
  const extKey = (r) => r.pmid || `${r.source}:${r.source_key}`;
  const setRefs = async (ids, addPmids) => {
    const r = await api(`/api/research/docs/${doc.doc_id}/refs`, { method: "PUT", body: { doc_ids: ids, add_pmids: addPmids } });
    setDoc((d) => ({ ...d, refs: r.refs.map((x) => x.doc_id), refs_detail: r.refs }));
    if (addPmids) setRec((x) => x && ({ ...x, linked: x.linked?.map((p) => (addPmids.includes(p.pmid) ? { ...p, cited: true } : p)),
      papers: x.papers?.map((p) => (addPmids.includes(p.pmid) ? { ...p, cited: true } : p)) }));
    load();
  };
  const isCited = (r) => (r.pmid ? r.cited : doc.refs.includes(r.doc_id));
  const cite = (r) => (r.pmid ? setRefs(doc.refs, [r.pmid]) : setRefs([...doc.refs, r.doc_id]));
  const uncite = (r) => setRefs(doc.refs.filter((x) => x !== r.doc_id));

  const filled = doc.sections.filter((s) => (s.content || "").trim()).length;
  const busyAny = Object.values(gen).some(Boolean) || !!batch;
  const ctx = doc.context || {};
  const ready = doc.readiness || { ok: true, missing: [] };
  const noAi = !ready.ok;

  return (
    <>
      <div className="doc-bar">
        <b style={{ fontSize: 15 }}>{doc.doc_type}</b>
        <span className="muted">서식 「{doc.template.template_nm}」 v{doc.template.version} · {filled}/{doc.sections.length} 섹션 작성</span>
        <span className="spacer" />
        {batch && <span className="gen-progress"><Spinner ai />AI 작성 중 {batch.done}/{batch.total}<a onClick={() => { stop.current = true; }} style={{ marginLeft: 6 }}>멈추기</a></span>}
        {!readOnly && <>
          <Btn icon="check" disabled={busyAny || cons?.loading} onClick={checkConsistency} title="연구계획서·심의신청서 전체를 AI가 읽고 서로 어긋나는 곳만 찾습니다 (글은 고치지 않음)">{cons?.loading ? "점검 중…" : "일관성 점검"}</Btn>
          <Btn kind="ai" icon="sparkle" disabled={busyAny || noAi} onClick={() => generateAll(filled > 0)}>{filled ? "빈 섹션 AI 작성" : "전체 AI 작성"}</Btn>
          {filled > 0 && <Btn disabled={busyAny || noAi} onClick={() => { if (confirm("모든 섹션을 AI로 다시 씁니다. 직접 고친 내용도 바뀝니다. 계속할까요?")) generateAll(false); }}>전체 다시 쓰기</Btn>}
          <Btn icon="save" disabled={busyAny} onClick={saveVersion}>버전 저장</Btn>
        </>}
        <label className="row" style={{ fontSize: 12.5 }} title="AI 작성 문구의 근거(어떤 자료를 썼는지)를 기본으로 보여 줍니다 (11/04 회의)">
          <input type="checkbox" checked={showBasis} onChange={flipBasis} />근거 표시</label>
        <Btn icon="print" onClick={() => setPreview(true)}>미리보기·인쇄</Btn>
      </div>

      {noAi && !readOnly && (
        <div className="callout warn mb">
          <b>AI가 참고할 자료가 부족해 AI 작성을 잠가 두었습니다.</b> 자료 없이 쓰면 서식 지침만 보고 지어낸 일반 문장이 됩니다. 먼저 채워 주세요:
          <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>{ready.missing.map((m) => <li key={m}>{m}</li>)}</ul>
        </div>
      )}
      {cons && !cons.loading && <Consistency r={cons} docType={doc.doc_type} onGo={goSec} onClose={() => setCons(null)} />}
      <div className="doc-shell">
        {/* 목차 */}
        <div className="doc-toc">
          <div className="head"><span>섹션</span><span>{filled}/{doc.sections.length}</span></div>
          {doc.sections.map((s, i) => {
            const w = worst(s);
            const st = w >= 2 ? "warn" : s.origin === "edited" ? "edited" : s.origin === "ai" ? "ai" : "";
            return (
              <a key={s.key} className={active === s.key ? "on" : ""} onClick={() => { setActive(s.key); document.getElementById(`sec-${s.key}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); }}>
                {gen[s.key] ? <Spinner ai /> : <span className={`st ${st}`} />}<span>{i + 1}. {s.title}</span>
              </a>
            );
          })}
          <div className="legend"><i style={{ background: "var(--ai)" }} />AI 작성 <i style={{ background: "var(--ok)" }} />내가 수정 <i style={{ background: "#f0a020" }} />확인 필요 <i style={{ border: "1.5px solid var(--border-strong)" }} />비어 있음</div>
        </div>

        {/* 섹션 */}
        <div>
          {doc.sections.map((s, i) => {
            const h = doc.hints?.[s.key];
            return (
              <div key={s.key} id={`sec-${s.key}`} className={`sec ${active === s.key ? "on" : ""}`} onClick={() => setActive(s.key)}>
                <div className="sec-head">
                  <span className="no">{i + 1}</span><span className="tt">{s.title}</span>
                  {s.origin === "ai" && <AiBadge>AI 작성</AiBadge>}
                  {s.origin === "edited" && <Badge tone="ok">내가 수정</Badge>}
                  {s.stale && <Badge tone="warn" title="이 섹션을 쓴 뒤 설계·데이터가 바뀌었습니다">다시 생성 권장</Badge>}
                  {!s.stale && s.others_changed && <Badge tone="info" title="이 섹션을 AI가 쓴 뒤 다른 섹션(또는 다른 문서)이 바뀌었습니다. 흐름을 맞추려면 다시 쓰기">다른 섹션 바뀜</Badge>}
                  {h && <span className={`hint-chip ${h.avg_edit >= 0.3 ? "hot" : ""}`} title="같은 서식에서 연구자들이 AI 초안을 고친 정도">과거 수정률 {Math.round(h.avg_edit * 100)}% · {h.samples}건</span>}
                  {!readOnly && (
                    <div className="tools">
                      {gen[s.key] ? <span className="gen-progress"><Spinner ai />작성 중</span> : <>
                        <Btn size="sm" kind={s.content ? "" : "ai"} icon="sparkle" disabled={busyAny || noAi} title={noAi ? "참고할 자료가 부족합니다 (위 안내 참고)" : ""} onClick={(e) => { e.stopPropagation(); generate(s.key); }}>{s.content ? "다시 쓰기" : "AI 작성"}</Btn>
                        {s.content && <Btn size="sm" icon="edit" disabled={busyAny} onClick={(e) => { e.stopPropagation(); setInstrOpen((x) => ({ ...x, [s.key]: !x[s.key] })); }}>지시하며 고쳐쓰기</Btn>}
                      </>}
                    </div>
                  )}
                </div>
                <div className="sec-body">
                  <div className="guide">작성 지침: {s.guide}</div>
                  <FixedBlock b={s.fixed_block} />
                  {instrOpen[s.key] && !readOnly && (
                    <div className="instr mb">
                      <input autoFocus placeholder="AI에게 요청할 내용 (예: 더 간결하게)" value={instr[s.key] || ""}
                             onChange={(e) => setInstr((x) => ({ ...x, [s.key]: e.target.value }))}
                             onKeyDown={(e) => e.key === "Enter" && instr[s.key]?.trim() && generate(s.key, instr[s.key])} />
                      <Btn kind="ai" size="sm" disabled={!instr[s.key]?.trim() || busyAny} onClick={() => generate(s.key, instr[s.key])}>고쳐쓰기</Btn>
                    </div>
                  )}
                  <textarea className={s.origin === "ai" ? "ai-fill" : ""} readOnly={readOnly} rows={Math.min(14, Math.max(3, (s.content || "").split("\n").length + 2, Math.ceil((s.content || "").length / 70) + 1))}
                            value={s.content || ""} placeholder={readOnly ? "" : "직접 입력하거나 AI 작성"}
                            onFocus={() => s._saved === undefined && putSec({ key: s.key, _saved: s.content || "" })}
                            onChange={(e) => putSec({ key: s.key, content: e.target.value })}
                            onBlur={(e) => !readOnly && saveContent(s, e.target.value)} />
                  <Checks items={(s.checks || []).filter((c) => c.level !== "error" || (s.content || "").trim())} />
                  {s.basis && showBasis && <Basis b={s.basis} written={s.origin === "ai"} />}
                  {s.ai && (
                    <div className="sec-meta">
                      <span>AI: {s.ai.model_name?.split("/").pop()} · {(s.ai.latency_ms / 1000).toFixed(1)}초</span>
                      {s.ai.fallback && <Badge tone="warn">주력 AI 실패 → 예비 AI</Badge>}
                      {s.instruction && <span>요청: “{s.instruction}”</span>}
                      {s.others_used?.length > 0 && <span title={s.others_used.join("\n")}>참고한 다른 섹션 {s.others_used.length}개</span>}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* 오른쪽 패널 */}
        <div className="doc-side">
          <div className="card">
            <h4><Icon n="link" />참고 문헌 <span className="muted">본문에서 [번호]로 인용</span></h4>
            {doc.refs_detail?.length ? doc.refs_detail.map((r, i) => (
              <div key={r.doc_id} className="ref-item">
                <span className="no">[{i + 1}]</span>
                <div style={{ flex: 1 }}><div className="tt">{r.title}</div>
                  <div className="muted">{[r.doc_type !== "논문" && r.doc_type, r.journal || r.source, r.pub_year].filter(Boolean).join(" · ")}</div></div>
                <SourceBtn url={r.url} />
                {!readOnly && <a onClick={() => uncite(r)} title="빼기">✕</a>}
              </div>
            )) : <div className="muted">아직 없습니다. 아래 추천에서 추가하세요. 문헌을 넣은 뒤 다시 쓰면 AI가 인용합니다.</div>}
          </div>
          {!readOnly && (
            <div className="card">
              <h4><Icon n="sparkle" />선행연구 추천 <span className="muted">PubMed 최근 5년</span></h4>
              {!rec ? <Btn size="sm" onClick={() => loadRec()}>신청 내용으로 추천 받기</Btn> : (
                <>
                  <form className="row mb" onSubmit={(e) => { e.preventDefault(); loadRec(e.target.q.value); }}>
                    <input name="q" className="full" defaultValue={rec.query} placeholder="검색어 (한국어면 AI가 영어로 바꿔 찾음)" />
                    <Btn size="sm" type="submit" icon="search" disabled={rec.loading} />
                  </form>
                  {rec.loading ? <div className="muted"><Spinner /> 찾는 중…</div> : <>
                    <div className="muted small mb">{rec.mode}{rec.query_used && rec.query_used !== rec.query ? ` · "${rec.query_used}"` : ""} · {fmt(rec.total)}편</div>
                    {[["linked", "담은 데이터로 연구된 논문 (검수·승인)"], ["papers", "선행연구 · 논문"], ["similar", "유사 포털 연구계획서"]]
                      .filter(([k]) => rec[k]?.length).map(([k, label]) => (
                        <div key={k}>
                          <div className="sub-label">{label}</div>
                          {rec[k].map((r) => (
                            <div key={extKey(r) + (r.dataset_title || "")} className="ref-item">
                              <div style={{ flex: 1 }}><div className="tt">{r.title}</div>
                                <div className="muted">{[r.journal || r.doc_type, r.pub_year, r.dataset_title && `데이터: ${r.dataset_title}`].filter(Boolean).join(" · ")}</div>
                                {r.ai_summary && <div className="muted small"><span className="ai-tag">AI 요약</span>{r.ai_summary}</div>}</div>
                              {r.pmid && <SourceBtn url={`https://pubmed.ncbi.nlm.nih.gov/${r.pmid}/`} label="PubMed" />}
                              {isCited(r) ? <Badge tone="ok">인용 중</Badge> : <Btn size="sm" kind="ghost" icon="plus" onClick={() => cite(r)}>인용</Btn>}
                            </div>
                          ))}
                        </div>
                      ))}
                    {!rec.linked?.length && !rec.papers?.length && <div className="muted">찾은 논문이 없습니다. 검색어를 영어로 바꿔 보세요.</div>}
                  </>}
                </>
              )}
            </div>
          )}
          <div className="card">
            <h4><Icon n="info" />AI가 참고하는 근거 자료</h4>
            <div className="small stack">
              <div>신청 유형: <b>{ctx["신청 유형"]}</b></div>
              <div>활용 데이터: {(ctx["활용 데이터"] || []).length ? (ctx["활용 데이터"] || []).map((d) => <div key={d["데이터셋"]} className="muted">· {d["기관"]} 「{d["데이터셋"]}」</div>) : <span className="muted">없음</span>}</div>
              <div>코호트 탐색: {ctx["코호트 탐색 결과"] ? <b>{fmt(ctx["코호트 탐색 결과"]["합계"])}명</b> : <span className="muted">없음</span>}</div>
              <div>비교군·대조군: {ctx["연구 설계"] ? <b>{ctx["연구 설계"]["연구과제명"]}</b> : <span className="muted">연결 안 됨</span>}</div>
              <div>다른 섹션: 이 문서 {filled}개{(doc.sibling || []).map((x) => ` · ${x.doc_type} ${x.filled}개`).join("")} 작성됨 <span className="muted">(AI 작성 때 서로 참고, 연구자가 쓴 섹션 우선)</span></div>
              <div>규모 사전검증: {ctx["규모 사전검증"] ? Object.entries(ctx["규모 사전검증"]).map(([k, v]) => <div key={k} className="muted">· {k} {fmt(v["대상자 수"])}명 (결과 {v["결과 발생 수"] ?? "-"}건)</div>) : <span className="muted">안 함</span>}</div>
            </div>
          </div>
          <div className="card">
            <h4><Icon n="save" />버전</h4>
            {doc.versions?.length ? doc.versions.map((v) => <div key={v.ver_id} className="small">v{v.version} · {v.memo} · <span className="muted">{dt(v.created_at)}</span></div>)
              : <div className="muted">저장한 버전이 없습니다</div>}
          </div>
        </div>
      </div>
      {preview && <Preview doc={doc} onClose={() => setPreview(false)} />}
    </>
  );
}

function Basis({ b, written }) {
  return (
    <div className="basis">
      <span className="lbl">{written ? "작성 근거" : "AI가 참고할 근거"}</span>
      {b.used.length ? b.used.map((u) => <span key={u} className="chip">{u}</span>) : <span className="muted">없음</span>}
      {b.weak && <span className="badge warn" title="이 섹션의 작성 지침에 필요한 자료가 비어 있어 일반적인 문장이 될 수 있습니다">근거 부족: {b.missing.join(", ")}</span>}
    </div>
  );
}

function Consistency({ r, docType, onGo, onClose }) {
  return (
    <div className="card mb" style={{ borderColor: r.issues.length ? "var(--warn)" : "var(--ok)" }}>
      <div className="row">
        <b>일관성 점검</b>
        <span className="muted">작성된 섹션 {r.checked}개 확인 · AI {r.ai?.model_name?.split("/").pop()} {r.ai ? `· ${(r.ai.latency_ms / 1000).toFixed(1)}초` : ""}</span>
        <span className="spacer" /><a onClick={onClose}>닫기</a>
      </div>
      {r.issues.length ? r.issues.map((x, i) => (
        <div key={i} className="cons-item">
          <Badge tone={x.level === "오류" ? "bad" : "warn"}>{x.level}</Badge>
          <div style={{ flex: 1 }}>
            <div>{x.problem}</div>
            <div className="muted">
              {x.sections.map((s) => (
                s.doc_type === docType
                  ? <a key={s.doc_type + s.key} onClick={() => onGo(s.key)} style={{ marginRight: 8 }}>{s.title}</a>
                  : <span key={s.doc_type + s.key} style={{ marginRight: 8 }}>{s.doc_type} › {s.title}</span>
              ))}
              {x.with_data && <span>· 포털 자료와 비교</span>}
            </div>
            {x.fix && <div className="small">제안: {x.fix}</div>}
          </div>
        </div>
      )) : <div className="muted mt">서로 어긋나는 곳을 찾지 못했습니다.</div>}
      {r.empty.length > 0 && <div className="muted mt">아직 비어 있는 섹션 {r.empty.length}개는 점검하지 않았습니다.</div>}
      <div className="muted mt">AI가 찾은 결과이므로 빠뜨리거나 잘못 짚을 수 있습니다. 글은 자동으로 고치지 않습니다.</div>
    </div>
  );
}

export function Paper({ doc, applicant }) {
  return (
    <div className="paper">
      <h1>{doc.doc_type}</h1>
      <div className="meta">{doc.application?.title} · {doc.application?.request_type}{applicant ? ` · ${applicant}` : ""} · 서식 {doc.template.template_nm}</div>
      {doc.sections.map((s, i) => (
        <div key={s.key}>
          <h2>{i + 1}. {s.title}</h2>
          {s.fixed_block?.type === "table" && <FixedBlock b={s.fixed_block} />}
          {(s.content || "").split(/\n{2,}/).map((p, j) => <p key={j}>{p}</p>)}
          {!(s.content || "").trim() && <p style={{ color: "#999" }}>(미작성)</p>}
        </div>
      ))}
      {doc.refs_detail?.length > 0 && (
        <>
          <h2>참고 문헌</h2>
          <div className="refs">{doc.refs_detail.map((r, i) => <p key={r.doc_id || `${r.source}:${r.source_key}`}>[{i + 1}] {r.authors ? `${r.authors}. ` : ""}{r.title}. {r.journal || r.org || r.source}{r.pub_year ? `, ${r.pub_year}` : ""}.{r.source === "PubMed" ? ` PMID ${r.source_key || ""}` : ""}</p>)}</div>
        </>
      )}
    </div>
  );
}

function Preview({ doc, onClose }) {
  return (
    <Overlay center onClose={onClose}>
      <div className="modal" style={{ padding: 0 }}>
        <div className="row no-print" style={{ padding: "12px 18px", borderBottom: "1px solid var(--border)" }}>
          <b>미리보기</b><span className="muted">인쇄 창에서 ‘PDF로 저장’을 고르면 PDF 파일이 됩니다</span><span className="spacer" />
          <Btn kind="primary" icon="print" onClick={() => window.print()}>인쇄 / PDF 저장</Btn><Btn kind="ghost" onClick={onClose}>닫기</Btn>
        </div>
        <div className="print-area"><Paper doc={doc} /></div>
      </div>
    </Overlay>
  );
}
