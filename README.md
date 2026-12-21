# SyncTune

Plataforma para conectar YouTube y Spotify: importar, comparar y sincronizar
canciones y playlists entre ambos servicios.

**Estado actual**: podés importar una **canción** (flujo principal) o una
**playlist completa** (por tandas de 50) de YouTube a Spotify, de punta a
punta, con preview, nivel de confianza, detección de duplicados,
confirmación explícita e historial. Además: conexión con YouTube vía OAuth
de Google, un Centro de Conexiones, un Dashboard con estadísticas reales, y
herramientas de playlist (comparar, detectar y quitar duplicados, fusionar).

También podés:
- retomar o descartar una revisión pendiente, sin perder lo que ya elegiste;
- deshacer una importación;
- traer solo las canciones nuevas de las playlists ya importadas, de a una o
  de todas juntas;
- ver las canciones que no se encontraron en Spotify y descargarlas en CSV.

La app recuerda las versiones que elegís a mano y reintenta sola cuando
Spotify limita las solicitudes. Si algo falla al cargar, muestra el error con
un botón **Reintentar**, y solo pide reconectar una cuenta cuando el permiso
realmente venció, no por una caída momentánea de Spotify o Google. Tiene tema
claro/oscuro/sistema y command palette (Ctrl+K).

La sincronización automática o bidireccional y los jobs en background están
pospuestos a propósito: las novedades se buscan a mano.

| Documento | Contenido |
|-----------|-----------|
| [docs/DEPLOY.md](docs/DEPLOY.md) | Cómo publicarla en Render + Neon |
| [docs/SPOTIFY_TO_YOUTUBE.md](docs/SPOTIFY_TO_YOUTUBE.md) | Diseño para el sentido inverso, Spotify → YouTube (sin implementar) |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | Registro histórico, fase por fase |
| [docs/EVOLUTION_PLAN.md](docs/EVOLUTION_PLAN.md) | Análisis y plan de evolución |

## ⚠️ Limitación importante de Spotify (léela antes de probar)

Desde febrero/marzo de 2026, Spotify exige que la cuenta dueña de la app de
desarrollo tenga **Premium**, y limita las apps en Development Mode a
**5 usuarios**, que hay que agregar a mano en el dashboard de Spotify
(**App Settings → User Management**). Alcanzar el modo "Extended Quota" (sin
ese límite) requiere ser una empresa registrada con 250k usuarios activos —
fuera del alcance de un proyecto personal. Ver detalles y fuentes en
`IMPLEMENTATION_PLAN.md`.

## Arquitectura

```
React (frontend)
      ↓
FastAPI (backend)
      ↓
Services (spotify_service, youtube_service, matching_service, sync_service,
          correction_service, link_service, undo_service, dedupe_service,
          playlist_service, track_identity_service, analytics_service)
      ↓
Spotify Web API / YouTube Data API v3        PostgreSQL
```

El frontend nunca habla directamente con Spotify o YouTube para operaciones
que requieran tokens — todo pasa por el backend. Los tokens se guardan
cifrados en la base de datos, nunca en la cookie de sesión ni en el
frontend.

En desarrollo, el frontend y el backend son dos servidores. Publicada, es un
solo servicio: el backend entrega también el frontend ya compilado
(`STATIC_DIR`). Tiene que correr con **un solo proceso**, porque el avance de
los análisis y los bloqueos de operaciones en curso viven en memoria.

## Estructura

```
backend/
├── app/
│   ├── main.py              # arma la app, monta middlewares y routers
│   ├── api/                  # endpoints HTTP (sin lógica de negocio)
│   │   ├── spotify.py         # OAuth, perfil, playlists
│   │   ├── youtube.py         # OAuth de Google (login/callback/status/disconnect)
│   │   ├── sync.py            # preview, confirmar, revisión, deshacer, historial, sin coincidencia
│   │   ├── links.py           # playlists vinculadas y búsqueda de novedades
│   │   ├── dashboard.py       # estadísticas + actividad reciente
│   │   └── playlists.py       # comparar / salud / quitar duplicados / fusionar
│   ├── services/              # toda la comunicación con APIs externas + lógica
│   │   ├── spotify_service.py
│   │   ├── youtube_service.py       # video/playlist lookup (API key) + OAuth (Google)
│   │   ├── matching_service.py      # limpieza de título + scoring de confianza
│   │   ├── sync_service.py          # orquesta youtube+spotify+matching, persiste
│   │   ├── correction_service.py    # recuerda las versiones elegidas a mano
│   │   ├── link_service.py          # playlists vinculadas y qué videos ya se procesaron
│   │   ├── undo_service.py          # deshacer una importación
│   │   ├── dedupe_service.py        # quitar duplicados de una playlist
│   │   ├── track_identity_service.py # "¿son la misma canción?" (comparador, duplicados)
│   │   ├── playlist_service.py      # comparar/salud/fusionar playlists
│   │   └── analytics_service.py     # agregados de syncs/sync_items para el dashboard
│   ├── models/                 # tablas SQLAlchemy
│   │   ├── user.py, connection.py, sync.py, sync_item.py
│   │   └── track_correction.py, playlist_link.py
│   ├── schemas/                # modelos Pydantic de request/response
│   ├── core/
│   │   ├── config.py           # Settings (variables de entorno)
│   │   ├── database.py         # engine/sesión SQLAlchemy
│   │   ├── security.py         # ciclo de vida de tokens (Spotify + YouTube)
│   │   ├── crypto.py           # cifrado de tokens en reposo
│   │   ├── errors.py           # errores de las APIs externas
│   │   ├── frontend.py         # sirve el frontend compilado (STATIC_DIR)
│   │   ├── security_headers.py # encabezados de seguridad en producción
│   │   └── logging.py          # eventos nombrados, nunca con secretos
│   └── tests/                  # pytest (unit + integración contra Postgres + API/TestClient)
├── migrations/                 # Alembic
├── Dockerfile
└── requirements.txt

frontend/
├── src/
│   ├── pages/Home.tsx           # Centro de Importación: selector Canción/Playlist
│   ├── pages/Landing.tsx        # página de inicio sin sesión (estilos propios en Landing.css)
│   ├── pages/SongImport.tsx     # flujo de una canción
│   ├── pages/PlaylistImport.tsx # flujo de una playlist completa
│   ├── pages/review.tsx, reviewActions.ts # revisión compartida por los flujos de importación
│   ├── pages/History.tsx        # historial, descartar y deshacer
│   ├── pages/ResumeReview.tsx   # retomar una revisión pendiente
│   ├── pages/Links.tsx          # Novedades de playlists vinculadas
│   ├── pages/NotFound.tsx       # canciones sin coincidencia + CSV
│   ├── pages/Connections.tsx    # Centro de Conexiones (Spotify + YouTube)
│   ├── pages/Dashboard.tsx      # estadísticas + actividad reciente
│   ├── pages/PlaylistTools.tsx  # comparar / salud / fusionar
│   ├── pages/RemoveDuplicates.tsx # elegir y quitar duplicados
│   ├── pages/Settings.tsx       # modo simple/avanzado y seguro/rápido
│   ├── pages/ErrorNotice.tsx    # error con Reintentar o Reconectar
│   ├── pages/CommandPalette.tsx # Ctrl+K
│   ├── format.ts                # helpers compartidos (fechas, labels, errores)
│   └── api.ts, types.ts, settings.ts
└── Dockerfile, nginx.conf

Dockerfile, render.yaml          # publicación: un solo servicio (docs/DEPLOY.md)
docker-compose.yml               # local: Postgres + backend + frontend
.github/workflows/ci.yml         # tests de backend, tests y build de frontend
```

`api/auth.py`, `api/users.py` del layout original del spec todavía no
existen: se agregan cuando haya funcionalidad real que los necesite
(Regla 3: no crear código o carpetas sin uso). El OAuth de Spotify ya
cumple el rol que tendría `api/auth.py`.

## 1. Credenciales

### Spotify
1. [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) → **Create app**, con una cuenta **Premium**.
2. Redirect URI: `http://127.0.0.1:8000/api/spotify/callback`
3. Copiá **Client ID** y **Client Secret** desde Settings.
4. En **User Management**, agregá cada cuenta de Spotify que vaya a probar la app (máx. 5).

### YouTube Data API
1. [console.cloud.google.com](https://console.cloud.google.com/) → creá/elegí un proyecto.
2. **APIs & Services → Library** → habilitá "YouTube Data API v3".
3. **APIs & Services → Credentials** → **Create Credentials → API Key**.

### Google OAuth (opcional — solo para "Conectar YouTube")
El resto de la app funciona sin esto (Spotify + búsqueda de videos siguen
andando con la API key de arriba). Pasos si querés probar la conexión con
YouTube:
1. **APIs & Services → OAuth consent screen** → External → **Testing** (es
   la única opción viable para un proyecto personal — ver
   `docs/EVOLUTION_PLAN.md`). Agregá tu cuenta de Google como test user.
2. **APIs & Services → Credentials → Create Credentials → OAuth client ID**
   → Web application.
3. Redirect URI: `http://127.0.0.1:8000/api/youtube/callback`
4. Mientras la app no esté verificada por Google, hay que reconectar cada
   7 días (el token expira) — limitación conocida y aceptada.

## Opción A — Desarrollo local (recomendado para iterar)

### 1. Base de datos
```bash
docker compose up -d postgres
```
Publica Postgres en el puerto **5434** del host (no 5432 — evita chocar con
una instalación nativa de PostgreSQL que ya pueda existir en la máquina).

### 2. Backend
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
Completá `.env` con tus credenciales. Para `SECRET_KEY`:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```
Aplicar las migraciones y levantar el servidor:
```bash
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
Docs interactivas (OpenAPI): `http://127.0.0.1:8000/docs`.

Si en Windows el servidor se cuelga o no recarga, corrélo sin `--reload` y
reinicialo a mano después de cada cambio.

Después de bajar cambios, volvé a correr `alembic upgrade head`: puede haber
migraciones nuevas.

### 3. Frontend
```bash
cd frontend
npm install
copy .env.example .env
npm run dev
```
`VITE_API_BASE_URL` tiene que valer `http://127.0.0.1:8000` en desarrollo. Si
falta, la página le habla a su propio servidor y la API no responde.

Abrí `http://127.0.0.1:5173`.

### Variables opcionales del backend

No hacen falta para desarrollar. Van en `backend/.env` o en el panel del
hosting:

| Variable | Por defecto | Para qué |
|----------|-------------|----------|
| `PRODUCTION` | `false` | Modo producción: cookie de sesión solo por HTTPS, encabezados de seguridad y `/docs` apagado. Exige una `SECRET_KEY` de 32 caracteres o más y un `FRONTEND_ORIGIN` con `https://`; si no, el servidor no arranca |
| `ALLOWED_SPOTIFY_IDS` | vacío | IDs de Spotify que pueden entrar, separados por comas. Vacío: cualquiera que Spotify deje pasar (su propia lista de hasta 5) |
| `STATIC_DIR` | sin definir | Carpeta con el frontend compilado, para servirlo desde el backend. El `Dockerfile` de la raíz ya la define |

## Opción B — Todo con Docker Compose

Con `backend/.env` ya creado (paso anterior):
```bash
docker compose up -d --build
```
Levanta Postgres + backend (corre `alembic upgrade head` solo al arrancar)
+ frontend (build de producción de Vite servido por nginx) —
`http://127.0.0.1:5173`. Verificado end-to-end: build, migración y
frontend↔backend↔Postgres funcionando juntos.

## Publicarla en internet

El repo trae lo necesario para publicarla en Render (servicio web) y Neon
(PostgreSQL): el `Dockerfile` de la raíz, `render.yaml` y el modo producción.
El paso a paso, incluidas las cuentas y claves que tenés que cargar vos, está
en [docs/DEPLOY.md](docs/DEPLOY.md). Publicarla no cambia los límites de
Spotify ni el vencimiento a los 7 días de la conexión con Google.

## Flujo actual

En `/` elegís **🎵 Canción** o **📋 Playlist**.

**Canción** (flujo principal):
1. Conectás tu cuenta de Spotify (OAuth) — se crea tu usuario en la base de
   datos la primera vez.
2. Pegás una URL de YouTube.
3. El backend limpia el título del video (saca "(Official Video)", "Lyrics",
   "Remastered", "[Sub Español]", etc. — sin depender del canal, para que
   funcione igual con reuploads/subtítulos) y busca coincidencias en Spotify,
   sin usar `search.list` de YouTube para no gastar cuota innecesariamente.
4. Cada candidato muestra un % de confianza (artista + título + duración +
   versión — live/acoustic/remix/remastered/etc.).
5. Elegís el track correcto y una playlist (existente o nueva).
6. Confirmás explícitamente — recién ahí se modifica Spotify. Si la canción
   ya estaba en la playlist, se detecta y no se duplica.
7. La operación queda en `/history`, con su resultado.

**Playlist** (requiere conectar YouTube en `/connections` — OAuth de
Google, lee incluso playlists privadas):
1. Pegás una URL de playlist de YouTube.
2. Se procesan de a 50 canciones por tanda: al confirmar una tanda, un
   botón te deja seguir con las siguientes (cada tanda es su propia
   sincronización en el historial).
3. Por cada canción se muestra el mejor candidato de Spotify con su
   confianza; podés cambiarlo por otro candidato, ignorarla, o **buscar
   manualmente** en Spotify si ninguno sirve.
4. Elegís la playlist destino y confirmás una sola vez para todo el lote —
   duplicados contra la playlist destino se detectan y no se repiten.
5. Igual que con una canción, la operación queda en `/history`.

**Después de importar**:
- **Retomar**: una revisión sin confirmar se reabre o descarta desde
  `/history`. Lo que elegiste se guarda solo, así que seguís donde estabas.
- **Deshacer**: saca de la playlist solo lo que agregó esa importación, con
  confirmación previa.
- **Novedades** (`/links`): al confirmar una playlist queda vinculada con su
  destino; "Buscar novedades" analiza solo las canciones que no se
  procesaron antes. Las que ignoraste no vuelven a aparecer. "Buscar
  novedades en todas" las revisa una detrás de otra y se puede detener.
- **Sin coincidencia** (`/not-found`): las canciones que no se encontraron en
  Spotify, con enlaces para buscarlas y descarga en CSV. Salen de la lista
  cuando las importás.
- **Duplicados** (`/playlists`): elegís qué versión conservar. Conviene
  probarlo primero en una playlist de prueba.

**Otras secciones**: `/dashboard` (estadísticas reales + actividad
reciente), `/connections` (conectar/desconectar Spotify y YouTube, nunca
tokens), `/playlists` (comparar dos playlists, detectar duplicados dentro
de una — "Playlist Health" —, fusionar varias con opción de evitar
duplicados), `/settings` (modo simple/avanzado y seguro/rápido). **Ctrl+K** abre un command palette para saltar entre
secciones; el ícono de tema en el header cicla Sistema → Claro → Oscuro.

## Endpoints principales

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/spotify/login` | Redirige al OAuth de Spotify |
| GET | `/api/spotify/callback` | Callback de OAuth, crea/vincula el usuario |
| GET | `/api/spotify/me` | Estado de la sesión actual |
| POST | `/api/spotify/logout` | Cierra la sesión (mantiene la conexión guardada) |
| POST | `/api/spotify/disconnect` | Revoca y borra la conexión guardada |
| GET | `/api/spotify/playlists` | Playlists del usuario |
| POST | `/api/spotify/playlists` | Crea una playlist |
| POST | `/api/spotify/playlists/{id}/tracks` | Agrega un track a una playlist |
| GET | `/api/youtube/login` | Redirige al OAuth de Google (requiere sesión de Spotify activa) |
| GET | `/api/youtube/callback` | Callback de OAuth, vincula la conexión al usuario actual |
| GET | `/api/youtube/status` | Estado de la conexión con YouTube |
| POST | `/api/youtube/disconnect` | Borra la conexión guardada |
| POST | `/api/sync/preview` | Analiza un video de YouTube, devuelve candidatos con confianza |
| POST | `/api/sync/{id}/confirm` | Confirma un candidato + playlist, con detección de duplicados |
| POST | `/api/sync/playlist/preview` | Analiza una tanda de 50 canciones de una playlist de YouTube (`offset` para las siguientes) |
| GET | `/api/spotify/search?q=` | Búsqueda libre de tracks en Spotify (para elegir a mano) |
| POST | `/api/sync/{id}/playlist/confirm` | Confirma las selecciones del lote + playlist, con detección de duplicados |
| GET | `/api/sync/history` | Historial de sincronizaciones del usuario |
| GET | `/api/sync/{id}` | Detalle de una sincronización |
| GET | `/api/sync/playlist/progress` | Avance del análisis de una playlist |
| GET | `/api/sync/{id}/review` | Reabre una revisión pendiente |
| POST | `/api/sync/{id}/rematch` | Vuelve a buscar candidatos de una revisión antigua |
| PUT | `/api/sync/{id}/draft` | Guarda lo elegido en una revisión sin confirmar |
| POST | `/api/sync/{id}/discard` | Descarta una revisión pendiente |
| GET | `/api/sync/not-found` | Canciones importadas que no se encontraron en Spotify |
| GET / POST | `/api/sync/{id}/undo` | Vista previa y ejecución de deshacer una importación |
| GET | `/api/playlists/{id}/duplicates` | Grupos de duplicados para elegir qué quitar |
| POST | `/api/playlists/{id}/duplicates/remove` | Quita los duplicados confirmados |
| GET | `/api/links` | Playlists vinculadas |
| POST | `/api/links/{id}/check` | Analiza solo las canciones nuevas |
| DELETE | `/api/links/{id}` | Quita el vínculo (no toca Spotify) |
| GET | `/api/youtube/playlists` | Playlists de YouTube del usuario |
| GET | `/api/dashboard` | Estadísticas + actividad reciente |
| GET | `/api/playlists/compare` | Compara dos playlists de Spotify (coinciden/solo en A/solo en B) |
| GET | `/api/playlists/{id}/health` | Detecta duplicados dentro de una playlist |
| POST | `/api/playlists/merge/preview` | Vista previa de fusionar N playlists (con o sin dedupe) |
| POST | `/api/playlists/merge/confirm` | Fusiona N playlists en una nueva o existente |
| GET | `/api/health` | Control de salud para el hosting (no consulta la base) |

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest app/tests -v
```

Requiere Postgres corriendo (`docker compose up -d postgres`) — algunos
tests insertan filas reales contra la base y las revierten al final (ver
`app/tests/conftest.py`). Cubren, entre otras cosas: motor de matching (con los
casos de ejemplo del spec), identidad de tracks, parser de URLs (video y
playlist), OAuth y renovación de tokens, cifrado, límites de Spotify,
revisiones pendientes, correcciones recordadas, deshacer, quitar duplicados,
playlists vinculadas, modo producción, agregados del dashboard, y un test de seguridad a nivel API (`test_api_auth.py`, con `TestClient` de
FastAPI) que confirma que todo endpoint protegido devuelve 401 sin sesión.

```bash
cd frontend
npm test
```

Los tests de frontend usan Vitest y Testing Library sobre jsdom, con la API
simulada: no necesitan backend ni base de datos.

## Integración continua

El repo es [Gianfranco05/SyncTune_v1](https://github.com/Gianfranco05/SyncTune_v1).
GitHub Actions (`.github/workflows/ci.yml`) corre en cada push a `main` y en
cada pull request: migraciones y tests de backend contra un Postgres real,
tests, chequeo de tipos y build de frontend, y arranque de la imagen que se
publica. El lint (`npm run lint`) se corre
a mano.

## License

Copyright (c) 2026 Gianfranco. Este proyecto se publica bajo una **licencia
personalizada** (ver [LICENSE](LICENSE)), que **no** es de código abierto:

- **Permitido**: ver el código, descargarlo, ejecutarlo localmente y
  modificarlo para fines **personales, educativos o de investigación**, y
  usarlo como referencia para estudiar cómo funciona.
- **No permitido sin autorización expresa del autor**: redistribuir el
  código o copias del proyecto (incluidos forks o versiones modificadas
  publicadas para terceros), venderlo, sublicenciarlo, ofrecerlo como
  servicio (SaaS) o utilizarlo con fines comerciales, presentarlo como propio,
  o eliminar los avisos de copyright y de licencia.
- Modificar el código para uso propio **no** da permiso para distribuir esas
  modificaciones ni para usarlas comercialmente.
- Para uso comercial o para distribuir el proyecto a terceros, hay que
  contactar al autor y obtener su autorización por escrito.

Las bibliotecas de terceros que usa el proyecto (React, FastAPI, etc.) se
rigen por sus propias licencias; esta licencia cubre solo el código original
del autor.
