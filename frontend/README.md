# Frontend — Not Yet Built

This directory is a placeholder. The design system, page inventory, and
navigation flows for the frontend were completed in `docs/06_UI_UX_Design.md`
(design tokens, per-role page lists, wireframes, Mermaid navigation
diagrams) — but the actual React + TypeScript + Tailwind implementation
was not built in this pass.

## What exists to build against
- `docs/06_UI_UX_Design.md` — the design system (colors, type, the
  "status line" signature component) and every page's wireframe/flow.
- The backend's live OpenAPI schema at `/api/docs` (once `backend/` is
  running) — the authoritative API contract to build the frontend against.
- `docs/02_System_Architecture.md`, section on infrastructure topology,
  for how the frontend is expected to be served (static build behind
  Nginx — see `deployment/nginx/nginx.conf`'s commented `location /` block).

## Suggested structure when this is built
```
frontend/
├── src/
│   ├── pages/          # one folder per Module 6 page (by role)
│   ├── components/      # shared components, incl. the "status line" signature element
│   ├── api/              # typed client generated/hand-written against the backend's OpenAPI schema
│   ├── hooks/
│   ├── styles/           # Tailwind config using Module 6's design tokens
│   └── App.tsx
├── public/
├── package.json
├── tailwind.config.ts
└── vite.config.ts
```
