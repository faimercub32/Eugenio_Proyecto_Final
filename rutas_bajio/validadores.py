"""Conversiones y validaciones reutilizables de los contratos CSV."""

from datetime import date
from decimal import Decimal, InvalidOperation
import re

from .errores import DatoInvalido

CIUDADES = ("León", "Irapuato", "Celaya", "Salamanca", "Guanajuato Capital")


def texto(valor, campo):
    if not isinstance(valor, str) or not valor.strip():
        raise DatoInvalido(f"{campo}: se requiere texto.")
    return valor.strip()


def clave(valor, prefijo, digitos):
    valor = texto(valor, prefijo).upper()
    if not re.fullmatch(rf"{prefijo}-[0-9]{{{digitos},}}", valor):
        raise DatoInvalido(f"Clave inválida: {valor}. Se espera {prefijo}-{'0' * digitos}.")
    return valor


def ciudad(valor):
    valor = texto(valor, "Ciudad")
    for nombre in CIUDADES:
        if valor.casefold() == nombre.casefold():
            return nombre
    raise DatoInvalido(f"Ciudad fuera del catálogo: {valor}.")


def entero_positivo(valor, campo="Cantidad"):
    if not re.fullmatch(r"[0-9]+", str(valor).strip()) or int(valor) <= 0:
        raise DatoInvalido(f"{campo}: se requiere un entero positivo.")
    return int(valor)


def decimal(valor, campo, *, permite_cero=False):
    try:
        numero = Decimal(str(valor).strip())
    except InvalidOperation as error:
        raise DatoInvalido(f"{campo}: se requiere un número decimal.") from error
    if not numero.is_finite() or numero < 0 or (numero == 0 and not permite_cero):
        minimo = "mayor o igual a cero" if permite_cero else "mayor que cero"
        raise DatoInvalido(f"{campo}: se requiere un número finito {minimo}.")
    return numero


def fecha_iso(valor):
    fecha = texto(valor, "Fecha")
    try:
        if date.fromisoformat(fecha).isoformat() != fecha:
            raise ValueError(fecha)
    except ValueError as error:
        raise DatoInvalido(f"Fecha inválida: {fecha}. Se espera AAAA-MM-DD.") from error
    return fecha


def booleano(valor, campo):
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str) and valor.casefold() in ("true", "false"):
        return valor.casefold() == "true"
    raise DatoInvalido(f"{campo}: se requiere True o False.")
