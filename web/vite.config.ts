import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

import { browserAssets, ISOLATION_HEADERS } from './browserAssets.ts'

// VITE_ANALYSIS picks where games are analysed:
//   server (the default): the page calls the API of `chess-explainer serve`. In development `npm run dev` proxies
//     the API to a running `chess-explainer serve` on its default port.
//   browser: the page analyses games itself (Python in Pyodide, Stockfish as WebAssembly) and needs no API. It must
//     be served with the cross-origin isolation headers below; `chess-explainer serve` sends them for such a build.
// Either way the production build goes inside the Python package, so `chess-explainer serve` (and wheels built after
// `npm run build`) ship the web app; it is also plain static files that any host can serve.
export default defineConfig(({ mode }) => {
  const browser = loadEnv(mode, process.cwd(), 'VITE_').VITE_ANALYSIS === 'browser'
  return {
    plugins: [react(), tailwindcss(), ...(browser ? [browserAssets()] : [])],
    base: './',
    build: { outDir: '../chess_explainer/webapp', emptyOutDir: true },
    server: browser ? { headers: ISOLATION_HEADERS } : { proxy: { '/api': 'http://127.0.0.1:8765' } },
    preview: browser ? { headers: ISOLATION_HEADERS } : {},
  }
})
