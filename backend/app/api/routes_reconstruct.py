import asyncio
import json
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pathlib import Path
from typing import Dict, List

from app.core.config import PROJECTS_DIR
from app.core.database import get_project_record, update_project_status
from app.pipeline.preprocessor import preprocess_image_directory
from app.pipeline.colmap_runner import ColmapRunner
from app.pipeline.mesh_extractor import MeshExtractor
from app.pipeline.gaussian_runner import GaussianRunner, check_gsplat_availability

router = APIRouter(prefix="/api/reconstruct", tags=["reconstruct"])

active_websockets: Dict[str, List[WebSocket]] = {}
active_jobs: set = set()


@router.get("/gsplat-status")
def gsplat_status():
    return check_gsplat_availability()


async def broadcast_log(project_id: str, message: str, stage: str = "", progress: int = 0):
    if project_id in active_websockets:
        payload = json.dumps({"project_id": project_id, "message": message, "stage": stage, "progress": progress})
        for ws in active_websockets[project_id]:
            try:
                await ws.send_text(payload)
            except Exception:
                pass


@router.websocket("/ws/{project_id}")
async def websocket_logs(websocket: WebSocket, project_id: str):
    await websocket.accept()
    if project_id not in active_websockets:
        active_websockets[project_id] = []
    active_websockets[project_id].append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in active_websockets.get(project_id, []):
            active_websockets[project_id].remove(websocket)


@router.post("/{project_id}/start")
async def start_reconstruction(project_id: str):
    p = get_project_record(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")
    if project_id in active_jobs:
        raise HTTPException(status_code=409, detail="A reconstruction job is already running for this project.")

    active_jobs.add(project_id)
    project_dir = PROJECTS_DIR / project_id
    asyncio.create_task(run_full_pipeline(project_id, project_dir))
    return {"status": "started", "message": "Multi-view 3D reconstruction pipeline initiated"}


async def run_full_pipeline(project_id: str, project_dir: Path):
    def log(msg, stage="", progress=0):
        print(f"[{project_id}] {msg}")
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(broadcast_log(project_id, msg, stage, progress))
        except RuntimeError:
            pass

    stages = {
        "preprocessing": "running",
        "sfm": "pending",
        "dense_mvs": "pending",
        "geometry_mesh": "pending",
        "gaussian_splatting": "pending",
    }
    update_project_status(project_id, status="processing", stages=stages)
    log("=== Commencing HAWKVISION Multi-View 3D Reconstruction ===", "preprocessing", 5)

    report: Dict[str, any] = {
        "uploaded_images": 0,
        "registered_images": 0,
        "registration_percentage": 0.0,
        "matched_image_pairs": 0,
        "sparse_3d_points": 0,
        "dense_3d_points": 0,
        "mesh_vertices": 0,
        "mesh_faces": 0,
        "texture_status": "Not started",
        "reconstruction_status": "Failed",
        "error": None,
    }

    try:
        uploads_dir = project_dir / "uploads"
        preproc_dir = project_dir / "preprocessed_images"

        # Phase 2: Ensure preprocessing & quality validation
        if uploads_dir.exists() and (not preproc_dir.exists() or len(list(preproc_dir.iterdir())) == 0):
            log("Running image validation & quality assessment...", "preprocessing", 15)
            pre_summary = preprocess_image_directory(uploads_dir, preproc_dir)
            report["uploaded_images"] = pre_summary["total_inputs"]
        else:
            valid_exts = {".jpg", ".jpeg", ".png"}
            uploaded_count = len([f for f in uploads_dir.iterdir() if f.suffix.lower() in valid_exts]) if uploads_dir.exists() else 0
            preproc_count = len([f for f in preproc_dir.iterdir() if f.suffix.lower() in valid_exts]) if preproc_dir.exists() else 0
            report["uploaded_images"] = max(uploaded_count, preproc_count)

        stages["preprocessing"] = "completed"
        stages["sfm"] = "running"
        update_project_status(project_id, status="processing", stages=stages)

        # Phase 3: COLMAP SfM
        is_video = (project_dir / "temp_video_frames").exists()
        colmap = ColmapRunner(project_dir, logger_callback=lambda m: log(m, "sfm", 30))
        sfm_res = colmap.run_sparse_reconstruction(is_video=is_video)

        report["uploaded_images"] = max(report["uploaded_images"], sfm_res["uploaded_images"])
        report["registered_images"] = sfm_res["registered_images"]
        report["registration_percentage"] = sfm_res["registration_percentage"]
        report["matched_image_pairs"] = sfm_res["matched_image_pairs"]
        report["sparse_3d_points"] = sfm_res["sparse_3d_points"]

        stages["sfm"] = "completed"
        stages["dense_mvs"] = "running"
        update_project_status(project_id, status="processing", stages=stages)

        # Phase 4: Dense Multi-View Reconstruction
        dense_res = colmap.run_dense_reconstruction()
        report["dense_3d_points"] = dense_res["dense_3d_points"]
        report["mvs_backend"] = dense_res["mvs_backend"]

        stages["dense_mvs"] = "completed"
        stages["geometry_mesh"] = "running"
        update_project_status(project_id, status="processing", stages=stages)

        # Phase 5 & 6: Architectural Mesh Generation & Multi-View Projection
        mesh_extractor = MeshExtractor(project_dir, logger_callback=lambda m: log(m, "geometry_mesh", 75))
        mesh_res = mesh_extractor.generate_architectural_mesh()
        report["mesh_vertices"] = mesh_res["mesh_vertices"]
        report["mesh_faces"] = mesh_res["mesh_faces"]
        report["mesh_connectivity"] = mesh_res["mesh_connectivity"]
        report["surface_completeness"] = mesh_res["surface_completeness"]
        report["texture_coverage"] = mesh_res["texture_coverage"]
        report["texture_status"] = mesh_res["texture_status"]
        report["has_walkable_floor"] = mesh_res["collision_info"]["has_walkable_floor"]

        stages["geometry_mesh"] = "completed"
        stages["gaussian_splatting"] = "running"
        update_project_status(project_id, status="processing", stages=stages)

        # Phase 7: Gaussian Splatting (separate photorealistic option if installed)
        gs = GaussianRunner(project_dir, logger_callback=lambda m: log(m, "gaussian_splatting", 90))
        gs_res = gs.run_training()
        report["gaussian_splatting_status"] = gs_res["status"]
        if gs_res.get("gaussian_count"):
            report["gaussian_count"] = gs_res["gaussian_count"]
        if gs_res["status"] in ("unavailable_dependency", "failed", "skipped"):
            report["gaussian_splatting_note"] = gs_res.get("reason", "")
            stages["gaussian_splatting"] = "skipped" if gs_res["status"] == "unavailable_dependency" else gs_res["status"]
        else:
            stages["gaussian_splatting"] = gs_res["status"]

        report["reconstruction_status"] = "Success"
        report_path = project_dir / "reconstruction_report.json"
        with open(report_path, "w") as rf:
            json.dump(report, rf, indent=2)

        update_project_status(project_id, status="completed", stages=stages, metrics=report)
        log("=== Multi-View 3D Reconstruction Completed Successfully! ===", "ready", 100)

    except Exception as e:
        report["reconstruction_status"] = "Failed"
        report["error"] = str(e)
        report_path = project_dir / "reconstruction_report.json"
        with open(report_path, "w") as rf:
            json.dump(report, rf, indent=2)

        for k, v in stages.items():
            if v == "running":
                stages[k] = "failed"
        update_project_status(project_id, status="failed", stages=stages, metrics=report)
        log(f"Reconstruction failed: {str(e)}", "error", 0)
    finally:
        active_jobs.discard(project_id)


@router.get("/{project_id}/report")
def get_reconstruction_report(project_id: str):
    project_dir = PROJECTS_DIR / project_id
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")
    report_file = project_dir / "reconstruction_report.json"
    if not report_file.exists():
        return {"reconstruction_status": "Pending"}
    with open(report_file, "r") as f:
        return json.load(f)


@router.get("/{project_id}/assets")
def get_project_assets(project_id: str):
    project_dir = PROJECTS_DIR / project_id
    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    glb_file = project_dir / "reconstructed_mesh.glb"
    mesh_ply = project_dir / "reconstructed_mesh.ply"
    dense_ply = project_dir / "dense.ply"
    sparse_ply = project_dir / "sparse.ply"
    splat_file = project_dir / "splat.ply"
    collision_file = project_dir / "collision_mesh.json"
    report_file = project_dir / "reconstruction_report.json"

    collision_data = None
    if collision_file.exists():
        with open(collision_file, "r") as f:
            collision_data = json.load(f)

    report_data = None
    if report_file.exists():
        with open(report_file, "r") as f:
            report_data = json.load(f)

    return {
        "has_glb": glb_file.exists(),
        "has_mesh_ply": mesh_ply.exists(),
        "has_dense_ply": dense_ply.exists(),
        "has_sparse_ply": sparse_ply.exists(),
        "has_splat": splat_file.exists(),
        "has_collision": collision_file.exists(),
        "glb_url": f"/data/projects/{project_id}/reconstructed_mesh.glb" if glb_file.exists() else None,
        "mesh_ply_url": f"/data/projects/{project_id}/reconstructed_mesh.ply" if mesh_ply.exists() else None,
        "dense_ply_url": f"/data/projects/{project_id}/dense.ply" if dense_ply.exists() else None,
        "sparse_ply_url": f"/data/projects/{project_id}/sparse.ply" if sparse_ply.exists() else None,
        "splat_url": f"/data/projects/{project_id}/splat.ply" if splat_file.exists() else None,
        "collision_data": collision_data,
        "report": report_data,
    }
