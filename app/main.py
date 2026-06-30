from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.routes import health, scanner, watchlist

app = FastAPI(title="trading_system_v1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(scanner.router)
app.include_router(watchlist.router)

# Static dashboard — served last so API routes take priority
app.mount("/", StaticFiles(directory="app/static", html=True), name="static")
