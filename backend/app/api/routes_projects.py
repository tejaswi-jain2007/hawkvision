from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import uuid
from typing import Optional, List, Dict, Any
from app.core.database import create_project_record, get_all_projects, get_project_record
from app.core.config import PROJECTS_DIR

router = APIRouter(prefix="/api/projects", tags=["projects"])

class ProjectCreateRequest(BaseModel):
    name: str
    environment_type: str = "interior" # "interior", "exterior", "combined"

@router.get("/")
def list_projects():
    return get_all_projects()

@router.post("/")
def create_project(req: ProjectCreateRequest):
    project_id = str(uuid.uuid4())[:8]
    project_dir = PROJECTS_DIR / project_id
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "uploads").mkdir(exist_ok=True)
    (project_dir / "preprocessed_images").mkdir(exist_ok=True)
    
    record = create_project_record(project_id, req.name, req.environment_type)
    return record

@router.get("/{project_id}")
def get_project(project_id: str):
    p = get_project_record(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    return p

