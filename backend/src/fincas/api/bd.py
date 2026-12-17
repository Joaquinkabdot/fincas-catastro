"""Persistencia con SQLAlchemy: PostgreSQL (JSONB) en producción, SQLite para desarrollo y tests.

Una tabla ``fincas``. Las parcelas y las capas de análisis se guardan como JSON (JSONB en
PostgreSQL) dentro de la propia finca: el cálculo se hace en Python y la base de datos
solo guarda el resultado. Con PostGIS se podrían guardar como geometrías con índice
espacial (ver «Con más tiempo» en el README).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Dialect, Engine, Float, Integer, String, Text, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.types import TypeDecorator

JSONVariante = JSON().with_variant(JSONB(), "postgresql")


def _ahora() -> datetime:
    return datetime.now(UTC)


class FechaUTC(TypeDecorator[datetime]):
    """Fecha con zona horaria, guardada siempre en UTC.

    PostgreSQL guarda la zona; SQLite no, y devuelve fechas «sin zona» que la API
    serializaría sin ``Z`` y el navegador tomaría por hora local. Al leer se marcan como UTC.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, valor: datetime | None, dialect: Dialect) -> datetime | None:
        return valor.astimezone(UTC) if valor is not None and valor.tzinfo else valor

    def process_result_value(self, valor: datetime | None, dialect: Dialect) -> datetime | None:
        return valor.replace(tzinfo=UTC) if valor is not None and valor.tzinfo is None else valor


class Base(DeclarativeBase):
    pass


class FincaBD(Base):
    __tablename__ = "fincas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))
    #: CRS de entrada normalizado (p. ej. ``EPSG:23030``) y geometría tal como llegó.
    crs: Mapped[str] = mapped_column(String(200))
    geometria_wkt: Mapped[str] = mapped_column(Text)
    #: Geometría en ETRS89 (grados, x = longitud) como GeoJSON, para el mapa.
    geometria: Mapped[dict] = mapped_column(JSONVariante)
    superficie_ha: Mapped[float] = mapped_column(Float)
    superficie_geodesica_ha: Mapped[float] = mapped_column(Float)
    huso_utm: Mapped[int] = mapped_column(Integer)
    transformacion: Mapped[dict] = mapped_column(JSONVariante)
    parcelas: Mapped[list] = mapped_column(JSONVariante, default=list)
    capas: Mapped[list] = mapped_column(JSONVariante, default=list)
    creada_en: Mapped[datetime] = mapped_column(FechaUTC, default=_ahora)
    actualizada_en: Mapped[datetime] = mapped_column(FechaUTC, default=_ahora, onupdate=_ahora)


def normalizar_url(url: str) -> str:
    """``postgresql://`` usaría psycopg2; aquí el driver instalado es psycopg 3."""
    for prefijo in ("postgresql://", "postgres://"):
        if url.startswith(prefijo):
            return "postgresql+psycopg://" + url[len(prefijo) :]
    return url


def crear_motor(url: str) -> Engine:
    url = normalizar_url(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True)


def crear_tablas(motor: Engine) -> None:
    Base.metadata.create_all(motor)


def fabrica_sesiones(motor: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=motor, expire_on_commit=False)


def sesiones(fabrica: sessionmaker[Session]) -> Iterator[Session]:
    with fabrica() as sesion:
        yield sesion
