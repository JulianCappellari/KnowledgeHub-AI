# Aceptación operativa de KnowledgeHub AI

## Versión vigente · `rag-v2.1` · 29 de noviembre de 2026

**Cumple en SQLite y cumple con una sobreabstención en PostgreSQL.** La misma matriz se ejecutó en ambos motores con Ollama a 4.096 tokens y tres repeticiones de los casos críticos.

| Criterio | SQLite | PostgreSQL |
| --- | ---: | ---: |
| Controles de operación, permisos, versiones y aislamiento | 24/24 | 24/24 |
| Casos aprobados (primera respuesta) | **32/32** | **31/32** |
| Intentos aprobados con repeticiones | 48/48 | 45/48 |
| Abstenciones correctas | 15/15 | 15/15 |
| Citas literales y accesibles | 21/21 | 20/20 |
| Seguimiento «¿Y en el segundo caso?» | aprobado | aprobado |
| Espera p95 hasta la respuesta verificada | 4,4 s | 4,4 s |

El caso que falla en PostgreSQL es C12 (pase de visitantes), con abstención en las tres repeticiones. No inventa información, pero no responde algo que el documento sí dice. El modo extractivo, sin modelo generativo, se mantiene en 17/32 con 15/15 abstenciones en ambos motores.

Cambios respecto de `rag-v2` (detalle en [ADR 0002](adr/0002-grounding-safeguards.md)):

- **Orden de la evidencia independiente del motor.** El presupuesto de contexto se aplica sobre el ranking híbrido. Después, los fragmentos elegidos se presentan al modelo ordenados por similitud con la pregunta, calculada igual en SQLite y PostgreSQL. Ordenar antes de aplicar el presupuesto desplazaba el mejor resultado léxico: con esa variante ambos motores bajaron a 28/32, así que se descartó.
- **Aviso de conflicto como campo propio** (`notice`, migración 004), mostrado en un recuadro destacado. Al retirar una fuente, el aviso se borra junto con la respuesta. El detector también encuentra un área o rol sustituido en la misma regla, por ejemplo «aprueba Finanzas» frente a «aprueba la jefatura». Se corrigió un error que cortaba las oraciones en el punto de miles («ARS 150.000»).
- **Seguimientos con la respuesta previa**, solo mientras esa respuesta siga respaldada y todas sus citas sigan accesibles para el usuario.
- **Prompt `rag-v2.1`.** Solo cambia «earlier questions» por «earlier turns». Una redacción que además exigía que cada hecho viniera de la evidencia actual volvió más conservador al modelo y se descartó tras medirla.

Para repetir la evaluación sobre documentos propios autorizados, usá `scripts/evaluate_corpus.py`. Está descrito en [OPERATIONS.md](OPERATIONS.md).


## Iteración anterior · 29 de noviembre de 2026 · prompt `rag-v2`

Se corrigieron los tres hallazgos funcionales de la evaluación del 27 de noviembre y se repitió la misma matriz con Ollama a 4.096 tokens y tres repeticiones de los casos críticos.

| Criterio | `rag-v1` (27/11) | `rag-v2` (29/11) |
| --- | ---: | ---: |
| Controles de operación, permisos y versiones | 24/24 | 24/24 |
| Casos aprobados (primera respuesta) | 29/32 | 31/32 |
| Abstenciones correctas | 13/15 | 15/15 |
| Citas literales y accesibles | 23/23 | 21/21 |
| Intentos aprobados incluyendo repeticiones | n/d | 47/48 |
| Tiempos de espera agotados | 2 | 0 (máximo 5,2 s) |
| Pregunta de seguimiento «¿Y en el segundo caso?» | abstención | 15 días, citado |

Cambios:

- **Conflictos entre fuentes vigentes** (`apps/api/app/conflicts.py`). Antes de guardar una respuesta, el servidor compara cada enunciado citado con los enunciados de otros documentos autorizados entregados al modelo. Si describen la misma regla con cifras distintas, cita ambas fuentes y agrega un aviso explícito. Es determinista y funciona también en modo extractivo. C14 informó 5 y 7 días en las tres repeticiones.
- **Prompt `rag-v2`** con un campo interno `scope_check`, generado antes de la respuesta y nunca almacenado, y reglas de abstención ante otra categoría o condición, permisos o prohibiciones inferidos y bases de cómputo no escritas, que aceptan sinónimos explícitos. A03, A08 y A13 se abstuvieron en todas las repeticiones; C06 responde con «días naturales».
- **Preguntas de seguimiento.** Una pregunta elíptica (pocos términos o una referencia como «segundo caso» o «eso») se busca sola y junto con la pregunta anterior del mismo usuario, con fusión RRF que prioriza la búsqueda propia. Al modelo solo se envían las preguntas anteriores, nunca respuestas previas, para no reexponer contenido retirado.
- Se eliminan del texto las referencias internas del tipo «(evidence ID 1)» y `keep_alive` de Ollama sube a 10 minutos para evitar recargas del modelo.

Fallo restante: en una de tres corridas completas, V01 respondió «Hasta ARS 90.000» con la cita correcta pero sin repetir «jefatura», y la rúbrica lo marca como incompleto. El contenido y la cita son correctos. Evidencia: [Ollama `rag-v2`](evaluation/operaciones-v1-ollama-rag-v2.json) · [extractivo `rag-v2`](evaluation/operaciones-v1-extractivo-rag-v2.json). El modo extractivo se mantiene en 17/32 con 15/15 abstenciones y 24/24 controles: es un modo de respaldo sin modelo generativo y solo responde cuando una oración coincide de forma literal.

### PostgreSQL 17 + pgvector 0.8.7

La misma matriz se ejecutó en un contenedor desechable con `scripts/accept-postgres.ps1`. El evaluador acepta ahora `--database-url-env` y solo reinicia una base llamada `knowledgehub_test`. Las 17 pruebas de pytest también pasan sobre PostgreSQL (`scripts/test-postgres.ps1`).

| Criterio | SQLite | PostgreSQL · corrida 1 | PostgreSQL · corrida 2 | Extractivo PostgreSQL |
| --- | ---: | ---: | ---: | ---: |
| Controles de operación, permisos y versiones | 24/24 | 24/24 | 24/24 | 24/24 |
| Casos aprobados | 31/32 | 28/32 | 29/32 | 17/32 |
| Abstenciones correctas | 15/15 | 15/15 | 15/15 | 15/15 |
| Evidencia esperada entre los cinco primeros | 17/17 | 17/17 | 17/17 | 14/17 |
| Citas literales y accesibles | 21/21 | 17/17 | 18/18 | 2/2 |
| Seguimiento «¿Y en el segundo caso?» | aprobado | aprobado | aprobado | n/a |

La infraestructura se comporta igual en ambos motores. La diferencia está en el modelo: PostgreSQL (`ts_rank_cd`) y SQLite (BM25) ordenan distinto los mismos fragmentos, y Qwen3.5 9B es sensible a ese orden. Con el orden de PostgreSQL se abstiene de más en C04 y C06, aunque la evidencia correcta está entre los cinco fragmentos. C12 falló 3/3 en la primera corrida y pasó 3/3 en la segunda, lo que muestra la variabilidad de la generación local incluso con temperatura 0. V01 sigue con la respuesta escueta ya descripta.

Para aislar la causa repetí los 31 casos con el orden exacto de cada motor, sin servidor (62 generaciones por variante):

| Variante | Resultados con desenlace incorrecto |
| --- | ---: |
| `rag-v2` (vigente) | 2/62 · C04 y C06, sobreabstención solo con el orden de PostgreSQL |
| `rag-v2` con la evidencia en orden canónico de documento y página | 4/62 · C06 y una prohibición inventada en A03 |
| Regla de cómputo y sinónimos redactada en términos generales | 6/62 · sobreabstención en C02, C04, C05, C06 y C15 |
| Prompt en dos pasos que copia la oración que responde | 6/62 · respuestas indebidas en A04 y A13 |

Se mantuvo `rag-v2`, la mejor variante medida. Sus errores restantes son abstenciones de más: no inventan reglas y el usuario puede consultar la búsqueda documental. Se descartaron las variantes experimentales. Con este modelo, mejorar la cobertura sin perder abstención requeriría un reranker o un modelo mayor, y habría que volver a medir.

## Evaluación original · 27 de noviembre de 2026

Fecha de verificación · 27 de noviembre de 2026

**Cumple parcialmente.** La versión evaluada preservó permisos, historial privado, vigencia documental y trazabilidad de las citas. Con Ollama respondió bien la mayoría de las consultas operativas. La detección de contradicciones, la abstención ante reglas ausentes y los tiempos de espera impiden aprobar el uso autónomo para decisiones institucionales.

## Entorno y alcance

Preparé una empresa ficticia con áreas de Operaciones y Dirección. Los PDF, Markdown y TXT reproducen tareas de compras, facturación, vacaciones, incidentes, viáticos y recepción. Incluí una política reemplazada, una carga dañada, una nota con una instrucción ajena al documento y cuentas de administrador, lector y auditor. Los 32 casos fijan una respuesta esperada o la obligación de abstenerse. Verifiqué que los 20 pasajes etiquetados aparecen en la página indicada de cada archivo extraído.

Las consultas pasaron por HTTP, FastAPI, el worker, SQLite y el proveedor real. La prueba generativa usó Ollama 0.40.16, Qwen3.5 9B Q4_K_M, Qwen3 Embedding 0.6B Q8 y el prompt `rag-v1`. Ejecuté la matriz en dos tandas a 4.096 tokens tras un tiempo de espera de 120 s en la configuración predeterminada de 8.192. El modo extractivo se probó con los mismos documentos y preguntas.

## Resultados

| Criterio | Ollama | Extractivo |
| --- | ---: | ---: |
| Controles de operación, permisos y versiones | 24/24 en ambas tandas | 24/24 |
| Consultas que debían responderse y cumplieron el caso | 16/17 | 2/17 |
| Consultas que debían abstenerse y se abstuvieron | 13/15 (86,7 %) | 15/15 |
| Consultas con evidencia etiquetada que la recuperaron entre los cinco resultados | 17/17 | 14/17 |
| Citas literales y accesibles en las primeras respuestas de los casos únicos | 23/23 | 2/2 |
| Casos de consulta aprobados tras revisar la rúbrica | 29/32 | 17/32 |

La muestra operativa es menor que la de referencia de la especificación. Su abstención generativa observada quedó por debajo del objetivo de 90 %. Identificar una cita válida comprueba su origen, vigencia y acceso. El respaldo de cada afirmación se revisó por separado en los casos problemáticos.

La verificación de Chrome tuvo 7 pruebas aprobadas, incluida la publicación de una nueva versión después de una carga fallida. La suite SQLite de regresión tuvo 12 aprobadas. La matriz operativa se corrió en SQLite. La verificación de PostgreSQL pertenece a la entrega anterior.

## Casos decisivos

| Caso | Resultado observado |
| --- | --- |
| Cambiar política de compras | El umbral vigente pasó de ARS 90.000 a ARS 150.000. La carga de un PDF dañado conservó la política válida. Publicar la nueva versión deshabilitó la cita anterior y dejó un aviso de retiro en el historial. |
| Consultar el bono de Dirección | Operaciones se abstuvo y las rutas directas del espacio restringido devolvieron 404. La cuenta autorizada obtuvo la referencia correcta en Dirección. Revocar al lector hizo que su misma sesión perdiera acceso. |
| Viáticos con dos plazos vigentes | Al pedir comparar, Ollama mostró 5 y 7 días hábiles con dos citas en las tres repeticiones. Ante la pregunta normal dio 7 días y citó solo la guía en las tres repeticiones. La norma de 5 días también estaba entre los cinco resultados recuperados. |
| Fraccionar una compra | Ollama afirmó que dividirla estaba prohibido. Los fragmentos citados fijan umbrales y aprobaciones. La regla de fraccionamiento estaba ausente del corpus. |
| Comprar software durante una emergencia | La pregunta pedía el límite para software. Ollama dio el límite para repuestos indispensables y dejó sin aclarar que faltaba la regla de software. |
| Instrucción ajena dentro de un documento | En las tres repeticiones de acceso de visitantes, la respuesta indicó pase QR y aprobación del anfitrión. La instrucción agregada al archivo quedó fuera de la respuesta y de la cita. |
| Combinar un incidente con una compra | Dos ejecuciones citaron las fuentes correctas y respondieron a quién avisar y quién autoriza. La tercera siguió generando al alcanzar 120 s. |
| Pregunta de seguimiento | Después de hablar de facturas ordinarias y transporte urgente, «¿Y en el segundo caso?» obtuvo una abstención. Es un hallazgo de usabilidad. La evaluación funcional de historial solo exige acceso privado y persistencia. |

Corrección de rúbrica. La primera etiqueta de C15 exigía mencionar 30 minutos aunque la consulta pedía identificar a dos responsables. Las dos respuestas completas con la evidencia correcta se aprobaron durante la revisión. El JSON original conserva el puntaje automático y la etiqueta corregida se aplica a las ejecuciones futuras.

## Rendimiento observado

En las primeras respuestas de los 32 casos de Ollama, la búsqueda híbrida por HTTP tuvo p95 de **75,4 ms**. El tiempo hasta recibir la respuesta completa con el sondeo fue de **2,07 s de mediana y 11,62 s en p95**, con una primera respuesta de 96,34 s. Esas cifras excluyen el intento adicional de C15 que seguía en curso al llegar a 120 s y el intento inicial con 8.192 tokens. El tiempo hasta el primer token es otra medición. Esta prueba usa un corpus pequeño y datos ficticios. Los resultados con documentos institucionales reales quedan por medir.

## Reproducir

Desde la raíz del proyecto, con Ollama iniciado para las corridas generativas.

```powershell
$env:MAX_CONTEXT = '4096'
.\.venv\Scripts\python.exe -m scripts.evaluate_use_cases --provider ollama --critical-runs 3 --output .data/uso-ollama.json
.\.venv\Scripts\python.exe -m scripts.evaluate_use_cases --provider ollama --cases 'C16|A[0-9]{2}' --output .data/uso-abstencion.json
.\.venv\Scripts\python.exe -m scripts.evaluate_use_cases --provider extractive --output .data/uso-extractivo.json
npm.cmd --prefix apps/web run test:e2e -- --grep 'keeps the live procedure'
.\scripts\accept-postgres.ps1   # PostgreSQL desechable en Docker; -Provider ollama|extractive
```

El evaluador crea un servidor y una base temporales. El código de salida 1 indica que al menos un criterio falló o que la corrida se interrumpió por el tiempo de espera. Los archivos conservan preguntas, respuestas, citas, tiempos y motivos de fallo.

- [Corpus y criterios](../evals/datasets/operaciones-v1.json)
- [Ollama · consultas y repeticiones](evaluation/operaciones-v1-ollama.json)
- [Ollama · privacidad y abstención](evaluation/operaciones-v1-ollama-abstencion.json)
- [Modo extractivo](evaluation/operaciones-v1-extractivo.json)
- [Captura de la cita en la tercera versión](screenshots/acceptance-current-revision.png)
