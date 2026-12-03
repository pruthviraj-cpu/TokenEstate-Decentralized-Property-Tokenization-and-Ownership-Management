from slowapi import Limiter
from slowapi.util import get_remote_address

from core.settings import get_settings

limiter = Limiter(key_func=get_remote_address, enabled=get_settings().app_env != "test")
