# 0001 · Arquitectura local

Next.js, FastAPI, PostgreSQL con pgvector y Ollama corresponden al perfil de referencia. Frente a un único servidor Python con HTML y a una arquitectura de microservicios, el stack conserva una UI tipada y una cola durable sin Redis. Para arranque nativo se ofrece SQLite con FTS5 y coseno exacto, compartiendo contratos y reglas. Este perfil está orientado a un equipo pequeño.

API y worker comparten persistencia. Originales, páginas y vectores se guardan en la base para simplificar backup y borrado. El índice se publica tras insertar todos los derivados. La membresía y la versión activa se comprueban al recuperar y al entregar evidencia. Los trabajos tienen leases, un propietario y un número de intentos.

Ollama se ejecuta en el host. El modo extractivo aplica vectores de rasgos léxicos y devuelve oraciones de la fuente para uso inmediato y evaluación reproducible. No se mezclan modelos ni dimensiones. El generador recibe evidencia en JSON sin herramientas. SSE publica fases y la respuesta validada.
