// 비교군·대조군 설정 (SFR-013, 11/04 회의 기준): 연구자가 각 군을 정의 → 병원별 적용 가능성 → 각 군 모수(규모) 확인 → 연구계획서·심의신청서 반영
import { useEffect, useRef, useState } from "react";
import { api, day, fmt, pct, DOMAIN_KOR } from "../../api";
import { go } from "../../router";
import { AiBadge, Badge, Bars, Btn, Card, Checks, Empty, Field, PageHead, Spinner } from "../../components/ui";
import { CondList, filled, itemLabel } from "../components/CondRow";
import ConceptPicker from "../components/ConceptPicker";

const GROUPS = [["reference_group", "기준군(대조군)", "ref"], ["comparison_group", "비교군", "cmp"]];
const FOLLOWUP = [[365, "1년"], [730, "2년"], [1095, "3년"], [1825, "5년"], [3650, "10년"]];

export default function Design({ route }) {
  const id = route.parts[1];
  return id ? <Editor id={Number(id)} /> : <Start cohortId={route.query.cohort} initialIntent={route.query.intent} />;
}

/* ---------------------------------------------------------------- 목록 + 새 설계 */
function Start({ cohortId, initialIntent }) {
  const [list, setList] = useState([]);
  const [examples, setExamples] = useState([]);
  const [intent, setIntent] = useState(initialIntent || "");
  const [cohort, setCohort] = useState(null);
  const [busy, setBusy] = useState("");
  const [concepts, setConcepts] = useState([]);
  useEffect(() => {
    api("/api/research/designs").then(setList);
    api("/api/research/examples").then((e) => { setExamples(e.design); setIntent((v) => v || e.design[0]); });
    api("/api/concepts").then(setConcepts);
  }, []);
  useEffect(() => { if (cohortId) api(`/api/cohort/query/${cohortId}`).then(setCohort); else setCohort(null); }, [cohortId]);
  const cname = (it) => itemLabel(it, concepts);

  const create = async (manual) => {
    setBusy(manual ? "빈 설계 만드는 중…" : "AI가 연구를 설계하는 중…");
    try {
      const r = await api("/api/research/designs", { method: "POST", body: { intent, cohort_query_id: cohortId ? Number(cohortId) : null, manual } });
      go(`/design/${r.design_id}`);
    } finally { setBusy(""); }
  };

  return (
    <>
      <PageHead title="비교군·대조군 설정" desc="대상군·비교군·대조군은 연구자가 정의합니다(자동 추천·자동 설정 없음). 각 군의 모수(대상자 수)를 협력 병원 집계로 확인하면, 그 결과가 연구계획서·심의신청서의 군 정의표·기관별 규모표로 들어갑니다." />
      <Card title="새로 정의하기" right={<span className="muted small">AI 초안은 참고용 - 연구자가 확인·수정</span>}>
        {cohort && (
          <div className="callout mb">
            <b>코호트 탐색 #{cohort.query_id}의 조건을 공통 대상으로 사용합니다</b>
            <div className="muted">{cohort.nl_text} · 포함: {(cohort.criteria.include || []).map(cname).join(", ") || "-"} · 제외: {(cohort.criteria.exclude || []).map(cname).join(", ") || "-"}</div>
          </div>
        )}
        <Field label="연구 의도 (무엇을 무엇과 비교해 무엇을 보려는지)">
          <textarea rows={3} value={intent} onChange={(e) => setIntent(e.target.value)} placeholder="연구 질문을 한 문장으로 (예: 당뇨병 환자에서 메트포르민 복용과 심근경색 위험)" />
        </Field>
        <div className="row mt">
          {examples.map((ex) => <a key={ex} className="chip" onClick={() => setIntent(ex)}>{ex.slice(0, 26)}…</a>)}
          <span className="spacer" />
          {busy && <span className="gen-progress"><Spinner ai />{busy}</span>}
          <Btn kind="ghost" icon="sparkle" disabled={!!busy || intent.trim().length < 5} onClick={() => create(false)} title="연구 의도로 조건 초안을 만듭니다. 연구자가 반드시 확인·수정">AI 초안 (참고)</Btn>
          <Btn kind="primary" disabled={!!busy} onClick={() => create(true)}>직접 정의 시작</Btn>
        </div>
      </Card>
      <Card title="내 비교군·대조군 정의">
        {list.length ? (
          <table>
            <thead><tr><th>#</th><th>연구과제명</th><th>연구 의도</th><th>모수 확인</th><th>신청</th><th>수정일</th></tr></thead>
            <tbody>{list.map((d) => (
              <tr key={d.design_id} className="click" onClick={() => go(`/design/${d.design_id}`)}>
                <td>{d.design_id}</td><td><b>{d.title || "(제목 없음)"}</b></td><td className="muted">{(d.intent_text || "").slice(0, 40)}</td>
                <td>{d.size_status ? <Badge t={d.size_status} /> : <span className="muted">-</span>}</td><td>{d.appl_cnt ? `${d.appl_cnt}건` : "-"}</td><td>{day(d.updated_at)}</td>
              </tr>))}
            </tbody>
          </table>
        ) : <Empty title="아직 정의한 것이 없습니다">위에서 연구 의도를 입력하고 직접 정의를 시작하세요.</Empty>}
      </Card>
    </>
  );
}

/* ---------------------------------------------------------------- 설계 편집 */
const ikey = (it) => (it ? `${it.domain}|${it.concept_id}|${it.value_min ?? ""}|${it.value_max ?? ""}|${it.descendants ?? ""}` : "");

function Editor({ id }) {
  const [row, setRow] = useState(null);
  const [d, setD] = useState(null);
  const [dirty, setDirty] = useState(false);
  const [concepts, setConcepts] = useState([]);
  const [appl, setAppl] = useState(null);
  const [size, setSize] = useState(null);
  const [busy, setBusy] = useState("");
  const [showRaw, setShowRaw] = useState(false);
  const timer = useRef(null);

  const load = async () => {
    const r = await api(`/api/research/designs/${id}`);
    setRow(r); setD(r.design); setDirty(false);
    if (r.size_check?.status === "완료") setSize(r.size_check); else setSize(null);
  };
  useEffect(() => { api("/api/concepts").then(setConcepts); load(); return () => clearInterval(timer.current); }, [id]); // eslint-disable-line
  useEffect(() => { if (row) api(`/api/research/designs/${id}/applicability`).then(setAppl); }, [row?.updated_at]); // eslint-disable-line

  if (!d) return <Empty>불러오는 중…</Empty>;
  const set = (patch) => { setD((x) => ({ ...x, ...patch })); setDirty(true); };
  const setPop = (patch) => set({ population: { ...d.population, ...patch } });
  const setGroup = (key, patch) => set({ [key]: { ...d[key], ...patch } });
  const cname = (it) => itemLabel(it, concepts);
  const numOrNull = (v) => (v === "" ? null : Number(v));

  const save = async () => {
    const clean = (g) => ({ ...g, include: filled(g.include), exclude: filled(g.exclude) });
    const body = { ...d, population: clean(d.population), reference_group: clean(d.reference_group), comparison_group: clean(d.comparison_group) };
    const r = await api(`/api/research/designs/${id}`, { method: "PUT", body: { design: body } });
    setRow(r); setD(r.design); setDirty(false); setSize(null);
    return r;
  };
  const run = async (label, fn) => { setBusy(label); try { await fn(); } finally { setBusy(""); } };
  const sizeCheck = () => run("협력 병원 3곳이 두 군을 집계하는 중…", async () => {
    if (dirty) await save();
    await api(`/api/research/designs/${id}/size-check`, { method: "POST" });
    clearInterval(timer.current);
    await new Promise((resolve) => {
      const tick = async () => {
        const s = await api(`/api/research/designs/${id}/size-check`);
        setSize(s);
        if (s.status === "완료") { clearInterval(timer.current); resolve(); }
      };
      tick(); timer.current = setInterval(tick, 1000);
    });
  });
  const apply = () => run("활용 신청서 만드는 중…", async () => {
    if (dirty) await save();
    const a = await api("/api/research/applications", { method: "POST", body: { design_id: id, cohort_query_id: row.cohort_query_id } });
    go(`/apply/${a.appl_id}`);
  });

  const meta = row.ai_meta;
  const idxOptions = (key) => {
    const strip = ({ window, min_count, min_days, ...rest }) => rest; // eslint-disable-line no-unused-vars
    const opts = [...filled(d[key].include), ...filled(d.population.include)].filter((o) => !o.window).map(strip);
    const cur = d[key].index_item;
    if (cur && !opts.some((o) => ikey(o) === ikey(cur))) opts.push(cur);
    return opts.filter((o, i) => opts.findIndex((x) => ikey(x) === ikey(o)) === i);
  };

  return (
    <>
      <div className="row mb"><Btn kind="ghost" size="sm" icon="back" onClick={() => go("/design")}>목록</Btn></div>
      <PageHead title={d.title || "(제목 없음)"} desc={row.intent_text && `연구 의도: ${row.intent_text}`}>
        {meta ? <AiBadge>AI 설계 · {meta.model_name?.split("/").pop()} · {(meta.latency_ms / 1000).toFixed(1)}초{meta.fallback ? " · 예비 AI" : ""}</AiBadge> : <Badge>직접 설계</Badge>}
      </PageHead>

      <div className="doc-bar">
        {dirty ? <Badge tone="warn">저장 안 된 수정이 있습니다</Badge> : <Badge tone="ok">저장됨</Badge>}
        <Btn kind={dirty ? "primary" : ""} icon="save" disabled={!dirty || !!busy} onClick={() => run("저장·재검증 중…", save)}>저장(재검증)</Btn>
        {meta && <Btn kind="ghost" size="sm" onClick={() => setShowRaw(!showRaw)}>{showRaw ? "AI 원본 닫기" : "AI 원본 응답"}</Btn>}
        <span className="spacer" />
        {busy && <span className="gen-progress"><Spinner />{busy}</span>}
        <Btn icon="users" disabled={!!busy} onClick={sizeCheck}>규모 사전검증</Btn>
        <Btn kind="primary" icon="arrow" disabled={!!busy} onClick={apply}>이 설계로 활용 신청</Btn>
      </div>
      {showRaw && <pre>{JSON.stringify(row.raw || row.design, null, 2)}</pre>}

      <Card title="AI 결과 검증" sub="AI가 만든 설계를 그대로 쓰지 않고 규칙으로 점검·보정한 내용입니다">
        <Checks items={row.validation?.length ? row.validation : [{ level: "ok", msg: "보정할 문제가 없습니다" }]} />
      </Card>

      <Card title="연구 개요">
        <div className="form-grid">
          <Field label="연구과제명" wide><input value={d.title} onChange={(e) => set({ title: e.target.value })} /></Field>
          <Field label="연구 목적" wide><textarea rows={2} value={d.objective} onChange={(e) => set({ objective: e.target.value })} /></Field>
        </div>
      </Card>

      <Card title="공통 대상" sub="두 군 모두에 적용되는 조건">
        <div className="row mb">
          <label className="row">성별 <select value={d.population.gender || ""} onChange={(e) => setPop({ gender: e.target.value || null })}>
            <option value="">전체</option><option value="M">남</option><option value="F">여</option></select></label>
          <label className="row">나이 <input type="number" style={{ width: 70 }} value={d.population.age_min ?? ""} onChange={(e) => setPop({ age_min: numOrNull(e.target.value) })} /> ~
            <input type="number" style={{ width: 70 }} value={d.population.age_max ?? ""} onChange={(e) => setPop({ age_max: numOrNull(e.target.value) })} /></label>
          <label className="row">연구 기간 <input type="date" value={d.population.period?.from || ""} onChange={(e) => setPop({ period: { ...d.population.period, from: e.target.value || undefined } })} /> ~
            <input type="date" value={d.population.period?.to || ""} onChange={(e) => setPop({ period: { ...d.population.period, to: e.target.value || undefined } })} /></label>
        </div>
        <div className="grid2">
          <CondList label="포함 조건 (모두 만족)" items={d.population.include} concepts={concepts} allowWindow onChange={(v) => setPop({ include: v })} />
          <CondList label="제외 조건 (하나라도 해당하면 제외)" items={d.population.exclude} concepts={concepts} allowWindow onChange={(v) => setPop({ exclude: v })} />
        </div>
      </Card>

      <div className="group-cols mb">
        {GROUPS.map(([key, nm, cls]) => (
          <div key={key} className={`group-card ${cls}`}>
            <div className="gh"><b>{nm}</b><input value={d[key].label} onChange={(e) => setGroup(key, { label: e.target.value })} style={{ flex: 1 }} /></div>
            <CondList label="이 군의 포함 조건" items={d[key].include} concepts={concepts} allowWindow onChange={(v) => setGroup(key, { include: v })} />
            <CondList label="이 군의 제외 조건" items={d[key].exclude} concepts={concepts} allowWindow onChange={(v) => setGroup(key, { exclude: v })} />
            <div className="sub-label">관찰 시작일(인덱스일)</div>
            <select className="full" value={ikey(d[key].index_item)} onChange={(e) => {
              const it = idxOptions(key).find((o) => ikey(o) === e.target.value);
              setGroup(key, { index_item: it || null });
            }}>
              <option value="">(지정 안 함 - '한 번이라도' 기준)</option>
              {idxOptions(key).map((o) => <option key={ikey(o)} value={ikey(o)}>{DOMAIN_KOR[o.domain]} · {cname(o)} 최초 발생일</option>)}
            </select>
          </div>
        ))}
      </div>

      <Card title="결과변수 · 관찰기간 · 비교 논리">
        <div className="form-grid">
          <Field label="결과변수 (관찰 시작 이후 발생 - 진단·처치·입원 등)">
            <div className="row">
              <ConceptPicker value={d.outcome} concepts={concepts} domains={["Condition", "Procedure", "Visit"]} placeholder="결과변수 검색"
                             onPick={(r) => set({ outcome: { domain: r.domain_id, concept_id: r.concept_id, ...(r.child_cnt > 0 ? { descendants: true } : {}) } })} />
              {d.outcome && <Btn size="sm" kind="ghost" icon="x" onClick={() => set({ outcome: null })} title="비우기" />}
            </div>
            {d.outcome && <div className="muted">{cname(d.outcome)}</div>}
          </Field>
          <Field label="관찰기간">
            <div className="row">
              <select value={FOLLOWUP.some(([v]) => v === d.followup_days) ? d.followup_days : ""} onChange={(e) => e.target.value && set({ followup_days: Number(e.target.value) })}>
                {FOLLOWUP.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                {!FOLLOWUP.some(([v]) => v === d.followup_days) && <option value="">{d.followup_days}일</option>}
              </select>
              <label className="row small"><input type="checkbox" checked={d.exclude_prior_outcome} onChange={(e) => set({ exclude_prior_outcome: e.target.checked })} />관찰 시작 전에 결과변수가 있던 환자 제외</label>
            </div>
          </Field>
          <Field label="보정 변수 (쉼표로 구분)" wide>
            <input value={(d.covariates || []).join(", ")} onChange={(e) => set({ covariates: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} />
          </Field>
          <Field label="비교 논리 (두 군을 이렇게 나눈 이유 - 심의신청서에 쓰입니다)" wide>
            <textarea rows={3} value={d.rationale || ""} onChange={(e) => set({ rationale: e.target.value })} />
          </Field>
        </div>
      </Card>

      <Applicability a={appl} dirty={dirty} />
      <SizeCheck size={size} d={d} />
    </>
  );
}

function Applicability({ a, dirty }) {
  if (!a) return null;
  return (
    <Card title="병원별 적용 가능성" sub="병원 메타데이터(포함 개념·데이터 기간)에 설계의 조건이 실제로 있는지 확인합니다"
          right={dirty && <Badge tone="warn">저장하면 다시 계산됩니다</Badge>}>
      <Checks items={a.warnings} />
      <div className="table-wrap mt">
        <table className="matrix">
          <thead><tr><th>구분</th><th>조건</th>{a.orgs.map((o) => <th key={o.org_id} className="num" style={{ textAlign: "center" }}>{o.org_nm}</th>)}</tr></thead>
          <tbody>
            {a.rows.map((r, i) => (
              <tr key={i}><td className="muted nowrap">{r.role}</td><td><b>{r.name}</b> <span className="muted">{r.domain}</span></td>
                {a.orgs.map((o) => {
                  const c = r.cells[o.org_id];
                  return <td key={o.org_id} className="cell">{c.present == null ? <span className="muted">모수 확인</span> : c.present ? <span className="mark-ok">✓ <span className="muted">{c.persons ? `${c.via_children ? "하위 합계 " : ""}${fmt(c.persons)}명` : "<10명"}</span></span> : <span className="mark-no">✕ 없음</span>}</td>;
                })}
              </tr>))}
            <tr><td className="muted">데이터 기간</td><td />{a.orgs.map((o) => <td key={o.org_id} className="cell"><span className={o.period_ok ? "" : "mark-no"}>{o.temporal}</span></td>)}</tr>
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function SizeCheck({ size, d }) {
  if (!size) return (
    <Card title="규모·분포 사전검증"><Empty>상단의 ‘규모 사전검증’을 누르면 협력 병원 3곳이 두 군의 대상자 수·성별·연령·결과 발생 수를 병원 안에서 집계해 돌려줍니다.</Empty></Card>
  );
  const orgs = (size.groups?.reference_group || []).map((x) => x.org_nm);
  const s = size.summary;
  return (
    <Card title="규모·분포 사전검증" sub="협력 병원 집계 · 10명 미만 억제" right={size.status !== "완료" && <span className="gen-progress"><Spinner />집계 중</span>}>
      <div className="table-wrap">
        <table>
          <thead><tr><th>군</th>{orgs.map((o) => <th key={o} className="num">{o}</th>)}<th className="num">합계</th><th className="num">결과 발생</th><th className="num">발생률</th><th className="num">남성</th><th className="num">70세+</th></tr></thead>
          <tbody>{GROUPS.map(([g, nm]) => (
            <tr key={g}>
              <td><b>{nm}</b><div className="muted">{d[g].label}</div></td>
              {(size.groups?.[g] || []).map((x) => <td key={x.org_id || x.org_nm} className="num">{x.status === "DONE" ? fmt(x.result.total) : x.status === "ERROR" ? "오류" : <Spinner />}</td>)}
              <td className="num"><b>{s ? s[g].total.toLocaleString() : "-"}</b></td>
              <td className="num">{s?.[g].outcome_n == null ? "-" : s[g].outcome_n === 0 && s[g].outcome_suppressed ? "<10" : `${s[g].outcome_n.toLocaleString()}${s[g].outcome_suppressed ? "+α" : ""}`}</td>
              <td className="num">{s?.[g].outcome_n ? pct(s[g].outcome_rate, 1) : "-"}</td>
              <td className="num">{pct(s?.[g].male_ratio)}</td><td className="num">{pct(s?.[g].old_ratio)}</td>
            </tr>))}
          </tbody>
        </table>
      </div>
      {s && <Checks items={size.warnings} />}
      {s && (
        <div className="grid2 mt">
          {GROUPS.map(([g, nm]) => {
            const ages = {};
            (size.groups[g] || []).forEach((x) => Object.entries(x.result?.by_age || {}).forEach(([k, v]) => { ages[k] = (ages[k] || 0) + (v || 0); }));
            return <div key={g}><div className="sub-label">{nm} 연령 분포 (기관 합계)</div><Bars data={ages} /></div>;
          })}
        </div>
      )}
    </Card>
  );
}
