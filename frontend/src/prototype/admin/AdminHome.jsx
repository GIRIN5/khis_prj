// 관리자 - 처리할 일: 메타데이터 버전 검증·승인 대기, 민감정보 알림, 논문 연결 승인 대기, 신청 접수
import { useEffect, useState } from "react";
import { api, dt, errText } from "../../api";
import { go } from "../../router";
import { Badge, Btn, Card, Empty, PageHead, toast } from "../../components/ui";

export default function AdminHome() {
  const [q, setQ] = useState(null);
  const [apps, setApps] = useState(null);
  const [s, setS] = useState(null);
  const reload = () => api("/api/admin/meta/queue").then(setQ);
  useEffect(() => {
    api("/api/admin/meta/queue").then(setQ);
    api("/api/admin/applications").then(setApps);
    api("/api/v2/stats").then(setS);
  }, []);
  if (!q || !apps) return <Empty>불러오는 중…</Empty>;
  const wait = (st) => q.versions.filter((v) => v.status === st);
  const sens = q.versions.filter((v) => v.sensitive > 0);
  const newApps = apps.items.filter((a) => ["접수", "서류검토", "DRB심의"].includes(a.status));
  return (
    <>
      <PageHead title="처리할 일" desc="메타데이터 등록·수정은 '작성 → 검증 → 승인 → 적용' 순서로 처리합니다. 적용된 버전만 연구자 화면에 보이고, 신청서는 신청 시점의 버전을 기준으로 합니다." />
      <div className="adm-kpis">
        <div className="kpi"><div className="k">검증 대기 버전</div><div className="v">{wait("검증").length}</div><div className="s">Agent 자동 전송 포함</div></div>
        <div className="kpi"><div className="k">적용 대기 (승인됨)</div><div className="v">{wait("승인").length}</div></div>
        <div className="kpi"><div className="k">논문 연결 검수 전</div><div className="v">{q.papers.reduce((a, p) => a + Number(p.waiting), 0)}</div><div className="s">자동 분류로 공개 중 · 담당자 확인 전</div></div>
        <div className="kpi"><div className="k">심사 중 신청</div><div className="v">{newApps.length}</div></div>
        {q.orgs_pending != null && <div className="kpi click" onClick={() => go("/admin/orgs")}><div className="k">미확정 기관</div><div className="v" style={q.orgs_pending ? { color: "var(--warn, #b7791f)" } : {}}>{q.orgs_pending}</div><div className="s">처음 보는 기관명 · 확인하면 다음부터 자동 연결</div></div>}
        <div className="kpi"><div className="k">검색 갱신 보류</div><div className="v" style={q.search_holds.length ? { color: "var(--bad)" } : {}}>{q.search_holds.length}</div><div className="s">검색 시험 실패 · 화면은 이전 그대로</div></div>
      </div>
      {q.search_holds.length > 0 && <SearchHolds holds={q.search_holds} onDone={reload} />}
      {sens.length > 0 && (
        <div className="sens"><b>민감정보 알림 {sens.length}건</b>등록·수정된 메타데이터 값에서 개인정보 의심 문자열(전화·이메일·주민번호 등)이 발견됐습니다. 공개 전에 확인하세요.
          {sens.map((v) => <div key={v.dataset_version_id}><a onClick={() => go(`/admin/datasets/${v.dataset_id}/v/${v.dataset_version_id}`)}>{v.title} v{v.version_seq}</a> · {v.sensitive}건 · {v.status}</div>)}
        </div>
      )}
      <div className="grid2">
        <Card title="메타데이터 버전 (처리 중)" right={<Btn size="sm" onClick={() => go("/admin/datasets")}>데이터셋 관리</Btn>}>
          {q.versions.length ? <table><thead><tr><th>데이터셋</th><th>버전</th><th>상태</th><th>수정</th></tr></thead>
            <tbody>{q.versions.map((v) => (
              <tr key={v.dataset_version_id} className="click" onClick={() => go(`/admin/datasets/${v.dataset_id}/v/${v.dataset_version_id}`)}>
                <td><b>{v.title || v.dataset_code}</b><div className="muted small">{v.dataset_code}</div></td><td>v{v.version_seq}</td>
                <td><Badge t={v.status} />{v.sensitive > 0 && <Badge tone="bad">민감 {v.sensitive}</Badge>}</td><td className="nowrap muted">{dt(v.updated_at)} {v.updated_by}</td></tr>))}
            </tbody></table> : <Empty>처리 중인 버전이 없습니다</Empty>}
        </Card>
        <div>
          <Card title="논문 연결 검수" right={<Btn size="sm" onClick={() => go("/admin/papers")}>논문 연결 검수</Btn>}>
            {q.papers.length ? <table><thead><tr><th>데이터셋</th><th>미검수</th><th>검수 전(공개 중)</th></tr></thead>
              <tbody>{q.papers.map((p) => (
                <tr key={p.dataset_id} className="click" onClick={() => go(`/admin/papers/${p.dataset_id}`)}><td>{p.title}</td><td>{p.unreviewed}</td><td><b>{p.waiting}</b></td></tr>))}
              </tbody></table> : <Empty>대기 중인 논문이 없습니다</Empty>}
          </Card>
          <Card title="활용 신청 (심사 중)" right={<Btn size="sm" onClick={() => go("/admin/review")}>신청·심의 관리</Btn>}>
            {newApps.length ? newApps.map((a) => (
              <div key={a.appl_id} className="row" style={{ padding: "6px 0", borderBottom: "1px solid var(--border)", cursor: "pointer" }} onClick={() => go(`/admin/review/${a.appl_id}`)}>
                <Badge t={a.status} /><b>{a.title}</b><span className="spacer" /><span className="muted">{a.applicant_nm}</span></div>
            )) : <Empty>심사 중인 신청이 없습니다</Empty>}
          </Card>
          <SearchOps />
          {s && <Card title="현황"><div className="muted">제공 {s.offerings} · 데이터셋(실체) {s.datasets} · 제공기관 {s.orgs} · 항목 {s.elements} · PubMed 최근 {s.paper_years}년 {Number(s.papers).toLocaleString()}편 · 연결 논문 {s.linked_papers}</div></Card>}
        </div>
      </div>
    </>
  );
}

// 검색 갱신 보류 — 시험(차단 케이스)이 실패해 반영하지 않은 갱신. 처리 내용을 남기면 목록에서 빠짐
function SearchHolds({ holds, onDone }) {
  const resolve = async (h) => {
    const note = prompt("처리 내용 (예: 실수 수정 후 재적용 / 의정원 합의로 정답지 수정 후 재갱신)");
    if (!note) return;
    try { await api(`/api/admin/meta/search/holds/${h.refresh_id}/resolve`, { method: "POST", body: { note }, quiet: true }); toast("처리했습니다", "ok"); onDone(); }
    catch (e) { toast(errText(e), "error"); }
  };
  return (
    <div className="sens"><b>검색 갱신 보류 {holds.length}건</b>검색 문서를 새로 만들었지만 검색 시험(정답지)과 결과가 달라 반영하지 않았습니다. 연구자 화면은 이전 상태 그대로입니다.
      {holds.map((h) => (
        <div key={h.refresh_id} className="mt">· <b>#{h.refresh_id}</b> {dt(h.started_at)} · {h.trigger_txt} · {h.status_cd}{h.error_txt ? ` (${h.error_txt})` : ""}
          {(h.fails || []).map((f) => <div key={f.case} style={{ marginLeft: 14 }}>{f.case} '{f.query}' 기대 {f.expected} → 실제 {f.actual} {f.blocking ? "(차단)" : "(참고)"}</div>)}
          <Btn size="sm" kind="ghost" onClick={() => resolve(h)}>처리 완료 기록</Btn></div>))}
    </div>
  );
}

// 검색 시험·갱신 — 정답지(의정원 E 시트 등) · 최근 결과 · 수동 실행 · 야간 배치 시각
function SearchOps() {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState("");
  const load = () => api("/api/admin/meta/search").then(setD);
  useEffect(() => { load(); }, []);
  if (!d) return null;
  const run = async (kind) => {
    setBusy(kind);
    try {
      if (kind === "tests") { await api("/api/admin/meta/search/run-tests", { method: "POST" }); toast("시험을 실행했습니다 (검색 문서는 그대로)", "ok"); }
      else { const r = await api("/api/admin/meta/search-index", { method: "POST", body: {} }); toast(r.message, r.run?.status_cd === "반영" ? "ok" : "error"); }
    } finally { setBusy(""); load(); }
  };
  const editCase = async (c) => {
    const v = prompt(`'${c.query_txt}' 기대 건수 (의정원과 합의한 값)`, c.expected_cnt ?? "");
    if (v === null) return;
    const note = prompt("바꾸는 이유 (기록에 남습니다)", c.note_txt || "");
    try { await api(`/api/admin/meta/search/cases/${c.case_cd}`, { method: "PUT", body: { expected_cnt: v === "" ? null : Number(v), expected_cds: null, note_txt: note, agreed_dt: new Date().toISOString().slice(0, 10) }, quiet: true });
      toast("정답지를 고쳤습니다. 시험을 다시 실행하세요", "ok"); load(); }
    catch (e) { toast(errText(e), "error"); }
  };
  const last = d.runs[0];
  return (
    <Card title="검색 시험 · 갱신" right={<><Btn size="sm" disabled={!!busy} onClick={() => run("tests")}>시험만 실행</Btn> <Btn size="sm" kind="primary" disabled={!!busy} onClick={() => run("refresh")}>전체 갱신</Btn></>}>
      <div className="muted small mb">적용·갱신 때마다 아래 정답지로 시험하고, '차단' 케이스가 실패하면 반영하지 않습니다. 야간 배치 {d.schedule || "꺼짐"}
        {last && <> · 최근 갱신 #{last.refresh_id} {dt(last.started_at)} <Badge tone={last.status_cd === "반영" ? "ok" : "bad"}>{last.status_cd}</Badge></>}</div>
      <table><thead><tr><th>케이스</th><th>검색어</th><th className="num">기대</th><th className="num">최근 실제</th><th>구분</th><th /></tr></thead>
        <tbody>{d.cases.map((c) => (
          <tr key={c.case_cd} style={c.is_active ? {} : { opacity: .5 }}>
            <td>{c.case_cd}<div className="muted small">{c.source_txt}</div></td><td><b>{c.query_txt}</b>{c.note_txt && <div className="muted small">{c.note_txt}</div>}</td>
            <td className="num">{c.expected_cnt ?? "-"}</td>
            <td className="num">{c.last ? <>{c.last.actual_cnt} {c.last.is_pass ? <Badge tone="ok">통과</Badge> : <Badge tone="bad">실패</Badge>}</> : "-"}</td>
            <td>{c.is_blocking ? <Badge tone="warn">차단</Badge> : <Badge>참고</Badge>}</td>
            <td><Btn size="sm" kind="ghost" onClick={() => editCase(c)}>정답 수정</Btn></td></tr>))}
        </tbody></table>
    </Card>
  );
}
