import logging 
import redis
from app.config import settings

logger=logging.getLogger(__name__)
client = redis.Redis.from_url(settings.redis_url,decode_responses=True)

def check_redis()->tuple[str,str|None]:
    """Return ("ok", None) or ("down", error message). Never raises."""
    try:
        if client.ping():
            return "ok",None
        return "down", "Redis ping failed"
    except Exception as e:
        logger.warning("redis health check failed: %s", e)
        return "down",str(e)