// 담은 데이터 → 바로 활용 신청 시작
import { useState } from "react";
import { api } from "../../api";
import { go } from "../../router";
import { useCart } from "../../store";
import { Btn, Empty, Icon, Overlay } from "../../components/ui";

export default function CartPanel({ onClose }) {
  const { cart, remove, setCohort, clear } = useCart();
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setBusy(true);
    try {
      const a = await api("/api/research/applications", { method: "POST",
        body: { meta_dataset_ids: cart.datasets.map((d) => d.dataset_id), cohort_query_id: cart.cohortQueryId } });
      clear(); onClose(); go(`/apply/${a.appl_id}`);
    } finally { setBusy(false); }
  };
  return (
    <Overlay onClose={onClose}>
      <div className="drawer" style={{ width: 460 }}>
        <button className="x-btn" onClick={onClose}>✕</button>
        <h3 style={{ marginBottom: 4 }}>담은 데이터</h3>
        <p className="muted">데이터셋 검색·코호트 탐색에서 담은 항목입니다. 활용 신청을 시작하면 신청서에 자동으로 들어갑니다.</p>
        {!cart.datasets.length && !cart.cohortQueryId ? <Empty title="아직 담은 데이터가 없습니다">데이터셋 검색에서 ‘담기’를 누르세요.</Empty> : (
          <div className="card flat tight mt">
            {cart.datasets.map((d) => (
              <div key={d.dataset_id} className="row" style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
                <Icon n="table" /><div><b>{d.title}</b><div className="muted">{d.org_nm}</div></div>
                <span className="spacer" /><Btn size="sm" kind="ghost" onClick={() => remove(d.dataset_id)}>빼기</Btn>
              </div>
            ))}
            {cart.cohortQueryId && (
              <div className="row" style={{ padding: "8px 0" }}>
                <Icon n="users" /><div><b>코호트 탐색 결과 #{cart.cohortQueryId}</b><div className="muted">조건과 기관별 규모가 신청서 근거로 들어갑니다</div></div>
                <span className="spacer" /><Btn size="sm" kind="ghost" onClick={() => setCohort(null)}>빼기</Btn>
              </div>
            )}
          </div>
        )}
        <div className="row end mt">
          <Btn kind="ghost" onClick={clear} disabled={!cart.datasets.length && !cart.cohortQueryId}>모두 비우기</Btn>
          <Btn kind="primary" icon="arrow" onClick={start} disabled={busy || (!cart.datasets.length && !cart.cohortQueryId)}>이 데이터로 활용 신청 시작</Btn>
        </div>
      </div>
    </Overlay>
  );
}
