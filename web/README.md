# Unison web (React + Vite)

Contract (Studionet): `0xB43FFdcB7E869815c0094CDddCaD64a86bCC5E56`

Local: `npm install && npm run dev`

Cloudflare Pages
- Git: build command `npm run build`, output directory `dist` (set Root directory if this is a subfolder).
- Upload: drag `unison-dist.zip` into a new Pages project.
- CLI: `npm run deploy`

There is no 404.html on purpose: Pages then serves index.html for every route.
Demo video: `python3 scripts/demo.py` (Playwright and ffmpeg; simulated wallet and data), then rebuild.
