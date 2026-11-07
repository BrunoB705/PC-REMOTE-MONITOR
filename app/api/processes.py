import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core.security import require_api_key
from app.services import process_service

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_api_key)])

# Máximo de un PID en Windows (DWORD).
MAX_PID = 2**32 - 1

# KillResult -> (código HTTP, mensaje al cliente)
ERRORES = {
    process_service.KillResult.NOT_FOUND: (404, "Proceso no encontrado"),
    process_service.KillResult.PROTECTED: (403, "Proceso protegido: no se puede terminar"),
    process_service.KillResult.FAILED: (500, "No se pudo terminar el proceso"),
}


class ConfirmPayload(BaseModel):
    confirm: bool = False


@router.get("/api/processes")
def get_processes():
    procesos = process_service.list_processes()
    return {"processes": procesos, "count": len(procesos)}


@router.post("/api/processes/{pid}/kill")
def terminate_process(pid: str, payload: ConfirmPayload | None = None):
    # La confirmación se valida antes de tocar el servicio.
    if payload is None or not payload.confirm:
        raise HTTPException(status_code=400, detail="Confirmación requerida")

    # Se parsea a mano para responder 404 en vez del 422 automático de FastAPI.
    try:
        pid_value = int(pid)
    except (TypeError, ValueError):
        raise HTTPException(status_code=404, detail="Proceso no encontrado")
    if pid_value <= 0 or pid_value > MAX_PID:
        raise HTTPException(status_code=404, detail="Proceso no encontrado")

    resultado = process_service.kill_process(pid_value)
    if resultado is process_service.KillResult.OK:
        return {"status": "ok", "pid": pid_value, "message": "Proceso terminado"}

    status_code, detail = ERRORES[resultado]
    raise HTTPException(status_code=status_code, detail=detail)
