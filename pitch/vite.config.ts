import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// base './': the built folder works at any address (its own site, a sub-folder, a static Space).
// fs.allow '..': the route engine is imported from the tour's own code, colab/real_scenes/final/poi_core.js.
export default defineConfig({
  base: './',
  plugins: [react()],
  build: { target: 'es2022', assetsInlineLimit: 40000 },
  server: { host: '127.0.0.1', fs: { allow: ['..'] } },
})
