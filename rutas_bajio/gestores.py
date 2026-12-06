"""CRUD logístico e integridad referencial."""

from dataclasses import asdict, fields, replace
import re

from .errores import DatoInvalido, ReferenciaInvalida
from .estados import TRANSICIONES, validar_transicion
from .modelos import Cliente, Pedido, Ruta
from . import validadores as v


def campos(modelo):
    return tuple(campo.name for campo in fields(modelo))


def indexar(registros, campo, tabla):
    indice = {}
    for registro in registros:
        clave = getattr(registro, campo)
        if clave in indice:
            raise DatoInvalido(f"Clave duplicada en {tabla}: {clave}.")
        indice[clave] = registro
    return indice


CAMPOS_CLIENTES = campos(Cliente)
CAMPOS_RUTAS = campos(Ruta)
CAMPOS_PEDIDOS = campos(Pedido)
CAMPOS_SECUENCIAS = ("ultimo_folio",)


class SistemaRutas:
    def __init__(self, almacen):
        self.almacen = almacen
        self.produccion = None
        self._clientes = indexar(
            (self._validar_cliente(Cliente(**fila)) for fila in almacen.leer("clientes.csv", CAMPOS_CLIENTES)),
            "id_cliente", "clientes.csv",
        )
        self._rutas = indexar(
            (self._validar_ruta(Ruta(**fila)) for fila in almacen.leer("rutas.csv", CAMPOS_RUTAS)),
            "id_ruta", "rutas.csv",
        )
        self._pedidos = indexar(
            (self.normalizar_pedido(Pedido(**fila)) for fila in almacen.leer("pedidos.csv", CAMPOS_PEDIDOS)),
            "folio", "pedidos.csv",
        )
        consecutivos = almacen.leer("secuencias.csv", CAMPOS_SECUENCIAS)
        if consecutivos and (
            len(consecutivos) != 1 or not re.fullmatch(r"[0-9]+", consecutivos[0]["ultimo_folio"])
        ):
            raise DatoInvalido("secuencias.csv debe contener un único folio numérico.")
        ultimo = int(consecutivos[0]["ultimo_folio"]) if consecutivos else 0
        self._ultimo_folio = max([ultimo, *map(self._numero, self._pedidos)])

    def listar_clientes(self):
        return tuple(self._clientes.values())

    def listar_rutas(self):
        return tuple(self._rutas.values())

    def listar_pedidos(self):
        return tuple(self._pedidos.values())

    def buscar_cliente(self, id_cliente):
        return self._clientes.get(v.clave(id_cliente, "CLI", 3))

    def buscar_ruta(self, id_ruta):
        return self._rutas.get(v.clave(id_ruta, "RUTA", 2))

    def buscar_pedido(self, folio):
        return self._pedidos.get(v.clave(folio, "PED", 4))

    @staticmethod
    def _validar_cliente(cliente):
        telefono = v.texto(cliente.telefono, "Teléfono")
        if not re.fullmatch(r"[+0-9 ()-]+", telefono) or not 10 <= len(re.sub(r"\D", "", telefono)) <= 15:
            raise DatoInvalido("El teléfono debe contener entre 10 y 15 dígitos.")
        return Cliente(
            v.clave(cliente.id_cliente, "CLI", 3), v.texto(cliente.nombre, "Nombre"),
            v.ciudad(cliente.ciudad), telefono,
        )

    @staticmethod
    def _trayecto(origen, destino):
        origen, destino = v.ciudad(origen), v.ciudad(destino)
        if origen == destino:
            raise DatoInvalido("El origen y el destino deben ser distintos.")
        return origen, destino

    def _validar_ruta(self, ruta):
        origen, destino = self._trayecto(ruta.origen, ruta.destino)
        return Ruta(
            v.clave(ruta.id_ruta, "RUTA", 2), origen, destino,
            v.decimal(ruta.distancia_km, "Distancia"), v.decimal(ruta.tiempo_horas, "Tiempo"),
            v.texto(ruta.transportista, "Transportista"), v.booleano(ruta.disponible, "Disponible"),
        )

    def normalizar_pedido(self, pedido, *, exigir_disponible=False):
        origen, destino = self._trayecto(pedido.origen, pedido.destino)
        cliente = v.clave(pedido.id_cliente, "CLI", 3)
        ruta_id = v.clave(pedido.ruta_id, "RUTA", 2) if pedido.ruta_id not in (None, "") else None
        if pedido.estado not in TRANSICIONES:
            raise DatoInvalido(f"Estado de pedido inválido: {pedido.estado}.")
        if cliente not in self._clientes:
            raise ReferenciaInvalida(f"El cliente {cliente} no existe.")
        if ruta_id is None and pedido.estado in ("en_transito", "entregado"):
            raise ReferenciaInvalida("Un pedido en tránsito o entregado requiere una ruta.")
        if ruta_id is not None:
            ruta = self._rutas.get(ruta_id)
            if ruta is None or (ruta.origen, ruta.destino) != (origen, destino):
                raise ReferenciaInvalida(f"La ruta {ruta_id} no existe o no coincide con el trayecto.")
            if exigir_disponible and not ruta.disponible:
                raise ReferenciaInvalida(f"La ruta {ruta_id} no está disponible.")
        return Pedido(
            v.clave(pedido.folio, "PED", 4), cliente, v.texto(pedido.producto, "Producto").upper(),
            v.entero_positivo(pedido.cantidad), origen, destino, v.fecha_iso(pedido.fecha),
            pedido.estado, ruta_id,
        )

    def _guardar_clientes(self, registros):
        self.almacen.guardar("clientes.csv", CAMPOS_CLIENTES, map(asdict, registros.values()))
        self._clientes = registros

    def _guardar_rutas(self, registros):
        self.almacen.guardar("rutas.csv", CAMPOS_RUTAS, map(asdict, registros.values()))
        self._rutas = registros

    @staticmethod
    def _insertar(registros, clave, registro):
        if clave in registros:
            raise DatoInvalido(f"Ya existe {clave}.")
        return {**registros, clave: registro}

    @staticmethod
    def _sin(registros, clave):
        return {identificador: registro for identificador, registro in registros.items() if identificador != clave}

    @staticmethod
    def _editar(registro, cambios, protegidos):
        if cambios.keys() & protegidos:
            raise DatoInvalido("La operación intenta modificar campos protegidos.")
        try:
            return replace(registro, **cambios)
        except TypeError as error:
            raise DatoInvalido("Se solicitó editar un campo desconocido.") from error

    def crear_cliente(self, cliente):
        nuevo = self._validar_cliente(cliente)
        self._guardar_clientes(self._insertar(self._clientes, nuevo.id_cliente, nuevo))
        return nuevo

    def actualizar_cliente(self, id_cliente, /, **cambios):
        anterior = self.buscar_cliente(id_cliente)
        if anterior is None:
            return False
        nuevo = self._validar_cliente(self._editar(anterior, cambios, {"id_cliente"}))
        self._guardar_clientes({**self._clientes, nuevo.id_cliente: nuevo})
        return True

    def eliminar_cliente(self, id_cliente):
        cliente = self.buscar_cliente(id_cliente)
        if cliente is None:
            return False
        if any(p.id_cliente == cliente.id_cliente for p in self._pedidos.values()):
            raise ReferenciaInvalida("El cliente tiene pedidos asociados.")
        self._guardar_clientes(self._sin(self._clientes, cliente.id_cliente))
        return True

    def crear_ruta(self, ruta):
        nueva = self._validar_ruta(ruta)
        self._guardar_rutas(self._insertar(self._rutas, nueva.id_ruta, nueva))
        return nueva

    def actualizar_ruta(self, id_ruta, /, **cambios):
        anterior = self.buscar_ruta(id_ruta)
        if anterior is None:
            return False
        nueva = self._validar_ruta(self._editar(anterior, cambios, {"id_ruta"}))
        for pedido in self._pedidos.values():
            if pedido.ruta_id != anterior.id_ruta:
                continue
            if (nueva.origen, nueva.destino) != (pedido.origen, pedido.destino):
                raise ReferenciaInvalida("La ruta debe conservar el trayecto de sus pedidos.")
            if pedido.estado != "pendiente" and replace(nueva, disponible=anterior.disponible) != anterior:
                raise ReferenciaInvalida("Una ruta con pedidos en tránsito o cerrados solo cambia disponibilidad.")
        self._guardar_rutas({**self._rutas, nueva.id_ruta: nueva})
        return True

    def eliminar_ruta(self, id_ruta):
        ruta = self.buscar_ruta(id_ruta)
        if ruta is None:
            return False
        if any(p.ruta_id == ruta.id_ruta for p in self._pedidos.values()):
            raise ReferenciaInvalida("La ruta tiene pedidos asociados.")
        self._guardar_rutas(self._sin(self._rutas, ruta.id_ruta))
        return True

    @staticmethod
    def _numero(folio):
        return int(folio.split("-")[1])

    def crear_pedidos(self, pedidos, *, tabla_rechazos=None):
        registros = dict(self._pedidos)
        aceptados = []
        for pedido in pedidos:
            nuevo = self.normalizar_pedido(pedido, exigir_disponible=True)
            if nuevo.estado != "pendiente":
                raise DatoInvalido("El pedido nuevo debe estar pendiente.")
            if nuevo.folio in registros:
                raise DatoInvalido(f"Ya existe el pedido {nuevo.folio}.")
            registros[nuevo.folio] = nuevo
            aceptados.append(nuevo)

        if aceptados:
            ultimo = max(self._ultimo_folio, *(self._numero(p.folio) for p in aceptados))
            tablas = [
                ("pedidos.csv", CAMPOS_PEDIDOS, map(asdict, registros.values())),
                ("secuencias.csv", CAMPOS_SECUENCIAS, ({"ultimo_folio": ultimo},)),
            ]
            if tabla_rechazos is not None:
                tablas.append(tabla_rechazos)
            self.almacen.guardar_conjunto(*tablas)
            self._pedidos, self._ultimo_folio = registros, ultimo
        elif tabla_rechazos is not None:
            self.almacen.guardar(*tabla_rechazos)
        return tuple(aceptados)

    def crear_pedido(self, pedido):
        return self.crear_pedidos((pedido,))[0]

    def registrar_pedido(self, id_cliente, producto, cantidad, origen, destino, fecha, ruta_id=None):
        folio = f"PED-{self._ultimo_folio + 1:04d}"
        return self.crear_pedido(Pedido(folio, id_cliente, producto, cantidad, origen, destino, fecha, ruta_id=ruta_id))

    def _guardar_pedidos(self, registros):
        self.almacen.guardar("pedidos.csv", CAMPOS_PEDIDOS, map(asdict, registros.values()))
        self._pedidos = registros

    def actualizar_pedido(self, folio, /, **cambios):
        anterior = self.buscar_pedido(folio)
        if anterior is None:
            return False
        if anterior.estado != "pendiente":
            raise DatoInvalido("Solo se modifican los datos de pedidos pendientes.")
        nuevo = self.normalizar_pedido(
            self._editar(anterior, cambios, {"folio", "estado"}), exigir_disponible=True,
        )
        if self.produccion and self.produccion.orden_activa(anterior.folio):
            if (nuevo.producto, nuevo.cantidad, nuevo.fecha) != (anterior.producto, anterior.cantidad, anterior.fecha):
                raise ReferenciaInvalida("El producto, la cantidad y la fecha están vinculados con una orden.")
        self._guardar_pedidos({**self._pedidos, nuevo.folio: nuevo})
        return True

    def asignar_ruta(self, folio, ruta_id):
        return self.actualizar_pedido(folio, ruta_id=ruta_id)

    def cambiar_estado(self, folio, estado):
        pedido = self.buscar_pedido(folio)
        if pedido is None:
            return False
        validar_transicion(pedido.estado, estado)
        nuevo = self.normalizar_pedido(replace(pedido, estado=estado), exigir_disponible=estado == "en_transito")
        orden = self.produccion.orden_activa(pedido.folio) if self.produccion else None
        if estado == "en_transito" and (orden is None or orden.estado != "completada"):
            raise ReferenciaInvalida("El despacho requiere una orden completada con las inspecciones aprobadas.")
        if estado == "cancelado" and orden is not None:
            raise ReferenciaInvalida("El pedido conserva una orden de producción activa.")
        self._guardar_pedidos({**self._pedidos, nuevo.folio: nuevo})
        return True

    def cancelar_pedido(self, folio):
        return self.cambiar_estado(folio, "cancelado")

    def eliminar_pedido(self, folio):
        pedido = self.buscar_pedido(folio)
        if pedido is None:
            return False
        if pedido.estado not in ("pendiente", "cancelado"):
            raise DatoInvalido("Solo se eliminan pedidos pendientes o cancelados.")
        if self.produccion and self.produccion.tiene_orden(pedido.folio):
            raise ReferenciaInvalida("El pedido está vinculado con una orden de producción.")
        self._guardar_pedidos(self._sin(self._pedidos, pedido.folio))
        return True
