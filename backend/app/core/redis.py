from redis.asyncio import Redis, from_url
from app.config import settings
import logging

logger = logging.getLogger(__name__)

async def get_redis_client() -> Redis:
    """
    Retorna una instancia de cliente Redis asíncrono.
    """
    try:
        # from_url maneja el pool de conexiones internamente
        return from_url(
            settings.REDIS_URL,
            encoding="utf-8", 
            decode_responses=True
        )
    except Exception as e:
        logger.error(f"❌ Error conectando a Redis: {e}")
        raise e


async def revoke_token(jti: str, ttl_seconds: int) -> bool:
    """Marca un token JWT (por jti) como revocado en Redis."""
    if not jti or ttl_seconds <= 0:
        return False
    try:
        client = await get_redis_client()
        try:
            await client.setex(f"jwt:revoked:{jti}", ttl_seconds, "1")
            return True
        finally:
            await client.aclose()
    except Exception as e:
        logger.warning(f"⚠️ No se pudo revocar token en Redis (fail-open): {e}")
        return False


async def is_token_revoked(jti: str) -> bool:
    """Verifica si un token JWT (por jti) fue revocado en Redis."""
    if not jti:
        return False
    try:
        client = await get_redis_client()
        try:
            result = await client.exists(f"jwt:revoked:{jti}")
            return bool(result)
        finally:
            await client.aclose()
    except Exception as e:
        logger.warning(f"⚠️ No se pudo verificar revocación en Redis (fail-open): {e}")
        return False
