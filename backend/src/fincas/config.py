"""Configuración por variables de entorno.

Se lee en cada uso (no al importar), así que basta con cambiar la variable y reiniciar
la API; los tests la cambian con ``monkeypatch``.
"""

from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass

log = logging.getLogger(__name__)

URL_CATASTRO_POR_DEFECTO = "http://ovc.catastro.meh.es/INSPIRE/wfsCP.aspx"
BD_POR_DEFECTO = "sqlite:///./fincas.db"


@dataclass(frozen=True)
class Ajustes:
    #: Dirección del WFS de parcelas (``CATASTRO_WFS_URL``). Se usa para simular fallos.
    catastro_wfs_url: str
    #: Tiempo máximo de espera de cada petición al Catastro, en segundos.
    catastro_timeout_s: float
    #: Lado de las teselas en que se divide una finca grande para consultar el Catastro.
    catastro_tesela_m: float
    #: Máximo de teselas por finca (protege al servicio público y a la API).
    catastro_max_teselas: int
    #: Peticiones simultáneas al Catastro para una misma finca.
    catastro_concurrencia: int
    #: Cadena de conexión SQLAlchemy. Por defecto, SQLite en un fichero local.
    database_url: str


def leer_ajustes() -> Ajustes:
    return Ajustes(
        catastro_wfs_url=os.environ.get("CATASTRO_WFS_URL", "").strip() or URL_CATASTRO_POR_DEFECTO,
        catastro_timeout_s=_numero("CATASTRO_TIMEOUT_S", 20.0, minimo=0.1),
        catastro_tesela_m=_numero("CATASTRO_TESELA_M", 500.0, minimo=50.0),
        catastro_max_teselas=int(_numero("CATASTRO_MAX_TESELAS", 400, minimo=1)),
        catastro_concurrencia=int(_numero("CATASTRO_CONCURRENCIA", 4, minimo=1)),
        database_url=os.environ.get("DATABASE_URL", "").strip() or BD_POR_DEFECTO,
    )


def _numero(nombre: str, por_defecto: float, minimo: float) -> float:
    texto = os.environ.get(nombre, "").strip()
    if not texto:
        return por_defecto
    try:
        valor = float(texto)
    except ValueError:
        valor = math.nan
    if not math.isfinite(valor):  # «abc», pero también «nan» o «inf», que float() acepta
        log.warning("%s=%r no es un número válido; se usa %s", nombre, texto, por_defecto)
        return por_defecto
    return max(valor, minimo)
