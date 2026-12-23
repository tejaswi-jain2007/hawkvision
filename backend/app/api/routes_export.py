import zipfile
import io
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from app.core.config import PROJECTS_DIR
from app.core.database import get_project_record

router = APIRouter(prefix="/api/export", tags=["export"])


@router.get("/{project_id}/manifest")
def get_export_manifest(project_id: str):
    p = get_project_record(project_id)
    if not p:
        raise HTTPException(status_code=404, detail="Project not found")

    p_dir = PROJECTS_DIR / project_id
    glb_file = p_dir / "reconstructed_mesh.glb"
    mesh_ply = p_dir / "reconstructed_mesh.ply"
    dense_ply = p_dir / "dense.ply"
    sparse_ply = p_dir / "sparse.ply"
    splat_file = p_dir / "splat.ply"
    collision_file = p_dir / "collision_mesh.json"
    poses_file = p_dir / "camera_poses.json"

    return {
        "project_id": project_id,
        "name": p["name"],
        "assets": {
            "model_glb": {
                "available": glb_file.exists(),
                "size_bytes": glb_file.stat().st_size if glb_file.exists() else 0,
                "url": f"/api/export/{project_id}/download/glb",
            },
            "mesh_ply": {
                "available": mesh_ply.exists(),
                "size_bytes": mesh_ply.stat().st_size if mesh_ply.exists() else 0,
                "url": f"/api/export/{project_id}/download/mesh",
            },
            "dense_ply": {
                "available": dense_ply.exists(),
                "size_bytes": dense_ply.stat().st_size if dense_ply.exists() else 0,
                "url": f"/api/export/{project_id}/download/dense",
            },
            "sparse_ply": {
                "available": sparse_ply.exists(),
                "size_bytes": sparse_ply.stat().st_size if sparse_ply.exists() else 0,
                "url": f"/api/export/{project_id}/download/sparse",
            },
            "collision_json": {
                "available": collision_file.exists(),
                "size_bytes": collision_file.stat().st_size if collision_file.exists() else 0,
                "url": f"/api/export/{project_id}/download/collision",
            },
            "camera_poses": {
                "available": poses_file.exists(),
                "size_bytes": poses_file.stat().st_size if poses_file.exists() else 0,
                "url": f"/api/export/{project_id}/download/poses",
            },
            "full_bundle_zip": {
                "available": True,
                "url": f"/api/export/{project_id}/download/bundle",
            },
        },
    }


@router.get("/{project_id}/download/{asset_type}")
def download_asset(project_id: str, asset_type: str):
    p_dir = PROJECTS_DIR / project_id
    if not p_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    file_map = {
        "glb": ("reconstructed_mesh.glb", f"{project_id}_architectural_mesh.glb", "model/gltf-binary"),
        "mesh": ("reconstructed_mesh.ply", f"{project_id}_architectural_mesh.ply", "application/octet-stream"),
        "dense": ("dense.ply", f"{project_id}_dense_cloud.ply", "application/octet-stream"),
        "sparse": ("sparse.ply", f"{project_id}_sparse_cloud.ply", "application/octet-stream"),
        "collision": ("collision_mesh.json", f"{project_id}_collision_boundaries.json", "application/json"),
        "poses": ("camera_poses.json", f"{project_id}_camera_poses.json", "application/json"),
        "report": ("reconstruction_report.json", f"{project_id}_reconstruction_report.json", "application/json"),
    }

    if asset_type in file_map:
        fname, dl_name, mime = file_map[asset_type]
        f = p_dir / fname
        if not f.exists():
            raise HTTPException(404, f"Asset {fname} not found")
        return FileResponse(f, filename=dl_name, media_type=mime)

    if asset_type == "bundle":
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for item in [
                "reconstructed_mesh.glb",
                "reconstructed_mesh.ply",
                "dense.ply",
                "sparse.ply",
                "collision_mesh.json",
                "camera_poses.json",
                "reconstruction_report.json",
            ]:
                p = p_dir / item
                if p.exists():
                    zf.write(p, arcname=item)
        zip_buffer.seek(0)
        return StreamingResponse(
            zip_buffer,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename={project_id}_hawkvision_full_bundle.zip"},
        )

    raise HTTPException(status_code=400, detail="Invalid asset type")
