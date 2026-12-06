"""Importación de pedidos con limpieza y reporte de rechazos por fila."""

import csv
from dataclasses import asdict, dataclass
from pathlib import Path

from .errores import DatoInvalido
from .gestores import CAMPOS_PEDIDOS
from .modelos import Pedido


@dataclass(frozen=True)
class Rechazo:
    linea: int
    folio: str
    motivo: str


@dataclass(frozen=True)
class ReporteLote:
    aceptados: tuple[Pedido, ...]
    rechazos: tuple[Rechazo, ...]
    archivo_rechazos: Path


ARCHIVO_RECHAZOS = "rechazos_pedidos.csv"
CAMPOS_RECHAZOS = ("linea", "folio", "motivo")
CAMPOS_LOTE = set(CAMPOS_PEDIDOS) - {"estado"}


def cargar_pedidos(gestor, origen):
    aceptados, rechazos = [], []
    usados = {p.folio for p in gestor.listar_pedidos()}
    try:
        with Path(origen).open(encoding="utf-8-sig", newline="") as archivo:
            lector = csv.reader(archivo, strict=True)
            campos = next(lector, [])
            if len(campos) != len(set(campos)) or set(campos) not in (CAMPOS_LOTE, set(CAMPOS_PEDIDOS)):
                raise DatoInvalido("El lote requiere: " + ", ".join(c for c in CAMPOS_PEDIDOS if c != "estado"))
            while True:
                linea = lector.line_num + 1
                valores_csv = next(lector, None)
                if valores_csv is None:
                    break
                if not valores_csv:
                    continue
                valores = dict(zip(campos, (valor.strip() for valor in valores_csv)))
                folio = valores.get("folio", "")
                try:
                    if len(valores_csv) != len(campos):
                        raise DatoInvalido("Número incorrecto de columnas.")
                    if "estado" in valores:
                        valores["estado"] = valores["estado"].lower() or "pendiente"
                    pedido = gestor.normalizar_pedido(Pedido(**valores), exigir_disponible=True)
                    if pedido.estado != "pendiente":
                        raise DatoInvalido("El pedido nuevo debe estar pendiente.")
                    if pedido.folio in usados:
                        raise DatoInvalido(f"Ya existe el pedido {pedido.folio}.")
                except DatoInvalido as error:
                    rechazos.append(Rechazo(linea, folio, str(error)))
                else:
                    aceptados.append(pedido)
                    usados.add(pedido.folio)
    except (csv.Error, UnicodeError) as error:
        raise DatoInvalido(f"Lote ilegible: {error}") from error

    tabla = ARCHIVO_RECHAZOS, CAMPOS_RECHAZOS, map(asdict, rechazos)
    guardados = gestor.crear_pedidos(aceptados, tabla_rechazos=tabla)
    return ReporteLote(guardados, tuple(rechazos), gestor.almacen.directorio / ARCHIVO_RECHAZOS)
