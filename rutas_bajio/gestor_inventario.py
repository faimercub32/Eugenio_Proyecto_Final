"""Catálogo de materiales, BOM y reglas RN-01 y RN-02."""

from collections import defaultdict
from dataclasses import asdict, replace
from decimal import Decimal

from .errores import AutorizacionRequerida, DatoInvalido, ReferenciaInvalida, StockInsuficiente
from .gestores import campos, indexar
from .modelos import Insumo, Material
from . import validadores as v


ARCHIVO_INVENTARIO = "inventario.csv"
ARCHIVO_BOM = "lista_materiales.csv"
CAMPOS_INVENTARIO = campos(Material)
CAMPOS_BOM = campos(Insumo)


class GestorInventario:
    def __init__(self, almacen):
        self.almacen = almacen
        self._materiales = indexar(
            (self._validar_material(Material(**fila)) for fila in almacen.leer(ARCHIVO_INVENTARIO, CAMPOS_INVENTARIO)),
            "id_material", ARCHIVO_INVENTARIO,
        )
        self._bom = self._validar_bom(
            Insumo(**fila) for fila in almacen.leer(ARCHIVO_BOM, CAMPOS_BOM)
        )

    @staticmethod
    def _validar_material(material):
        return Material(
            v.clave(material.id_material, "MP", 3), v.texto(material.nombre, "Nombre"),
            v.texto(material.unidad, "Unidad"),
            v.decimal(material.stock_actual, "Stock actual", permite_cero=True),
            v.decimal(material.stock_minimo, "Stock mínimo", permite_cero=True),
        )

    def listar_materiales(self):
        return tuple(self._materiales.values())

    def buscar_material(self, id_material):
        clave = v.clave(id_material, "MP", 3)
        try:
            return self._materiales[clave]
        except KeyError as error:
            raise ReferenciaInvalida(f"El material {clave} no existe.") from error

    def crear_material(self, material):
        nuevo = self._validar_material(material)
        if nuevo.id_material in self._materiales:
            raise DatoInvalido(f"Ya existe el material {nuevo.id_material}.")
        self._guardar({**self._materiales, nuevo.id_material: nuevo})
        return nuevo

    def actualizar_material(self, id_material, *, nombre, stock_minimo):
        anterior = self.buscar_material(id_material)
        nuevo = self._validar_material(replace(anterior, nombre=nombre, stock_minimo=stock_minimo))
        self._guardar({**self._materiales, nuevo.id_material: nuevo})
        return nuevo

    def eliminar_material(self, id_material):
        material = self.buscar_material(id_material)
        if material.stock_actual or any(i.id_material == material.id_material for i in self._bom):
            raise ReferenciaInvalida("El material todavía tiene existencias o forma parte de una lista.")
        self._guardar({k: m for k, m in self._materiales.items() if k != material.id_material})

    def ingresar(self, id_material, cantidad):
        anterior = self.buscar_material(id_material)
        nuevo = replace(anterior, stock_actual=anterior.stock_actual + v.decimal(cantidad, "Ingreso"))
        self._guardar({**self._materiales, nuevo.id_material: nuevo})
        return nuevo

    def retirar(self, id_material, cantidad, *, autorizado_por=""):
        material = self.buscar_material(id_material)
        retiro = v.decimal(cantidad, "Retiro")
        nuevos, alertas = self.preparar_retiro({material.id_material: retiro}, autorizado_por=autorizado_por)
        self._guardar(nuevos)
        return nuevos[material.id_material], alertas

    def _validar_bom(self, insumos):
        claves = set()
        nuevos = []
        for insumo in insumos:
            producto = v.texto(insumo.producto, "Producto").upper()
            material = self.buscar_material(insumo.id_material)
            clave = producto, material.id_material
            if clave in claves:
                raise DatoInvalido(f"Insumo duplicado: {producto} / {material.id_material}.")
            claves.add(clave)
            consumo = v.decimal(insumo.consumo_unitario, "Consumo unitario")
            nuevos.append(Insumo(producto, material.id_material, consumo))
        return tuple(nuevos)

    def definir_lista(self, insumos):
        nueva = self._validar_bom(insumos)
        self.almacen.guardar(ARCHIVO_BOM, CAMPOS_BOM, map(asdict, nueva))
        self._bom = nueva

    def listar_insumos(self, producto):
        producto = v.texto(producto, "Producto").upper()
        return tuple(insumo for insumo in self._bom if insumo.producto == producto)

    def calcular_demanda(self, producto, cantidad):
        cantidad = v.entero_positivo(cantidad)
        insumos = self.listar_insumos(producto)
        if not insumos:
            raise ReferenciaInvalida(f"El producto {producto} no tiene lista de materiales.")
        return {i.id_material: cantidad * i.consumo_unitario for i in insumos}

    def preparar_retiro(self, demanda, *, autorizado_por=""):
        """Valida el retiro completo antes de devolver los saldos proyectados."""
        acumulado = defaultdict(Decimal)
        for clave, cantidad in demanda.items():
            material = self.buscar_material(clave)
            acumulado[material.id_material] += v.decimal(cantidad, "Consumo")

        insuficientes, alertas = [], []
        nuevos = self._materiales.copy()
        for clave, cantidad in acumulado.items():
            material = self._materiales[clave]
            saldo = material.stock_actual - cantidad
            if saldo < 0:
                insuficientes.append(f"{clave}: faltan {-saldo} {material.unidad}")
                continue
            if saldo < material.stock_minimo:
                alertas.append(f"{clave}: {saldo} {material.unidad} (mínimo {material.stock_minimo})")
            nuevos[clave] = replace(material, stock_actual=saldo)

        if insuficientes:
            raise StockInsuficiente("Stock insuficiente: " + "; ".join(insuficientes))
        if alertas and not autorizado_por:
            raise AutorizacionRequerida(alertas)
        if autorizado_por:
            v.texto(autorizado_por, "Responsable de autorización")
        return nuevos, tuple(alertas)

    def _guardar(self, nuevos):
        self.almacen.guardar(*self.tabla(nuevos))
        self.aplicar_saldos(nuevos)

    def aplicar_saldos(self, nuevos):
        self._materiales = nuevos

    @staticmethod
    def tabla(nuevos):
        return ARCHIVO_INVENTARIO, CAMPOS_INVENTARIO, map(asdict, nuevos.values())
