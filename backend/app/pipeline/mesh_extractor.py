import json
from pathlib import Path
from typing import Dict, Any, Callable, Optional, List
import numpy as np
import cv2
from PIL import Image
import open3d as o3d
import trimesh
import pycolmap
from app.pipeline.preprocessor import estimate_sky_mask


class MeshExtractor:
    """
    Phase 2 Sections 3 & 4: Architectural Mesh Generation & Multi-View UV Texture Mapping.
    - Cleans dense point cloud (statistical + radius + DBSCAN) while preserving outward normals
    - Poisson Surface Reconstruction + low-density trimming + disconnected fragment removal
    - True per-face best-view UV texture projection from undistorted COLMAP cameras (sky-masked)
    - Exports textured multi-material GLB (Y-up Three.js frame) and vertex-colored PLY
    - Computes mesh connectivity, surface completeness, texture coverage, and walkable floor bounds
    """

    def __init__(self, project_dir: Path, logger_callback: Optional[Callable[[str], None]] = None):
        self.project_dir = project_dir
        self.collision_json = project_dir / "collision_mesh.json"
        self.logger = logger_callback or (lambda msg: print(f"[MESH] {msg}"))

    def generate_architectural_mesh(self) -> Dict[str, Any]:
        dense_ply = self.project_dir / "dense.ply"
        if not dense_ply.exists():
            raise RuntimeError("dense.ply not found. Dense reconstruction must complete before meshing.")

        self.logger("Loading dense point cloud for architectural meshing...")
        pcd = o3d.io.read_point_cloud(str(dense_ply))
        if len(pcd.points) < 200:
            raise RuntimeError(f"Dense point cloud too sparse ({len(pcd.points)} points) for surface meshing.")

        # 1. Remove isolated noise & tiny floating point clusters
        pcd, _ = pcd.remove_statistical_outlier(nb_neighbors=24, std_ratio=1.8)
        labels = np.array(pcd.cluster_dbscan(eps=0.35, min_points=25, print_progress=False))
        if len(labels) > 0 and np.max(labels) >= 0:
            unique, counts = np.unique(labels[labels >= 0], return_counts=True)
            max_count = np.max(counts)
            keep_clusters = set(unique[counts >= max(30, int(max_count * 0.03))])
            keep_indices = [i for i, lbl in enumerate(labels) if lbl in keep_clusters]
            if len(keep_indices) >= 200:
                pcd = pcd.select_by_index(keep_indices)

        self.logger(f"Cleaned dense cloud: {len(pcd.points)} points remaining.")

        if not pcd.has_normals():
            pcd.estimate_normals(search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=0.2, max_nn=30))
            pcd.orient_normals_towards_camera_location(np.array([0.0, 0.0, 0.0]))

        # 2. Poisson Surface Reconstruction
        self.logger("Running Open3D Poisson Surface Reconstruction (depth=9)...")
        mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
            pcd, depth=9, linear_fit=True
        )
        densities = np.asarray(densities)

        # Trim low-density extrapolated vertices to prevent bloated bubbles
        density_thresh = np.quantile(densities, 0.20)
        mesh.remove_vertices_by_mask(densities < density_thresh)
        mesh.remove_unreferenced_vertices()
        mesh.remove_degenerate_triangles()
        mesh.remove_duplicated_triangles()

        # 3. Remove small disconnected floating triangle fragments
        tri_clusters, cluster_n_tris, _ = mesh.cluster_connected_triangles()
        tri_clusters = np.asarray(tri_clusters)
        cluster_n_tris = np.asarray(cluster_n_tris)
        if len(cluster_n_tris) > 0:
            total_tris = int(np.sum(cluster_n_tris))
            min_tris = max(150, int(total_tris * 0.02))
            remove_mask = cluster_n_tris[tri_clusters] < min_tris
            mesh.remove_triangles_by_mask(remove_mask)
            mesh.remove_unreferenced_vertices()

        # Simplify while preserving architectural edges
        if len(mesh.triangles) > 65000:
            mesh = mesh.simplify_quadric_decimation(target_number_of_triangles=65000)

        mesh.compute_vertex_normals()
        mesh.compute_triangle_normals()

        num_verts = len(mesh.vertices)
        num_faces = len(mesh.triangles)
        if num_verts == 0 or num_faces == 0:
            raise RuntimeError("Mesh generation produced 0 vertices or faces.")

        # Recompute connectivity metrics after cleanup
        _, post_cluster_tris, _ = mesh.cluster_connected_triangles()
        post_cluster_tris = np.asarray(post_cluster_tris)
        n_components = len(post_cluster_tris)
        largest_pct = round(float(np.max(post_cluster_tris) / num_faces * 100.0), 1) if n_components > 0 else 0.0
        mesh_connectivity = f"{n_components} component(s) (largest: {largest_pct}%)"

        # Compute surface completeness: fraction of dense points within 0.20m of mesh vertices
        mesh_pcd = o3d.geometry.PointCloud()
        mesh_pcd.points = mesh.vertices
        dists = np.asarray(pcd.compute_point_cloud_distance(mesh_pcd))
        surface_completeness = round(float(np.mean(dists < 0.25) * 100.0), 1)

        self.logger(
            f"Architectural mesh: {num_verts} vertices, {num_faces} faces | "
            f"Connectivity: {mesh_connectivity} | Completeness: {surface_completeness}%"
        )

        # 4. Multi-View UV Texture Projection & GLB Export
        glb_path = self.project_dir / "reconstructed_mesh.glb"
        mesh_ply = self.project_dir / "reconstructed_mesh.ply"

        # Compute Y-up alignment transform & centering shift
        T_colmap_to_yup = np.array([
            [1.0,  0.0,  0.0, 0.0],
            [0.0, -1.0,  0.0, 0.0],
            [0.0,  0.0, -1.0, 0.0],
            [0.0,  0.0,  0.0, 1.0],
        ])
        mesh_yup_tmp = o3d.geometry.TriangleMesh(mesh)
        mesh_yup_tmp.transform(T_colmap_to_yup)
        verts_yup = np.asarray(mesh_yup_tmp.vertices)
        center_xz = np.mean(verts_yup, axis=0)
        min_y = float(np.min(verts_yup[:, 1]))
        shift_yup = np.array([-center_xz[0], -min_y, -center_xz[2]])

        texture_coverage_pct, texture_status = self._build_textured_glb_and_ply(
            mesh, T_colmap_to_yup, shift_yup, glb_path, mesh_ply
        )

        # 5. Extract real collision boundaries & check walkable floor via RANSAC
        mesh_yup_tmp.translate(shift_yup)
        collision_info = self._extract_real_colliders(mesh_yup_tmp)

        return {
            "status": "completed",
            "mesh_ply": str(mesh_ply),
            "mesh_glb": str(glb_path),
            "mesh_vertices": num_verts,
            "mesh_faces": num_faces,
            "mesh_connectivity": mesh_connectivity,
            "surface_completeness": surface_completeness,
            "texture_coverage": texture_coverage_pct,
            "texture_status": texture_status,
            "collision_info": collision_info,
        }

    def _build_textured_glb_and_ply(
        self,
        mesh: o3d.geometry.TriangleMesh,
        T_colmap_to_yup: np.ndarray,
        shift_yup: np.ndarray,
        glb_path: Path,
        mesh_ply: Path,
    ):
        """
        Phase 2 Section 4: Per-face best-view projective UV texture mapping.
        - Selects the best front-facing undistorted COLMAP photograph per triangle face
        - Masks out sky pixels so sky is never projected onto building walls
        - Builds a multi-material textured GLB scene with exact UVs per camera view
        - Marks uncovered faces honestly with neutral gray
        """
        dense_sparse = self.project_dir / "colmap" / "dense" / "sparse"
        undist_dir = self.project_dir / "colmap" / "dense" / "images"

        verts = np.asarray(mesh.vertices)
        faces = np.asarray(mesh.triangles)
        face_normals = np.asarray(mesh.triangle_normals)
        n_faces = len(faces)

        # Compute face centroids
        v0 = verts[faces[:, 0]]
        v1 = verts[faces[:, 1]]
        v2 = verts[faces[:, 2]]
        centroids = (v0 + v1 + v2) / 3.0

        best_cam_idx = np.full(n_faces, -1, dtype=np.int32)
        best_score = np.full(n_faces, -1.0, dtype=np.float32)

        cam_entries = []
        if dense_sparse.exists() and undist_dir.exists():
            rec = pycolmap.Reconstruction(str(dense_sparse))
            for _, image in rec.images.items():
                if not image.has_pose:
                    continue
                img_path = undist_dir / image.name
                if not img_path.exists():
                    continue
                bgr = cv2.imread(str(img_path))
                if bgr is None:
                    continue
                h, w = bgr.shape[:2]
                fg_mask, _ = estimate_sky_mask(bgr)
                cam = rec.cameras[image.camera_id]
                K = cam.calibration_matrix()
                cam_from_world = image.cam_from_world() if callable(image.cam_from_world) else image.cam_from_world
                R = cam_from_world.rotation.matrix()
                t = cam_from_world.translation
                cam_center = -R.T @ t

                cam_idx = len(cam_entries)
                cam_entries.append({
                    "name": image.name,
                    "bgr": bgr,
                    "fg_mask": fg_mask,
                    "h": h,
                    "w": w,
                    "K": K,
                    "R": R,
                    "t": t,
                    "cam_center": cam_center,
                })

                fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]

                # Project centroids & check bounds + sky mask
                c_cam = (R @ centroids.T + t.reshape(3, 1)).T
                zc = c_cam[:, 2]
                in_front = zc > 0.25

                uc = np.round(fx * (c_cam[:, 0] / np.maximum(zc, 1e-4)) + cx).astype(np.int32)
                vc = np.round(fy * (c_cam[:, 1] / np.maximum(zc, 1e-4)) + cy).astype(np.int32)
                in_bounds = in_front & (uc >= 2) & (uc < w - 2) & (vc >= 2) & (vc < h - 2)

                # Sky check at centroid
                non_sky = np.zeros(n_faces, dtype=bool)
                valid_idx = np.where(in_bounds)[0]
                if len(valid_idx) > 0:
                    non_sky[valid_idx] = fg_mask[vc[valid_idx], uc[valid_idx]] > 0

                # Front-facing angle check
                view_dirs = cam_center.reshape(1, 3) - centroids
                view_dists = np.linalg.norm(view_dirs, axis=1, keepdims=True) + 1e-6
                view_dirs = view_dirs / view_dists
                cos_angle = np.sum(face_normals * view_dirs, axis=1)

                # Score prefers head-on views closer to the camera
                score = np.where(
                    in_bounds & non_sky & (cos_angle > 0.10),
                    (cos_angle ** 2) / np.maximum(zc, 0.5),
                    -1.0
                )
                better = score > best_score
                best_score[better] = score[better]
                best_cam_idx[better] = cam_idx

        covered_faces = int(np.sum(best_cam_idx >= 0))
        coverage_pct = round(float(covered_faces / max(1, n_faces) * 100.0), 1)
        self.logger(f"Multi-view UV projection covered {covered_faces}/{n_faces} faces ({coverage_pct}%).")

        # Build vertex colors for PLY export
        vert_colors = np.full((len(verts), 3), 0.65, dtype=np.float64)
        for cam_idx, ce in enumerate(cam_entries):
            f_mask = best_cam_idx == cam_idx
            if not np.any(f_mask):
                continue
            v_indices = np.unique(faces[f_mask].flatten())
            pts_cam = (ce["R"] @ verts[v_indices].T + ce["t"].reshape(3, 1)).T
            z = np.maximum(pts_cam[:, 2], 1e-4)
            fx, fy, cx, cy = ce["K"][0, 0], ce["K"][1, 1], ce["K"][0, 2], ce["K"][1, 2]
            u = np.clip(np.round(fx * (pts_cam[:, 0] / z) + cx).astype(np.int32), 0, ce["w"] - 1)
            v = np.clip(np.round(fy * (pts_cam[:, 1] / z) + cy).astype(np.int32), 0, ce["h"] - 1)
            rgb = cv2.cvtColor(ce["bgr"], cv2.COLOR_BGR2RGB)[v, u].astype(np.float64) / 255.0
            vert_colors[v_indices] = rgb

        mesh.vertex_colors = o3d.utility.Vector3dVector(vert_colors)
        o3d.io.write_triangle_mesh(str(mesh_ply), mesh)

        # Build Y-up vertices for GLB scene
        verts_h = np.hstack([verts, np.ones((len(verts), 1))])
        verts_yup = (T_colmap_to_yup @ verts_h.T).T[:, :3] + shift_yup

        scene = trimesh.Scene()

        # Add one textured submesh per camera view
        for cam_idx, ce in enumerate(cam_entries):
            f_mask = best_cam_idx == cam_idx
            if not np.any(f_mask):
                continue
            sub_faces = faces[f_mask]
            unique_v, inverse = np.unique(sub_faces.flatten(), return_inverse=True)
            sub_verts_yup = verts_yup[unique_v]
            sub_verts_colmap = verts[unique_v]
            remapped_faces = inverse.reshape(-1, 3)

            # Projective UV coordinates in [0, 1]
            pts_cam = (ce["R"] @ sub_verts_colmap.T + ce["t"].reshape(3, 1)).T
            z = np.maximum(pts_cam[:, 2], 1e-4)
            fx, fy, cx, cy = ce["K"][0, 0], ce["K"][1, 1], ce["K"][0, 2], ce["K"][1, 2]
            u_norm = np.clip((fx * (pts_cam[:, 0] / z) + cx) / float(ce["w"]), 0.0, 1.0)
            v_norm = np.clip(1.0 - (fy * (pts_cam[:, 1] / z) + cy) / float(ce["h"]), 0.0, 1.0)
            uvs = np.column_stack([u_norm, v_norm])

            # Resize texture to max 1024px wide for fast WebGL rendering
            rgb_full = cv2.cvtColor(ce["bgr"], cv2.COLOR_BGR2RGB)
            pil_tex = Image.fromarray(rgb_full)
            if pil_tex.width > 1024:
                new_h = int(pil_tex.height * (1024.0 / pil_tex.width))
                pil_tex = pil_tex.resize((1024, new_h), Image.Resampling.LANCZOS)

            mat = trimesh.visual.material.PBRMaterial(
                name=f"cam_{cam_idx}",
                baseColorTexture=pil_tex,
                roughnessFactor=0.85,
                metallicFactor=0.05,
            )
            visual = trimesh.visual.TextureVisuals(uv=uvs, material=mat)
            sub_mesh = trimesh.Trimesh(
                vertices=sub_verts_yup,
                faces=remapped_faces,
                visual=visual,
                process=False,
            )
            scene.add_geometry(sub_mesh, node_name=f"view_{cam_idx}")

        # Add uncovered faces honestly in neutral gray
        uncovered_mask = best_cam_idx < 0
        if np.any(uncovered_mask):
            unc_faces = faces[uncovered_mask]
            unique_v, inverse = np.unique(unc_faces.flatten(), return_inverse=True)
            sub_verts_yup = verts_yup[unique_v]
            remapped_faces = inverse.reshape(-1, 3)
            mat_unc = trimesh.visual.material.PBRMaterial(
                name="uncovered_surface",
                baseColorFactor=[155, 160, 168, 255],
                roughnessFactor=0.9,
                metallicFactor=0.0,
            )
            unc_mesh = trimesh.Trimesh(
                vertices=sub_verts_yup,
                faces=remapped_faces,
                visual=trimesh.visual.TextureVisuals(material=mat_unc),
                process=False,
            )
            scene.add_geometry(unc_mesh, node_name="uncovered")

        scene.export(str(glb_path))
        self.logger(f"Exported multi-view textured GLB to {glb_path.name}")

        status = f"textured_multiview ({coverage_pct}% face coverage)" if coverage_pct >= 30.0 else f"incomplete ({coverage_pct}% face coverage)"
        return coverage_pct, status

    def _extract_real_colliders(self, mesh_yup: o3d.geometry.TriangleMesh) -> Dict[str, Any]:
        verts = np.asarray(mesh_yup.vertices)
        min_b = verts.min(axis=0)
        max_b = verts.max(axis=0)

        pcd_tmp = o3d.geometry.PointCloud()
        pcd_tmp.points = o3d.utility.Vector3dVector(verts)
        has_walkable_floor = False
        floor_y = float(min_b[1])

        if len(verts) >= 200:
            plane_model, inliers = pcd_tmp.segment_plane(distance_threshold=0.08, ransac_n=3, num_iterations=500)
            _, b, _, _ = plane_model
            if abs(b) > 0.85 and len(inliers) > max(50, int(len(verts) * 0.05)):
                floor_pts = verts[inliers]
                if float(np.mean(floor_pts[:, 1])) < float(min_b[1] + (max_b[1] - min_b[1]) * 0.35):
                    has_walkable_floor = True
                    floor_y = float(np.median(floor_pts[:, 1]))

        center = ((min_b + max_b) / 2.0).tolist()
        size = (max_b - min_b).tolist()

        collision_data = {
            "has_walkable_floor": has_walkable_floor,
            "room_bounds": {
                "min": [round(float(x), 3) for x in min_b],
                "max": [round(float(x), 3) for x in max_b],
            },
            "walkable_floor": {
                "y": round(floor_y, 3),
                "player_eye_height": 1.65,
                "player_radius": 0.35,
            },
            "colliders": [
                {
                    "type": "structure",
                    "name": "Reconstructed Structure Bounds",
                    "box": {
                        "center": [round(float(x), 3) for x in center],
                        "size": [round(float(x), 3) for x in size],
                    },
                }
            ],
        }

        with open(self.collision_json, "w") as f:
            json.dump(collision_data, f, indent=2)

        return {
            "has_walkable_floor": has_walkable_floor,
            "bounds": collision_data["room_bounds"],
        }
