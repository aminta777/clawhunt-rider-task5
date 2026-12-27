import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// API base is taken from VITE_API_BASE_URL (see .env.example, default
// http://localhost:8000). No dev proxy is configured on purpose: the
// dashboard talks to the backend via the absolute base URL, so the same
// build works in `vite preview` and in the Docker image (set the env var
// at build time if the backend lives elsewhere).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
  },
  preview: {
    port: 4173,
    strictPort: true,
  },
})
