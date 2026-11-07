import json
import logging
import subprocess
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)

# Lista blanca del operador: se relee en cada request para que una edición
# tome efecto sin reiniciar el servidor.
PROGRAMS_FILE: Path = Path(__file__).resolve().parents[2] / "data" / "programs.json"


@dataclass(frozen=True)
class ProgramEntry:
    alias: str
    name: str
    path: Path


class ProgramConfigError(Exception):
    """La lista blanca no se puede interpretar."""


class LaunchResult(Enum):
    OK = "ok"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


def _config_error(motivo: str) -> ProgramConfigError:
    # El mensaje siempre nombra el archivo: el operador tiene que saber qué corregir.
    return ProgramConfigError(f"{PROGRAMS_FILE}: {motivo}")


def load_programs() -> dict[str, ProgramEntry]:
    """Lee y valida la lista blanca. Archivo ausente es un catálogo vacío, no un error."""
    if not PROGRAMS_FILE.is_file():
        return {}

    try:
        contenido = json.loads(PROGRAMS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _config_error(f"No se pudo interpretar el archivo ({exc})") from exc

    if not isinstance(contenido, list):
        raise _config_error("la raíz debe ser una lista de programas")

    programas: dict[str, ProgramEntry] = {}
    for indice, entrada in enumerate(contenido):
        if not isinstance(entrada, dict):
            raise _config_error(f"la entrada {indice} no es un objeto")

        alias = entrada.get("alias")
        nombre = entrada.get("name")
        ruta = entrada.get("path")
        if not isinstance(alias, str) or not alias:
            raise _config_error(f"la entrada {indice} no tiene 'alias' válido")
        if not isinstance(nombre, str) or not nombre:
            raise _config_error(f"la entrada {indice} no tiene 'name' válido")
        if not isinstance(ruta, str) or not ruta:
            raise _config_error(f"la entrada {indice} no tiene 'path' válido")
        if alias in programas:
            raise _config_error(f"alias duplicado: '{alias}'")

        programas[alias] = ProgramEntry(alias=alias, name=nombre, path=Path(ruta))

    return programas


def _is_available(path: Path) -> bool:
    """Disponible solo si es un archivo existente que termina en .exe."""
    return path.is_file() and path.suffix.lower() == ".exe"


def list_programs() -> list[dict]:
    """Catálogo visible: alias, nombre y disponibilidad. Nunca expone la ruta."""
    return [
        {"alias": entrada.alias, "name": entrada.name, "available": _is_available(entrada.path)}
        for entrada in load_programs().values()
    ]


def _popen(path: Path) -> None:
    """Seam de lanzamiento: los tests lo sustituyen y nunca se abre un programa real."""
    # La ruta va como único argumento en una lista (una ruta con espacios se
    # parsearía mal como string) y sin shell para no interpretar nada más.
    subprocess.Popen(
        [str(path)],
        cwd=str(path.parent),
        shell=False,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def launch_program(alias: str) -> LaunchResult:
    """Lanza el ejecutable declarado para `alias`. No propaga errores del sistema operativo."""
    # ProgramConfigError se propaga al router: es configuración, no un desenlace de lanzamiento.
    programas = load_programs()
    entrada = programas.get(alias)
    if entrada is None:
        logger.warning("Lanzamiento rechazado: el alias '%s' no está en la lista blanca", alias)
        return LaunchResult.NOT_FOUND

    if not _is_available(entrada.path):
        logger.warning(
            "Lanzamiento rechazado: '%s' apunta a una ruta no disponible (%s)",
            alias,
            entrada.path,
        )
        return LaunchResult.UNAVAILABLE

    try:
        _popen(entrada.path)
    except OSError as exc:
        logger.error("No se pudo iniciar '%s' (%s): %s", alias, entrada.path, exc)
        return LaunchResult.FAILED

    # Popen no espera: la respuesta vuelve sin bloquearse por el programa.
    logger.info("Programa iniciado: %s (%s)", alias, entrada.path)
    return LaunchResult.OK
