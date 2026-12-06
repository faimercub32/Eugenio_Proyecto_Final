"""Entrada común para conectar los gestores y el directorio de datos."""

from .almacen import AlmacenCSV
from .gestor_inventario import GestorInventario
from .gestor_produccion import GestorProduccion
from .gestores import SistemaRutas
from .lotes import cargar_pedidos


class SistemaIntegrado:
    def __init__(self, directorio):
        self.almacen = AlmacenCSV(directorio)
        with self.almacen.sesion_lectura():
            self.rutas = SistemaRutas(self.almacen)
            self.inventario = GestorInventario(self.almacen)
            self.produccion = GestorProduccion(self.almacen, self.inventario, self.rutas)
        self.rutas.produccion = self.produccion

    def cargar_pedidos(self, origen):
        return cargar_pedidos(self.rutas, origen)
