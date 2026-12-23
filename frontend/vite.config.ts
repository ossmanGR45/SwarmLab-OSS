import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    // The API checks the browser Origin against the original loopback Host.
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
      '/ws/runs/': { target: 'http://127.0.0.1:8000', changeOrigin: false, ws: true },
    },
  },
})
