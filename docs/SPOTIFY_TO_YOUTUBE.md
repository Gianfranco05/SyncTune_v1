# Spotify → YouTube: diseño para implementar más adelante

**Estado**: solo diseño, escrito el 2026-12-21. No hay código de esto en el
repo y no hay que adelantarlo: la regla del proyecto es no dejar código sin
uso. Los nombres de tablas, columnas y rutas nuevas son propuestas.

**Objetivo**: elegir una playlist de Spotify, revisar qué video le corresponde
a cada canción y crear o completar una playlist de YouTube. En un solo
sentido y a pedido. No es sincronización automática ni bidireccional.

**Lo que condiciona todo**: YouTube permite buscar unas **100 canciones por
día para toda la app**, sumando a todos los usuarios. Una playlist larga se
importa en varios días, salvo por las canciones cuyo video ya se conoce.

```mermaid
flowchart TD
    A[Playlist de Spotify] --> B{¿Ya se conoce el video?}
    B -->|Sí| C[Validar el video: 1 unidad cada 50]
    B -->|No| D{¿Quedan búsquedas hoy?}
    D -->|Sí| E[Buscar en YouTube y puntuar]
    D -->|No| F[Queda pendiente para otro día]
    F -.->|Continuar| D
    C --> G[Revisión]
    E --> G
    G -->|Confirmar| H{¿Queda cuota para escribir?}
    H -->|Sí| I[Agregar de a una y guardar el avance]
    H -->|No| J[Importación parcial]
    J -.->|Continuar| H
    I --> K[Historial y deshacer]
```

## 1. Límites de YouTube

Verificados el 2026-12-21 en la documentación oficial. Conviene revisarlos de
nuevo antes de empezar.

| Operación | Costo | Cupo diario por defecto |
|---|---|---|
| `search.list` | 1 llamada | **100 llamadas**, cupo propio |
| `playlistItems.insert` / `delete` | 50 unidades | 10.000 unidades, compartidas |
| `playlists.insert` | 50 unidades | las mismas 10.000 |
| `videos.list`, `playlistItems.list`, `playlists.list` | 1 unidad (hasta 50 resultados) | las mismas 10.000 |

Fuentes: [costos](https://developers.google.com/youtube/v3/determine_quota_cost),
[cambio de junio de 2026](https://developers.google.com/youtube/v3/revision_history),
[cupos y ampliación](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits).

- El cupo es del **proyecto de Google Cloud**, no de cada usuario.
- Se renueva a la medianoche del Pacífico: las 05:00 de Argentina, o las 04:00
  durante el horario de verano de Estados Unidos.
- Más cupo requiere una auditoría de Google. Las
  [políticas](https://developers.google.com/youtube/terms/developer-policies)
  exigen un solo proyecto por aplicación, así que crear varios para sumar cupo
  no es una opción.

**Cuentas**
- **Buscar**: una búsqueda por canción da un techo de 100 canciones por día.
  `matching_service.build_search_queries` arma varias consultas por canción;
  acá tiene que ser **una sola**. Cada búsqueda manual también descuenta.
- **Escribir**: (10.000 − 50) / 50 = **199 canciones por día** como máximo,
  sin contar lecturas.
- **Caso típico**: 100 canciones nuevas a una playlist nueva usan las 100
  búsquedas y unas 5.100 unidades.
- **Deshacer cuesta igual que agregar**: importar 100 y deshacerlas el mismo
  día necesita 10.050 unidades. No entra.
- **Cupo compartido**: si se agotan las 10.000 unidades, también deja de
  andar YouTube → Spotify, que lee playlists con ellas. Hay que reservar una
  parte.

### Cómo aprovechar el cupo

1. **Pares ya conocidos, sin buscar.** Cada importación confirmada dejó un par
   video ↔ canción: `sync_items` con estado `imported` o `duplicate`
   (`source_id` es el video, `destination_id` la canción) y
   `track_corrections` (`video_id` y `track["id"]`).
   - Leerlos al revés, solo del propio usuario. Una corrección le gana al
     historial; entre varios videos, primero un canal "- Topic" y después el
     más reciente.
   - Si el ID de la canción no coincide, probar con
     `track_identity_service.is_same_track`: la misma canción puede tener otro
     ID en otro álbum.
   - Validar con `youtube_service.fetch_videos_bulk`, que omite los borrados y
     privados. Llegan a la revisión marcados como "ya usado antes".
2. **Guardar resultados.** Los candidatos quedan en `sync_items.candidates`,
   como hoy: reabrir una revisión no vuelve a buscar.
3. **Continuar otro día.** Lo que no se llegó a buscar queda con
   `candidates` en NULL, que ya significa "todavía no se buscó".
4. **Contador de cuota.** Reservar antes de cada llamada y mostrar lo que
   queda. El error `quotaExceeded` de Google siempre manda sobre el contador.
5. **Pegar un enlace** en vez de buscar a mano: cuesta 1 unidad y ninguna
   búsqueda. `youtube_service.extract_video_id` ya entiende los enlaces.

**Límite para la caché**: las políticas (III.E.4) piden borrar o refrescar en
30 días los datos obtenidos de la API. No armar un catálogo permanente:
guardar el par de IDs y volver a pedir título y duración al usarlo. Los
títulos que hoy conserva el historial merecen la misma revisión.

## 2. Permisos de Google

> **Gobernanza CRÍTICA.** Cambia la autenticación y permite modificar la
> cuenta de YouTube. No se escribe código de esta parte sin aprobación
> explícita del dueño.

Hoy `youtube_service.build_auth_url` pide solo `youtube.readonly`, que no
alcanza. [`playlists.insert`](https://developers.google.com/youtube/v3/docs/playlists/insert),
[`playlistItems.insert`](https://developers.google.com/youtube/v3/docs/playlistItems/insert) y
[`playlistItems.delete`](https://developers.google.com/youtube/v3/docs/playlistItems/delete)
aceptan `youtube`, `youtube.force-ssl` o `youtubepartner`. No existe un
permiso limitado a playlists.

| Permiso | [Lo que Google le muestra al usuario](https://developers.google.com/identity/protocols/oauth2/scopes) (en inglés) |
|---|---|
| `youtube.readonly` (actual) | "View your YouTube account" |
| `youtube` (recomendado) | "Manage your YouTube account" |
| `youtube.force-ssl` | Suma de forma explícita videos, calificaciones, comentarios y subtítulos |

Los dos últimos son amplios. La app tiene que explicar antes de pedirlo que
solo crea playlists y agrega o quita canciones de las que el usuario elija.

**Cambios**
- **Pedirlo recién al usarlo.** Quien solo importa hacia Spotify sigue con
  lectura. `GET /api/youtube/login` recibe si hace falta escritura, y la URL
  agrega [`include_granted_scopes=true`](https://developers.google.com/identity/protocols/oauth2/web-server).
- **Guardar lo concedido.** El usuario puede rechazar un permiso y completar
  igual el login. El callback (`api/youtube.py`) guarda el campo `scope` de la
  respuesta en `connections.granted_scopes`. NULL, el valor de todas las
  conexiones actuales, significa solo lectura.
- **No perder el permiso al reconectar.** Si una conexión ya tenía escritura,
  "Reconectar" la vuelve a pedir. Si no, cada reconexión la bajaría a lectura.
- **Dependencia nueva** en `core/security.py`, junto a
  `get_valid_youtube_access_token`: sin escritura responde 403 con "Falta el
  permiso para modificar YouTube". Es distinto de "la conexión expiró".
- **Conexiones existentes**: siguen funcionando igual hasta que el usuario
  quiera usar esta función.
- **7 días**: con la app en Testing, Google
  [vence el refresh token a los 7 días](https://developers.google.com/identity/protocols/oauth2).
  Una importación de varios días puede necesitar reconectar en el medio, y el
  avance no se puede perder.
- **Desconectar** hoy borra la fila pero no revoca el permiso en Google. Con
  escritura conviene revocarlo también. Revocar un permiso combinado retira
  todos juntos.

## 3. Qué hay y qué necesita cada parte

### Se reutiliza sin cambios importantes
- `spotify_service.get_user_playlists` y `get_playlist_tracks`: leen el
  origen. El permiso actual `playlist-read-private` alcanza.
- `youtube_service`: `fetch_my_playlists`, `fetch_videos_bulk`,
  `extract_video_id`, `extract_playlist_id`.
- `matching_service`: `score_candidate`, `topic_artist`, `detect_version` y
  `confidence_level`, con los ajustes de la sección 4.
- El ciclo revisar, borrador, confirmar y descartar, la barra de avance y los
  bloqueos `confirming`, `undoing` y `checking`.
- `syncs.source` y `syncs.destination` ya existen. Hoy se escriben fijos
  ("youtube", "spotify") y nada decide según su valor: pasan a indicar el
  sentido.

### Supone YouTube → Spotify

| Lugar | Qué supone | Qué necesita |
|---|---|---|
| `sync_service.create_pending_sync` y `create_pending_playlist_sync` | Sentido fijo | Recibirlo como parámetro |
| `sync_service._pending_item` y `get_review` | El origen es un video (`video_id`, `channel_title`) | Una forma neutra del origen; `source_artist`, hoy sin uso, guarda los artistas |
| `sync_service._match_candidates` y `match_videos` | Busca en Spotify, varias consultas | Equivalente para YouTube con una sola búsqueda y control de cuota |
| `sync_service.search_missing_candidates` | Vuelve a pedir videos de origen | Usar los datos guardados de la canción. Sirve de base para "Continuar" |
| `sync_service.confirm_playlist_sync` | Agrega de a 100 y guarda al final | Agregar de a una y guardar después de cada una |
| `sync_service.list_not_found` y `notFoundCsv.ts` | Lo no encontrado son videos | Filtrar por sentido o adaptar columnas y enlaces |
| `matching_service.build_search_queries` | Limpia títulos de YouTube | No se usa: Spotify ya da artista y título separados |
| `matching_service.score_candidate` | El candidato es una canción | Invertir los argumentos y ajustar el puntaje |
| `link_service.record_import` | Todo `source_playlist_id` es de YouTube | **Trampa**: sin cambios, guardaría un ID de Spotify en `youtube_playlist_id`. Filtrar por sentido |
| `link_service.known_videos` y `_removed_by_undo` | Procesados = videos | La lógica sirve con cualquier `source_id`; agregar el filtro por sentido |
| `api/links._check` | Lee YouTube, escribe en Spotify | Una rama por sentido |
| `correction_service` (`remember`, `apply_to_*`) | `source_id` es un video | **Trampa**: guardaría un ID de canción como `video_id`. Usar otra tabla |
| `undo_service` (`_uri`, `plan_undo`, `undo_sync`) | URIs de Spotify, se borran todas las copias | Borrar por ID de elemento (sección 6) |
| `analytics_service` | Todo es una importación a Spotify | Los totales siguen bien; separar por sentido solo si se muestra |
| `playlist_links` y `uq_playlist_link` | `youtube_playlist_id` es el origen | Columnas neutras y el sentido dentro de la restricción |
| `track_corrections`, clave `(user_id, video_id)` | Un video lleva a una canción | Tabla aparte para canción → video |
| `api/sync.py` y `schemas/sync.py` | `youtube_url`, `SpotifyTrackCandidate`, `track_uri` | Rutas y esquemas propios para el origen y los candidatos |
| `review.tsx`, `reviewActions.ts`, `ManualSearch.tsx` | Candidatos y destinos de Spotify, textos fijos | Pasar como parámetro el destino, los textos y la búsqueda |
| `Dashboard`, `History`, `Links`, `Home` | Un solo sentido | Mostrar de dónde a dónde |
| `main.external_api_error_handler` | Un 403 es una conexión vencida | Reconocer `quotaExceeded`, que también llega como **403** |

`playlist_service.py` y `dedupe_service.py` trabajan solo dentro de Spotify y
no cambian.

## 4. Encontrar el video correcto

**Consulta**: `"{artista principal} {título}"`, con
[`type=video`, `videoCategoryId` de Música y `maxResults`](https://developers.google.com/youtube/v3/docs/search/list)
de 10 a 25. Pedir más resultados no gasta más búsquedas. La respuesta
[no trae la duración](https://developers.google.com/youtube/v3/docs/search):
hay que completar con `fetch_videos_bulk`, y usar los títulos de ahí.

**Puntaje**: `score_candidate` funciona invertido, con el video en
`video_title` y `channel_title` y la canción en `candidate_*`. Necesita estos
ajustes. Hoy un cover o un vivo de la misma duración puede pasar de 90 sobre
100, o sea confianza **alta**, si el título es largo (probado con un ejemplo:
91,1 y 90,2). Y una versión ajena que no dice "cover" puede llegar a 100:

| Señal | Efecto |
|---|---|
| Canal "- Topic" del artista (`topic_artist`) | La mejor opción |
| Canal oficial (nombre del artista o "VEVO") | Buena |
| Otro canal | Nunca pasa de confianza media |
| Versión distinta según `detect_version` (vivo, cover, karaoke, remix) | Nunca pasa de confianza baja |
| Letra, "sped up", "slowed", "nightcore", "8D", reacción, tutorial | Penalizar; `detect_version` no las reconoce |
| Duración | Hasta 15 s de diferencia, como hoy. Un videoclip con introducción pierde puntos frente al audio |
| Dos candidatos casi empatados | Marcar como dudosa |

El nombre del canal es un indicio, no una garantía: cualquiera puede ponerse
un nombre parecido.

**Duplicados en el destino**: leer la playlist antes de escribir.
- Mismo video: se marca `duplicate` y no se agrega.
- Misma canción en otro video: se avisa y decide el usuario. Comparar títulos
  no alcanza para descartarla sola.
- Dos canciones del lote con el mismo video: se agrega una vez.
- Si YouTube responde `videoAlreadyInPlaylist`, se trata como duplicada.

## 5. Datos, rutas y pantallas

### Migraciones
- `connections.granted_scopes`: texto, admite NULL.
- `sync_items.destination_item_id`: ID del elemento creado en la playlist de
  YouTube. Hace falta para deshacer.
- `youtube_quota_usage`: fecha del Pacífico, cupo (`search` o `general`) y
  usado; clave `(fecha, cupo)`. La reserva es un UPDATE atómico.
- `video_corrections`: usuario, canción y video elegido; clave
  `(user_id, track_id)`.
- `playlist_links`: agregar el sentido, renombrar `youtube_*` a `source_*` e
  incluir el sentido en `uq_playlist_link`. Las filas actuales quedan como
  YouTube → Spotify.
- `SyncStatus.partial` y `SyncItemStatus.selected` ya existen sin uso: sirven
  para "importación a medias" y "elegida, falta agregar". Revisar
  `_get_pending_sync`, `can_undo` y `get_dashboard_stats`, que hoy no los
  contemplan.

La fecha del Pacífico sale de `zoneinfo`; Windows y las imágenes mínimas
necesitan además el paquete `tzdata`.

### Rutas propuestas

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/youtube/quota` | Búsquedas y unidades que quedan, y cuándo se renuevan |
| POST | `/api/youtube/playlists` | Crea la playlist, **privada** |
| POST | `/api/export/preview` | Lee la playlist de Spotify, usa pares conocidos y busca hasta donde alcance |
| POST | `/api/export/{id}/continue` | Sigue buscando lo pendiente |
| POST | `/api/export/{id}/confirm` | Guarda las elecciones y agrega la primera tanda |
| POST | `/api/export/{id}/write` | Agrega la tanda siguiente |

Revisión, borrador, descartar, deshacer e historial conservan `/api/sync/{id}`
y se resuelven por el sentido guardado. Cada tanda debe ser corta (unas 25
canciones) para que la solicitud no se corte: el frontend pide la siguiente.
Así no hacen falta jobs en background.

### Pantallas
- **Importar**: selector de sentido y playlist de Spotify de origen.
- **Antes de analizar**: cuántas canciones ya se conocen, cuántas hay que
  buscar, cuántas búsquedas quedan y en cuántos días terminaría.
- **Revisión**: miniatura, canal, duración, enlace para escuchar el video y
  "Pegar enlace". La búsqueda manual avisa que descuenta del cupo.
- **Permiso**: explicación previa y botón para ampliarlo.
- **A medias**: "Agregadas 120 de 300. Podés continuar mañana desde las 05:00",
  con la hora calculada.

Son cambios visuales: pasan por el proceso de diseño vigente del proyecto.

## 6. Escribir, fallar y deshacer

**Escribir**: una canción por llamada. Después de cada respuesta se guardan
`destination_item_id` y el estado. Si se corta la conexión, no se sabe si
entró: antes de reintentar hay que leer la playlist. No reintentar a ciegas
evita duplicados y gasto.

**[Errores](https://developers.google.com/youtube/v3/docs/errors)**

| Error | Qué hacer |
|---|---|
| `quotaExceeded` (403) | Marcar agotado ese cupo, conservar el avance y decir cuándo se renueva. Nunca pedir reconectar |
| `rateLimitExceeded` (403) | Esperar y reintentar pocas veces |
| `RATE_LIMIT_EXCEEDED` (429) al crear | Afecta a playlists públicas u ocultas; por eso se crean privadas |
| `videoAlreadyInPlaylist` (409) | Duplicada |
| `videoNotFound` (404) | Marcar `failed` y seguir con las demás |
| `playlistNotFound` (404) | Detener y pedir otro destino |
| `playlistContainsMaximumNumberOfVideos` (403) | Detener y ofrecer otra playlist |
| `playlistItemsNotAccessible` (403) | Detener y revisar permisos |
| Token vencido (401) | Reconectar y continuar |

El motivo viene en el cuerpo de la respuesta. El código HTTP solo no alcanza.

**Deshacer**: `playlistItems.delete` usa el ID del elemento, así que quita
exactamente la copia que agregó la app. No necesita las precauciones de
`undo_service.plan_undo` por canciones repetidas. Cuesta 50 unidades por
canción, por lo que también tiene que poder quedar a medias y continuar, y
avisar el costo antes. Un elemento que ya no está cuenta como quitado. La
playlist nunca se borra.

## 7. Pruebas

- **Puntaje**: Topic contra videoclip, vivo, cover, karaoke, letra y otro
  canal. Un cover con mismo título y duración nunca es confianza alta.
- **Pares conocidos**: gana la corrección, se descarta el video borrado y no
  se usan datos de otro usuario.
- **Cuota**: la búsqueda 101 no se llama, dos solicitudes simultáneas no se
  pasan, cambio de día en el Pacífico y `quotaExceeded` antes de lo previsto.
- **Continuar**: cortes al buscar, al escribir y después de escribir sin
  haber recibido la respuesta. Sin duplicados ni pérdidas.
- **Permisos**: conexión anterior, permiso rechazado y reconexión que
  conserva la escritura.
- **Regresión**: YouTube → Spotify sin cambios, incluidos vínculos,
  correcciones y canciones sin coincidencia.
- **API**: 401 en cada ruta nueva (`test_api_auth.py`) y 404 con datos ajenos.
- Todo con YouTube simulado. Una prueba real, con pocas canciones y una
  playlist privada, antes de cerrar cada etapa que escribe.

## 8. Etapas

Cada una se puede entregar sola.

1. **Errores de cuota claros.** Reconocer `quotaExceeded` en el flujo actual.
   - *Listo cuando*: con la cuota agotada, la app dice cuándo se renueva y no
     pide reconectar.
2. **Vista previa con lo conocido.** Sentido, lectura de Spotify y pares al
   revés. Sin búsquedas ni permisos nuevos.
   - *Listo cuando*: se ve qué canciones ya tienen video, con cero llamadas a
     `search.list`, y el flujo actual no cambia.
3. **Búsqueda con cupo.** Contador, puntaje, revisión y "Continuar".
   - *Listo cuando*: una playlist de más de 100 canciones desconocidas se
     analiza en varios días sin repetir búsquedas.
4. **Permiso de escritura.** Requiere aprobación previa (sección 2).
   - *Listo cuando*: se puede ampliar, rechazar y reconectar, y quien no lo
     usa sigue con solo lectura.
5. **Crear y agregar.** Escritura por tandas, continuable.
   - *Listo cuando*: cortar el proceso en cualquier punto y continuar deja
     cada canción una sola vez.
6. **Deshacer.**
   - *Listo cuando*: quita solo lo agregado por la app y puede continuar otro
     día.
7. **Novedades y correcciones** en este sentido.
   - *Listo cuando*: "Buscar novedades" trae solo lo agregado en Spotify y una
     elección a mano se ofrece primero la vez siguiente.

## 9. Decisiones para el dueño

| Decisión | Recomendación |
|---|---|
| ¿Se acepta pedir permiso para administrar la cuenta de YouTube? | Sí, solo a quien use la función. Sin esto, se puede llegar hasta la etapa 3 |
| ¿`youtube` o `youtube.force-ssl`? | `youtube`: alcanza y no pide lo relativo a comentarios y subtítulos |
| ¿Cómo repartir las 100 búsquedas entre usuarios? | Por orden de llegada, mostrando lo que queda. Un tope por persona recién si molesta |
| ¿Cuánta cuota general reservar para YouTube → Spotify? | 500 unidades: deja unas 189 canciones por día para escribir |
| ¿Usar pares confirmados por otros usuarios? | No al principio: ahorra búsquedas, pero mezcla datos entre cuentas |
| ¿Pedir más cupo a Google? | No por ahora: exige una auditoría. Medir primero el uso real |
| ¿Verificar la app para evitar los 7 días? | No para uso personal. Reconectar y continuar alcanza |
| ¿Audio "- Topic" o videoclip oficial? | Audio, porque coincide mejor con la versión de Spotify |
| ¿Qué hacer con títulos de YouTube de más de 30 días en el historial? | Decidirlo antes de la etapa 3, leyendo la política completa |
