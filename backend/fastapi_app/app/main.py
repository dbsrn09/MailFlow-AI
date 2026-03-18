from fastapi import FastAPI

from .routers import actions, analyze, health, webhook_gmail

app = FastAPI(title="Mailflow AI - FastAPI", version="0.1.0")

app.include_router(health.router)
app.include_router(analyze.router)
app.include_router(webhook_gmail.router)
app.include_router(actions.router)

