# LupaCop Web MVP (`frontend/`)

Interfaz web de investigación ciudadana para LupaCop construida con **React 19 + Vite + TypeScript + Tailwind CSS v4 + Recharts**.

## Requisitos

- **Node.js >= 20.19** (en desarrollo local se recomienda `nvm use 24`).
- Backend FastAPI de LupaCop escuchando en `http://127.0.0.1:8080` (Docker o `uvicorn`).

## Inicio rápido en local

### 1. Levantar el backend FastAPI (Docker Compose)

Desde la raíz del repositorio (con `.env` sin comillas y `gcloud auth application-default login` activo):

```bash
docker compose up -d
```

### 2. Iniciar el frontend

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

Abre `http://localhost:5173`. En modo desarrollo, Vite reenvía `/api/*` hacia `VITE_PROXY_TARGET` (`http://127.0.0.1:8080` por defecto), evitando problemas de CORS.

Para apuntar a un backend remoto (por ejemplo Cloud Run), define `VITE_API_URL=https://tu-api.run.app` en `.env`.

## Scripts

| Comando | Descripción |
|---|---|
| `npm run dev` | Servidor de desarrollo Vite con proxy `/api` |
| `npm run lint` | ESLint sobre `src/` |
| `npm run typecheck` | Verificación estricta de tipos TypeScript (`tsc -b`) |
| `npm run build` | `tsc -b && vite build` |
| `npm run preview` | Sirve el build de producción en local |
