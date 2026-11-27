// 관리자 - 데이터셋 관리 (SFR-047 등록·수정, 버전 관리, 민감정보 즉시 알림)
import { useEffect, useMemo, useState } from "react";
import { api, dt, errText } from "../../api";
import { go } from "../../router";
import { Badge, Btn, Card, Empty, Field, Icon, Overlay, PageHead, Spinner, toast } from "../../components/ui";
import { OrgPicker } from "./OrgAdmin";

const FLOW = ["작성", "검증", "승인", "적용"];

export default function DatasetAdmin({ route }) {
  const [, , id, , vid] = route.parts;     // /admin/datasets/:id/v/:vid
  if (id && vid) return <VersionEditor datasetId={Number(id)} versionId={Number(vid)} />;
  return <List />;
}

function List() {
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [st, setSt] = useState("");
  const [creating, setCreating] = useState(false);
  const load = () => api(`/api/admin/meta/datasets?status=${encodeURIComponent(st)}`).then(setRows);
  useEffect(() => { load(); }, [st]); // eslint-disable-line
  const shown = useMemo(() => (rows || []).filter((r) => !q || `${r.title} ${r.org_name} ${r.dataset_code}`.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  const newVersion = async (r) => {
    const x = await api(`/api/admin/meta/datasets/${r.dataset_id}/versions`, { method: "POST", body: { note: "관리자 수정" } });
    go(`/admin/datasets/${r.dataset_id}/v/${x.dataset_version_id}`);
  };
  const reindex = async () => { const r = await api("/api/admin/meta/search-index", { method: "POST", body: {} }); toast(r.message, "ok"); };
  return (
    <>
      <PageHead title="데이터셋 관리" desc="HealthDCAT-KR 기준 메타데이터를 등록·수정합니다. 수정은 새 버전으로 만들어 검증·승인 후 적용되며, 이전 버전은 '종료'로 남습니다.">
        <Btn icon="refresh" onClick={reindex} title="검색용 색인(키워드) 갱신 + 의미검색 임베딩">검색 색인 갱신</Btn>
        <Btn kind="primary" icon="plus" onClick={() => setCreating(true)}>새 데이터셋</Btn>
      </PageHead>
      <div className="row mb">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="이름·기관·코드로 거르기" style={{ width: 320 }} />
        <select value={st} onChange={(e) => setSt(e.target.value)}><option value="">전체 상태</option>{["작성", "검증", "승인", "반려", "적용", "종료"].map((s) => <option key={s}>{s}</option>)}</select>
        <span className="muted">{shown.length}건</span>
      </div>
      <div className="card" style={{ padding: 0 }}>
        {!rows ? <Empty>불러오는 중…</Empty> : <div className="table-wrap"><table>
          <thead><tr><th>데이터셋</th><th>제공기관</th><th>구분</th><th>신청 방식</th><th>버전</th><th>논문 검수 전</th><th /></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={r.dataset_id}>
              <td><a onClick={() => go(`/dataset/${r.dataset_id}`)}><b>{r.title || r.dataset_code}</b></a>
                <div className="muted small">{r.dataset_code} · {r.dataset_kind}{(r.offerings || []).length ? ` · 제공 ${r.offerings.map((o) => `${o.cd}(${o.channel})`).join(", ")}` : " · 제공 없음(상위 묶음으로 신청)"}</div></td>
              <td>{r.org_name}</td><td><Badge tone={`cat-${r.category}`}>{r.category}</Badge> <span className="muted small">{r.dataset_type}</span></td>
              <td><Badge t={r.access_type} /></td>
              <td><div className="vstat">{(r.versions || []).map((v) => (
                <a key={v.id} onClick={() => go(`/admin/datasets/${r.dataset_id}/v/${v.id}`)} title={dt(v.updated_at)}>
                  <Badge t={v.status}>v{v.seq} {v.status}{v.sensitive ? " ⚠" : ""}</Badge></a>))}</div></td>
              <td>{r.papers_wait ? <a onClick={() => go(`/admin/papers/${r.dataset_id}`)}><Badge tone="warn">{r.papers_wait}</Badge></a> : "-"}</td>
              <td className="nowrap"><Btn size="sm" icon="edit" onClick={() => newVersion(r)}>수정(새 버전)</Btn></td>
            </tr>))}
          </tbody></table></div>}
      </div>
      {creating && <CreateModal onClose={() => setCreating(false)} />}
    </>
  );
}

function CreateModal({ onClose }) {
  const [o, setO] = useState(null);
  const [f, setF] = useState({ dataset_code: "", catalog_id: "", title: "", provider: "", category: "임상", dataset_type: "", access_type: "링크연결", access_url: "" });
  const [org, setOrg] = useState({ text: "", org_id: null, new_org: null });
  useEffect(() => { api("/api/admin/meta/options").then((x) => { setO(x); setF((y) => ({ ...y, catalog_id: x.catalogs[0]?.catalog_id || "" })); }); }, []);
  const save = async () => {
    try {
      const r = await api("/api/admin/meta/datasets", { method: "POST", body: { ...f, catalog_id: Number(f.catalog_id), provider: org.text.trim(), provider_org_id: org.org_id || undefined, new_org: org.new_org || undefined }, quiet: true });
      onClose(); go(`/admin/datasets/${r.dataset_id}/v/${r.dataset_version_id}`);
    } catch (e) { toast(errText(e), "error"); }
  };
  const inp = (k, props = {}) => <input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} {...props} />;
  return (
    <Overlay onClose={onClose} center>
      <div className="modal" style={{ width: 620 }}>
        <button className="x-btn" onClick={onClose}>✕</button>
        <h3>새 데이터셋 등록</h3>
        <p className="muted">기본 정보를 넣으면 1번 버전이 '작성' 상태로 만들어집니다. 나머지 HealthDCAT-KR 항목은 다음 화면에서 채웁니다.</p>
        {!o ? <Empty>…</Empty> : <div className="form-grid">
          <Field label="데이터셋 코드 (고유)">{inp("dataset_code", { placeholder: "예: KCURE-OOO병원_위암" })}</Field>
          <Field label="카탈로그"><select value={f.catalog_id} onChange={(e) => setF({ ...f, catalog_id: e.target.value })}>{o.catalogs.map((c) => <option key={c.catalog_id} value={c.catalog_id}>{c.title}</option>)}</select></Field>
          <Field label="제목 (dct:title)" wide>{inp("title")}</Field>
          <div className="field wide"><span>데이터 제공 기관 (dct:publisher)</span><OrgPicker value={org} onChange={setOrg} /></div>
          <Field label="구분 (상위 분류)"><select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{o.categories.map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="유형 (세부)">{inp("dataset_type", { placeholder: "예: 임상, Baseline, 표본" })}</Field>
          <Field label="신청 방식"><select value={f.access_type} onChange={(e) => setF({ ...f, access_type: e.target.value })}>{o.access_types.map((c) => <option key={c}>{c}</option>)}</select></Field>
          {f.access_type === "링크연결" && <Field label="신청 창구 링크" wide>{inp("access_url", { placeholder: "https://" })}</Field>}
        </div>}
        <div className="row end mt"><Btn onClick={onClose}>취소</Btn><Btn kind="primary" onClick={save}>등록</Btn></div>
      </div>
    </Overlay>
  );
}

function VersionEditor({ datasetId, versionId }) {
  const [v, setV] = useState(null);
  const [rows, setRows] = useState({});       // attribute_id → [{value, raw_value, ...}]
  const [dirty, setDirty] = useState(false);
  const [result, setResult] = useState(null);
  const [only, setOnly] = useState("all");
  const [hold, setHold] = useState(null);
  const load = async () => {
    const x = await api(`/api/admin/meta/versions/${versionId}`);
    setV(x);
    const m = {};
    x.groups.forEach((g) => g.items.forEach((i) => { m[i.attribute_id] = i.values.length ? i.values.map((y) => ({ ...y })) : [{ value_seq: 1, value: "" }]; }));
    setRows(m); setDirty(false);
  };
  useEffect(() => { setV(null); setResult(null); load(); }, [versionId]); // eslint-disable-line
  if (!v) return <Empty><Spinner /> 불러오는 중…</Empty>;
  const editable = ["작성", "반려"].includes(v.status);
  const upd = (aid, i, k, val) => { setRows((r) => ({ ...r, [aid]: r[aid].map((x, j) => (j === i ? { ...x, [k]: val } : x)) })); setDirty(true); };
  const add = (aid) => { setRows((r) => ({ ...r, [aid]: [...r[aid], { value_seq: r[aid].length + 1, value: "" }] })); setDirty(true); };
  const save = async () => {
    const body = Object.entries(rows).flatMap(([aid, xs]) => xs.map((x, i) => ({ attribute_id: Number(aid), value_seq: i + 1, value: x.value, raw_value: x.raw_value,
      value_origin: x.value_origin, missing_reason: x.missing_reason, evidence_loc: x.evidence_loc, note: x.note, doc_id: x.doc_id })));
    try {
      const r = await api(`/api/admin/meta/versions/${versionId}/values`, { method: "PUT", body: { rows: body }, quiet: true });
      setResult(r); await load();
      toast(r.sensitive.length ? `저장했습니다 - 민감정보 의심 ${r.sensitive.length}건을 확인하세요` : "저장했습니다", r.sensitive.length ? "error" : "ok");
    } catch (e) { toast(errText(e), "error"); }
  };
  const act = async (action) => {
    const reason = action === "reject" ? prompt("반려 사유") : null;
    if (action === "reject" && !reason) return;
    if (dirty && !confirm("저장하지 않은 변경이 있습니다. 버리고 진행할까요?")) return;
    try { await api(`/api/admin/meta/versions/${versionId}/status`, { method: "POST", body: { action, reason }, quiet: true }); toast("처리했습니다", "ok"); load(); }
    catch (e) {
      if (e.body?.hold) { setHold(e.body); return; }   // 검색 시험 실패 → 적용 보류 (버전은 '승인' 그대로)
      toast(errText(e), "error");
    }
  };
  const force = async () => {
    const reason = prompt("강제 적용 사유 (기록에 남습니다)\n예: 의정원 요청으로 데이터 범위 변경 — 정답지 수정 예정");
    if (!reason) return;
    try { await api(`/api/admin/meta/versions/${versionId}/status`, { method: "POST", body: { action: "apply", force: true, reason }, quiet: true });
      setHold(null); toast("강제 적용했습니다 (검색 문서 반영 · 기록 남김)", "ok"); load(); }
    catch (e) { toast(errText(e), "error"); }
  };
  const del = async () => {
    if (!confirm("이 버전을 지울까요?")) return;
    try { await api(`/api/admin/meta/versions/${versionId}`, { method: "DELETE", quiet: true }); go("/admin/datasets"); } catch (e) { toast(errText(e), "error"); }
  };
  const sens = result?.sensitive || v.sensitive || [];
  const idx = FLOW.indexOf(v.status);
  return (
    <>
      <div className="row mb"><Btn kind="ghost" size="sm" icon="back" onClick={() => go("/admin/datasets")}>데이터셋 목록</Btn></div>
      <PageHead title={`${v.title || v.dataset_code} · v${v.version_seq}`} desc={`${v.dataset_code} · ${v.provider || "-"} · ${v.catalog_title} · ${v.batch_name || "수기"} · 수정 ${dt(v.updated_at)} ${v.updated_by || ""}`}>
        <a className="btn" onClick={() => go(`/dataset/${datasetId}?v=${versionId}`)}><Icon n="ext" />연구자 화면으로 보기</a>
      </PageHead>
      <Card>
        <div className="row">
          <div className="flowbar">{FLOW.map((s, i) => <span key={s} className={v.status === s ? "on" : i < idx ? "done" : ""}>{s}</span>)}{v.status === "반려" && <span className="on" style={{ background: "var(--bad)" }}>반려</span>}{v.status === "종료" && <span className="on">종료</span>}</div>
          <span className="spacer" />
          {editable && <><Btn icon="save" disabled={!dirty} onClick={save}>저장</Btn><Btn kind="primary" disabled={dirty} onClick={() => act("submit")}>검증 요청</Btn><Btn kind="ghost" onClick={del}>버전 삭제</Btn></>}
          {v.status === "검증" && <><Btn onClick={() => act("withdraw")}>되돌리기</Btn><Btn kind="ghost" onClick={() => act("reject")}>반려</Btn><Btn kind="primary" onClick={() => act("approve")}>승인</Btn></>}
          {v.status === "승인" && <><Btn onClick={() => act("withdraw")}>되돌리기</Btn><Btn kind="primary" onClick={() => act("apply")}>적용 (공개 버전 교체)</Btn></>}
        </div>
        {v.reject_reason && <div className="callout warn mt">반려 사유: {v.reject_reason}</div>}
        {hold && <div className="callout warn mt" style={{ display: "block" }}><b>검색 시험 실패로 적용을 보류했습니다.</b> 연구자 화면·검색은 이전 버전 그대로이고, 이 버전은 '승인' 상태로 남습니다.
          <table className="mt"><thead><tr><th>케이스</th><th>검색어</th><th className="num">기대</th><th className="num">실제</th><th>결과</th></tr></thead>
            <tbody>{hold.tests.map((t) => <tr key={t.case_cd}><td>{t.case_cd}</td><td>{t.query_txt}</td><td className="num">{t.expected_cnt}</td><td className="num">{t.actual_cnt}</td>
              <td>{t.is_pass ? <Badge tone="ok">통과</Badge> : t.is_blocking ? <Badge tone="bad">실패 (차단)</Badge> : <Badge>실패 (참고)</Badge>}</td></tr>)}</tbody></table>
          <div className="small mt">실수라면 '되돌리기'로 고친 뒤 다시 적용하세요. 의도한 변경이면 의정원과 합의해 정답지를 고치거나(처리할 일 › 검색 시험), 사유를 남기고 강제 적용할 수 있습니다.</div>
          <div className="row mt"><Btn size="sm" onClick={() => setHold(null)}>닫기</Btn><Btn size="sm" kind="primary" onClick={force}>사유 입력 후 강제 적용</Btn></div></div>}
        {v.changed?.length > 0 && <div className="muted mt">현재 적용본과 달라진 항목 {v.changed.length}개 (노란 표시)</div>}
      </Card>
      {sens.length > 0 && <div className="sens"><b>민감정보 알림 - 저장 시점 검사 결과 {sens.length}건</b>
        {sens.map((x, i) => <div key={i}>· {x.label}: {x.kind} 의심 ({x.sample})</div>)}
        <div className="small mt">공개 메타데이터에 개인 연락처·식별정보가 들어가지 않도록 확인하세요. (알림만 하고 저장은 막지 않습니다)</div></div>}
      {result?.problems?.length > 0 && <div className="callout warn mb">형식 변환 확인: {result.problems.map((p) => `${p.label}(${p.msg})`).join(", ")}</div>}
      <div className="row mb"><span className="muted">보기:</span>
        {[["all", "전체"], ["filled", "값 있는 항목"], ["empty", "빈 항목"], ["required", "필수"]].map(([k, l]) => <Btn key={k} size="sm" kind={only === k ? "navy" : ""} onClick={() => setOnly(k)}>{l}</Btn>)}</div>
      {v.groups.map((g) => {
        const items = g.items.filter((i) => {
          const has = (rows[i.attribute_id] || []).some((x) => x.value);
          return only === "all" || (only === "filled" && has) || (only === "empty" && !has) || (only === "required" && i.requirement === "필수");
        });
        if (!items.length) return null;
        return (
          <Card key={g.class} title={g.label} sub={`${items.length}개 항목`}>
            {items.map((i) => (
              <div key={i.attribute_id} className={`attr-row ${v.changed?.includes(i.attribute_id) ? "changed" : ""}`}>
                <div className="lbl"><b>{i.label}{i.requirement === "필수" && <span style={{ color: "var(--bad)" }}> *</span>}</b><span className="rdf">{i.rdf}</span>
                  <div className="muted small">{i.value_type}{i.repeatable ? " · 여러 값" : ""}</div></div>
                <div>
                  {(rows[i.attribute_id] || []).map((x, j) => (
                    <div key={j} className="mb">
                      {i.value_type === "CODE" && i.code_set_id ? (
                        <CodeSelect setId={i.code_set_id} value={x.value} disabled={!editable} onChange={(val) => upd(i.attribute_id, j, "value", val)} />
                      ) : (
                        <textarea rows={(x.value || "").length > 80 ? 3 : 1} className="full" disabled={!editable} value={x.value || ""}
                                  placeholder={i.value_type === "PERIOD" ? "YYYY-MM-DD ~ YYYY-MM-DD" : i.value_type === "DATE" ? "YYYY-MM-DD" : i.definition}
                                  onChange={(e) => upd(i.attribute_id, j, "value", e.target.value)} />
                      )}
                      <div className="ev-grid">
                        <select disabled={!editable} value={x.value_origin || ""} onChange={(e) => upd(i.attribute_id, j, "value_origin", e.target.value)}>
                          <option value="">출처 구분</option>{["원문", "가공", "제안", "시스템"].map((o) => <option key={o}>{o}</option>)}</select>
                        <input disabled={!editable} placeholder="근거 원문" value={x.raw_value || ""} onChange={(e) => upd(i.attribute_id, j, "raw_value", e.target.value)} />
                        <input disabled={!editable} placeholder="근거 위치 (예: PDF 6쪽 요약표)" value={x.evidence_loc || ""} onChange={(e) => upd(i.attribute_id, j, "evidence_loc", e.target.value)} />
                        <input disabled={!editable} placeholder={x.value ? "비고" : "누락 이유 (비었을 때)"} value={(x.value ? x.note : x.missing_reason) || ""}
                               onChange={(e) => upd(i.attribute_id, j, x.value ? "note" : "missing_reason", e.target.value)} />
                      </div>
                      {x.file_name && <div className="muted small">📄 {x.file_name}</div>}
                    </div>
                  ))}
                  {editable && i.repeatable && <Btn size="sm" kind="ghost" icon="plus" onClick={() => add(i.attribute_id)}>값 추가</Btn>}
                </div>
              </div>
            ))}
          </Card>
        );
      })}
      <Card title="항목정의서" sub={`테이블 ${v.tables.length}개`}>
        {v.tables.length ? <table><thead><tr><th>테이블</th><th>한글명</th><th>항목 수</th><th>코드 연결</th></tr></thead>
          <tbody>{v.tables.map((t) => <tr key={t.table_id}><td><code>{t.table_name}</code></td><td>{t.table_name_ko}</td><td>{t.elements.length}</td>
            <td className="muted">{t.elements.filter((e) => e.code_set_id || e.code_system_id).length}개 (이름매칭 {t.elements.filter((e) => e.code_link_method === "이름매칭").length})</td></tr>)}</tbody></table>
          : <Empty>등록된 항목정의서가 없습니다. 항목정의서 엑셀(K-CURE 카탈로그 레이아웃)은 tools/import_lv2.py 로 올립니다.</Empty>}
      </Card>
    </>
  );
}

const _codeCache = {};
function CodeSelect({ setId, value, onChange, disabled }) {
  const [c, setC] = useState(_codeCache[setId]);
  useEffect(() => { if (!c) api(`/api/v2/code-sets/${setId}`).then((x) => { _codeCache[setId] = x; setC(x); }); }, [setId]); // eslint-disable-line
  return (
    <select className="full" disabled={disabled} value={value || ""} onChange={(e) => onChange(e.target.value)}>
      <option value="">(선택)</option>
      {(c?.values || []).map((v) => <option key={v.code} value={v.code_name}>{v.code_name} ({v.code})</option>)}
      {value && c && !c.values.some((v) => v.code_name === value) && <option value={value}>{value} (허용값 아님)</option>}
    </select>
  );
}
