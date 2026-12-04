import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In dev, API calls go to FastAPI (in production FastAPI serves the built app, so it's the same origin).
const api = process.env.API_URL ?? 'http://127.0.0.1:8000'
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/auth': api, '/orders': api, '/health': api } },
})
