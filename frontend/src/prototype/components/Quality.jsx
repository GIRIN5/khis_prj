// 품질 진단 결과 표 (운영 현황)
import { fmt, scoreCls } from "../../api";

export const Score = ({ s }) => <b className={`score ${scoreCls(s)}`}>{s}</b>;

export function QualityTable({ rows }) {
  const color = (r) => (r > 0.005 ? "var(--bad)" : r > 0 ? "var(--warn)" : "var(--ok)");
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>규칙</th><th>유형</th><th>대상</th><th className="num">점검</th><th className="num">오류</th><th className="num">오류율</th></tr></thead>
      <tbody>{rows.map((q) => (
        <tr key={q.rule_id}><td>{q.rule_id} {q.rule_nm}</td><td>{q.rule_type}</td><td><code>{q.target}</code></td>
          <td className="num">{fmt(q.checked_cnt)}</td><td className="num">{Number(q.error_cnt).toLocaleString()}</td>
          <td className="num" style={{ color: color(q.error_ratio) }}>{(q.error_ratio * 100).toFixed(3)}%</td></tr>))}
      </tbody>
    </table></div>
  );
}
