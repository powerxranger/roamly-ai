# Roamly Frontend

React + Vite + TypeScript + Tailwind client for [Roamly AI](../README.md).

**Live:** [roamly-frontend-eight.vercel.app](https://roamly-frontend-eight.vercel.app/)

## Run locally

```bash
npm install
npm run dev
```

The app starts at **http://localhost:5173**. Vite proxies `/api` and `/health` to `http://127.0.0.1:8000`, so no local environment variables are required.

## Build

```bash
npm run build
```

## What lives here

- `src/App.tsx` — landing, chat, streaming state, results orchestration
- `src/components/` — prompt postcards, chat cards, results tabs, trip history drawer
- Results actions: print/Save as PDF with a print-only full itinerary, and create, copy, or revoke read-only public share links
- `public/architecture.html` — standalone system architecture page (`/architecture.html`), linked from the navbar's "How it works"
- `vercel.json` — SPA rewrite for client-side routes

## Deployment (Vercel)

1. Import the repository and set the root directory to `frontend`.
2. Add `VITE_API_BASE_URL=https://your-render-backend.onrender.com`.
3. Deploy.

The full project documentation, architecture notes, and design decisions live in the [root README](../README.md).
