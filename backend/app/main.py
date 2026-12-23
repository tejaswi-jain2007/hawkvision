from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.core.config import DATA_DIR
from app.core.database import init_db
from app.api.routes_projects import router as projects_router
from app.api.routes_upload import router as upload_router
from app.api.routes_reconstruct import router as reconstruct_router
from app.api.routes_export import router as export_router

app = FastAPI(
    title="HAWKVISION Backend API",
    description="AI-Powered 3D Environment Reconstruction & Navigation Platform",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize SQLite database
init_db()

# Mount static files for scene assets (.ply, images, collision meshes)
DATA_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/data", StaticFiles(directory=str(DATA_DIR)), name="data")

# Register Routers
app.include_router(projects_router)
app.include_router(upload_router)
app.include_router(reconstruct_router)
app.include_router(export_router)

@app.get("/")
def root():
    return {
        "platform": "HAWKVISION",
        "version": "1.0.0",
        "status": "online",
        "description": "3D Environment Reconstruction & First-Person Exploration System"
    }
