import logging
import os
import threading
import time
from enum import Enum

import psutil

logger = logging.getLogger(__name__)

# Procesos críticos de Windows: terminarlos puede tumbar la sesión o el sistema.
# explorer.exe y dwm.exe no van: se reinician sin cerrar la sesión.
PROTECTED_NAMES: frozenset[str] = frozenset({
    "system",
    "system idle process",
    "registry",
    "memory compression",
    "secure system",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "audiodg.exe",
})

# Snapshot de CPU por PID: hace posible el porcentaje por diferencia entre llamadas.
# El lock cubre lectura y escritura para que dos listados simultáneos no se pisen.
_lock = threading.Lock()
_last_cpu: dict[int, float] = {}
_last_ts: float | None = None


class KillResult(Enum):
    OK = "ok"
    NOT_FOUND = "not_found"
    PROTECTED = "protected"
    FAILED = "failed"


def list_processes(limit: int = 20) -> list[dict]:
    """Hasta `limit` procesos ordenados por memoria descendente, con CPU por delta."""
    global _last_cpu, _last_ts

    with _lock:
        ahora = time.monotonic()
        cpu_anterior = _last_cpu
        ts_anterior = _last_ts
        cpu_actual: dict[int, float] = {}
        filas: list[dict] = []

        try:
            for proc in psutil.process_iter(
                ["pid", "name", "memory_info", "memory_percent", "cpu_times"]
            ):
                try:
                    info = proc.info
                    pid = info["pid"]
                    nombre = info["name"]
                    memoria = info["memory_info"]
                    # Un proceso sin nombre o sin memoria no aporta nada al listado.
                    if not nombre or memoria is None:
                        continue

                    tiempos = info["cpu_times"]
                    cpu_total = tiempos.user + tiempos.system
                    cpu_actual[pid] = cpu_total

                    cpu_percent = 0.0
                    if ts_anterior is not None:
                        previo = cpu_anterior.get(pid)
                        transcurrido = ahora - ts_anterior
                        if previo is not None and transcurrido > 0:
                            # Sin dividir por la cantidad de CPUs: un proceso multihilo
                            # puede superar el 100 %, igual que en psutil.
                            delta = ((cpu_total - previo) / transcurrido) * 100
                            cpu_percent = max(delta, 0.0)

                    filas.append({
                        "pid": pid,
                        "name": nombre,
                        "memory_mb": round(memoria.rss / (1024 * 1024), 1),
                        "memory_percent": round(info["memory_percent"] or 0.0, 1),
                        "cpu_percent": round(cpu_percent, 1),
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    # El proceso murió o no se puede leer: se omite, no rompe el listado.
                    continue
        finally:
            # Se reemplaza el snapshot para que los PIDs muertos no se acumulen.
            _last_cpu = cpu_actual
            _last_ts = ahora

    filas.sort(key=lambda fila: fila["memory_mb"], reverse=True)
    return filas[:limit]


def _is_protected(pid: int, name: str) -> bool:
    """True si el PID pertenece al servidor, a un proceso del sistema o a la lista negra."""
    if pid <= 4:
        return True
    if pid in (os.getpid(), os.getppid()):
        return True
    return name.strip().lower() in PROTECTED_NAMES


def _terminate(pid: int) -> None:
    """Seam de terminación: los tests lo sustituyen y nunca se mata un proceso real."""
    psutil.Process(pid).terminate()


def kill_process(pid: int) -> KillResult:
    """Termina el proceso si no es protegido. No propaga excepciones de psutil."""
    # Los protegidos por identificador se rechazan sin tocar el sistema operativo.
    if _is_protected(pid, ""):
        logger.warning("Terminación rechazada: el proceso %s es protegido", pid)
        return KillResult.PROTECTED

    try:
        nombre = psutil.Process(pid).name()
    except psutil.NoSuchProcess:
        logger.info("Terminación rechazada: el proceso %s no existe", pid)
        return KillResult.NOT_FOUND
    except (psutil.AccessDenied, psutil.ZombieProcess):
        # Sin nombre no se puede descartar la lista negra, pero el intento de
        # terminación fallará igual y se traduce a FAILED.
        nombre = ""

    if _is_protected(pid, nombre):
        logger.warning("Terminación rechazada: el proceso %s (%s) es protegido", pid, nombre)
        return KillResult.PROTECTED

    try:
        _terminate(pid)
    except psutil.NoSuchProcess:
        logger.info("El proceso %s desapareció antes de terminar", pid)
        return KillResult.NOT_FOUND
    except (psutil.AccessDenied, psutil.ZombieProcess, OSError) as exc:
        logger.error("No se pudo terminar el proceso %s (%s): %s", pid, nombre, exc)
        return KillResult.FAILED

    logger.info("Proceso %s (%s) terminado", pid, nombre)
    return KillResult.OK
