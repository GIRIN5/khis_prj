import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 개발 서버(5173)에서 /api 요청을 백엔드(8000)로 넘겨준다 → CORS 신경 쓸 필요 없음
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",   // Windows에서 localhost가 IPv6(::1)로만 열리는 문제 방지
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
