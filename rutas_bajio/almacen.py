"""Persistencia CSV. Cada escritura usa reemplazo atómico y control de versión."""

import base64
from contextlib import contextmanager
import csv
import io
import json
import os
from pathlib import Path
import tempfile

from .errores import DatoInvalido

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class AlmacenCSV:
    def __init__(self, directorio):
        self.directorio = Path(directorio)
        self._diario = self.directorio / ".operacion_pendiente.json"
        self._versiones = {}

    @contextmanager
    def sesion_lectura(self):
        """Carga todos los gestores con la misma vista del directorio."""
        with self._bloqueo():
            self._recuperar()
            yield

    @contextmanager
    def _bloqueo(self):
        self.directorio.mkdir(parents=True, exist_ok=True)
        with (self.directorio / ".sesion.lock").open("a+b") as archivo:
            try:
                if os.name == "nt":
                    archivo.seek(0)
                    msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise DatoInvalido("El directorio de datos está ocupado. Intente de nuevo.") from error
            yield

    def _destino(self, nombre):
        if Path(nombre).name != nombre or not nombre.endswith(".csv"):
            raise DatoInvalido(f"Nombre de tabla CSV inválido: {nombre}.")
        return self.directorio / nombre

    @staticmethod
    def _contenido(destino):
        try:
            return destino.read_bytes()
        except FileNotFoundError:
            return None

    def leer(self, nombre, campos):
        contenido = self._contenido(self._destino(nombre))
        self._versiones[nombre] = contenido
        if contenido is None:
            return []
        try:
            archivo = io.StringIO(contenido.decode("utf-8-sig"), newline="")
            lector = csv.DictReader(archivo, strict=True)
            if lector.fieldnames != list(campos):
                raise DatoInvalido(f"Encabezados incorrectos en {nombre}.")
            filas = []
            for numero, fila in enumerate(lector, 2):
                if None in fila or None in fila.values():
                    raise DatoInvalido(f"{nombre}, fila {numero}: columnas incorrectas.")
                filas.append(fila)
            return filas
        except (csv.Error, UnicodeError) as error:
            raise DatoInvalido(f"CSV ilegible: {nombre}: {error}") from error

    def _verificar_versiones(self):
        for nombre, version in self._versiones.items():
            if self._contenido(self._destino(nombre)) != version:
                raise DatoInvalido("Los datos cambiaron en otra sesión. Vuelva a abrir el sistema.")

    def guardar(self, nombre, campos, filas):
        destino, contenido = self._destino(nombre), self._csv(campos, filas)
        with self._bloqueo():
            self._recuperar()
            self._verificar_versiones()
            self._reemplazar(destino, contenido)
            self._versiones[nombre] = contenido

    def guardar_conjunto(self, *tablas):
        """Aplica tablas juntas y permite revertir una operación interrumpida."""
        cambios = {nombre: self._csv(campos, filas) for nombre, campos, filas in tablas}
        if len(cambios) != len(tablas):
            raise DatoInvalido("Una escritura conjunta no admite tablas repetidas.")
        with self._bloqueo():
            self._recuperar()
            self._verificar_versiones()
            anteriores = {}
            for nombre in cambios:
                original = self._contenido(self._destino(nombre))
                anteriores[nombre] = None if original is None else base64.b64encode(original).decode("ascii")
            self._reemplazar(self._diario, json.dumps(anteriores).encode("utf-8"))
            try:
                for nombre, contenido in cambios.items():
                    self._reemplazar(self._destino(nombre), contenido)
                self._diario.unlink()
            except BaseException:
                self._recuperar()
                raise
            self._versiones.update(cambios)

    def _recuperar(self):
        if not self._diario.exists():
            return
        anteriores = json.loads(self._diario.read_text(encoding="utf-8"))
        for nombre, contenido in anteriores.items():
            destino = self._destino(nombre)
            if contenido is None:
                destino.unlink(missing_ok=True)
            else:
                original = base64.b64decode(contenido)
                if self._contenido(destino) != original:
                    self._reemplazar(destino, original)
        self._diario.unlink()

    @staticmethod
    def _csv(campos, filas):
        salida = io.StringIO(newline="")
        escritor = csv.DictWriter(salida, campos)
        escritor.writeheader()
        escritor.writerows(filas)
        return salida.getvalue().encode("utf-8")

    @staticmethod
    def _reemplazar(destino, contenido):
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=destino.parent, suffix=".tmp", delete=False
            ) as archivo:
                temporal = Path(archivo.name)
                archivo.write(contenido)
                archivo.flush()
                os.fsync(archivo.fileno())
            os.replace(temporal, destino)
        finally:
            if temporal is not None:
                temporal.unlink(missing_ok=True)
