from fastapi import APIRouter, UploadFile, File, HTTPException, status, Response, Depends
import uuid
from pathlib import Path
import logging
from app.auth_deps import get_current_user
from app.models.user import User

# Setup logger
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/uploads", tags=["uploads"])

MAX_UPLOAD_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
CHUNK_SIZE = 1024 * 64  # 64 KB
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


def _is_valid_image_magic_bytes(header: bytes, file_ext: str) -> bool:
    """Validate basic image file signature (magic bytes)."""
    if file_ext in {".jpg", ".jpeg"}:
        return header.startswith(b"\xff\xd8\xff")
    if file_ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if file_ext == ".gif":
        return header.startswith(b"GIF87a") or header.startswith(b"GIF89a")
    if file_ext == ".webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False

# Directorio base para subidas (relativo a backend/)
# Usamos ruta absoluta para evitar ambigüedades
BASE_DIR = Path(__file__).resolve().parent.parent.parent
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@router.get("/{filename}")
async def get_uploaded_file(filename: str):
    """
    Servir archivos subidos manualmente.
    Leyendo en memoria para evitar problemas de locking/streaming en Docker Windows.
    """
    if "/" in filename or "\\" in filename or ".." in filename or Path(filename).name != filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nombre de archivo inválido")

    upload_root = UPLOAD_DIR.resolve()
    file_path = (UPLOAD_DIR / filename).resolve()
    if not file_path.is_relative_to(upload_root):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nombre de archivo inválido")

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Archivo no encontrado")
    
    # Lectura síncrona simple para máxima compatibilidad
    try:
        with open(file_path, "rb") as f:
            data = f.read()
        
        # Determinar content type básico
        content_type = "application/octet-stream"
        suffix = file_path.suffix.lower()
        if suffix in [".png"]:
            content_type = "image/png"
        elif suffix in [".jpg", ".jpeg"]:
            content_type = "image/jpeg"
        elif suffix in [".webp"]:
            content_type = "image/webp"
        elif suffix in [".gif"]:
            content_type = "image/gif"
            
        return Response(content=data, media_type=content_type)
    except Exception as e:
        logger.error(f"Error leyendo archivo subido: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Error al leer el archivo")

@router.post("/", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """
    Subir una imagen y obtener su URL (requiere autenticación, máx 5 MB).
    """
    logger.debug(f"Upload request received from user_id={current_user.id}, filename={file.filename}")
    
    try:
        if not file.filename:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nombre de archivo requerido"
            )

        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Formato de archivo no permitido. Use imágenes (jpg, png, webp, gif)"
            )

        if file.content_type not in ALLOWED_CONTENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tipo MIME no permitido. Use imágenes (jpg, png, webp, gif)"
            )

        # Leer en chunks verificando límite de tamaño
        chunks = []
        total_size = 0
        while True:
            chunk = await file.read(CHUNK_SIZE)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > MAX_UPLOAD_SIZE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Archivo excede el límite de 5MB"
                )
            chunks.append(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El archivo está vacío"
            )

        content = b"".join(chunks)
        if not _is_valid_image_magic_bytes(content[:16], file_ext):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El contenido del archivo no corresponde a una imagen válida"
            )

        # Generar nombre único
        unique_filename = f"{uuid.uuid4()}{file_ext}"
        file_path = UPLOAD_DIR / unique_filename

        # Guardar archivo
        with file_path.open("wb") as buffer:
            buffer.write(content)
        
        logger.info(f"File uploaded: {unique_filename} ({total_size} bytes) by user_id={current_user.id}")
        
        return {
            "url": f"/uploads/{unique_filename}",
            "filename": unique_filename
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al subir archivo: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al subir archivo"
        )

