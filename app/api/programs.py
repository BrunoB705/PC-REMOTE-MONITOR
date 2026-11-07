import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_api_key
from app.services import program_service

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_api_key)])

CONFIG_ERROR = "Configuración de programas inválida"

# LaunchResult -> (código HTTP, mensaje al cliente)
ERRORES = {
    program_service.LaunchResult.NOT_FOUND: (404, "Programa no encontrado"),
    program_service.LaunchResult.UNAVAILABLE: (409, "El programa no está disponible"),
    program_service.LaunchResult.FAILED: (500, "No se pudo iniciar el programa"),
}


@router.get("/api/programs")
def get_programs():
    try:
        programas = program_service.list_programs()
    except program_service.ProgramConfigError as exc:
        # Una configuración rota no puede confundirse con un catálogo vacío.
        logger.error("Configuración de programas inválida al listar: %s", exc)
        raise HTTPException(status_code=500, detail=CONFIG_ERROR) from exc

    return {"programs": programas, "count": len(programas)}


@router.post("/api/programs/{alias}/launch")
def launch_program(alias: str):
    # Se carga antes de lanzar para conocer el nombre visible y responder con él.
    try:
        programas = program_service.load_programs()
    except program_service.ProgramConfigError as exc:
        logger.error("Configuración de programas inválida al lanzar '%s': %s", alias, exc)
        raise HTTPException(status_code=500, detail=CONFIG_ERROR) from exc

    resultado = program_service.launch_program(alias)

    if resultado is program_service.LaunchResult.OK:
        entrada = programas.get(alias)
        nombre = entrada.name if entrada else alias
        return {"status": "ok", "alias": alias, "message": f"Se inició {nombre}"}

    status_code, detail = ERRORES[resultado]
    raise HTTPException(status_code=status_code, detail=detail)
