"""Comandos locales del sistema integrado."""

import argparse
import sys

from .demo import ejecutar_demo
from .errores import DatoInvalido
from .sistema import SistemaIntegrado


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sistema integrado de Gabinetes Eléctricos del Bajío")
    comandos = parser.add_subparsers(dest="comando", required=True)

    demo = comandos.add_parser("demo", help="ejecutar el caso PED-0101 en un directorio vacío")
    demo.add_argument("--datos", default="datos/demo")

    resumen = comandos.add_parser("resumen", help="listar pedidos, órdenes y materiales persistidos")
    resumen.add_argument("--datos", default="datos")

    lote = comandos.add_parser("importar", help="importar pedidos de un CSV externo")
    lote.add_argument("archivo")
    lote.add_argument("--datos", default="datos")

    args = parser.parse_args(argv)
    try:
        if args.comando == "demo":
            ejecutar_demo(args.datos)
        else:
            sistema = SistemaIntegrado(args.datos)
            if args.comando == "importar":
                reporte = sistema.cargar_pedidos(args.archivo)
                print(f"Aceptados: {len(reporte.aceptados)}. Rechazos: {len(reporte.rechazos)}.")
                print(reporte.archivo_rechazos.resolve())
            else:
                for material in sistema.inventario.listar_materiales():
                    print(f"{material.id_material}: {material.stock_actual:g} {material.unidad}")
                for orden in sistema.produccion.listar_ordenes():
                    print(f"{orden.id_orden}: {orden.estado}")
                for pedido in sistema.rutas.listar_pedidos():
                    print(f"{pedido.folio}: {pedido.estado}")
    except (DatoInvalido, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
