// 관리자: 신청·심의 관리 - 제출된 신청서와 연구계획서·심의신청서·연구 설계를 함께 검토하고 단계를 넘긴다
import { useEffect, useState } from "react";
import { api, day, fmt } from "../../api";
import { go } from "../../router";
import { Badge, Btn, Card, Empty, FixedBlock, PageHead, Tabs, toast } from "../../components/ui";
import { Paper } from "../../components/DocEditor";

export default function Review({ route }) {
  const id = route.parts[2];
  return id ? <Detail id={Number(id)} /> : <List />;
}

function List() {
  const [d, setD] = useState(null);
  const [filter, setFilter] = useState("진행");
  useEffect(() => { api("/api/admin/applications").then(setD); }, []);
  if (!d) return <Empty>불러오는 중…</Empty>;
  const items = d.items.filter((a) => filter === "전체" || (filter === "진행" ? !["제공완료", "반려"].includes(a.status) : ["제공완료", "반려"].includes(a.status)));
  const cnt = (s) => d.items.filter((a) => a.status === s).length;
  return (
    <>
      <PageHead title="신청·심의 관리" desc="연구자가 제출한 활용 신청입니다. 연구계획서·심의신청서·연구 설계를 함께 보고 서류검토 → DRB 심의 → 승인 단계로 넘깁니다." />
      <div className="grid4 mb">
        {["접수", "서류검토", "DRB심의", "승인"].map((s) => <div key={s} className="stat"><div className="k">{s}</div><div className="v">{cnt(s)}<small>건</small></div></div>)}
      </div>
      <Card>
        <Tabs tabs={[["진행", "진행 중"], ["완료", "완료·반려"], ["전체", "전체", d.items.length]]} cur={filter} onPick={setFilter} />
        {items.length ? (
          <table>
            <thead><tr><th>#</th><th>과제명</th><th>유형</th><th>신청자</th><th>데이터셋</th><th>제출일</th><th>상태</th></tr></thead>
            <tbody>{items.map((a) => (
              <tr key={a.appl_id} className="click" onClick={() => go(`/admin/review/${a.appl_id}`)}>
                <td>{a.appl_id}</td><td><b>{a.title}</b></td><td>{a.request_type}</td><td>{a.applicant_nm}<div className="muted">{a.affiliation}</div></td>
                <td>{a.ds_cnt}개</td><td>{day(a.submitted_at)}</td><td><Badge t={a.status} /></td>
              </tr>))}
            </tbody>
          </table>
        ) : <Empty title="해당하는 신청이 없습니다">연구자 화면에서 신청서를 제출하면 여기에 나타납니다.</Empty>}
      </Card>
    </>
  );
}

const NEXT = { 접수: "서류검토", 서류검토: "DRB심의", DRB심의: "승인", 승인: "제공완료" };

function Detail({ id }) {
  const [a, setA] = useState(null);
  const [tab, setTab] = useState("연구계획서");
  const [memo, setMemo] = useState("");
  const load = () => api(`/api/admin/applications/${id}`).then(setA);
  useEffect(() => { load(); }, [id]); // eslint-disable-line
  if (!a) return <Empty>불러오는 중…</Empty>;
  const change = async (status) => {
    await api(`/api/admin/applications/${id}/status`, { method: "POST", body: { status, memo: memo || undefined } });
    setMemo(""); toast(`‘${status}’(으)로 변경했습니다`, "ok"); load();
  };
  const next = NEXT[a.status];
  const doc = a.documents.find((d) => d.doc_type === tab);
  const s = a.design_full?.size_check?.summary;
  return (
    <>
      <div className="row mb"><Btn kind="ghost" size="sm" icon="back" onClick={() => go("/admin/review")}>신청 목록</Btn></div>
      <PageHead title={a.title} desc={`신청 #${a.appl_id} · ${a.request_type} · ${a.applicant_nm} (${a.affiliation || "-"}) · 제출 ${day(a.submitted_at)}`}><Badge t={a.status} /></PageHead>
      <Card title="처리">
        <div className="row">
          <input placeholder="처리 메모" value={memo} onChange={(e) => setMemo(e.target.value)} style={{ flex: 1 }} />
          {next && <Btn kind="primary" onClick={() => change(next)}>{next}(으)로</Btn>}
          {!["제공완료", "반려", "보완요청"].includes(a.status) && <Btn onClick={() => change("보완요청")}>보완요청</Btn>}
          {!["제공완료", "반려"].includes(a.status) && <Btn kind="danger" onClick={() => change("반려")}>반려</Btn>}
        </div>
        <table className="mt"><tbody>{a.history.map((h, i) => <tr key={i}><td style={{ width: 120 }}>{day(h.changed_at)}</td><td style={{ width: 110 }}><Badge t={h.status} /></td><td>{h.memo}</td></tr>)}</tbody></table>
        {a.status === "승인" && <div className="callout mt">4단계: 승인 시 이 과제의 안심존 분석환경이 자동 생성됩니다 (SFR-012).</div>}
      </Card>
      <Tabs tabs={[["연구계획서", "연구계획서"], ["심의신청서", "심의신청서"], ["설계", "연구 설계·규모"], ["데이터", "근거 데이터"]]} cur={tab} onPick={setTab} />
      {(tab === "연구계획서" || tab === "심의신청서") && (doc ? <div className="card" style={{ padding: 0 }}><Paper doc={doc} applicant={a.applicant_nm} /></div> : <Empty>문서 없음</Empty>)}
      {tab === "설계" && (a.design_full ? (
        <>
          <Card title="기준군(대조군)·비교군 정의"><FixedBlock b={a.design_full.group_table} />
            <div className="muted">비교 논리: {a.design_full.design.rationale || "-"}</div></Card>
          <Card title="규모 사전검증">
            {s ? (
              <div className="grid2">{[["reference_group", "기준군(대조군)"], ["comparison_group", "비교군"]].map(([g, nm]) => (
                <div key={g} className="stat"><div className="k">{nm}</div><div className="v">{fmt(s[g].total)}<small>명</small></div>
                  <div className="muted">결과 발생 {s[g].outcome_n ?? "-"}건 · 남성 {s[g].male_ratio != null ? Math.round(s[g].male_ratio * 100) : "-"}%</div></div>))}
              </div>
            ) : <Empty>연구자가 규모 사전검증을 하지 않았습니다</Empty>}
          </Card>
        </>
      ) : <Empty>연결된 연구 설계가 없습니다</Empty>)}
      {tab === "데이터" && (
        <Card title="활용 데이터셋">
          <table><thead><tr><th>기관</th><th>데이터셋</th><th>구분</th><th className="num">대상자(약)</th></tr></thead>
            <tbody>{a.datasets.map((d) => <tr key={d.dataset_id}><td>{d.org_nm}</td><td>{d.title}</td><td><Badge t={d.catalog_type} /></td><td className="num">{fmt(d.person_cnt)}</td></tr>)}</tbody></table>
          {a.cohort && <div className="muted mt">코호트 탐색 #{a.cohort.query_id}: {a.cohort.nl_text} · 합계 {fmt(a.cohort.total)}명</div>}
        </Card>
      )}
    </>
  );
}
