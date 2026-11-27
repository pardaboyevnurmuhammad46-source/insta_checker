import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// npm run dev -> http://localhost:5173 (API Docker'dagi backendga yo'naltiriladi)
const backend = 'http://localhost'
const proxied = ['/api', '/media', '/oauth', '/instagram', '/health', '/privacy', '/django-admin', '/static']

export default defineConfig({
  plugins: [react()],
  server: { proxy: Object.fromEntries(proxied.map((p) => [p, backend])) },
})
