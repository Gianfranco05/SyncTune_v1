# Publicar SyncTune en internet

Guía para dejar la app funcionando en una dirección pública, gratis, con
[Render](https://render.com) (la app) y [Neon](https://neon.com) (la base de
datos). El repo ya trae todo preparado; las cuentas y las claves las cargás vos.

> **Las claves van solo en el panel de Render.** Nunca las pegues en un chat,
> un issue, una captura ni un archivo del repo. Si una se filtra, generá otra
> en el servicio de origen y reemplazala en Render.

```mermaid
flowchart LR
    N[Navegador] -->|HTTPS| R[Servicio en Render<br/>página + API]
    R --> D[(Neon<br/>PostgreSQL)]
    R --> S[Spotify]
    R --> Y[YouTube / Google]
```

## Antes de empezar

- Los cambios tienen que estar en la rama `main` de GitHub, con los tres
  checks de **Actions** en verde. Render publica solo commits con los checks
  aprobados.
- Tené a mano tu `backend/.env`: varias claves son las mismas que ya usás.
- La base nueva arranca **vacía**: el historial de tu PC no se migra. Tu
  instalación local sigue funcionando aparte.

## 1. Crear la base en Neon

1. Creá una cuenta en [console.neon.tech](https://console.neon.tech) y un
   proyecto nuevo.
2. Región: **AWS US East (N. Virginia)**. Es la misma zona que usa
   `render.yaml`; si quedan lejos, todo anda más lento.
3. En el proyecto, tocá **Connect** y **apagá "Connection pooling"**. El host
   no tiene que decir `-pooler`.
4. Copiá la dirección completa. Se ve así (valores de ejemplo):

   ```
   postgresql://usuario:clave-de-ejemplo@ep-ejemplo-123456.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
   ```

Pegala en Render tal cual, con todo lo que sigue al `?`: obliga a cifrar la
conexión y la app lo admite sin cambios.

Usamos la conexión directa porque al arrancar la app actualiza las tablas, y
Neon [recomienda la directa para eso](https://neon.com/docs/connect/connection-pooling).
Con un solo servidor no hace falta la otra.

## 2. Elegir la dirección

Render arma la dirección con el nombre del servicio:
`https://synctune.onrender.com`. Si el nombre ya está tomado, le agrega un
sufijo, y **eso recién se sabe después de crearlo**.

Para tener menos chances de que pase, cambiá `name: synctune` en `render.yaml`
por algo más propio (por ejemplo `synctune-gian`) antes de seguir. En los pasos
que siguen, `<app>` es ese nombre. Si al final sale otra dirección, se corrige
en el paso 4.

## 3. Crear el servicio en Render

1. Creá una cuenta en [dashboard.render.com](https://dashboard.render.com) y
   conectala con GitHub, dándole acceso solo a este repo.
2. **New > Blueprint**, elegí el repo y la rama `main`. Render lee
   `render.yaml` y pide los valores que faltan.
3. Completá la tabla y confirmá con **Deploy Blueprint**.

| Variable | De dónde sale | Ejemplo (falso) |
|---|---|---|
| `DATABASE_URL` | Neon, paso 1 | `postgresql://usuario:clave@ep-ejemplo.../neondb?sslmode=require&channel_binding=require` |
| `FRONTEND_ORIGIN` | La dirección, **sin barra al final** | `https://<app>.onrender.com` |
| `SPOTIFY_CLIENT_ID` | [Panel de Spotify](https://developer.spotify.com/dashboard) > tu app > Settings | `0a1b2c3d4e5f` |
| `SPOTIFY_CLIENT_SECRET` | El mismo lugar | `9f8e7d6c5b4a` |
| `SPOTIFY_REDIRECT_URI` | La dirección + `/api/spotify/callback` | `https://<app>.onrender.com/api/spotify/callback` |
| `YOUTUBE_API_KEY` | [Consola de Google](https://console.cloud.google.com/apis/credentials) > Credentials | `AIza-ejemplo` |
| `GOOGLE_CLIENT_ID` | El mismo lugar, cliente OAuth. Opcional* | `123-ejemplo.apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | El mismo lugar. Opcional* | `GOCSPX-ejemplo` |
| `GOOGLE_REDIRECT_URI` | La dirección + `/api/youtube/callback`. Opcional* | `https://<app>.onrender.com/api/youtube/callback` |
| `ALLOWED_SPOTIFY_IDS` | Vacía al principio; ver paso 6 | `ana123,beto456` |

\* Sin las tres de Google, la app funciona pero no se puede usar "Conectar
YouTube" ni, por lo tanto, importar playlists completas.

`PRODUCTION` y `SECRET_KEY` se cargan solas: no las toques.

Si el formulario no te deja dejar una variable vacía, no inventes un valor en
`ALLOWED_SPOTIFY_IDS`, porque nadie podría entrar. Poné tu id de Spotify: es lo
que sigue a `/user/` en el enlace de tu perfil.

## 4. Confirmar la dirección

Cuando el servicio esté creado, mirá la dirección que aparece arriba, en su
página de Render. Si no es la que habías supuesto:

1. En el servicio, entrá a **Environment**.
2. Corregí `FRONTEND_ORIGIN`, `SPOTIFY_REDIRECT_URI` y `GOOGLE_REDIRECT_URI`.
3. Guardá con **Save and deploy**.

## 5. Autorizar la dirección en Spotify y Google

Tienen que quedar **idénticas** a las de Render: `https`, sin barra al final,
sin espacios. No borres las de `127.0.0.1`, que son las de tu PC.

1. **Spotify**: [panel](https://developer.spotify.com/dashboard) > tu app >
   Settings > **Redirect URIs** > agregá
   `https://<app>.onrender.com/api/spotify/callback` y guardá.
2. **Google**: [Credentials](https://console.cloud.google.com/apis/credentials)
   > tu cliente OAuth > **Authorized redirect URIs** > agregá
   `https://<app>.onrender.com/api/youtube/callback` y guardá. Puede tardar
   [entre 5 minutos y unas horas](https://support.google.com/cloud/answer/15549257)
   en tomar efecto.
3. Quién puede entrar: en Spotify, **User Management**; en Google, los **test
   users** de la pantalla de consentimiento. Agregá ahí a cada persona.

## 6. Verificar

1. Abrí `https://<app>.onrender.com/api/health`. Tiene que decir `{"ok":true}`.
   La primera vez puede tardar cerca de un minuto. Esto confirma que la app
   arrancó y creó las tablas.
2. Abrí `https://<app>.onrender.com` y conectá Spotify.
3. Conectá YouTube desde **Conexiones** e importá una canción a una playlist de
   prueba.
4. Opcional, recomendado: limitá quién entra. Con tu sesión iniciada abrí
   `https://<app>.onrender.com/api/spotify/me` y copiá el valor de `"id"`.
   Cargalo en `ALLOWED_SPOTIFY_IDS` (varios, separados por comas) y guardá con
   **Save and deploy**.

Si algo falla, mirá **Logs** en Render:

| Qué ves | Qué revisar |
|---|---|
| El log dice `SECRET_KEY debe tener...` o `FRONTEND_ORIGIN debe empezar...` | Esa variable. La app no arranca con una configuración insegura. |
| El log dice `Field required` | Falta cargar la variable que nombra. |
| Error de conexión a la base al arrancar | `DATABASE_URL` copiada completa y sin `-pooler`. |
| Spotify dice `INVALID_CLIENT` o `redirect_uri` | La dirección del paso 5 no es idéntica a `SPOTIFY_REDIRECT_URI`. |
| Google dice `redirect_uri_mismatch` | Lo mismo con `GOOGLE_REDIRECT_URI`, o todavía no pasaron las horas de espera. |
| Una persona no puede entrar | Que esté en User Management y, si la usás, en `ALLOWED_SPOTIFY_IDS`. |

## Actualizar la app

Mezclá tus cambios en `main`. Cuando los checks quedan en verde, Render publica
solo; las tablas se actualizan al arrancar. Si un arranque falla, sigue
funcionando la versión anterior.

- No publiques mientras alguien está importando: el servidor se reemplaza y la
  operación en curso se corta.
- Para publicar a mano: **Manual Deploy > Deploy latest commit**.
- Si más adelante `render.yaml` suma una variable con `sync: false`, Render no
  te la va a pedir: cargala a mano en **Environment**.

## Volver atrás

En el servicio: **Deploys > Rollback** en una versión que andaba. En el plan
gratis las versiones se guardan
[7 días](https://render.com/docs/rollbacks).

- **El rollback apaga las publicaciones automáticas.** Volvé a activarlas en
  **Settings** cuando esté arreglado.
- **Si la versión nueva cambió las tablas, el rollback no arranca** (el log
  dice `Can't locate revision`). No se rompe nada, sigue la versión actual. En
  ese caso conviene corregir el código y publicar de nuevo, sin borrar el
  archivo de `backend/migrations/versions`.
- **Datos**: Neon permite restaurar la base a un momento de las últimas
  **6 horas**. Se pierde todo lo guardado después de ese momento.

## Costos y límites

Todo esto cuesta $0. Los límites pueden cambiar; consultados en diciembre de
2026.

| Límite | Qué significa | Fuente |
|---|---|---|
| Render se duerme tras 15 minutos sin uso | La próxima visita espera cerca de un minuto | [Render](https://render.com/docs/free) |
| 750 horas por mes en Render | Alcanza para un servicio prendido todo el mes. Si se agotan, se suspende hasta el mes siguiente | [Render](https://render.com/docs/free) |
| Tráfico y tiempo de construcción de Render | Si te pasás sin tarjeta cargada, se suspende. **Con tarjeta, te cobra el excedente** | [Render](https://render.com/docs/free) |
| Neon: 1 GB por proyecto | De sobra para el historial. Si se llena, no guarda más, pero no borra nada | [Neon](https://neon.com/docs/introduction/plans) |
| Neon: 100 CU-horas por mes | Unas 400 horas de uso con la capacidad mínima. Se duerme sola a los 5 minutos | [Neon](https://neon.com/docs/introduction/plans) |
| Spotify: solo cuentas agregadas a mano | El dueño, con Premium, y hasta 5 personas más | [Spotify](https://developer.spotify.com/documentation/web-api/concepts/access-tiers) |
| Google en modo Testing | Hay que reconectar YouTube cada 7 días | [Google](https://developers.google.com/identity/protocols/oauth2) |

**¿Por qué no la base gratis de Render?** Porque
[vence a los 30 días](https://render.com/docs/free) y después se borra.

No uses servicios que "despiertan" la app con visitas automáticas: gastan las
horas gratis.

## Sobre `SECRET_KEY`

Render la genera una vez y la mantiene. Con ella se firman las sesiones y se
cifran los permisos de Spotify y YouTube guardados, así que no la cambies sin
motivo. Si la cambiás:

- Se cierran todas las sesiones. Cada persona vuelve a conectar Spotify.
- YouTube puede figurar conectado y fallar: hay que desconectarlo y volver a
  conectarlo desde **Conexiones**.
- El historial no se pierde.
