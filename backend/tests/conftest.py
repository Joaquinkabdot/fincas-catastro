"""Fixtures de pytest. Ningún test llama al Catastro real.

Las respuestas salen de ``fixtures/`` (respuestas reales guardadas) o se construyen en el
propio test, y se sirven desde un Catastro falso en local (``utiles.CatastroFalso``).
"""

from __future__ import annotations

import os
import socket
from collections.abc import Iterator

import pytest

from .utiles import CatastroFalso


@pytest.fixture
def catastro_falso() -> Iterator[CatastroFalso]:
    falso = CatastroFalso()
    yield falso
    falso.cerrar()


@pytest.fixture
def puerto_cerrado() -> int:
    """Un puerto local en el que no escucha nadie (conexión rechazada)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def url_bd(tmp_path) -> Iterator[str]:
    """SQLite temporal, o la base de datos de ``TEST_DATABASE_URL`` (PostgreSQL en CI)."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        yield f"sqlite:///{tmp_path / 'fincas.db'}"
        return
    from fincas.api.bd import Base, crear_motor

    motor = crear_motor(url)
    Base.metadata.drop_all(motor)
    yield url
    Base.metadata.drop_all(motor)
    motor.dispose()


@pytest.fixture
def api(url_bd, catastro_falso, monkeypatch):
    """Cliente de la API con el Catastro falso y un tiempo de espera corto."""
    from fastapi.testclient import TestClient

    from fincas.api.app import crear_app

    monkeypatch.setenv("CATASTRO_WFS_URL", catastro_falso.url)
    monkeypatch.setenv("CATASTRO_TIMEOUT_S", "1")
    with TestClient(crear_app(database_url=url_bd, dir_web="")) as cliente:
        cliente.catastro = catastro_falso
        yield cliente
