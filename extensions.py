"""Shared Flask extensions."""
import os
from flask_socketio import SocketIO
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

_origins = [item.strip() for item in os.getenv("SOCKETIO_ALLOWED_ORIGINS", "").split(",") if item.strip()]
socketio = SocketIO(cors_allowed_origins=_origins or "*")
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, default_limits=[])
