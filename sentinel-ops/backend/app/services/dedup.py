from app.redis_client import client

DEDUP_TTL_SECONDS=60*60*24

def _key(source:str,external_id:str)->str:
    return f"dedup:{source}:{external_id}"

def claim(source:str,external_id:str)->bool:
    """Take the lock if it is free. True means this caller is the first."""
    return bool(client.set(_key(source,external_id),"1",nx=True,ex=DEDUP_TTL_SECONDS))

def release(source:str,external_id:str)->None:
    """Drop the lock so a failed insert can be retried."""
    client.delete(_key(source,external_id))