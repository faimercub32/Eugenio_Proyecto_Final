"""Errores de las operaciones del sistema."""


class DatoInvalido(ValueError):
    """Un valor o una combinación de datos incumple el contrato."""


class ReferenciaInvalida(DatoInvalido):
    """Una llave foránea es inexistente o impide realizar la operación."""


class TransicionInvalida(DatoInvalido):
    """El cambio de estado solicitado está fuera del flujo permitido."""


class StockInsuficiente(DatoInvalido):
    """Al menos un insumo quedaría con un saldo negativo."""


class AutorizacionRequerida(DatoInvalido):
    """El retiro requiere aprobar un saldo por debajo del mínimo."""

    def __init__(self, alertas):
        self.alertas = tuple(alertas)
        super().__init__("Saldo inferior al mínimo: " + "; ".join(self.alertas))
