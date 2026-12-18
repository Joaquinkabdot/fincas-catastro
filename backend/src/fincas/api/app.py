"""API HTTP (FastAPI).

Contrato de la prueba:

* ``POST /fincas`` → 201 con la finca; 4xx con ``{"detail": "mensaje"}`` si la entrada no vale.
* ``GET /fincas`` → 200 con ``[{"id", "nombre", "superficie_ha"}]`` (más algún campo extra).
* ``GET /fincas/{id}`` → 200 con la finca o 404.

Los endpoints son funciones normales (``def``): FastAPI las ejecuta en un hilo aparte, así
que una consulta lenta al Catastro no bloquea al resto de peticiones.

Sin ``from __future__ import annotations`` a propósito: FastAPI lee las anotaciones de los
endpoints, y ``Depends(sesion_bd)`` apunta a una función local de ``crear_app``.
"""

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..config import leer_ajustes
from ..errores import EntradaNoValida
from .bd import FincaBD, crear_motor, crear_tablas, fabrica_sesiones
from .esquemas import Error, FincaEntrada, FincaResumen, FincaSalida
from .servicio import (
    a_salida,
    analizar,
    analizar_en_segundo_plano,
    listar,
    marcar_interrumpidas,
    marcar_pendiente,
    registrar_finca,
)

log = logging.getLogger(__name__)

DESCRIPCION = """
Alta de fincas forestales: valida la geometría y su sistema de coordenadas, calcula la
superficie en el huso UTM del terreno y la cruza con las parcelas del Catastro.

Si el Catastro falla, la finca se guarda igualmente con la capa `catastro` en estado
`fallida` y el motivo. La dirección del Catastro se configura con `CATASTRO_WFS_URL`.
"""

_TEXTOS_HTTP = {
    404: "No existe ese recurso.",
    405: "Método no permitido en esta dirección.",
}
#: Mensajes en inglés de FastAPI/Starlette que pueden llegar al usuario.
_TRADUCCIONES = {
    "Not Found": "No existe ese recurso.",
    "Method Not Allowed": "Método no permitido en esta dirección.",
    # JSON en una codificación que no es UTF-8, o anidado tan hondo que no se puede leer.
    "There was an error parsing the body": (
        "No se ha podido leer el cuerpo de la petición: tiene que ser JSON en UTF-8."
    ),
}
MENSAJE_ERROR_INTERNO = (
    "Ha ocurrido un error interno al procesar la petición. Si se repite, avisa a quien "
    "mantiene la aplicación."
)

RESPUESTAS_ERROR = {422: {"model": Error, "description": "Entrada no válida"}}

#: El id es un INTEGER: PostgreSQL rechaza compararlo con un número mayor.
ID_MAXIMO = 2**31 - 1

#: Análisis en segundo plano que se hacen a la vez; el resto espera su turno. Van en sus propios
#: hilos: como tareas de FastAPI compartían los 40 hilos de las peticiones y, con el Catastro
#: colgado, 45 altas asíncronas a la vez los ocupaban todos (alguna alta tardaba 26 s).
ANALISIS_SIMULTANEOS = 4

DESCRIPCION_ASINCRONO = (
    "Si es true, responde enseguida con la capa catastro «pendiente» y consulta el Catastro "
    "en segundo plano; GET /fincas/{id} muestra el resultado cuando termina."
)


def crear_app(database_url: str | None = None, dir_web: str | Path | None = None) -> FastAPI:
    ajustes = leer_ajustes()
    motor = crear_motor(database_url or ajustes.database_url)
    fabrica = fabrica_sesiones(motor)
    dir_web = dir_web or os.environ.get("FINCAS_WEB_DIR") or None
    analisis = ThreadPoolExecutor(ANALISIS_SIMULTANEOS, thread_name_prefix="analisis")

    @asynccontextmanager
    async def ciclo_de_vida(_app: FastAPI):
        crear_tablas(motor)
        interrumpidas = marcar_interrumpidas(fabrica)
        if interrumpidas:
            log.warning("%s fincas se quedaron con el análisis a medias", interrumpidas)
        yield
        # Los análisis que esperan turno se cancelan (al arrancar de nuevo quedan como
        # interrumpidos); los que están en marcha acaban, cada consulta con su límite de tiempo.
        await asyncio.to_thread(analisis.shutdown, wait=True, cancel_futures=True)
        motor.dispose()

    app = FastAPI(
        title="Fincas y Catastro",
        version=__version__,
        description=DESCRIPCION,
        lifespan=ciclo_de_vida,
    )
    app.state.fabrica = fabrica

    origenes = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    if origenes:
        app.add_middleware(
            CORSMiddleware, allow_origins=origenes, allow_methods=["*"], allow_headers=["*"]
        )

    def sesion_bd():
        with fabrica() as sesion:
            yield sesion

    # -- Errores: siempre {"detail": "mensaje en lenguaje llano"} ------------------------

    @app.exception_handler(RequestValidationError)
    async def _validacion(request: Request, error: RequestValidationError) -> JSONResponse:
        detalle = mensaje_validacion(error.errors(), request.headers.get("content-type"))
        return JSONResponse(status_code=422, content={"detail": detalle})

    @app.exception_handler(EntradaNoValida)
    async def _entrada(_request: Request, error: EntradaNoValida) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(StarletteHTTPException)
    async def _http(_request: Request, error: StarletteHTTPException) -> JSONResponse:
        detalle = error.detail
        if not isinstance(detalle, str):
            detalle = _TEXTOS_HTTP.get(error.status_code, str(detalle))
        detalle = _TRADUCCIONES.get(detalle, detalle)
        return JSONResponse(
            status_code=error.status_code, content={"detail": detalle}, headers=error.headers
        )

    @app.exception_handler(Exception)
    async def _inesperado(_request: Request, _error: Exception) -> JSONResponse:
        # Sin esto, un fallo no previsto sale como texto plano «Internal Server Error», sin
        # «detail». La traza la sigue registrando el servidor.
        return JSONResponse(status_code=500, content={"detail": MENSAJE_ERROR_INTERNO})

    @app.exception_handler(OperationalError)
    async def _bd(_request: Request, error: OperationalError) -> JSONResponse:
        log.error("Base de datos no disponible: %s", error)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "No se puede acceder a la base de datos. Inténtalo de nuevo en un momento."
            },
        )

    # -- Rutas ---------------------------------------------------------------------------

    @app.get("/salud", include_in_schema=False)
    def salud() -> dict:
        return {"estado": "ok", "version": __version__}

    @app.post(
        "/fincas",
        status_code=201,
        response_model=FincaSalida,
        responses=RESPUESTAS_ERROR,
        summary="Dar de alta una finca",
    )
    def crear_finca(
        entrada: FincaEntrada,
        response: Response,
        sesion: Annotated[Session, Depends(sesion_bd)],
        asincrono: Annotated[bool, Query(description=DESCRIPCION_ASINCRONO)] = False,
    ) -> FincaSalida:
        for campo in ("nombre", "geometria", "crs"):
            valor = getattr(entrada, campo)
            if isinstance(valor, str) and "\x00" in valor:
                # PostgreSQL no guarda el carácter NUL en un texto, y GEOS y PROJ dejarían de
                # leer ahí («EPSG:25830\0basura» pasaría por «EPSG:25830»).
                raise EntradaNoValida(f"El campo «{campo}» tiene un carácter no válido (NUL).")
        nombre = entrada.nombre.strip()
        if not nombre:
            raise EntradaNoValida("Ponle un nombre a la finca.")
        crs = None if entrada.crs is None else str(entrada.crs)
        registro = registrar_finca(
            sesion, nombre, entrada.geometria, crs, consultar_ahora=not asincrono
        )
        if asincrono:
            analisis.submit(analizar_en_segundo_plano, fabrica, registro.id)
        response.headers["Location"] = f"/fincas/{registro.id}"
        return a_salida(registro)

    @app.get("/fincas", response_model=list[FincaResumen], summary="Listar las fincas")
    def listar_fincas(sesion: Annotated[Session, Depends(sesion_bd)]) -> list[FincaResumen]:
        return listar(sesion)

    @app.get(
        "/fincas/{finca_id}",
        response_model=FincaSalida,
        responses={404: {"model": Error, "description": "No existe"}},
        summary="Detalle de una finca",
    )
    def obtener_finca(finca_id: str, sesion: Annotated[Session, Depends(sesion_bd)]) -> FincaSalida:
        return a_salida(_buscar(sesion, finca_id))

    @app.post(
        "/fincas/{finca_id}/analisis",
        response_model=FincaSalida,
        responses={404: {"model": Error, "description": "No existe"}},
        summary="Volver a consultar el Catastro (p. ej. si falló)",
    )
    def reanalizar(
        finca_id: str,
        sesion: Annotated[Session, Depends(sesion_bd)],
        asincrono: Annotated[bool, Query(description=DESCRIPCION_ASINCRONO)] = False,
    ) -> FincaSalida:
        registro = _buscar(sesion, finca_id)
        if asincrono:
            marcar_pendiente(sesion, registro)
            analisis.submit(analizar_en_segundo_plano, fabrica, registro.id)
            return a_salida(registro)
        return a_salida(analizar(sesion, registro))

    if dir_web and Path(dir_web).is_dir():
        # La interfaz React compilada, servida desde la misma dirección que la API.
        app.mount("/", StaticFiles(directory=dir_web, html=True), name="web")
    else:

        @app.get("/", include_in_schema=False)
        def inicio() -> dict:
            return {"mensaje": "API de fincas. Documentación interactiva en /docs"}

    return app


def _buscar(sesion: Session, finca_id: str) -> FincaBD:
    """Busca por id; cualquier id que no exista (también «abc», «²» o uno enorme) es un 404.

    Solo se consulta la base de datos con cifras ASCII (``"²".isdigit()`` es cierto, pero
    ``int("²")`` falla) y dentro del rango del INTEGER de PostgreSQL, que si no rechaza la
    consulta.
    """
    registro = None
    if finca_id.isascii() and finca_id.isdigit() and len(finca_id) <= 10:
        numero = int(finca_id)
        if numero <= ID_MAXIMO:
            registro = sesion.get(FincaBD, numero)
    if registro is None:
        raise StarletteHTTPException(404, f"No existe ninguna finca con id «{finca_id}».")
    return registro


def mensaje_validacion(errores: list[dict], tipo_contenido: str | None = None) -> str:
    """Convierte los errores de validación de FastAPI en una frase entendible."""
    # FastAPI solo lee el cuerpo como JSON si la cabecera lo dice (``curl -d`` manda
    # «application/x-www-form-urlencoded»): entonces el problema es la cabecera, no el JSON.
    cuerpo_sin_leer = any(
        tuple(e.get("loc", ()))[:1] == ("body",) and e.get("type") != "missing" for e in errores
    )
    if tipo_contenido and "json" not in tipo_contenido.lower() and cuerpo_sin_leer:
        tipo = tipo_contenido.split(";")[0].strip()
        return (
            "El cuerpo tiene que ir en JSON con la cabecera «Content-Type: application/json» "
            f"(ha llegado como «{tipo}»)."
        )
    mensajes: list[str] = []
    for error in errores:
        campos = [
            str(parte) for parte in error.get("loc", ()) if parte not in ("body", "query", "path")
        ]
        # Los campos son planos: basta el primero. En un campo con varios tipos (``crs``: texto
        # o número) pydantic añade detrás el tipo que ha probado («crs.str», «crs.int»).
        campo = campos[0] if campos else ""
        tipo = error.get("type", "")
        if tipo == "json_invalid":
            mensajes.append("El cuerpo de la petición no es un JSON válido.")
        elif tipo == "missing" and campo:
            mensajes.append(f"Falta el campo «{campo}».")
        elif tipo == "missing":
            mensajes.append(
                "Falta el cuerpo de la petición: un JSON con «nombre», «geometria» y «crs»."
            )
        elif tipo in ("model_attributes_type", "dict_type", "model_type"):
            mensajes.append(
                "El cuerpo tiene que ser un objeto JSON con «nombre», «geometria» y «crs»."
            )
        elif campo == "crs":
            mensajes.append(
                "El campo «crs» tiene que ser un texto como «EPSG:25830» o el número del código "
                "EPSG."
            )
        elif tipo == "string_too_long":
            maximo = (error.get("ctx") or {}).get("max_length")
            mensajes.append(f"El campo «{campo}» es demasiado largo (máximo {maximo} caracteres).")
        elif tipo.startswith("string") or tipo.endswith("_type"):
            mensajes.append(f"El campo «{campo}» tiene que ser texto.")
        elif tipo.startswith("bool"):
            mensajes.append(f"El parámetro «{campo}» tiene que ser true o false.")
        else:
            mensajes.append(f"El campo «{campo or 'cuerpo'}» no es válido.")
    return " ".join(dict.fromkeys(mensajes)) or "La petición no es válida."
