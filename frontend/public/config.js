// 화면 설정 (11/24 운영 구조) — 개발용. 운영 서버에서는 배포 스크립트가 이 파일을 운영 값으로 새로 씀 (deploy/scripts/deploy.sh)
// features: "all" 또는 켤 기능 목록 ["search", "ai_search", ...]  — 서버의 FEATURES 와 같게
window.__HDP_CONFIG__ = { env: "dev", features: "all" };
