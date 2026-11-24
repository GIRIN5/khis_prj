// 관리자: 운영 현황 - Agent 상태, 메타데이터 개인정보 검수, 품질 진단, 연계 이력
import { useEffect, useState } from "react";
import { api, dt } from "../../api";
import { Badge, Card, Empty, PageHead } from "../../components/ui";
import { QualityTable, Score } from "../../components/Quality";

export default function Ops() {
  const [o, setO] = useState(null);
  useEffect(() => { api("/api/ops").then(setO); }, []);
  if (!o) return <Empty>불러오는 중…</Empty>;
  const byDs = {};
  o.quality.forEach((q) => (byDs[q.dataset_id] ??= { ...q, rows: [] }).rows.push(q));
  return (
    <>
      <PageHead title="운영 현황" desc="병원 Agent 연결 상태, 메타데이터 개인정보 검수, 데이터 품질 진단, 연계 실행 이력입니다." />
      <div className="grid2">
        <Card title="Agent 상태" sub="2초마다 포털에 할 일을 묻습니다(폴링) · 60초 무응답 시 ‘응답없음’">
          <table><thead><tr><th>기관</th><th>상태</th><th>버전</th><th>마지막 응답</th></tr></thead>
            <tbody>{o.agents.map((a) => <tr key={a.org_id}><td>{a.org_nm}</td><td><Badge t={a.status} /></td><td>{a.agent_version || "-"}</td><td>{dt(a.last_heartbeat)}</td></tr>)}</tbody></table>
        </Card>
        <Card title="메타데이터 검수 (개인정보)">
          <table><thead><tr><th>일시</th><th>데이터셋</th><th>결과</th><th>사유</th></tr></thead>
            <tbody>{o.reviews.map((r) => <tr key={r.review_id}><td className="nowrap">{dt(r.reviewed_at)}</td><td>{r.title}</td><td><Badge t={r.result} /></td><td>{r.reason}</td></tr>)}</tbody></table>
        </Card>
      </div>
      <Card title="데이터 품질 진단" sub="OMOP DQD 방식 축약">
        {Object.values(byDs).length ? Object.values(byDs).map((d) => (
          <div key={d.dataset_id}><h4>{d.title} · 품질점수 <Score s={d.quality_score} /></h4><QualityTable rows={d.rows} /></div>
        )) : <Empty>결과 없음</Empty>}
      </Card>
      <Card title="연계 실행 이력">
        <div className="table-wrap"><table>
          <thead><tr><th>일시</th><th>기관</th><th>유형</th><th>결과</th><th className="num">건수</th><th className="num">크기</th><th>메시지</th></tr></thead>
          <tbody>{o.logs.map((l) => (
            <tr key={l.exec_id}><td className="nowrap">{dt(l.exec_at)}</td><td>{l.org_nm}</td><td>{l.if_type}</td><td><Badge t={l.status} /></td>
              <td className="num">{l.record_cnt ?? ""}</td><td className="num">{l.bytes ? `${(l.bytes / 1024).toFixed(1)}KB` : ""}</td><td>{l.message}</td></tr>))}
          </tbody>
        </table></div>
      </Card>
    </>
  );
}
