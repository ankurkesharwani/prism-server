import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// During development (`npm run dev`) API, media and thumbnail requests are
// proxied to the Python server, which must be running on port 8200.
const backend = process.env.TAGDLNA_URL || 'http://localhost:8200'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    proxy: {
      '/api': backend,
      '/media': backend,
      '/thumb': backend,
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
