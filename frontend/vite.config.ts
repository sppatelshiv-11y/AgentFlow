import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
const target = process.env.AGENTFLOW_API_TARGET || 'http://127.0.0.1:8000'
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: Object.fromEntries(['/api', '/health', '/docs', '/openapi.json'].map(path => [path, { target, changeOrigin: true }])),
  },
})
