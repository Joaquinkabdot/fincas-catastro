"""Guardar y reproducir las respuestas del Catastro.

La Parte A guarda cada respuesta tal cual llegó (bytes, con su fecha y su SHA-256) en
``datos/catastro/``. Con ``--sin-red`` el mismo código lee esas respuestas en lugar de
llamar al servicio, así el cálculo se puede repetir y comprobar sin depender del Catastro.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx

MANIFIESTO = "manifiesto.json"


def clave(peticion: httpx.Request) -> str:
    """Nombre de fichero estable para una petición (por bbox o por referencia catastral)."""
    parametros = {k.lower(): v for k, v in peticion.url.params.items()}
    if "bbox" in parametros:
        return "bbox_" + re.sub(r"[^0-9.-]+", "_", parametros["bbox"])
    if "refcat" in parametros:
        return "refcat_" + re.sub(r"[^0-9A-Za-z]+", "_", parametros["refcat"])
    raise ValueError(f"Petición sin bbox ni refcat: {peticion.url}")


class TransporteGrabador(httpx.BaseTransport):
    """Hace la petición real y guarda la respuesta en ``directorio``."""

    def __init__(self, directorio: Path):
        self.directorio = Path(directorio)
        self.directorio.mkdir(parents=True, exist_ok=True)
        self._real = httpx.HTTPTransport()
        self._manifiesto: dict[str, dict] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        respuesta = self._real.handle_request(request)
        cuerpo = respuesta.read()
        nombre = clave(request) + ".xml"
        (self.directorio / nombre).write_bytes(cuerpo)
        self._manifiesto[nombre] = {
            "url": str(request.url),
            "consultado_en": datetime.now(UTC).isoformat(timespec="seconds"),
            "http": respuesta.status_code,
            "bytes": len(cuerpo),
            "sha256": hashlib.sha256(cuerpo).hexdigest(),
        }
        # ``read()`` ya ha deshecho la compresión: no se copian Content-Encoding ni Content-Length.
        cabeceras = {"Content-Type": respuesta.headers.get("Content-Type", "text/xml")}
        return httpx.Response(
            respuesta.status_code, headers=cabeceras, content=cuerpo, request=request
        )

    def guardar_manifiesto(self) -> None:
        ruta = self.directorio / MANIFIESTO
        ruta.write_text(
            json.dumps(dict(sorted(self._manifiesto.items())), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    def close(self) -> None:
        self._real.close()


class TransporteGrabado(httpx.BaseTransport):
    """Responde con las respuestas guardadas; falla si falta alguna."""

    def __init__(self, directorio: Path):
        self.directorio = Path(directorio)
        manifiesto = self.directorio / MANIFIESTO
        self._manifiesto = (
            json.loads(manifiesto.read_text(encoding="utf-8")) if manifiesto.exists() else {}
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        nombre = clave(request) + ".xml"
        ruta = self.directorio / nombre
        if not ruta.exists():
            raise FileNotFoundError(
                f"No hay respuesta guardada para {request.url} (se esperaba {ruta}). "
                "Ejecuta la Parte A con red para grabarla."
            )
        cuerpo = ruta.read_bytes()
        esperado = self._manifiesto.get(nombre, {}).get("sha256")
        if esperado and hashlib.sha256(cuerpo).hexdigest() != esperado:
            raise ValueError(f"{ruta} no coincide con el SHA-256 del manifiesto")
        codigo = self._manifiesto.get(nombre, {}).get("http", 200)
        return httpx.Response(codigo, content=cuerpo, request=request)
