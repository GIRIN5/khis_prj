// 코호트 탐색 (Lv3): 자연어 → 조건 → 3개 병원 Agent가 병원 안에서 집계한 숫자만 회신
import { useEffect, useRef, useState } from "react";
import { api, fmt } from "../../api";
import { go } from "../../router";
import { useCart } from "../../store";
import { AiBadge, Badge, Bars, Btn, Card, Chip, Empty, PageHead, Spinner, toast } from "../../components/ui";
import { CondList, filled } from "../components/CondRow";

const EMPTY = { gender: null, age_min: null, age_max: null, include: [], exclude: [], period: {} };
const STEP_TXT = { PENDING: "포털 대기열 (병원 수신 대기)", SENT: "병원 수신 → 병원 내부 DB 집계 중", DONE: "집계 완료 · 숫자만 회신", ERROR: "오류" };

export default function Cohort({ route }) {
  const [concepts, setConcepts] = useState([]);
  const [nl, setNl] = useState(route?.query?.q || "");
  const [parsing, setParsing] = useState(false);
  const [notes, setNotes] = useState(null);
  const [crit, setCrit] = useState(EMPTY);
  const [query, setQuery] = useState(null);
  const timer = useRef(null);
  const { setCohort } = useCart();

  useEffect(() => { api("/api/concepts").then(setConcepts); return () => clearInterval(timer.current); }, []);
  const set = (patch) => setCrit((c) => ({ ...c, ...patch }));
  const num = (v) => (v === "" ? null : Number(v));

  const parse = async (mode) => {
    setParsing(true);
    try {
      const r = await api("/api/cohort/parse", { method: "POST", body: { text: nl, mode } });
      setCrit({ ...EMPTY, ...r.criteria }); setNotes(r);
    } finally { setParsing(false); }
  };
  const run = async () => {
    const body = { ...crit, include: filled(crit.include), exclude: filled(crit.exclude) };
    const { query_id } = await api("/api/cohort/query", { method: "POST", body: { criteria: body, nl_text: nl } });
    clearInterval(timer.current);
    const tick = async () => {
      const q = await api(`/api/cohort/query/${query_id}`);
      setQuery(q);
      if (q.dispatches.every((d) => ["DONE", "ERROR"].includes(d.status))) clearInterval(timer.current);
    };
    await tick();
    timer.current = setInterval(tick, 800);
  };

  return (
    <>
      <PageHead title="코호트 탐색" desc="OMOP CDM 기반 Baseline 데이터를 가진 협력 병원에 조건을 보내면, 병원 안에 설치된 집계 프로그램이 대상자 수와 분포만 돌려줍니다(10명 미만은 <10). 환자 단위 데이터는 병원 밖으로 나가지 않습니다. 지금 수치는 합성 데이터로 만든 예시입니다." />
      <Card title="1. 조건 입력" sub="자연어로 쓰면 AI가 표준 코드 조건으로 바꿉니다. 결과는 아래에서 확인·수정하세요" right={<AiBadge>자연어 조건 해석 AI</AiBadge>}>
        <div className="searchbar">
          <input value={nl} onChange={(e) => setNl(e.target.value)} onKeyDown={(e) => e.key === "Enter" && nl.trim() && parse()}
                 placeholder="대상 조건을 문장으로 입력 (예: 60세 이상 여성 당뇨병, HbA1c 7.0 이상)" />
          <Btn kind="ai" icon="sparkle" disabled={parsing || !nl.trim()} onClick={() => parse()}>{parsing ? "해석 중…" : "AI로 조건 만들기"}</Btn>
          <Btn kind="ghost" disabled={parsing || !nl.trim()} onClick={() => parse("rule")}>규칙으로</Btn>
        </div>
        {parsing && <div className="gen-progress mt" style={{ display: "inline-flex" }}><Spinner ai />AI가 문장을 표준 코드로 바꾸는 중…</div>}
        {notes && !parsing && (
          <div className="mt">
            <span className="muted">해석: {notes.parser}{notes.fallback ? " (예비 AI)" : ""} · </span>
            {notes.notes.length ? notes.notes.map((n) => <Chip key={n}>{n}</Chip>) : <span className="muted">인식된 조건 없음 - 아래에서 직접 추가하세요</span>}
          </div>
        )}
      </Card>
      <Card title="2. 조건 확인·수정">
        <div className="row mb">
          <label className="row">성별 <select value={crit.gender || ""} onChange={(e) => set({ gender: e.target.value || null })}>
            <option value="">전체</option><option value="M">남</option><option value="F">여</option></select></label>
          <label className="row">나이 <input type="number" style={{ width: 70 }} value={crit.age_min ?? ""} onChange={(e) => set({ age_min: num(e.target.value) })} /> ~
            <input type="number" style={{ width: 70 }} value={crit.age_max ?? ""} onChange={(e) => set({ age_max: num(e.target.value) })} /></label>
          <label className="row">기간 <input type="date" value={crit.period?.from || ""} onChange={(e) => set({ period: { ...crit.period, from: e.target.value || undefined } })} /> ~
            <input type="date" value={crit.period?.to || ""} onChange={(e) => set({ period: { ...crit.period, to: e.target.value || undefined } })} /></label>
        </div>
        <div className="grid2">
          <CondList label="포함 조건 (모두 만족)" items={crit.include} concepts={concepts} onChange={(v) => set({ include: v })} />
          <CondList label="제외 조건 (하나라도 해당하면 제외)" items={crit.exclude} concepts={concepts} onChange={(v) => set({ exclude: v })} />
        </div>
        <div className="row end mt"><Btn kind="primary" size="lg" icon="send" onClick={run}>3개 병원에 질의 보내기</Btn></div>
      </Card>
      <Card title="3. 병원별 결과">
        {query ? <Results q={query} onDesign={() => go(`/design?cohort=${query.query_id}`)}
                          onCart={() => { setCohort(query.query_id); toast("코호트 결과를 담았습니다. 활용 신청 때 근거로 들어갑니다.", "ok"); }} />
          : <Empty>질의를 보내면 병원별 결과가 여기 나타납니다</Empty>}
      </Card>
    </>
  );
}

function Results({ q, onDesign, onCart }) {
  const done = q.dispatches.filter((d) => d.status === "DONE");
  const allDone = done.length === q.dispatches.length;
  const sum = done.reduce((a, d) => a + (d.result.total || 0), 0);
  const anySup = done.some((d) => d.result.total == null);
  return (
    <>
      <div className="hosp-grid">
        {q.dispatches.map((d) => (
          <div className="hosp" key={d.dispatch_id}>
            <div className="row"><b>{d.org_nm}</b><Badge t={d.status} />{d.agent_status !== "정상" && <Badge t={d.agent_status} />}</div>
            <div className="timeline mt">{["PENDING", "SENT"].includes(d.status) && <Spinner />}{STEP_TXT[d.status]}</div>
            {d.status === "DONE" && (
              <>
                <div className="n">{fmt(d.result.total)}<span className="muted"> 명</span></div>
                <div className="timeline">병원 내부 쿼리 {d.elapsed_ms}ms · 요청→회신 {(d.wall_ms / 1000).toFixed(1)}초</div>
                {d.result.total == null ? <div className="muted mt">10명 미만이라 세부 분포를 공개하지 않습니다</div> : (
                  <><h4>성별</h4><Bars data={d.result.by_gender} /><h4>연령대</h4><Bars data={d.result.by_age} /></>
                )}
              </>
            )}
            {d.status === "ERROR" && <div className="muted">{d.error_msg}</div>}
            {d.status === "PENDING" && d.agent_status !== "정상" && <div className="muted">이 병원의 집계 프로그램이 꺼져 있습니다</div>}
          </div>
        ))}
      </div>
      {allDone && (
        <div className="callout mt row">
          <span>3개 병원 합계 <b style={{ fontSize: 16 }}>{sum.toLocaleString()}{anySup ? "+α" : ""}명</b> <span className="muted">(질의 #{q.query_id} · 병원 간 중복 환자는 구분 불가)</span></span>
          <span className="spacer" />
          <Btn icon="cart" onClick={onCart}>결과 담기</Btn>
          <Btn kind="primary" onClick={onDesign}>이 조건으로 비교군·대조군 정의</Btn>
        </div>
      )}
    </>
  );
}
