// 담은 데이터(장바구니) - 데이터 찾기/코호트에서 담고, 활용 신청에서 꺼내 쓴다. 이 브라우저에만 저장.
import { createContext, useContext, useEffect, useState } from "react";

const Ctx = createContext(null);
const KEY = "hdp.cart.v2";   // v2: 데이터셋 = 메타데이터(HealthDCAT-KR) 데이터셋
const load = () => {
  try { return JSON.parse(localStorage.getItem(KEY)) || { datasets: [], cohortQueryId: null }; }
  catch { return { datasets: [], cohortQueryId: null }; }
};

export function CartProvider({ children }) {
  const [cart, setCart] = useState(load);
  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify(cart)); } catch { /* 저장 불가 환경 무시 */ } }, [cart]);
  const has = (id) => cart.datasets.some((d) => d.dataset_id === id);
  const add = (d) => setCart((c) => (c.datasets.some((x) => x.dataset_id === d.dataset_id) ? c
    : { ...c, datasets: [...c.datasets, { dataset_id: d.dataset_id, title: d.title, org_nm: d.org_nm }] }));
  const remove = (id) => setCart((c) => ({ ...c, datasets: c.datasets.filter((x) => x.dataset_id !== id) }));
  const toggle = (d) => (has(d.dataset_id) ? remove(d.dataset_id) : add(d));
  const setCohort = (qid) => setCart((c) => ({ ...c, cohortQueryId: qid }));
  const clear = () => setCart({ datasets: [], cohortQueryId: null });
  return <Ctx.Provider value={{ cart, has, add, remove, toggle, setCohort, clear }}>{children}</Ctx.Provider>;
}

export const useCart = () => useContext(Ctx);
