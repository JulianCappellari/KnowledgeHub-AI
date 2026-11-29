import json

from .config import ROOT
from .documents import DEMO_DOCUMENTS, queue_upload

DATASET = ROOT / "evals/datasets/manual-v1.json"


def load_dataset() -> dict:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def synthetic_pdf(pages: list[list[str]]) -> bytes:
    """Build an ordinary text PDF with WinAnsi fonts using synthetic content."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    page_refs = []
    for lines in pages:
        page_id = len(objects) + 1
        page_refs.append(f"{page_id} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>".encode()
        )
        stream = bytearray(b"BT /F1 11 Tf 48 736 Td 19 TL\n")
        for line in lines:
            data = line.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            stream.extend(b"(" + data + b") Tj T*\n")
        stream.extend(b"ET\n")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream")
    objects[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(page_refs)}] >>".encode()
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, value in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + value + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for pointer in offsets[1:]:
        output.extend(f"{pointer:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


def manual_pdf() -> bytes:
    data = load_dataset()
    return synthetic_pdf([
        ["KnowledgeHub AI - Manual de compras (documento de ejemplo)", "", page["title"], ""]
        + [line for fact in page["facts"] for line in (fact["text"], "")]
        for page in data["pages"]
    ])


def load_demo(cx, settings, user: str, workspace: str) -> list[dict]:
    files = (
        manual_pdf(),
        """# Guía de vacaciones

Las solicitudes de vacaciones se presentan en el Portal de Personas con al menos diez días hábiles de anticipación.

La persona responsable del equipo aprueba la solicitud de vacaciones antes de que quede confirmada.

Al finalizar el año, Personas publica el saldo de días disponibles en el portal.
""".encode(),
        """Accesos y seguridad

Para obtener acceso a la red de invitados, pedí un código temporal de Wi-Fi en la recepción.

Las cuentas institucionales se protegen con autenticación multifactor. El equipo de Tecnología gestiona el restablecimiento de acceso.

Los dispositivos nuevos se registran en la mesa de ayuda antes de conectarse a la red interna.
""".encode(),
    )
    return [
        queue_upload(cx, settings, user, workspace, filename, data, title, category)
        for (title, category, filename), data in zip(DEMO_DOCUMENTS, files, strict=True)
    ]
