from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app.db import check_postgres
from app.redis_client import check_redis
from app.routes.incidents import router as incidents_router
from app.routes.webhooks import router as webhooks_router
from app.routes.hubspot import router as hubspot_router
from app.routes.approvals import router as approvals_router

app=FastAPI(title="SentinelOps AI")
app.include_router(incidents_router)
app.include_router(webhooks_router)
app.include_router(hubspot_router)
app.include_router(approvals_router)

@app.get("/health")
def health_check()->JSONResponse:
    postgres,postgres_error=check_postgres()
    redis_status,redis_error=check_redis()
    healthy=postgres=="ok" and redis_status=="ok"

    body:dict[str,str]={
        "status": "ok" if healthy else "down",
        "postgres":postgres,
        "redis":redis_status,
    }
    if postgres_error:
        body["postgres_error"]=postgres_error
    if redis_error:
        body["redis_error"]=redis_error
    return JSONResponse(content=body,status_code=200 if healthy else 503)