"""Órdenes, consumo de inventario y puertas de calidad."""

from dataclasses import asdict, replace
import json

from .capacidad import calcular_capacidad, evaluar_compromiso
from .errores import DatoInvalido, ReferenciaInvalida, TransicionInvalida
from .estados import TRANSICIONES_ORDEN, validar_transicion
from .gestores import campos, indexar
from .modelos import Estacion, OrdenProduccion, RegistroEstacion
from . import validadores as v


ARCHIVO_ORDENES = "ordenes_produccion.csv"
ARCHIVO_ESTACIONES = "estaciones.csv"
CAMPOS_ORDENES = campos(OrdenProduccion)
CAMPOS_ESTACIONES = campos(Estacion)
ESTACIONES_CASO = tuple(f"EST-{i:02d}" for i in range(1, 7))
PUERTAS_CALIDAD = frozenset(("EST-03", "EST-04", "EST-06"))


class GestorProduccion:
    def __init__(self, almacen, inventario, rutas):
        self.almacen, self.inventario, self.rutas = almacen, inventario, rutas
        estaciones = almacen.leer(ARCHIVO_ESTACIONES, CAMPOS_ESTACIONES)
        self._estaciones = self._validar_estaciones(Estacion(**fila) for fila in estaciones) if estaciones else ()
        self._ordenes = indexar(
            (self._leer_orden(fila) for fila in almacen.leer(ARCHIVO_ORDENES, CAMPOS_ORDENES)),
            "id_orden", ARCHIVO_ORDENES,
        )
        activos = [o.id_pedido for o in self._ordenes.values() if o.id_pedido and o.estado != "cancelada"]
        if len(activos) != len(set(activos)):
            raise DatoInvalido("Hay pedidos con más de una orden activa.")
        for pedido in rutas.listar_pedidos():
            if pedido.estado in ("en_transito", "entregado"):
                orden = self.orden_activa(pedido.folio)
                if orden is None or orden.estado != "completada":
                    raise ReferenciaInvalida(f"El pedido {pedido.folio} ya salió sin una orden completada.")

    def _leer_orden(self, fila):
        datos = dict(fila)
        try:
            datos["bitacora"] = tuple(RegistroEstacion(**e) for e in json.loads(datos["bitacora"]))
        except (ValueError, TypeError) as error:
            raise DatoInvalido(f"Bitácora inválida de {fila['id_orden']}.") from error
        orden = self._normalizar(OrdenProduccion(**datos))
        aprobadas = self._validar_bitacora(orden.bitacora)
        if orden.estado in ("pendiente", "cancelada", "liberada") and orden.bitacora:
            raise DatoInvalido(f"{orden.id_orden}: el estado no admite una bitácora de avance.")
        if orden.estado in ("liberada", "en_proceso", "completada") and not self._estaciones:
            raise DatoInvalido(f"{orden.id_orden}: falta la configuración de estaciones.")
        if orden.estado == "completada" and aprobadas != len(self._estaciones):
            raise DatoInvalido(f"{orden.id_orden}: falta completar la línea o sus inspecciones.")
        if orden.estado == "en_proceso" and aprobadas == len(self._estaciones):
            raise DatoInvalido(f"{orden.id_orden}: todas las estaciones ya se aprobaron.")
        return orden

    def _validar_bitacora(self, bitacora):
        completadas = 0
        for registro in bitacora:
            if completadas == len(self._estaciones) or registro.id_estacion != self._estaciones[completadas].id_estacion:
                raise DatoInvalido("Bitácora fuera de la secuencia de estaciones.")
            if type(registro.aprobado) is not bool or not isinstance(registro.observacion, str):
                raise DatoInvalido("Resultado de estación inválido.")
            if not registro.aprobado:
                if not self._estaciones[completadas].requiere_inspeccion or not registro.observacion.strip():
                    raise DatoInvalido("Un rechazo requiere una puerta de calidad y un motivo.")
            completadas += int(registro.aprobado)
        return completadas

    @staticmethod
    def _validar_estaciones(estaciones):
        nuevas = tuple(sorted((
            Estacion(
                v.clave(e.id_estacion, "EST", 2), v.texto(e.nombre, "Estación"),
                v.entero_positivo(e.secuencia, "Secuencia"),
                v.entero_positivo(e.minutos_por_unidad, "Minutos"),
                v.booleano(e.requiere_inspeccion, "Requiere inspección"),
            ) for e in estaciones
        ), key=lambda e: e.secuencia))
        if tuple(e.id_estacion for e in nuevas) != ESTACIONES_CASO or tuple(e.secuencia for e in nuevas) != tuple(range(1, 7)):
            raise DatoInvalido("Se requieren las estaciones EST-01 a EST-06 en secuencia.")
        if {e.id_estacion for e in nuevas if e.requiere_inspeccion} != PUERTAS_CALIDAD:
            raise DatoInvalido("Las puertas de calidad del caso son EST-03, EST-04 y EST-06.")
        return nuevas

    def definir_estaciones(self, estaciones):
        if any(o.estado not in ("pendiente", "cancelada") for o in self._ordenes.values()):
            raise ReferenciaInvalida("Ya hay órdenes liberadas que dependen de la configuración de la línea.")
        nuevas = self._validar_estaciones(estaciones)
        self.almacen.guardar(ARCHIVO_ESTACIONES, CAMPOS_ESTACIONES, map(asdict, nuevas))
        self._estaciones = nuevas

    def listar_estaciones(self):
        return self._estaciones

    def listar_ordenes(self):
        return tuple(self._ordenes.values())

    def buscar_orden(self, id_orden):
        clave = v.clave(id_orden, "OP", 4)
        try:
            return self._ordenes[clave]
        except KeyError as error:
            raise ReferenciaInvalida(f"La orden {clave} no existe.") from error

    def orden_activa(self, folio):
        return next((o for o in self._ordenes.values() if o.id_pedido == folio and o.estado != "cancelada"), None)

    def tiene_orden(self, folio):
        return any(o.id_pedido == folio for o in self._ordenes.values())

    def _normalizar(self, orden):
        if orden.estado not in TRANSICIONES_ORDEN:
            raise DatoInvalido(f"Estado de orden inválido: {orden.estado}.")
        producto = v.texto(orden.producto, "Producto").upper()
        cantidad = v.entero_positivo(orden.cantidad)
        fecha = v.fecha_iso(orden.fecha_compromiso) if orden.fecha_compromiso not in (None, "") else None
        id_pedido = v.clave(orden.id_pedido, "PED", 4) if orden.id_pedido not in (None, "") else None
        if id_pedido is not None:
            pedido = self.rutas.buscar_pedido(id_pedido)
            if pedido is None:
                raise ReferenciaInvalida(f"El pedido {id_pedido} no existe.")
            if orden.estado != "cancelada":
                if pedido.estado == "cancelado":
                    raise ReferenciaInvalida("Un pedido cancelado no admite una orden activa.")
                if (producto, cantidad) != (pedido.producto, pedido.cantidad):
                    raise DatoInvalido("El producto y la cantidad deben coincidir con el pedido.")
                if fecha is not None and fecha < pedido.fecha:
                    raise DatoInvalido("La fecha compromiso precede a la fecha del pedido.")
        autorizado = v.texto(orden.autorizado_por, "Responsable") if orden.autorizado_por else ""
        return OrdenProduccion(
            v.clave(orden.id_orden, "OP", 4), id_pedido, producto, cantidad, fecha,
            orden.estado, orden.bitacora, autorizado,
        )

    def crear_orden(self, orden):
        nueva = self._normalizar(orden)
        if nueva.id_orden in self._ordenes:
            raise DatoInvalido(f"Ya existe la orden {nueva.id_orden}.")
        if nueva.estado != "pendiente" or nueva.bitacora or nueva.autorizado_por:
            raise DatoInvalido("Una orden nueva debe estar pendiente y carecer de registros de ejecución.")
        if nueva.id_pedido:
            if self.rutas.buscar_pedido(nueva.id_pedido).estado != "pendiente":
                raise ReferenciaInvalida("Solo se vinculan órdenes nuevas a pedidos pendientes.")
            if self.orden_activa(nueva.id_pedido):
                raise ReferenciaInvalida("El pedido ya tiene una orden activa.")
        self._guardar(nueva)
        return nueva

    def reprogramar_orden(self, id_orden, fecha_compromiso):
        orden = self.buscar_orden(id_orden)
        if orden.estado != "pendiente":
            raise TransicionInvalida("Solo se reprograman órdenes pendientes.")
        nueva = self._normalizar(replace(orden, fecha_compromiso=fecha_compromiso))
        self._guardar(nueva)
        return nueva

    def capacidad(self, cantidad, *, minutos_adicionales=None, puestos_por_estacion=None):
        return calcular_capacidad(
            self._estaciones, cantidad, minutos_adicionales=minutos_adicionales,
            puestos_por_estacion=puestos_por_estacion,
        )

    def evaluar_orden(self, id_orden):
        orden = self.buscar_orden(id_orden)
        if not orden.id_pedido or not orden.fecha_compromiso:
            raise DatoInvalido("La evaluación requiere un pedido y una fecha compromiso.")
        pedido = self.rutas.buscar_pedido(orden.id_pedido)
        return evaluar_compromiso(self._estaciones, orden.cantidad, pedido.fecha, orden.fecha_compromiso)

    def liberar_orden(self, id_orden, *, autorizado_por=""):
        orden = self.buscar_orden(id_orden)
        validar_transicion(orden.estado, "liberada", TRANSICIONES_ORDEN)
        if not self._estaciones:
            raise DatoInvalido("Configure las estaciones antes de liberar la orden.")
        if orden.id_pedido and orden.fecha_compromiso and self.evaluar_orden(id_orden).condicionada:
            raise DatoInvalido("Capacidad insuficiente para la fecha compromiso. Reprograme la orden.")
        responsable = v.texto(autorizado_por, "Responsable de autorización") if autorizado_por else ""
        demanda = self.inventario.calcular_demanda(orden.producto, orden.cantidad)
        saldos, alertas = self.inventario.preparar_retiro(demanda, autorizado_por=responsable)
        nueva = replace(orden, estado="liberada", autorizado_por=responsable)
        ordenes = {**self._ordenes, nueva.id_orden: nueva}
        self.almacen.guardar_conjunto(self.inventario.tabla(saldos), self._tabla(ordenes))
        self.inventario.aplicar_saldos(saldos)
        self._ordenes = ordenes
        return nueva, alertas

    def iniciar_orden(self, id_orden):
        return self._cambiar_estado(id_orden, "en_proceso")

    def cancelar_orden(self, id_orden):
        return self._cambiar_estado(id_orden, "cancelada")

    def _cambiar_estado(self, id_orden, estado):
        orden = self.buscar_orden(id_orden)
        validar_transicion(orden.estado, estado, TRANSICIONES_ORDEN)
        nueva = replace(orden, estado=estado)
        self._guardar(nueva)
        return nueva

    def registrar_estacion(self, id_orden, id_estacion, *, aprobado, observacion=""):
        orden = self.buscar_orden(id_orden)
        if orden.estado != "en_proceso":
            raise TransicionInvalida("La orden debe estar en proceso.")
        indice = self._validar_bitacora(orden.bitacora)
        esperada = self._estaciones[indice].id_estacion
        clave = v.clave(id_estacion, "EST", 2)
        if clave != esperada:
            raise TransicionInvalida(f"La estación esperada es {esperada}.")
        nota = v.texto(observacion, "Observación") if observacion else ""
        registro = RegistroEstacion(clave, v.booleano(aprobado, "Aprobado"), nota)
        bitacora = (*orden.bitacora, registro)
        aprobadas = self._validar_bitacora(bitacora)
        estado = orden.estado
        if aprobadas == len(self._estaciones):
            validar_transicion(estado, "completada", TRANSICIONES_ORDEN)
            estado = "completada"
        nueva = replace(orden, estado=estado, bitacora=bitacora)
        self._guardar(nueva)
        return nueva

    @staticmethod
    def _tabla(ordenes):
        def filas():
            for orden in ordenes.values():
                fila = asdict(orden)
                fila["bitacora"] = json.dumps(fila["bitacora"], ensure_ascii=False)
                yield fila

        return ARCHIVO_ORDENES, CAMPOS_ORDENES, filas()

    def _guardar(self, orden):
        ordenes = {**self._ordenes, orden.id_orden: orden}
        self.almacen.guardar(*self._tabla(ordenes))
        self._ordenes = ordenes
