"""Entidades inmutables. Los gestores validan los datos al operar."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Cliente:
    id_cliente: str
    nombre: str
    ciudad: str
    telefono: str


@dataclass(frozen=True)
class Ruta:
    id_ruta: str
    origen: str
    destino: str
    distancia_km: Decimal
    tiempo_horas: Decimal
    transportista: str
    disponible: bool = True


@dataclass(frozen=True)
class Pedido:
    folio: str
    id_cliente: str
    producto: str
    cantidad: int
    origen: str
    destino: str
    fecha: str
    estado: str = "pendiente"
    ruta_id: str | None = None


@dataclass(frozen=True)
class Material:
    id_material: str
    nombre: str
    unidad: str
    stock_actual: Decimal
    stock_minimo: Decimal


@dataclass(frozen=True)
class Insumo:
    producto: str
    id_material: str
    consumo_unitario: Decimal


@dataclass(frozen=True)
class Estacion:
    id_estacion: str
    nombre: str
    secuencia: int
    minutos_por_unidad: int
    requiere_inspeccion: bool


@dataclass(frozen=True)
class RegistroEstacion:
    id_estacion: str
    aprobado: bool
    observacion: str = ""


@dataclass(frozen=True)
class OrdenProduccion:
    id_orden: str
    id_pedido: str | None
    producto: str
    cantidad: int
    fecha_compromiso: str | None = None
    estado: str = "pendiente"
    bitacora: tuple[RegistroEstacion, ...] = ()
    autorizado_por: str = ""
