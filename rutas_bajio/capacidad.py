"""Capacidad de una línea secuencial y viabilidad de una fecha compromiso."""

from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from math import ceil

from .errores import DatoInvalido
from . import validadores as v


@dataclass(frozen=True)
class Capacidad:
    cuello: tuple[str, ...]
    ciclo_minutos: Fraction
    flujo_minutos: int
    unidades_por_hora: Fraction
    eficiencia: Fraction
    pieza_a_pieza_minutos: Fraction
    lote_completo_minutos: int
    utilizacion: tuple[tuple[str, Fraction], ...]
    ociosidad: tuple[tuple[str, Fraction], ...]


@dataclass(frozen=True)
class Viabilidad:
    capacidad: Capacidad
    minutos_disponibles: int
    takt_minutos: Fraction
    condicionada: bool


def calcular_capacidad(estaciones, cantidad, *, minutos_adicionales=None, puestos_por_estacion=None):
    cantidad = v.entero_positivo(cantidad)
    adicionales = minutos_adicionales or {}
    paralelos = puestos_por_estacion or {}
    if not estaciones:
        raise DatoInvalido("Se requiere una línea de ensamblaje configurada.")
    if (adicionales.keys() | paralelos.keys()) - {e.id_estacion for e in estaciones}:
        raise DatoInvalido("Se ajustó una estación desconocida.")
    tiempos = {}
    puestos = {}
    for estacion in estaciones:
        minutos = adicionales.get(estacion.id_estacion, 0)
        if type(minutos) is not int or minutos < 0:
            raise DatoInvalido("Los minutos adicionales deben ser enteros no negativos.")
        if type(estacion.minutos_por_unidad) is not int or estacion.minutos_por_unidad <= 0:
            raise DatoInvalido("Cada estación requiere un tiempo base entero positivo.")
        tiempos[estacion.id_estacion] = estacion.minutos_por_unidad + minutos
        puestos[estacion.id_estacion] = v.entero_positivo(paralelos.get(estacion.id_estacion, 1), "Puestos")

    efectivos = {clave: Fraction(tiempo, puestos[clave]) for clave, tiempo in tiempos.items()}
    ciclo, flujo = max(efectivos.values()), sum(tiempos.values())
    cuello = tuple(clave for clave, minutos in efectivos.items() if minutos == ciclo)
    lote_completo = sum(ceil(Fraction(cantidad, puestos[clave])) * tiempo for clave, tiempo in tiempos.items())
    return Capacidad(
        cuello, ciclo, flujo, 60 / ciclo, flujo / (sum(puestos.values()) * ciclo),
        flujo + (cantidad - 1) * ciclo, lote_completo,
        tuple((clave, tiempo / ciclo) for clave, tiempo in efectivos.items()),
        tuple((clave, ciclo - tiempo) for clave, tiempo in efectivos.items()),
    )


def evaluar_compromiso(estaciones, cantidad, fecha_pedido, fecha_compromiso, *, minutos_por_turno=480):
    capacidad = calcular_capacidad(estaciones, cantidad)
    inicio = date.fromisoformat(v.fecha_iso(fecha_pedido))
    fin = date.fromisoformat(v.fecha_iso(fecha_compromiso))
    if fin < inicio:
        raise DatoInvalido("La fecha compromiso precede a la fecha del pedido.")
    dias = (fin - inicio).days
    semanas, resto = divmod(dias, 7)
    laborables = 5 * semanas + sum(
        (inicio + timedelta(days=i)).weekday() < 5 for i in range(1, resto + 1)
    )
    disponibles = laborables * v.entero_positivo(minutos_por_turno, "Minutos por turno")
    return Viabilidad(
        capacidad, disponibles, Fraction(disponibles, v.entero_positivo(cantidad)),
        capacidad.pieza_a_pieza_minutos > disponibles,
    )
