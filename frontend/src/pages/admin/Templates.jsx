// 관리자: 서식 관리 - 신청 유형별 연구계획서·심의신청서 섹션 구성 (편집 기능은 다음 단계)
import { useEffect, useState } from "react";
import { api, day } from "../../api";
import { Badge, Card, Empty, PageHead } from "../../components/ui";

const FIXED = { group_table: "군 정의표", size_table: "기관별 규모표", dataset_table: "데이터 목록표" };

export default function Templates() {
  const [rows, setRows] = useState(null);
  useEffect(() => { api("/api/admin/templates").then(setRows); }, []);
  return (
    <>
      <PageHead title="서식 관리" desc="신청 유형별 문서 서식입니다. 섹션의 ‘작성 지침’은 AI에게 그대로 전달되고, ‘자동표’ 섹션은 AI가 아닌 데이터로 표를 만듭니다. 섹션별 수정률이 높으면 지침을 손볼 곳입니다. (서식 편집·버전 관리는 다음 단계)" />
      {!rows ? <Empty>불러오는 중…</Empty> : rows.map((t) => (
        <Card key={t.template_id} title={t.template_nm} sub={`${t.template_id} · v${t.version} · ${day(t.updated_at)}`}
              right={<><Badge tone="primary">{t.doc_type}</Badge><Badge>{t.apply_to}</Badge><Badge tone="info">사용 {t.used}건</Badge></>}>
          <table>
            <thead><tr><th style={{ width: 40 }}>#</th><th style={{ width: 220 }}>섹션</th><th>작성 지침 (AI에 전달)</th><th style={{ width: 120 }}>자동표</th><th className="num" style={{ width: 130 }}>연구자 수정률</th></tr></thead>
            <tbody>{t.sections.map((s, i) => {
              const f = t.feedback[s.key];
              return (
                <tr key={s.key}><td>{i + 1}</td><td><b>{s.title}</b> <span className="muted">{s.key}</span></td><td>{s.guide}</td>
                  <td>{s.fixed ? <Badge tone="info">{FIXED[s.fixed]}</Badge> : "-"}</td>
                  <td className="num">{f ? <span style={{ color: f.avg_edit >= 0.3 ? "var(--warn)" : undefined }}>{Math.round(f.avg_edit * 100)}% ({f.n}건)</span> : "-"}</td></tr>
              );
            })}</tbody>
          </table>
        </Card>
      ))}
    </>
  );
}
