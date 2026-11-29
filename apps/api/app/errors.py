class Problem(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


class ProcessingError(Exception):
    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


MISSING = "No se encontró el recurso solicitado."
ABSTENTION = "No encontré evidencia suficiente en los documentos vigentes de este espacio."
WITHDRAWN = "Esta respuesta ya no está disponible porque cambió la vigencia de sus fuentes."


def missing() -> Problem:
    return Problem(404, "not_found", MISSING)
