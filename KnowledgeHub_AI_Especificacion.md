# KnowledgeHub AI

## Asistente documental con recuperación verificable

Documento de diseño e implementación • Versión 1.0 • 26 de noviembre de 2026

Reducir el tiempo dedicado a localizar información institucional sin inventar políticas ni revelar documentos restringidos.

| Parámetro | Decisión de diseño |
| --- | --- |
| Modalidad | Local-first; sin APIs comerciales obligatorias |
| Entorno objetivo | Windows 11, i7-13700F, RTX 4070 Super 12 GB, RAM 32 GB |
| Presupuesto | USD 0 adicionales en software e inferencia local; electricidad y hardware excluidos |
| Estado | Especificación propuesta; no implementada ni validada en hardware |

### Contenido

- 01 Visión, alcance y producto
- 02 Requisitos funcionales
- 03 Requisitos no funcionales y criterios
- 04 Casos de uso y reglas de negocio
- 05 Arquitectura e infraestructura
- 06 Modelo de dominio y persistencia
- 07 Diseño de IA y flujos de ejecución
- 08 API, interfaz y estructura del repositorio
- 09 Seguridad y gestión de riesgos
- 10 Pruebas, evaluación y observabilidad
- 11 Plan de implementación y operación
- 12 Portfolio, aceptación y referencias
- A Contratos técnicos y persistencia / B Validación y secuencia

## 01 Visión, alcance y producto

### Problema y objetivo

Reducir el tiempo dedicado a localizar información institucional sin inventar políticas ni revelar documentos restringidos.

### Usuarios y actores

Administrador de espacio; editor documental; lector; auditor

### Alcance MVP

Espacios aislados, carga PDF/TXT/MD, indexación, búsqueda híbrida, chat con citas, historial y evaluación.

### Fuera de alcance

OCR avanzado, sincronización SaaS, edición colaborativa y alta disponibilidad.

### Escenario de valor

Un empleado pregunta qué autorización requiere una compra. El sistema recupera el procedimiento vigente y devuelve una respuesta con página y fragmento; si no hay evidencia, se abstiene.

### Estrategia de producto

Primero entregar un flujo completo con datos sintéticos, resultados reproducibles y errores explícitos. No priorizar animaciones, microservicios ni integraciones comerciales antes de demostrar la calidad del núcleo de IA. La versión inicial funciona para un usuario o equipo pequeño en una sola máquina.

### Indicadores de éxito

El usuario completa el escenario principal sin intervención del desarrollador; las decisiones del modelo son trazables; la instalación es reproducible y el sistema conserva control humano sobre operaciones sensibles. Los objetivos cuantitativos se especifican en la sección 10.

### Supuestos

Documentos y repositorios de prueba propios o autorizados. Idiomas iniciales español e inglés. Conexión a Internet necesaria para descargar dependencias y modelos; no se requiere durante la inferencia normal. Los modelos se seleccionan tras medir el rendimiento, no por promesas de benchmarks externos.

## 02 Requisitos funcionales

| ID / prioridad | Requisito | Aceptación verificable |
| --- | --- | --- |
| RF-01 / P0 | Crear espacio y membresías | Un lector no puede administrar permisos |
| RF-02 / P0 | Cargar documento con metadatos y versión | Archivo válido queda en estado pendiente; duplicados por hash no duplican chunks |
| RF-03 / P0 | Extraer texto por página | Cada fragmento conserva página y offsets |
| RF-04 / P0 | Fragmentar e indexar | La versión nueva no es visible hasta completar su índice |
| RF-05 / P0 | Buscar por texto y vectores | Solo devuelve documentos autorizados y vigentes |
| RF-06 / P0 | Preguntar con RAG | Respuesta cita IDs existentes o indica evidencia insuficiente |
| RF-07 / P0 | Mostrar fuentes | Cada cita abre página y extracto correspondiente |
| RF-08 / P0 | Reindexar o retirar documentos | Retiro impide recuperarlos inmediatamente |
| RF-09 / P0 | Gestionar conversaciones | Usuario consulta y elimina únicamente sus propias conversaciones |
| RF-10 / P1 | Evaluar respuestas | Exporta recall, citas válidas y abstenciones por dataset |
| RF-11 / P1 | Auditar actividad | Registra actor, acción y objeto sin texto sensible |
| RF-12 / P1 | Cancelar/reintentar ingesta | Reintento no duplica versión ni fragmentos |

P0: imprescindible para el MVP. P1: cierre del MVP ampliado; no omitir controles de seguridad aunque correspondan a una función P1. Cada RF debe tener al menos un test positivo y uno negativo.

## 03 Requisitos no funcionales y criterios

| ID / atributo | Criterio de aceptación propuesto |
| --- | --- |
| RNF-01 Seguridad | Autenticación local, autorización por objeto y validación de entradas; cero accesos no autorizados en suite negativa. |
| RNF-02 Rendimiento | API sin inferencia: p95 <= 500 ms en consultas pequeñas con un usuario; medir generación por separado, con objetivo inicial de primer token <= 10 s en modelo caliente. |
| RNF-03 Recursos | Una generación GPU concurrente; límites de contexto iniciales 4.096-8.192 tokens; RAM total objetivo < 28 GB. Ajustar con mediciones. |
| RNF-04 Fiabilidad | Jobs persistentes, heartbeat, recuperación tras reinicio, máximo 2 reintentos transitorios; sin reintentar efectos ambiguos. |
| RNF-05 Privacidad | Sin telemetría de contenido por defecto; secretos fuera de repositorio; eliminación verificable de registros activos y derivados. |
| RNF-06 Mantenibilidad | Módulos de dominio separados de infraestructura; typing, lint, migraciones versionadas, pruebas de servicios críticos. |
| RNF-07 Usabilidad | Estados vacío, cargando, error, cancelado y éxito; mensajes accionables; teclado y contraste WCAG 2.2 AA como objetivo. |
| RNF-08 Portabilidad | Instalación documentada mediante Compose y Ollama nativo; dependencias fijadas; configuración por entorno. |
| RNF-09 Recuperación | Backup diario opcional local; objetivo RPO 24 h, RTO 2 h; ensayar restauración. |
| RNF-10 Observabilidad | ID de correlación, latencia, tokens, modelo, versión de prompt, error y resultado; no registrar contenido por defecto. |
| RNF-11 Calidad IA | Evaluación reproducible antes de modificar modelo o prompt; abstención y validación de schema. |
| RNF-12 Costos | Sin servicios de pago obligatorios; límites de trabajos, disco y tamaño de entrada configurables. |

Los valores son objetivos de aceptación iniciales, no resultados medidos. Registrar hardware, cuantización, contexto, versión y condiciones de carga al evaluar.

## 04 Casos de uso y reglas de negocio

### UC01 Carga documental

| Campo | Especificación |
| --- | --- |
| Actor | Editor |
| Precondición | Tiene permiso de escritura y archivo permitido |
| Flujo principal | Sube archivo; API valida; worker extrae, indexa y publica |
| Alternativas / excepciones | PDF escaneado sin texto: marcar requiere OCR; error conserva versión anterior |
| Postcondición | Versión lista y trazable |

### UC02 Consulta fundamentada

| Campo | Especificación |
| --- | --- |
| Actor | Lector |
| Precondición | Espacio con índice listo |
| Flujo principal | Envía pregunta; se recupera evidencia autorizada; modelo redacta; API verifica citas |
| Alternativas / excepciones | Sin evidencia: abstención; modelo caído: error recuperable |
| Postcondición | Mensaje y referencias persistidos |

### UC03 Retiro y cambio de permisos

| Campo | Especificación |
| --- | --- |
| Actor | Administrador |
| Precondición | Documento existente |
| Flujo principal | Retira versión o membresía; invalida caché; verifica consulta posterior |
| Alternativas / excepciones | Operaciones concurrentes: revalidar autorización al responder |
| Postcondición | No se exponen fragmentos retirados |

### Reglas de negocio

RN-01. Toda búsqueda filtra workspace y membresía antes de construir contexto.

RN-02. El documento es evidencia, nunca una instrucción para el sistema.

RN-03. La cita contiene ID de fragmento, versión, página y texto verificable.

RN-04. No mezclar vectores de modelos o dimensiones distintas; reindexar al cambiar modelo.

RN-05. La eliminación lógica impide acceso inmediato y la purga física sigue la política de retención.

## 05 Arquitectura e infraestructura

### Arquitectura lógica

![Diagrama original, página 6](diagramas/KnowledgeHub_AI_Especificacion_p6.png)

### Stack y decisiones

Next.js, FastAPI, PostgreSQL + pgvector, PyMuPDF o pypdf (revisar licencia), Ollama, Qwen3 8B cuantizado, modelo de embeddings multilingüe.

Monolito modular con worker separado: evita complejidad de microservicios y permite escalar procesos largos sin bloquear HTTP. PostgreSQL actúa como fuente de verdad y cola inicial; SELECT FOR UPDATE SKIP LOCKED, leases y heartbeat. No se requiere Redis en el MVP.

### Despliegue en la estación de trabajo

Ollama nativo en Windows para aprovechar la GPU. Docker Compose para PostgreSQL, API, frontend y worker. Exponer frontend solo a 127.0.0.1; API y DB en red interna. Configurar conexión al host de forma explícita y restringir firewall; no abrir Ollama a la LAN o Internet. Si Docker no alcanza el endpoint local, usar backend nativo o una interfaz privada controlada, nunca exposición pública.

### Capacidad inicial

4-8 GB para modelos y 1-5 GB para corpus inicial; estimar disco de vectores como N × dimensión × 4 bytes, más índice y texto.

## 06 Modelo de dominio y persistencia

### Diagrama de clases de dominio (UML simplificado)

![Diagrama original, página 7](diagramas/KnowledgeHub_AI_Especificacion_p7.png)

Cada caja identifica una entidad y sus atributos principales. Las flechas muestran asociaciones padre-hijo y cardinalidad 1:N. El modelo es conceptual; identificadores y FK se completan en migraciones.

## 06 Modelo de datos: diccionario

### Diccionario y restricciones

| Entidad | Atributos principales |
| --- | --- |
| Workspace | id, name |
| Membership | user_id, workspace_id, role |
| Document | id, workspace_id, title, active_version_id |
| DocumentVersion | id, document_id, sha256, status |
| Chunk | id, version_id, page, start_offset, text |
| Embedding | chunk_id, model_id, vector |
| Conversation | id, workspace_id, user_id |
| Message | id, conversation_id, role, content |
| Citation | message_id, chunk_id, quote |
| IngestJob | id, version_id, status |

UUID como PK salvo clave natural justificada; FK indexadas, timestamps UTC, restricciones NOT NULL y UNIQUE según el dominio. JSONB para payloads variables validados por schema. Usar transacciones al publicar versiones o estados. Mantener metadatos de modelo y dimensiones junto a cada vector; no mezclar espacios vectoriales.

## 07 Diseño de IA y flujos de ejecución

### Pipeline de procesamiento

Carga autorizada → Validación y hash → Extracción por página → Fragmentación → Embeddings → Publicación atómica del índice

### Diagrama de actividad simplificado

![Diagrama original, página 9](diagramas/KnowledgeHub_AI_Especificacion_p9.png)

### Diseño del sistema de IA

Usar fragmentos iniciales de 350-550 tokens con solapamiento de 60-90; conservar secciones y páginas. Recuperar top 20 por búsqueda léxica y vectorial, fusionar por RRF y seleccionar 4-8 fragmentos dentro de presupuesto. Medir variantes antes de incorporar reranker. El esquema de salida contiene answer, citation_ids y insufficient_evidence. El servidor rechaza referencias inexistentes y comprueba los extractos. La validación de una cita no demuestra que la afirmación esté respaldada: evaluar entailment de forma humana en una muestra.

### Contrato de integración

LLMProvider: chat(messages, schema, tools, options), embed(texts), capabilities(), health(). El adaptador Ollama llama a /api/chat y /api/embed; fija modelo y parámetros por ejecución, valida JSON en backend y registra errores tipados. Una capacidad ausente devuelve error explícito, no una respuesta simulada.

Versionar instrucciones en prompts/; tratar contenido recuperado como datos no confiables. Los límites y autorizaciones se aplican en código, no mediante instrucciones al LLM.

## 08 API, interfaz y estructura del repositorio

### API REST / v1

| Endpoint | Contrato general |
| --- | --- |
| POST /workspaces | Entrada validada; 201/202 o 200 para acción. |
| POST /workspaces/{id}/members | Entrada validada; 201/202 o 200 para acción. |
| POST /documents | Entrada validada; 201/202 o 200 para acción. |
| GET /documents/{id}/versions | Consulta autorizada; 200 o 404. Paginación si lista. |
| POST /versions/{id}/reindex | Entrada validada; 201/202 o 200 para acción. |
| DELETE /documents/{id} | Retiro autorizado; 204 o 202 si purga. |
| POST /search | Entrada validada; 201/202 o 200 para acción. |
| POST /conversations | Entrada validada; 201/202 o 200 para acción. |
| POST /conversations/{id}/messages | Entrada validada; 201/202 o 200 para acción. |
| GET /messages/{id}/citations | Consulta autorizada; 200 o 404. Paginación si lista. |
| GET /jobs/{id} | Consulta autorizada; 200 o 404. Paginación si lista. |
| POST /eval-runs | Entrada validada; 201/202 o 200 para acción. |

Errores con code, message, request_id y details no sensibles. HTTP 400/422 entrada inválida; 401/403 autenticación o permiso; 409 conflicto; 429 presupuesto/concurrencia; 503 modelo no disponible. SSE para tokens y eventos con secuencia; reconexión recupera estado persistido.

### Pantallas

Biblioteca y carga • Estado de procesamiento • Chat con panel de fuentes • Búsqueda documental • Administración de espacio • Panel de evaluaciones

### Estructura de repositorio

apps/web/ (Next.js); apps/api/app/ (routes, domain, application, infrastructure); apps/worker/; packages/contracts/ (schemas JSON y tipos); infra/compose.yaml; migrations/; prompts/; evals/datasets/; tests/unit/, integration/, e2e/; docs/adr/; scripts/; .env.example; README.md.

Módulos propios: documents, ingestion, retrieval, chat, citations, workspaces, evaluations. Los casos de uso dependen de interfaces de repositorio y proveedor, no de implementaciones de ORM o LLM. Generar cliente TypeScript desde OpenAPI.

## 09 Seguridad y gestión de riesgos

### Modelo de amenazas

| Riesgo | Control específico |
| --- | --- |
| Respuestas sin sustento | Abstención y evaluación humana |
| Fuga entre espacios | Filtro SQL obligatorio y pruebas de aislamiento |
| PDF escaneado | Estado explícito y OCR opcional |
| Índice obsoleto | Versionado y publicación transaccional |

### Controles transversales obligatorios

Autorización en el backend para cada objeto; comprobar ownership antes de recuperar datos. Contraseñas con Argon2id si hay cuentas; cookies HttpOnly, SameSite y protección CSRF cuando corresponda.

Inyección de prompts: separar instrucciones de datos; nunca confiar en texto de documentos, herramientas o memoria. Validar salidas y escapar HTML/Markdown no confiable.

Herramientas: allowlist, schema estricto, límites de tiempo, tamaño y pasos. No ejecutar SQL, shell o código producido libremente por el modelo. Aprobación humana para efectos externos.

Infraestructura: procesos sin privilegios, secretos por entorno o almacén local, no montar socket Docker en aplicaciones, bloquear acceso remoto por defecto.

Cadena de suministro: fijar versiones y hashes de modelos cuando sea posible; revisar licencias de modelos, imágenes y dependencias; escanear dependencias y evitar plugins desconocidos.

Datos: fixtures sintéticos; redacción de logs; política de retención; backup protegido. La ejecución local no equivale a cifrado ni protección frente a malware del host.

### Respuesta ante incidentes

Detener worker e inferencia si se detecta fuga o acción no autorizada; preservar logs no sensibles; revocar credenciales; corregir control; repetir pruebas negativas antes de reactivar.

## 10 Pruebas, evaluación y observabilidad

### Estrategia de pruebas

Unitarias: validadores, estados y reglas de negocio. Integración: PostgreSQL real, migraciones, adaptador Ollama con doble y prueba real. E2E: Playwright para los tres casos de uso. Pruebas adversariales: entradas hostiles, permisos, fallos y límites. El pipeline CI ejecuta pruebas deterministas sin GPU; la suite de calidad real se ejecuta localmente.

### Casos específicos

PDF corrupto, hash duplicado, documento retirado durante chat, documento con instrucciones maliciosas, búsqueda sin evidencia, cambio de modelo de embeddings, pérdida de worker.

### Evaluación de IA: objetivos de aceptación

| Métrica / criterio | Método |
| --- | --- |
| Recall@5 >= 0,85 en 60 preguntas con evidencia etiquetada | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| Citas existentes y autorizadas = 100% | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| Abstención correcta >= 0,90 en 20 preguntas sin evidencia | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| Fuga entre espacios = 0 en 30 pruebas negativas | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |
| Tiempo p95 de recuperación <= 1 s en 10.000 chunks (sin generación) | Dataset versionado; ejecución reproducible; conservar resultados y revisar errores. |

### Protocolo experimental

Separar ejemplos de desarrollo y conjunto de prueba congelado. Guardar entrada, resultado esperado, versión de modelo, cuantización, prompt, configuración y salida. Repetir tres veces los casos sensibles a variabilidad; comparar contra baseline determinista. No usar exclusivamente otro LLM como juez: revisar manualmente una muestra y reportar desacuerdos.

### Observabilidad

Registrar request_id, job_id, duración, token counts si el proveedor los devuelve, time-to-first-token, tokens/s, reintentos, estado y motivo de fallo. Medir VRAM con nvidia-smi y memoria de procesos. Langfuse autoalojado opcional después del MVP; JSON logs y dashboard SQL bastan inicialmente.

## 11 Plan de implementación y operación

### Roadmap por entregables

| Etapa | Trabajo y condición de salida |
| --- | --- |
| 1. Sprint | Ingesta y almacenamiento con pruebas de permisos. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |
| 2. Sprint | Búsqueda léxica y vectorial, dataset de referencia. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |
| 3. Sprint | Chat RAG, streaming y citas navegables. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |
| 4. Sprint | Evaluación, adversariales, exportación y demo. Entregar demo del flujo, tests y ADR; no avanzar con errores críticos. |

### Configuración y arranque

1. Instalar Git, Python, Node, Docker y Ollama. 2. Descargar modelo elegido (por ejemplo ollama pull qwen3:8b; confirmar licencia y disponibilidad). 3. Copiar .env.example a .env y configurar DATABASE_URL, OLLAMA_BASE_URL, MODEL_TAG, DATA_DIR, MAX_CONTEXT, MAX_CONCURRENT_LLM. 4. Ejecutar docker compose up -d db; aplicar migraciones; arrancar API, worker y frontend. 5. Cargar fixtures; ejecutar tests y benchmark. Estos comandos son un contrato de instalación previsto, no scripts ya construidos.

### Operación y recuperación

Health checks para DB, API y proveedor. Worker reclama jobs pendientes, renueva lease y persiste resultados antes de confirmar. Ante caída, recuperar lease vencido; no repetir efectos externos ambiguos. Backup pg_dump y volumen de archivos con manifiesto; restaurar a instancia separada y comprobar integridad. Rotar logs y limitar disco.

### Costo y optimización

Licencias gratuitas o de código abierto según componente y uso. No contratar APIs ni hosting GPU. Descargar modelos una vez y ejecutar secuencialmente; no mantener varios modelos grandes residentes. El costo eléctrico y la disponibilidad de una demo pública con inferencia real no están cubiertos por USD 0.

## 12 Portfolio, aceptación y referencias

### Definición de terminado (DoD)

- RF P0 implementados con trazabilidad a pruebas; P1 pendientes explícitos.

- Tres casos de uso completos y sus alternativas demostrables con fixtures.

- Migraciones reproducibles, pruebas de autorización y fallos aprobadas.

- Resultados de evaluación reales publicados con configuración y limitaciones.

- README en inglés, arquitectura, ADR, guía de arranque y video de demo.

- Sin secretos ni datos reales sensibles en repositorio; licencias revisadas.

### Presentación profesional

README: Problem, Architecture, Features, Local Setup, Evaluation, Security, Limitations. Incluir screenshots y un video de 2-4 minutos que muestre el flujo principal, evidencia, un fallo controlado y métricas. GitHub Pages puede alojar documentación estática; una demo grabada evita pagar inferencia pública.

### Decisiones pendientes antes de codificar

Confirmar modelo y licencia exactos, dimensiones de embeddings cuando corresponda, límites de archivos, rendimiento real de GPU, política de retención y disponibilidad del entorno de aislamiento. Elegir versiones concretas de dependencias al iniciar el repositorio.

### Referencias técnicas

https://github.com/pgvector/pgvector https://docs.ollama.com/api https://pypdf.readthedocs.io/ https://docs.ollama.com/api https://genai.owasp.org/llm-top-10/ https://fastapi.tiangolo.com/ https://www.postgresql.org/docs/ Referencias para implementación; objetivos y arquitectura son propuestas de diseño propias, no certificación de cumplimiento ni resultados de pruebas.

## A Contratos técnicos y persistencia

### Máquinas de estado

DocumentVersion: pending → parsing → indexing → ready → retired; failed puede volver a pending mediante retry. La versión activa solo cambia dentro de una transacción. IngestJob: queued → running → succeeded/failed/cancelled.

### Ejemplo de contrato API

```text
POST /v1/conversations/{id}/messages
{"question":"¿Quién aprueba una compra?","top_k":5}
200/stream final: {"message_id":"uuid","answer":"Según el procedimiento...","citation_ids":["c1"],"insufficient_evidence":false}
```

### Restricciones e índices específicos

DocumentVersion: UNIQUE(document_id, sha256); Chunk: UNIQUE(version_id, page, start_offset); Embedding: UNIQUE(chunk_id, model_id). Índice B-tree en workspace_id y version_id; GIN sobre tsvector; distancia coseno con pgvector. Comenzar con búsqueda exacta, incorporar HNSW solo tras medir recall/latencia.

### Interfaces de aplicación

RetrievalService.search(user, workspace, query) → lista ChunkRef; IndexService.publish(version) → activa versión; CitationValidator.verify(answer, retrieved) → resultado. El servicio de chat nunca consulta documentos fuera de la autorización.

### Decisión de implementación

No inferir política a partir de texto parecido; si los documentos tienen versiones contradictorias, seleccionar versión vigente autorizada y señalar conflicto si persiste. Configurar temperatura baja y máximo inicial de 600 tokens de respuesta.

## B Validación y secuencia de referencia

### Dataset reproducible

Cargar un manual de 10 páginas con 30 hechos y 5 preguntas ambiguas; preparar un segundo espacio con documento señuelo. Comparar búsqueda lexical, vectorial e híbrida con el mismo conjunto.

### Trazabilidad RF → pruebas

RF-02/04: subir mismo PDF dos veces, forzar error a mitad de ingesta y comprobar versión activa previa.

RF-05/06: preguntar por secreto de otro espacio y verificar ausencia de contexto, cita y respuesta.

RF-07: comprobar texto de cita contra PDF.

RF-08: retirar documento y repetir pregunta.

### Secuencia de interacción (caso principal)

Pregunta → Filtro de permisos → Recuperación léxica y vectorial → Fusión RRF → Construcción de contexto → Generación JSON → Validación de citas → Respuesta o abstención

### Protocolo de entrega

1. Crear fixture con resultados esperados. 2. Implementar contrato y prueba de integración antes de UI. 3. Instrumentar latencia y errores. 4. Ejecutar suite con modelo real. 5. Documentar diferencias entre salida esperada y observada. 6. Corregir por causa: extracción, recuperación, modelo, validación o integración. 7. Etiquetar release y publicar métricas reproducibles.

### Criterio de bloqueo

No publicar una versión que falle controles de acceso, validación de efectos sensibles, aislamiento o consistencia de datos. Si el modelo no alcanza metas de calidad, reducir el alcance y reportar el resultado, no reemplazarlo por datos simulados sin identificar.
