# Equipo 3 · Gabinetes Eléctricos del Bajío

Backend en Python que conecta inventario de materia prima (P1), logística de Rutas del Bajío (P2) y producción y calidad (P3). La arquitectura, las entidades y el caso `PED-0101` parten del Capítulo 1 redactado por André. El [repositorio de P2](https://github.com/faimercub32/Eugenio-Team/tree/790712757361867a9bedfb8a718c7463cbf0ee2f) sirve como referencia para los estados y la integridad del CRUD logístico.

## Ejecutar

Python 3.10 o superior. El sistema usa la biblioteca estándar.

```powershell
py -3 -m rutas_bajio resumen
py -3 -m rutas_bajio demo
py -3 -m rutas_bajio resumen --datos datos/demo
```

En la carpeta `datos` se incluyen el cliente CLI-010 y las existencias iniciales. El comando `resumen` usa esa carpeta por defecto.

La demostración escribe en `datos/demo`. Para repetirla sin sobrescribir datos, use `py -3 -m rutas_bajio demo --datos datos/otra-corrida`. Fuera de Windows, use `python3` en lugar de `py -3`.

La corrida registra el pedido de 20 gabinetes, calcula la demanda de materiales, solicita autorización por la pintura, recorre las seis estaciones y confirma el estado `entregado` al recargar los CSV. Los nombres o datos auxiliares de ruta y autorización son de demostración. Los mínimos de MP-001, MP-002 y MP-004 se fijan en cero porque el borrador solo especifica el mínimo de MP-003.

Para operar individualmente desde Python, abra `SistemaIntegrado("datos/operacion")` e invoque sus gestores `rutas`, `inventario` y `produccion`. Las entidades de entrada están en `rutas_bajio.modelos`.

## Archivos y operaciones

| Componentes | Operaciones |
| --- | --- |
| `gestores.py` y `estados.py` | `SistemaRutas` administra clientes, rutas y pedidos, asigna rutas y verifica transiciones e integridad referencial. |
| `lotes.py` | `cargar_pedidos` normaliza valores, conserva pedidos válidos y genera un `ReporteLote` y un CSV de rechazos. |
| `gestor_inventario.py` | `GestorInventario` administra materiales, registra ingresos y retiros, verifica existencias y explota la lista por producto. |
| `gestor_produccion.py` y `capacidad.py` | `GestorProduccion` vincula órdenes, reprograma fechas, libera contra inventario y registra la secuencia e inspecciones. El cálculo proyecta ciclo, capacidad, cuello de botella, takt y duración del lote. |
| `almacen.py` | `AlmacenCSV` lee UTF-8 con BOM opcional y usa `os.replace`. La liberación recupera ambos archivos del respaldo si falla una escritura. Una sesión con datos desactualizados debe recargar antes de escribir. |

| Archivo | Campos |
| --- | --- |
| `clientes.csv` | `id_cliente,nombre,ciudad,telefono` |
| `rutas.csv` | `id_ruta,origen,destino,distancia_km,tiempo_horas,transportista,disponible` |
| `pedidos.csv` | `folio,id_cliente,producto,cantidad,origen,destino,fecha,estado,ruta_id` |
| `secuencias.csv` | `ultimo_folio` |
| `inventario.csv` | `id_material,nombre,unidad,stock_actual,stock_minimo` |
| `lista_materiales.csv` | `producto,id_material,consumo_unitario` |
| `estaciones.csv` | `id_estacion,nombre,secuencia,minutos_por_unidad,requiere_inspeccion` |
| `ordenes_produccion.csv` | `id_orden,id_pedido,producto,cantidad,fecha_compromiso,estado,bitacora,autorizado_por` |
| `rechazos_pedidos.csv` | `linea,folio,motivo` |

`pedidos.csv.id_cliente` referencia a `clientes.csv.id_cliente`. El campo opcional `pedidos.csv.ruta_id` referencia a `rutas.csv.id_ruta`. El campo opcional `ordenes_produccion.csv.id_pedido` referencia a `pedidos.csv.folio`. Cada renglón de la lista de materiales referencia el `id_material` de inventario. La bitácora de cada orden se conserva en JSON dentro del CSV.

Para importar pedidos, use un archivo con `folio,id_cliente,producto,cantidad,origen,destino,fecha,ruta_id`. Puede incluir la columna `estado`, con valor vacío o `pendiente`. Los clientes y las rutas referenciadas deben existir en el directorio destino.

```powershell
py -3 -m rutas_bajio importar entrada.csv --datos datos/demo
```

## Reglas implementadas

- **RN-01.** La liberación valida todas las cantidades. Si falta un solo insumo, inventario y orden conservan sus valores.
- **RN-02.** Si el saldo proyectado de un insumo queda por debajo del mínimo, se exige la identificación de jefatura antes de liberar. La autorización queda en la orden. El flujo académico registra el nombre provisto por el operador y carece de autenticación de usuarios.
- **RN-03.** La orden avanza en la secuencia EST-01 a EST-06. Los rechazos en EST-03, EST-04 y EST-06 quedan en la bitácora y exigen repetir la estación antes de avanzar.
- **RN-04.** Un pedido puede empezar sin ruta. Para pasar a `en_transito` requiere una ruta disponible del trayecto y una orden vinculada y completada. En P3 la orden activa vinculada cubre la totalidad del pedido. La entrega se registra desde `en_transito`.

El pedido sigue `pendiente → en_transito → entregado` o `pendiente → cancelado`. La orden sigue `pendiente → liberada → en_proceso → completada` o `pendiente → cancelada`. Una orden sin pedido se fabrica para inventario y queda registrada como lote completado.

La fecha compromiso usa el horario del caso, con turnos de ocho horas de lunes a viernes, desde el día siguiente al pedido. Se estima bajo flujo pieza a pieza, con la duración por lote completo disponible como comparación. Una fecha sin capacidad suficiente condiciona la orden pendiente a reprogramación. Los escenarios de pintura y dos puestos de soldadura son proyecciones con los supuestos del Capítulo 1.

## Pruebas

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

La suite usa directorios temporales y cubre el flujo integrado, los rechazos de inventario y calidad, el cambio de cuello de botella, la importación, la recuperación de escrituras y el rechazo de sesiones que intentan guardar datos desactualizados.

## Entrega final del Parcial 3

- [Documentación del Equipo 3](https://docs.google.com/document/d/1EzzTs2cdTVFUEevmmj6_e50ObnPL8K-_9TPF9bu3VOk/edit) con el modelo de datos, las reglas de negocio y la evidencia del encargado de pruebas.
- [Sección 2.8](https://docs.google.com/document/d/1EzzTs2cdTVFUEevmmj6_e50ObnPL8K-_9TPF9bu3VOk/edit#heading=h.z2cjkb1lihbu) con los tres fragmentos de código editables.
- [Anexo A](https://docs.google.com/document/d/1EzzTs2cdTVFUEevmmj6_e50ObnPL8K-_9TPF9bu3VOk/edit#heading=h.qfqguscdye9j) con los extractos de prompts y la declaración de originalidad confirmada.
- Verificación de cierre del código el 7 de diciembre de 2026 con `python -m pytest -q`. Pasaron los 14 casos.
