"""Datos y utilidades compartidas por los tests (las fixtures de pytest están en conftest.py)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

FIXTURES = Path(__file__).parent / "fixtures"
RAIZ_REPO = Path(__file__).resolve().parents[2]

PINAREJOS_WKT = (
    "POLYGON ((577778.48 4455865.50, 578228.48 4455865.50, 578228.48 4456065.50, "
    "578008.48 4456065.50, 578008.48 4456265.50, 577778.48 4456265.50, 577778.48 4455865.50))"
)
DUDOSA_WKT = (
    "POLYGON ((578000 4456000, 578300 4456300, 578300 4456000, 578000 4456300, 578000 4456000))"
)

#: Las 14 parcelas que ocupa Los Pinarejos (comprobadas a mano contra el Catastro).
REFCATS_PINAREJOS = {
    "16255A50900025",
    "16255A50900026",
    "16255A50900027",
    "16255A50900041",
    "16255A50900042",
    "16255A50900043",
    "16255A50900048",
    "16255A50900049",
    "16255A50900050",
    "16255A50900051",
    "16255A50909011",
    "16255A50909015",
    "16255A51000079",
    "16255A51000080",
}


def fixture(nombre: str) -> bytes:
    return (FIXTURES / nombre).read_bytes()


@dataclass
class RespuestaFalsa:
    cuerpo: bytes
    estado_http: int = 200
    retraso_s: float = 0.0
    tipo: str = "text/xml; charset=utf-8"


class CatastroFalso:
    """Servidor HTTP local que imita al WFS del Catastro, para apuntar CATASTRO_WFS_URL a él."""

    def __init__(self) -> None:
        self.respuesta = RespuestaFalsa(fixture("pinarejos_bbox.xml"))
        self.por_refcat: dict[str, RespuestaFalsa] = {}
        self.peticiones: list[dict[str, str]] = []
        falso = self

        class Manejador(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parametros = dict(parse_qsl(urlparse(self.path).query))
                falso.peticiones.append(parametros)
                respuesta = falso.por_refcat.get(parametros.get("refcat", ""), falso.respuesta)
                time.sleep(respuesta.retraso_s)
                try:
                    self.send_response(respuesta.estado_http)
                    self.send_header("Content-Type", respuesta.tipo)
                    self.send_header("Content-Length", str(len(respuesta.cuerpo)))
                    self.end_headers()
                    self.wfile.write(respuesta.cuerpo)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass  # el cliente ya se cansó de esperar (test de tiempo agotado)

            def log_message(self, *_args) -> None:
                pass

        self._servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self._servidor.daemon_threads = True
        self._hilo = threading.Thread(target=self._servidor.serve_forever, daemon=True)
        self._hilo.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._servidor.server_address[1]}/INSPIRE/wfsCP.aspx"

    def responder(
        self, cuerpo: bytes, estado_http: int = 200, retraso_s: float = 0.0, tipo: str = "text/xml"
    ) -> None:
        self.respuesta = RespuestaFalsa(cuerpo, estado_http, retraso_s, tipo)

    def cerrar(self) -> None:
        self._servidor.shutdown()
        self._servidor.server_close()
