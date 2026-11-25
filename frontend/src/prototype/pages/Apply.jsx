// 활용 신청: 내 신청 목록 + 단계형 작성(신청 정보·유형 → 근거 데이터 → 연구계획서 → 심의신청서 → 검토·제출)
import { useEffect, useState } from "react";
import { api, day, errText, fmt } from "../../api";
import { go } from "../../router";
import { Badge, Btn, Card, Checks, Empty, Field, Icon, PageHead, Stepper, toast } from "../../components/ui";
import DocEditor from "../components/DocEditor";

const TYPES = [
  ["중개포털", "중개포털 데이터 활용", "병원·공공 데이터로 임상·정책 연구 (통계분석 중심)"],
  ["AI바우처", "의료 AI 바우처", "데이터로 AI 모델 개발 (가공·라벨링·성능 목표)"],
  ["테스트베드", "의료 AI 실증 테스트베드", "개발된 AI 솔루션을 병원 현장에서 실증"],
];
const FLOW = ["작성중", "접수", "서류검토", "DRB심의", "승인", "제공완료"];

export default function Apply({ route }) {
  const id = route.parts[1];
  return id ? <Wizard id={Number(id)} step={route.query.step} /> : <List />;
}

function List() {
  const [list, setList] = useState(null);
  useEffect(() => { api("/api/research/applications").then(setList); }, []);
  const create = async () => { const a = await api("/api/research/applications", { method: "POST", body: {} }); go(`/apply/${a.appl_id}`); };
  return (
    <>
      <PageHead title="활용 신청" desc="데이터 활용 신청서와 함께 연구계획서·심의신청서를 작성합니다. 연구자가 주도해 쓰고, AI는 담은 데이터·코호트 결과·비교군 모수·인용 논문을 근거로 섹션별 문구를 추천합니다(근거 함께 표시).">
        <Btn kind="primary" icon="plus" onClick={create}>새 신청</Btn>
      </PageHead>
      {!list ? <Empty>불러오는 중…</Empty> : list.length ? list.map((a) => {
        const tot = a.docs.reduce((x, d) => x + d.total, 0), fil = a.docs.reduce((x, d) => x + d.filled, 0);
        return (
          <div key={a.appl_id} className="card appl-card" style={{ cursor: "pointer" }} onClick={() => go(`/apply/${a.appl_id}`)}>
            <div>
              <div className="row"><Badge t={a.status} /><Badge tone="primary">{a.request_type}</Badge><span className="t">{a.title || "(제목 없음)"}</span></div>
              <div className="muted mt">#{a.appl_id} · 데이터셋 {a.ds_cnt}개{a.design_id ? ` · 비교군 설계 #${a.design_id}` : ""}{a.cohort_query_id ? ` · 코호트 #${a.cohort_query_id}` : ""} · 수정 {day(a.updated_at)}{a.submitted_at ? ` · 제출 ${day(a.submitted_at)}` : ""}</div>
            </div>
            <div style={{ textAlign: "right" }}>
              <div className="muted">문서 {fil}/{tot || "-"} 섹션</div>
              <div className="progress" style={{ marginLeft: "auto", marginTop: 4 }}><div style={{ width: `${tot ? (fil / tot) * 100 : 0}%` }} /></div>
            </div>
          </div>
        );
      }) : <Empty title="아직 신청이 없습니다">데이터 찾기에서 데이터를 담거나, 연구 설계에서 ‘이 설계로 활용 신청’을 누르거나, ‘새 신청’으로 시작하세요.</Empty>}
    </>
  );
}

function Wizard({ id, step }) {
  const [a, setA] = useState(null);
  const [form, setForm] = useState(null);
  const [cur, setCur] = useState(Number(step) || 0);
  const [problems, setProblems] = useState(null);
  const load = async () => { const x = await api(`/api/research/applications/${id}`); setA(x); setForm((f) => f || pick(x)); };
  useEffect(() => { setForm(null); load(); }, [id]); // eslint-disable-line
  useEffect(() => { if (step !== undefined) setCur(Number(step) || 0); }, [step]);
  if (!a || !form) return <Empty>불러오는 중…</Empty>;
  const editable = ["작성중", "보완요청"].includes(a.status);

  const saveForm = async (extra = {}) => {
    if (!editable) return;
    const x = await api(`/api/research/applications/${id}`, { method: "PUT", body: { ...form, ...extra } });
    setA(x); setForm(pick(x));
  };
  const goStep = async (i) => { await saveForm(); setCur(i); window.scrollTo(0, 0); };
  const docOf = (t) => a.docs.find((d) => d.doc_type === t);
  const docDone = (t) => { const d = docOf(t); return !!d && d.total > 0 && d.filled === d.total; };
  const steps = [
    { key: "info", label: "신청 정보·유형", desc: form.request_type, done: !!(form.title && form.applicant_nm) },
    { key: "data", label: "근거 데이터", desc: `데이터셋 ${a.dataset_ids.length}${a.design ? " · 비교군" : ""}${a.cohort ? " · 코호트" : ""}`, done: a.dataset_ids.length > 0 },
    { key: "plan", label: "연구계획서", desc: docOf("연구계획서") ? `${docOf("연구계획서").filled}/${docOf("연구계획서").total}` : "미작성", done: docDone("연구계획서") },
    { key: "drb", label: "심의신청서", desc: docOf("심의신청서") ? `${docOf("심의신청서").filled}/${docOf("심의신청서").total}` : "미작성", done: docDone("심의신청서") },
    { key: "submit", label: editable ? "검토·제출" : "진행 상태", desc: a.status, done: !editable },
  ];
  const submit = async () => {
    setProblems(null);
    try {
      const x = await api(`/api/research/applications/${id}/submit`, { method: "POST", quiet: true });
      setA(x); toast("제출했습니다. 관리자 심사가 시작됩니다.", "ok");
    } catch (e) {
      if (e.detail?.problems) setProblems(e.detail.problems); else toast(errText(e), "error");
    }
  };

  return (
    <>
      <div className="row mb"><Btn kind="ghost" size="sm" icon="back" onClick={() => go("/apply")}>신청 목록</Btn></div>
      <PageHead title={a.title || "새 활용 신청"} desc={`신청 #${a.appl_id} · ${a.request_type}`}><Badge t={a.status} /></PageHead>
      <Stepper steps={steps} cur={cur} onPick={goStep} />

      {cur === 0 && <InfoStep a={a} form={form} setForm={setForm} editable={editable} />}
      {cur === 1 && <DataStep a={a} editable={editable} onSave={saveForm} />}
      {cur === 2 && <DocEditor applId={id} docType="연구계획서" readOnly={!editable} onChanged={load} />}
      {cur === 3 && <DocEditor applId={id} docType="심의신청서" readOnly={!editable} onChanged={load} />}
      {cur === 4 && <SubmitStep a={a} editable={editable} onSubmit={submit} problems={problems} />}

      {cur < 4 && (
        <div className="row end mt2">
          {cur > 0 && <Btn icon="back" onClick={() => goStep(cur - 1)}>이전</Btn>}
          <Btn kind="primary" onClick={() => goStep(cur + 1)}>다음: {steps[cur + 1].label} <Icon n="arrow" /></Btn>
        </div>
      )}
    </>
  );
}

const pick = (x) => ({ request_type: x.request_type, title: x.title || "", applicant_nm: x.applicant_nm || "", affiliation: x.affiliation || "",
  purpose: x.purpose || "", provide_type: x.provide_type || "안심활용센터" });

function InfoStep({ a, form, setForm, editable }) {
  const f = (k) => ({ value: form[k], disabled: !editable, onChange: (e) => setForm({ ...form, [k]: e.target.value }) });
  const [sug, setSug] = useState(a.type_suggest);
  useEffect(() => {
    const t = setTimeout(() => api(`/api/research/detect-type?text=${encodeURIComponent(`${form.title} ${form.purpose}`)}`, { quiet: true }).then(setSug).catch(() => {}), 500);
    return () => clearTimeout(t);
  }, [form.title, form.purpose]);
  return (
    <>
      <Card title="신청 유형" sub="유형에 따라 연구계획서 서식(섹션 구성)이 달라집니다">
        <div className="type-cards">
          {TYPES.map(([k, t, d]) => (
            <div key={k} className={`type-card ${form.request_type === k ? "on" : ""}`} onClick={() => editable && setForm({ ...form, request_type: k })}>
              <div className="t"><input type="radio" readOnly checked={form.request_type === k} />{t}
                {sug?.request_type === k && sug.evidence?.length > 0 && <Badge tone="ai">자동 제안</Badge>}</div>
              <div className="d">{d}</div>
            </div>
          ))}
        </div>
        {sug?.evidence?.length > 0 && <div className="muted mt">자동 제안 근거: 과제명·목적에 “{sug.evidence.join("”, “")}”가 있습니다. 최종 선택은 신청자가 합니다.</div>}
      </Card>
      <Card title="신청 정보">
        <div className="form-grid">
          <Field label="연구과제명" wide><input {...f("title")} /></Field>
          <Field label="신청자"><input {...f("applicant_nm")} /></Field>
          <Field label="소속"><input {...f("affiliation")} /></Field>
          <Field label="활용 목적 (간단히 - 문서 작성 AI가 참고합니다)" wide><textarea rows={3} {...f("purpose")} /></Field>
          <Field label="제공 방식"><select {...f("provide_type")}><option>안심활용센터</option><option>반출(가명처리)</option></select></Field>
        </div>
      </Card>
    </>
  );
}

function DataStep({ a, editable, onSave }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const [designs, setDesigns] = useState([]);
  useEffect(() => { api("/api/research/designs").then(setDesigns); }, []);
  const ids = a.dataset_ids;
  const find = async (e) => { e?.preventDefault(); setRes((await api(`/api/v2/datasets?q=${encodeURIComponent(q)}&limit=30`)).items); };
  const toggle = (dsid) => onSave({ meta_dataset_ids: ids.includes(dsid) ? ids.filter((x) => x !== dsid) : [...ids, dsid] });
  return (
    <>
      <div className="callout mb">여기서 고른 자료만 문서 작성 AI의 근거가 됩니다(저장된 검색 정보 기반 추천). 데이터셋 메타데이터(현재 버전)·항목정의서·코호트 규모·비교군·대조군 모수가 들어가고,
        표는 AI가 아닌 데이터에서 만들어집니다. 제출하면 그 시점의 메타데이터 버전이 신청서에 고정됩니다.</div>
      <div className="grid2">
        <Card title="활용 데이터셋" sub={`${ids.length}개 선택`}>
          {a.datasets.length ? a.datasets.map((d) => (
            <div key={d.dataset_id} className="row" style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
              <Badge tone={`cat-${d.category}`}>{d.category}</Badge>
              <span><b><a onClick={() => go(`/dataset/${d.dataset_id}`)}>{d.title}</a></b><div className="muted">{d.org_nm} · 메타데이터 v{d.version_seq}{d.persons ? ` · ${fmt(d.persons)}명` : ""}
                {d.access_type === "링크연결" && " · 신청은 제공기관 링크"}</div></span>
              <span className="spacer" />{editable && <Btn size="sm" kind="ghost" onClick={() => toggle(d.dataset_id)}>빼기</Btn>}
            </div>
          )) : <div className="muted">아직 고른 데이터셋이 없습니다. 아래에서 찾아 추가하거나, 데이터 찾기에서 '담기' 후 신청을 시작하세요.</div>}
          {editable && (
            <>
              <form className="row mt" onSubmit={find}><input className="full" value={q} onChange={(e) => setQ(e.target.value)} placeholder="데이터셋 찾아 추가 (예: 간암, 국립암센터)" />
                <Btn icon="search" type="submit">찾기</Btn></form>
              {res && res.map((d) => (
                <label key={d.offering_id || d.dataset_id} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--border)" }}>
                  <input type="checkbox" checked={ids.includes(d.dataset_id)} onChange={() => toggle(d.dataset_id)} />
                  <Badge tone={`cat-${d.category}`}>{d.category}</Badge><span><b>{d.title}</b><div className="muted">{d.org_name}</div></span>
                </label>
              ))}
            </>
          )}
        </Card>
        <div>
          <Card title="비교군·대조군 연결" sub="SFR-013 · 각 군 정의표와 모수(규모)가 문서에 들어갑니다">
            <select className="full" disabled={!editable} value={a.design_id || ""} onChange={(e) => onSave({ design_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">(연결 안 함)</option>
              {designs.map((d) => <option key={d.design_id} value={d.design_id}>#{d.design_id} {d.title}</option>)}
            </select>
            {a.design ? (
              <div className="row mt"><span className="muted">모수 확인: {a.design.size_status ? <Badge t={a.design.size_status} /> : "안 함"}</span><span className="spacer" />
                <Btn size="sm" onClick={() => go(`/design/${a.design.design_id}`)}>열기</Btn></div>
            ) : <div className="row mt"><span className="muted">비교 연구라면 대상군·비교군·대조군을 정의해 연결하세요.</span><span className="spacer" /><Btn size="sm" kind="ai" icon="sparkle" onClick={() => go("/design")}>비교군·대조군 정의</Btn></div>}
          </Card>
          <Card title="코호트 탐색 결과">
            {a.cohort ? (
              <div className="row"><Icon n="users" /><div><b>질의 #{a.cohort.query_id} · 합계 {fmt(a.cohort.total)}명</b><div className="muted">{a.cohort.nl_text}</div></div><span className="spacer" />
                {editable && <Btn size="sm" kind="ghost" onClick={() => onSave({ cohort_query_id: null })}>연결 해제</Btn>}</div>
            ) : <div className="muted">연결된 코호트 결과가 없습니다. 코호트 탐색에서 ‘결과 담기’ 후 담은 데이터로 신청을 시작하면 연결됩니다.</div>}
          </Card>
        </div>
      </div>
    </>
  );
}

function SubmitStep({ a, editable, onSubmit, problems }) {
  const checks = [
    [!!a.title, "연구과제명"], [!!a.applicant_nm, "신청자"], [a.dataset_ids.length > 0, "활용 데이터셋"],
    ...["연구계획서", "심의신청서"].map((t) => {
      const d = a.docs.find((x) => x.doc_type === t);
      return [d && d.filled === d.total, `${t} ${d ? `${d.filled}/${d.total} 섹션` : "미작성"}`];
    }),
  ];
  const idx = FLOW.indexOf(a.status);
  return (
    <>
      <Card title="진행 상태">
        <div className="flow">{FLOW.map((s, i) => <span key={s} className={a.status === "반려" ? "" : i < idx ? "done" : i === idx ? "cur" : ""}>{s}</span>)}</div>
        <table className="mt"><tbody>{a.history.map((h, i) => <tr key={i}><td style={{ width: 160 }}>{day(h.changed_at)}</td><td><Badge t={h.status} /></td><td>{h.memo}</td></tr>)}</tbody></table>
      </Card>
      {editable && (
        <Card title="제출 전 확인">
          <ul className="checks">{checks.map(([ok, label]) => <li key={label} className={ok ? "ok" : "warn"}><Icon n={ok ? "check" : "alert"} />{label}</li>)}</ul>
          {problems && <Checks items={problems.map((p) => ({ level: "error", msg: p }))} />}
          <div className="callout warn mt">제출하면 문서를 더 이상 고칠 수 없습니다(관리자가 ‘보완요청’하면 다시 열림). 제출본은 버전으로 남고, 연구계획서는 이후 다른 연구자의 ‘유사 연구계획서’ 추천 대상이 됩니다.</div>
          <div className="row end mt"><Btn kind="primary" size="lg" icon="send" onClick={onSubmit}>제출</Btn></div>
        </Card>
      )}
    </>
  );
}
