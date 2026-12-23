from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from pathlib import Path
from typing import List
import shutil
import aiofiles

from app.core.config import PROJECTS_DIR
from app.core.database import get_project_record, update_project_status
from app.pipeline.preprocessor import preprocess_image_directory, extract_frames_from_video

router = APIRouter(prefix="/api/upload", tags=["upload"])

@router.post("/{project_id}/images")
async def upload_images(project_id: str, files: List[UploadFile] = File(...)):
    p = get_project_record(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")

    project_dir = PROJECTS_DIR / project_id
    upload_dir = project_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    saved_files = []
    for f in files:
        target_path = upload_dir / f.filename
        async with aiofiles.open(target_path, "wb") as out:
            content = await f.read()
            await out.write(content)
        saved_files.append(f.filename)

    # Trigger preprocessing on uploaded images
    preprocessed_dir = project_dir / "preprocessed_images"
    summary = preprocess_image_directory(upload_dir, preprocessed_dir)
    
    stages = p.get("stages", {})
    stages["preprocessing"] = "completed"
    
    metrics = p.get("metrics", {})
    metrics["preprocessing"] = summary
    
    update_project_status(
        project_id,
        status="preprocessed",
        stages=stages,
        metrics=metrics,
        image_count=summary["accepted"]
    )

    return {
        "message": f"Successfully uploaded {len(saved_files)} images",
        "preprocessing_summary": summary
    }

@router.post("/{project_id}/video")
async def upload_video(project_id: str, file: UploadFile = File(...), fps: float = Form(1.0)):
    p = get_project_record(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")

    project_dir = PROJECTS_DIR / project_id
    upload_dir = project_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    video_path = upload_dir / file.filename
    async with aiofiles.open(video_path, "wb") as out:
        content = await file.read()
        await out.write(content)

    # Frame extraction & preprocessing
    preprocessed_dir = project_dir / "preprocessed_images"
    summary = extract_frames_from_video(video_path, preprocessed_dir, fps_sample=fps)

    stages = p.get("stages", {})
    stages["preprocessing"] = "completed"
    
    metrics = p.get("metrics", {})
    metrics["video_extraction"] = summary

    update_project_status(
        project_id,
        status="preprocessed",
        stages=stages,
        metrics=metrics,
        image_count=summary["extracted_frames"]
    )

    return {
        "message": f"Extracted {summary['extracted_frames']} frames from video",
        "extraction_summary": summary
    }

