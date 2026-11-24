// 기능 스위치 (11/24 운영 구조) — /config.js 의 window.__HDP_CONFIG__.features 로 켬/끔
// 꺼진 기능은 메뉴·버튼을 보이되 누를 수 없게("준비 중") 하고, 서버도 같은 기능을 503 으로 막음 (portal/ops.py)
const cfg = (typeof window !== "undefined" && window.__HDP_CONFIG__) || { features: "all" };
const ALL = cfg.features === "all";
const SET = new Set(Array.isArray(cfg.features) ? cfg.features : String(cfg.features || "").split(",").map((x) => x.trim()));

export const ENV = cfg.env || "dev";
/** search(메인·검색 결과·상세)는 항상 켜짐 */
export const on = (f) => !f || f === "search" || ALL || SET.has(f);
export const SOON = "준비 중인 기능입니다";

/** 화면 경로 → 기능 */
export const PAGE_FEATURE = { "/datamap": "datamap", "/cohort": "cohort", "/design": "apply", "/apply": "apply", "/about": "about", "/admin": "admin" };
/** 검색 탭 → 기능 */
export const TAB_FEATURE = { ai: "ai_search", dataset: "search", element: "element", cohort: "cohort", research: "research" };
