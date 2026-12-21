# Frontend de SyncTune

React 19 + TypeScript + Vite. La descripción del proyecto, el backend y las
credenciales están en el [README principal](../README.md).

## Correrlo

Con el backend andando en `http://127.0.0.1:8000`:

```bash
npm install
copy .env.example .env
npm run dev
```

Abrí `http://127.0.0.1:5173` (no `localhost`: el servidor y el backend están
configurados para esa dirección).

`VITE_API_BASE_URL` es la dirección del backend. Vacía significa "el mismo
servidor que entregó la página", como en la versión publicada.

## Comandos

| Comando | Qué hace |
|---------|----------|
| `npm run dev` | Servidor de desarrollo |
| `npm test` | Tests (Vitest + Testing Library, con la API simulada) |
| `npm run lint` | Oxlint |
| `npm run build` | Chequeo de tipos y build en `dist/` |

## Organización

- `src/App.tsx`: sesión, encabezado, tema y rutas. Sin sesión, cualquier ruta
  muestra `pages/Landing.tsx`.
- `src/api.ts` y `src/types.ts`: todas las llamadas al backend y sus tipos,
  que reflejan los esquemas Pydantic.
- `src/pages/`: una pantalla por archivo, con su test al lado.
  `review.tsx` y `reviewActions.ts` son la revisión que comparten los flujos
  de importación; `ErrorNotice.tsx`, el aviso de error.
- `src/settings.ts`: preferencias guardadas en el navegador.
- Los estilos son CSS global (`index.css`, `App.css`). Las clases de la página
  de inicio llevan el prefijo `landing-`.
