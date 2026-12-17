"""API de fincas. ``uvicorn fincas.api:app`` la arranca con la configuración del entorno."""

import logging

from .app import crear_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = crear_app()

__all__ = ["app", "crear_app"]
