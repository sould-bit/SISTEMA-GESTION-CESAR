import logging
from urllib.parse import parse_qs
import socketio
from typing import Any, Dict, Optional
from app.utils.security import decode_access_token
from app.core.redis import is_token_revoked

logger = logging.getLogger(__name__)

CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

# Initialize Socket.IO server (Async)
sio = socketio.AsyncServer(
    async_mode='asgi',
    cors_allowed_origins=CORS_ALLOWED_ORIGINS,
    logger=False,
    engineio_logger=False
)

@sio.event
async def connect(sid: str, environ: Dict[str, Any], auth: Optional[Dict[str, Any]] = None):
    """
    Handle new WebSocket connection.
    Authenticates user via python-jose JWT and assigns them to tenant/branch Rooms.
    """
    logger.debug(f"SocketIO Connect attempt: {sid}")
    
    # 1. Extract Token
    token = None
    if auth and 'token' in auth:
        token = auth['token']
    else:
        query_string = environ.get('QUERY_STRING', '')
        if 'token=' in query_string:
            params = parse_qs(query_string)
            values = params.get('token')
            if values:
                token = values[0]

    if not token:
        logger.warning(f"SocketIO rejected (no token): {sid}")
        return False

    # 2. Validate Token (unified python-jose + revocation check)
    try:
        payload = decode_access_token(token)
        if not payload:
            logger.warning(f"SocketIO rejected (invalid token): {sid}")
            return False

        token_type = payload.get("type")
        if token_type in {"refresh", "customer"}:
            logger.warning(f"SocketIO rejected (invalid token type '{token_type}'): {sid}")
            return False

        jti = payload.get("jti")
        if jti and await is_token_revoked(jti):
            logger.warning(f"SocketIO rejected (revoked token): {sid}")
            return False

        user_id = payload.get("user_id") or payload.get("sub")
        company_id = payload.get("company_id")
        branch_id = payload.get("branch_id")
        role = payload.get("role_code") or payload.get("role")
        
        if not user_id or not company_id:
            logger.warning(f"SocketIO rejected (missing claims): {sid}")
            return False

        # 3. Store Session Data
        await sio.save_session(sid, {
            "user_id": user_id,
            "company_id": company_id,
            "branch_id": branch_id,
            "role": role
        })

        # 4. Join Rooms
        await sio.enter_room(sid, f"company_{company_id}")
        
        if branch_id:
            await sio.enter_room(sid, f"branch_{branch_id}")
            if role:
                await sio.enter_room(sid, f"role_{role}_{branch_id}")

        logger.info(f"SocketIO authenticated: sid={sid}, user={user_id}, company={company_id}, role={role}")
        return True

    except Exception as e:
        logger.error(f"SocketIO connection error for {sid}: {e}")
        return False

@sio.event
async def disconnect(sid: str):
    """Handle disconnection"""
    logger.debug(f"SocketIO Disconnect: {sid}")
