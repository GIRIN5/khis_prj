// 관리자 - 논문 연결 검수: 검색어로 후보 찾기 → AI 판정(확인/제외/보류 + 근거 구절) → 관리자 승인 → 데이터셋 상세에 공개
//  (11/03 확정: 해당 데이터셋을 활용한 논문만 제공 · 관리자 검수 절차 / 의정원 설명서 P-10~P-12)
import { useEffect, useMemo, useState } from "react";
import { api, day, errText } from "../../api";
import { go } from "../../router";
import { Badge, Btn, Card, Empty, Field, PageHead, Spinner, toast } from "../../components/ui";
import { PaperDrawer } from "../../components/Catalog";

export default function PaperLinks({ route }) {
  const id = route.parts[2];
  return id ? <Dataset id={Number(id)} /> : <Pick />;
}

function Pick() {
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  useEffect(() => { api("/api/admin/meta/datasets").then(setRows); }, []);
  const shown = useMemo(() => (rows || []).filter((r) => !q || `${r.title} ${r.org_name}`.includes(q)), [rows, q]);
  return (
    <>
      <PageHead title="논문 연결 검수" desc="데이터셋 상세의 '이 데이터로 연구된 논문'은 판정이 '확인'인 연결을 바로 보여 줍니다('자동 분류' 표시). 담당자가 승인하면 '검수 완료'로 바뀌고, 반려하면 화면에서 빠집니다." />
      <input className="mb" value={q} onChange={(e) => setQ(e.target.value)} placeholder="데이터셋 거르기" style={{ width: 320 }} />
      <div className="card" style={{ padding: 0 }}>{!rows ? <Empty>불러오는 중…</Empty> : <table>
        <thead><tr><th>데이터셋</th><th>제공기관</th><th>검수 전(공개 중)</th><th /></tr></thead>
        <tbody>{shown.map((r) => <tr key={r.dataset_id} className="click" onClick={() => go(`/admin/papers/${r.dataset_id}`)}>
          <td><b>{r.title}</b></td><td>{r.org_name}</td><td>{r.papers_wait ? <Badge tone="warn">{r.papers_wait}</Badge> : "-"}</td><td><Btn size="sm">열기</Btn></td></tr>)}</tbody>
      </table>}</div>
    </>
  );
}

function Dataset({ id }) {
  const [d, setD] = useState(null);
  const [rule, setRule] = useState(null);
  const [flt, setFlt] = useState({ verdict: "", approval: "" });
  const [sel, setSel] = useState([]);
  const [busy, setBusy] = useState("");
  const [open, setOpen] = useState(null);
  const load = async () => {
    const x = await api(`/api/admin/papers/datasets/${id}?verdict=${encodeURIComponent(flt.verdict)}&approval=${encodeURIComponent(flt.approval)}`);
    setD(x); setRule((r) => r || x.rule || { query: "", criteria: "", years: 5 }); setSel([]);
  };
  useEffect(() => { load(); }, [id, flt]); // eslint-disable-line
  if (!d) return <Empty><Spinner /> 불러오는 중…</Empty>;
  const cnt = (v, a) => d.counts.filter((c) => (!v || c.verdict === v) && (!a || c.approval === a)).reduce((s, c) => s + c.n, 0);
  const run = async (label, fn) => { setBusy(label); try { await fn(); await load(); } catch (e) { toast(errText(e), "error"); } finally { setBusy(""); } };
  const saveRule = () => run("저장 중", async () => { await api(`/api/admin/papers/datasets/${id}/rule`, { method: "PUT", body: rule, quiet: true }); toast("저장했습니다", "ok"); });
  const find = () => run("후보 찾는 중", async () => { await api(`/api/admin/papers/datasets/${id}/rule`, { method: "PUT", body: rule, quiet: true });
    const r = await api(`/api/admin/papers/datasets/${id}/find`, { method: "POST", quiet: true }); toast(`새 후보 ${r.added}편 (미검수)`, "ok"); });
  const review = () => run("AI 판정 중", async () => { const r = await api(`/api/admin/papers/datasets/${id}/ai-review`, { method: "POST", body: { limit: 10 }, quiet: true }); toast(`${r.reviewed}편 판정`, "ok"); });
  const decide = (body) => run("처리 중", async () => { await api(`/api/admin/papers/datasets/${id}/decide`, { method: "POST", body: { pmids: sel, ...body }, quiet: true }); toast("처리했습니다", "ok"); });
  const togAll = () => setSel(sel.length === d.rows.length ? [] : d.rows.map((r) => r.pmid));
  return (
    <>
      <div className="row mb"><Btn kind="ghost" size="sm" icon="back" onClick={() => go("/admin/papers")}>데이터셋 목록</Btn></div>
      <PageHead title={d.dataset?.title || "데이터셋"} desc={`${d.dataset?.publisher || ""} · ${d.dataset?.dataset_code || ""}`}>
        <Btn onClick={() => go(`/dataset/${id}`)}>상세 화면</Btn>
      </PageHead>
      <div className="adm-kpis">
        <div className="kpi"><div className="k">미검수</div><div className="v">{cnt("미검수")}</div></div>
        <div className="kpi"><div className="k">'확인' · 검수 전(공개 중)</div><div className="v">{cnt("확인", "대기")}</div></div>
        <div className="kpi"><div className="k">공개 중 (확인+승인)</div><div className="v">{cnt("확인", "승인")}</div></div>
        <div className="kpi"><div className="k">제외 · 보류</div><div className="v">{cnt("제외") + cnt("보류")}</div></div>
      </div>
      <Card title="1. 후보 검색어와 검수 기준" sub="PubMed DB(최근 N년) 안에서 찾습니다. 검색 문법: 띄어쓰기=AND, OR, &quot;구문&quot;">
        <div className="form-grid">
          <Field label="검색어 (영문 명칭·약어)" wide><input value={rule.query || ""} onChange={(e) => setRule({ ...rule, query: e.target.value })} /></Field>
          <Field label="검수 기준 (AI·검수자가 따름)" wide><textarea rows={2} value={rule.criteria || ""} onChange={(e) => setRule({ ...rule, criteria: e.target.value })} /></Field>
          <Field label="최근 N년"><input type="number" value={rule.years || 5} onChange={(e) => setRule({ ...rule, years: e.target.value })} /></Field>
        </div>
        <div className="row end mt">{busy && <span className="gen-progress"><Spinner ai />{busy}</span>}
          <Btn onClick={saveRule} disabled={!!busy}>저장</Btn>
          <Btn kind="primary" onClick={find} disabled={!!busy || !rule.query}>후보 찾기</Btn>
          <Btn kind="ai" icon="sparkle" onClick={review} disabled={!!busy || !cnt("미검수")}>AI 판정 (10편씩)</Btn></div>
      </Card>
      <Card title="2. 판정·승인" right={<div className="row">
        <select value={flt.verdict} onChange={(e) => setFlt({ ...flt, verdict: e.target.value })}><option value="">모든 판정</option>{["미검수", "확인", "제외", "보류"].map((x) => <option key={x}>{x}</option>)}</select>
        <select value={flt.approval} onChange={(e) => setFlt({ ...flt, approval: e.target.value })}><option value="">모든 승인 상태</option>{["대기", "승인", "반려"].map((x) => <option key={x}>{x}</option>)}</select></div>}>
        <div className="row mb">
          <span className="muted">선택 {sel.length}편</span><span className="spacer" />
          <Btn size="sm" disabled={!sel.length || !!busy} onClick={() => decide({ verdict: "확인" })}>판정: 확인</Btn>
          <Btn size="sm" disabled={!sel.length || !!busy} onClick={() => decide({ verdict: "제외" })}>판정: 제외</Btn>
          <Btn size="sm" disabled={!sel.length || !!busy} onClick={() => decide({ verdict: "보류" })}>판정: 보류</Btn>
          <Btn size="sm" kind="ghost" disabled={!sel.length || !!busy} onClick={() => decide({ approval: "반려" })}>반려</Btn>
          <Btn size="sm" kind="primary" disabled={!sel.length || !!busy} onClick={() => decide({ approval: "승인" })}>승인 (공개)</Btn>
        </div>
        {d.rows.length ? <div className="table-wrap"><table>
          <thead><tr><th><input type="checkbox" checked={sel.length === d.rows.length} onChange={togAll} /></th><th>논문</th><th>판정 · 근거</th><th>승인</th></tr></thead>
          <tbody>{d.rows.map((r) => (
            <tr key={r.pmid}>
              <td><input type="checkbox" checked={sel.includes(r.pmid)} onChange={() => setSel(sel.includes(r.pmid) ? sel.filter((x) => x !== r.pmid) : [...sel, r.pmid])} /></td>
              <td style={{ maxWidth: 520 }}><a onClick={() => setOpen(r.pmid)}><b>{r.title}</b></a><div className="muted small">{r.journal} · {r.pub_year} · PMID {r.pmid}</div>
                {r.ai_summary && <div className="small"><span className="ai-tag">AI 요약</span>{r.ai_summary}</div>}</td>
              <td style={{ maxWidth: 360 }}><Badge t={r.verdict} /> <span className="muted small">{r.reviewer} {day(r.reviewed_at)}</span>
                {r.reason && <div className="small muted" style={{ marginTop: 4 }}>{r.reason}</div>}</td>
              <td>{r.approval ? <Badge t={r.approval} /> : <span className="muted">대기</span>}<div className="muted small">{r.approved_by} {r.approved_at ? day(r.approved_at) : ""}</div></td>
            </tr>))}
          </tbody></table></div> : <Empty>논문이 없습니다. 위에서 '후보 찾기'를 실행하세요.</Empty>}
      </Card>
      {open && <PaperDrawer pmid={open} onClose={() => setOpen(null)} />}
    </>
  );
}
