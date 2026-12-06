"""Datos del caso y demostración de la cadena integrada."""

from pathlib import Path

from .errores import AutorizacionRequerida, DatoInvalido, ReferenciaInvalida
from .modelos import Cliente, Estacion, Insumo, Material, OrdenProduccion, Pedido, Ruta
from .sistema import SistemaIntegrado


def cargar_datos_caso(sistema):
    inventario = sistema.inventario
    for material in (
        Material("MP-001", "Lámina de acero", "kg", 450, 0),
        Material("MP-002", "Material MP-002", "pzas", 12000, 0),
        Material("MP-003", "Pintura RAL 7035", "L", 80, 100),
        Material("MP-004", "Material MP-004", "m", 300, 0),
    ):
        inventario.crear_material(material)
    inventario.definir_lista((
        Insumo("GAB-400", "MP-001", 6),
        Insumo("GAB-400", "MP-002", 16),
        Insumo("GAB-400", "MP-003", "0.5"),
        Insumo("GAB-400", "MP-004", 3),
    ))
    sistema.produccion.definir_estaciones((
        Estacion("EST-01", "Corte de lámina", 1, 6, False),
        Estacion("EST-02", "Doblez", 2, 8, False),
        Estacion("EST-03", "Soldadura y armado", 3, 12, True),
        Estacion("EST-04", "Pintura electrostática", 4, 10, True),
        Estacion("EST-05", "Ensamble eléctrico", 5, 9, False),
        Estacion("EST-06", "Inspección final y empaque", 6, 5, True),
    ))
    sistema.rutas.crear_cliente(Cliente("CLI-010", "Constructora Guanajuato S.A.", "Guanajuato Capital", "4731002233"))
    sistema.rutas.crear_ruta(Ruta("RUTA-01", "Celaya", "Guanajuato Capital", 55, "1.5", "Transporte de demostración"))


def ejecutar_demo(directorio):
    carpeta = Path(directorio)
    if carpeta.exists() and any(carpeta.iterdir()):
        raise DatoInvalido("Use un directorio vacío para la demostración.")
    sistema = SistemaIntegrado(carpeta)
    cargar_datos_caso(sistema)
    rutas, produccion = sistema.rutas, sistema.produccion

    pedido = rutas.crear_pedido(Pedido(
        "PED-0101", "CLI-010", "GAB-400", 20, "Celaya", "Guanajuato Capital", "2026-10-19",
    ))
    print(f"{pedido.folio}: {pedido.estado}, sin ruta asignada.")
    orden = produccion.crear_orden(OrdenProduccion(
        "OP-0001", pedido.folio, pedido.producto, pedido.cantidad, "2026-10-23",
    ))
    viabilidad = produccion.evaluar_orden(orden.id_orden)
    capacidad = viabilidad.capacidad
    real = produccion.capacidad(pedido.cantidad, minutos_adicionales={"EST-04": 3})
    print(f"Capacidad: {capacidad.cuello[0]} a {capacidad.ciclo_minutos} min/u. "
          f"Lote de 20: {capacidad.pieza_a_pieza_minutos} min pieza a pieza "
          f"o {capacidad.lote_completo_minutos} min por lote completo.")
    print(f"Takt: {viabilidad.takt_minutos} min/u. Escenario de pintura: "
          f"{real.cuello[0]} a {real.ciclo_minutos} min/u, {real.pieza_a_pieza_minutos} min.")
    dos_soldadoras = produccion.capacidad(pedido.cantidad, puestos_por_estacion={"EST-03": 2})
    print(f"Con dos puestos de soldadura: {dos_soldadoras.cuello[0]}, "
          f"{dos_soldadoras.unidades_por_hora} gabinetes/h y {dos_soldadoras.pieza_a_pieza_minutos} min.")
    print("Demanda:", ", ".join(
        f"{material}: {cantidad.normalize():f}"
        for material, cantidad in sistema.inventario.calcular_demanda(pedido.producto, pedido.cantidad).items()
    ))

    try:
        produccion.liberar_orden(orden.id_orden)
    except AutorizacionRequerida as error:
        print(f"Liberación en espera de autorización. {error}")
    produccion.liberar_orden(orden.id_orden, autorizado_por="Jefatura de demostración")
    print(f"{orden.id_orden}: liberada. MP-003 restante: {sistema.inventario.buscar_material('MP-003').stock_actual:g} L.")

    rutas.asignar_ruta(pedido.folio, "RUTA-01")
    try:
        rutas.cambiar_estado(pedido.folio, "en_transito")
    except ReferenciaInvalida as error:
        print(f"Despacho anticipado rechazado. {error}")
    produccion.iniciar_orden(orden.id_orden)
    for estacion in produccion.listar_estaciones():
        produccion.registrar_estacion(orden.id_orden, estacion.id_estacion, aprobado=True)

    print(f"{orden.id_orden}: {produccion.buscar_orden(orden.id_orden).estado}.")
    rutas.cambiar_estado(pedido.folio, "en_transito")
    rutas.cambiar_estado(pedido.folio, "entregado")
    persistido = SistemaIntegrado(carpeta).rutas.buscar_pedido(pedido.folio)
    print(f"{persistido.folio}: {persistido.estado}, confirmado al recargar.")
    print(f"CSV generados en {carpeta.resolve()}")
