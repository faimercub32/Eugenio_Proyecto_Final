"""Máquinas de estados de pedidos y órdenes de producción."""

from .errores import TransicionInvalida

TRANSICIONES = {
    "pendiente": ("en_transito", "cancelado"),
    "en_transito": ("entregado",),
    "entregado": (),
    "cancelado": (),
}

TRANSICIONES_ORDEN = {
    "pendiente": ("liberada", "cancelada"),
    "liberada": ("en_proceso",),
    "en_proceso": ("completada",),
    "completada": (),
    "cancelada": (),
}


def validar_transicion(actual, destino, transiciones=TRANSICIONES):
    if destino not in transiciones.get(actual, ()):
        raise TransicionInvalida(f"Cambio no permitido: {actual} -> {destino}.")
