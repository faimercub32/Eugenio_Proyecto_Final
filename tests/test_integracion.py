import base64
import csv
from dataclasses import FrozenInstanceError
from decimal import Decimal
from fractions import Fraction
import json

import pytest

from rutas_bajio import SistemaIntegrado
from rutas_bajio.demo import cargar_datos_caso
from rutas_bajio.errores import (
    AutorizacionRequerida, DatoInvalido, ReferenciaInvalida, StockInsuficiente, TransicionInvalida,
)
from rutas_bajio.modelos import Cliente, OrdenProduccion


@pytest.fixture
def sistema(tmp_path):
    sistema = SistemaIntegrado(tmp_path / "datos")
    cargar_datos_caso(sistema)
    return sistema


def pedido(sistema, cantidad=20, ruta_id=None):
    return sistema.rutas.registrar_pedido(
        "CLI-010", "GAB-400", cantidad, "Celaya", "Guanajuato Capital",
        "2026-10-19", ruta_id=ruta_id,
    )


def orden(sistema, *, vincular=True, cantidad=20, fecha="2026-10-23"):
    referencia = pedido(sistema, cantidad).folio if vincular else None
    return sistema.produccion.crear_orden(OrdenProduccion("OP-0001", referencia, "GAB-400", cantidad, fecha))


def archivos(sistema):
    return {p.name: p.read_bytes() for p in sistema.almacen.directorio.glob("*.csv")}


def test_bom_y_calidad_permiten_entrega_y_recarga(sistema):
    op = orden(sistema)
    rutas, produccion = sistema.rutas, sistema.produccion
    folio = op.id_pedido
    assert rutas.buscar_pedido(folio).ruta_id is None
    with pytest.raises(FrozenInstanceError):
        op.estado = "completada"
    with pytest.raises(TransicionInvalida):
        rutas.cambiar_estado(folio, "entregado")
    rutas.asignar_ruta(folio, "RUTA-01")
    with pytest.raises(ReferenciaInvalida, match="orden completada"):
        rutas.cambiar_estado(folio, "en_transito")
    liberada, alertas = produccion.liberar_orden(op.id_orden, autorizado_por="Jefatura")
    assert liberada.estado == "liberada"
    assert "MP-003" in alertas[0]
    for clave, saldo in {"MP-001": 330, "MP-002": 11680, "MP-003": 70, "MP-004": 240}.items():
        assert sistema.inventario.buscar_material(clave).stock_actual == saldo
    produccion.iniciar_orden(op.id_orden)
    with pytest.raises(TransicionInvalida, match="EST-01"):
        produccion.registrar_estacion(op.id_orden, "EST-03", aprobado=True)
    for clave in ("EST-01", "EST-02"):
        produccion.registrar_estacion(op.id_orden, clave, aprobado=True)
    produccion.registrar_estacion(op.id_orden, "EST-03", aprobado=False, observacion="Requiere retrabajo")
    with pytest.raises(TransicionInvalida, match="EST-03"):
        produccion.registrar_estacion(op.id_orden, "EST-04", aprobado=True)
    for estacion in range(3, 7):
        produccion.registrar_estacion(op.id_orden, f"EST-{estacion:02d}", aprobado=True)
    rutas.actualizar_ruta("RUTA-01", disponible=False)
    with pytest.raises(ReferenciaInvalida, match="no está disponible"):
        rutas.cambiar_estado(folio, "en_transito")
    rutas.actualizar_ruta("RUTA-01", disponible=True)
    assert rutas.cambiar_estado(folio, "en_transito")
    assert rutas.cambiar_estado(folio, "entregado")
    recarga = SistemaIntegrado(sistema.almacen.directorio)
    assert recarga.rutas.buscar_pedido(folio).estado == "entregado"
    op_persistida = recarga.produccion.buscar_orden(op.id_orden)
    assert op_persistida.estado == "completada"
    assert op_persistida.autorizado_por == "Jefatura"
    assert not op_persistida.bitacora[2].aprobado


@pytest.mark.parametrize("cantidad, error", [(80, StockInsuficiente), (20, AutorizacionRequerida)])
def test_liberacion_rechazada_preserva_todos_los_csv_y_saldos(sistema, cantidad, error):
    op = orden(sistema, cantidad=cantidad)
    antes = archivos(sistema)
    with pytest.raises(error, match="MP-00"):
        sistema.produccion.liberar_orden(op.id_orden)
    assert archivos(sistema) == antes
    assert sistema.produccion.buscar_orden(op.id_orden).estado == "pendiente"
    assert sistema.inventario.buscar_material("MP-003").stock_actual == 80


def test_saldo_igual_al_minimo_no_requiere_autorizacion(sistema):
    inventario = sistema.inventario
    inventario.ingresar("MP-003", 30)
    restante, alertas = inventario.retirar("MP-003", Decimal("10"))
    assert restante.stock_actual == restante.stock_minimo == 100
    assert alertas == ()


def test_orden_para_inventario_y_liberacion_unica(sistema):
    op = orden(sistema, vincular=False)
    sistema.produccion.liberar_orden(op.id_orden, autorizado_por="Jefatura")
    antes = archivos(sistema)
    with pytest.raises(TransicionInvalida):
        sistema.produccion.liberar_orden(op.id_orden, autorizado_por="Jefatura")
    assert archivos(sistema) == antes
    assert SistemaIntegrado(sistema.almacen.directorio).produccion.buscar_orden(op.id_orden).id_pedido is None


def test_integridad_del_pedido_y_sus_referencias(sistema):
    op = orden(sistema)
    rutas = sistema.rutas
    rutas.asignar_ruta(op.id_pedido, "RUTA-01")
    with pytest.raises(ReferenciaInvalida):
        rutas.eliminar_ruta("RUTA-01")
    with pytest.raises(ReferenciaInvalida):
        rutas.eliminar_cliente("CLI-010")
    with pytest.raises(ReferenciaInvalida):
        rutas.actualizar_pedido(op.id_pedido, cantidad=21)
    with pytest.raises(ReferenciaInvalida):
        rutas.cancelar_pedido(op.id_pedido)
    sistema.produccion.cancelar_orden(op.id_orden)
    assert rutas.cancelar_pedido(op.id_pedido)
    with pytest.raises(ReferenciaInvalida):
        rutas.eliminar_pedido(op.id_pedido)
    with pytest.raises(ReferenciaInvalida):
        sistema.produccion.crear_orden(OrdenProduccion("OP-0002", op.id_pedido, "GAB-400", 20))


def test_capacidad_y_cambio_de_cuello_con_datos_del_borrador(sistema):
    op = orden(sistema)
    viabilidad = sistema.produccion.evaluar_orden(op.id_orden)
    base = viabilidad.capacidad
    assert (base.cuello, base.ciclo_minutos, base.unidades_por_hora) == (("EST-03",), 12, 5)
    assert (base.eficiencia, sum(t for _, t in base.ociosidad)) == (Fraction(50, 72), 22)
    assert (base.pieza_a_pieza_minutos, base.lote_completo_minutos) == (278, 1000)
    assert (viabilidad.minutos_disponibles, viabilidad.takt_minutos, viabilidad.condicionada) == (1920, 96, False)
    pintura = sistema.produccion.capacidad(20, minutos_adicionales={"EST-04": 3})
    assert (pintura.cuello, pintura.pieza_a_pieza_minutos) == (("EST-04",), 300)
    soldadura = sistema.produccion.capacidad(20, puestos_por_estacion={"EST-03": 2})
    assert (soldadura.cuello, soldadura.unidades_por_hora, soldadura.pieza_a_pieza_minutos) == (("EST-04",), 6, 240)


def test_compromiso_sin_capacidad_queda_pendiente_hasta_reprogramar(sistema):
    op = orden(sistema, fecha="2026-10-19")
    antes = archivos(sistema)
    assert sistema.produccion.evaluar_orden(op.id_orden).condicionada
    with pytest.raises(DatoInvalido, match="Reprograme"):
        sistema.produccion.liberar_orden(op.id_orden, autorizado_por="Jefatura")
    assert archivos(sistema) == antes
    sistema.produccion.reprogramar_orden(op.id_orden, "2026-10-23")
    assert not sistema.produccion.evaluar_orden(op.id_orden).condicionada


def test_fallo_en_segunda_tabla_revierte_liberacion(sistema, monkeypatch):
    op = orden(sistema)
    original = sistema.almacen._reemplazar
    antes = archivos(sistema)

    def simular_fallo(destino, contenido):
        if destino.name == "ordenes_produccion.csv":
            raise OSError("Fallo simulado antes de reemplazar órdenes")
        original(destino, contenido)

    monkeypatch.setattr(sistema.almacen, "_reemplazar", simular_fallo)
    with pytest.raises(OSError, match="Fallo simulado"):
        sistema.produccion.liberar_orden(op.id_orden, autorizado_por="Jefatura")
    assert archivos(sistema) == antes
    assert not (sistema.almacen.directorio / ".operacion_pendiente.json").exists()
    assert sistema.inventario.buscar_material("MP-003").stock_actual == 80


def test_apertura_recupera_una_operacion_interrumpida(sistema):
    directorio = sistema.almacen.directorio
    inventario = directorio / "inventario.csv"
    respaldo = inventario.read_bytes()
    diario = directorio / ".operacion_pendiente.json"
    diario.write_text(json.dumps({"inventario.csv": base64.b64encode(respaldo).decode("ascii")}), encoding="utf-8")
    inventario.write_bytes(b"escritura parcial")
    recuperado = SistemaIntegrado(directorio)
    assert inventario.read_bytes() == respaldo
    assert recuperado.inventario.buscar_material("MP-003").stock_actual == 80
    assert not diario.exists()


def test_dos_sesiones_no_sobrescriben_un_cambio_reciente(sistema):
    alterna = SistemaIntegrado(sistema.almacen.directorio)
    sistema.inventario.ingresar("MP-003", 30)
    with pytest.raises(DatoInvalido, match="otra sesión"):
        alterna.inventario.ingresar("MP-003", 15)
    assert SistemaIntegrado(sistema.almacen.directorio).inventario.buscar_material("MP-003").stock_actual == 110


def test_lote_importa_normaliza_y_reporta_lineas_reales(sistema, tmp_path):
    origen = tmp_path / "entrada.csv"
    origen.write_text(
        "folio,id_cliente,producto,cantidad,origen,destino,fecha,ruta_id\n"
        " ped-0101 ,cli-010, gab-400 ,20,celaya,guanajuato capital,2026-10-19,\n"
        "\n"
        "PED-0101,CLI-010,GAB-400,20,Celaya,Guanajuato Capital,2026-10-19,\n"
        "PED-0102,CLI-999,GAB-400,20,Celaya,Guanajuato Capital,2026-10-19,\n"
        "PED-0103,CLI-010\n",
        encoding="utf-8-sig",
    )
    reporte = sistema.cargar_pedidos(origen)
    assert [p.folio for p in reporte.aceptados] == ["PED-0101"]
    assert [r.linea for r in reporte.rechazos] == [4, 5, 6]
    with reporte.archivo_rechazos.open(encoding="utf-8", newline="") as archivo:
        assert [r["linea"] for r in csv.DictReader(archivo)] == ["4", "5", "6"]
    assert sistema.cargar_pedidos(origen).aceptados == ()
    assert pedido(sistema).folio == "PED-0102"


def test_lote_con_encabezado_incorrecto_no_escribe(sistema, tmp_path):
    origen = tmp_path / "invalido.csv"
    origen.write_text("folio,cantidad\nPED-0001,20\n", encoding="utf-8")
    antes = archivos(sistema)
    with pytest.raises(DatoInvalido, match="lote requiere"):
        sistema.cargar_pedidos(origen)
    assert archivos(sistema) == antes


def test_cliente_invalido_se_rechaza_en_el_gestor(sistema):
    invalido = Cliente("CLI-999", "Pruebas", "Querétaro", "4731002233")
    with pytest.raises(DatoInvalido, match="Ciudad"):
        sistema.rutas.crear_cliente(invalido)
    assert sistema.rutas.buscar_cliente("CLI-999") is None
