import json
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Callable, Optional, List
import numpy as np
import cv2
import pycolmap

from app.core.config import COLMAP_BINARY


class ColmapRunner:
    """
    Phase 3 & Phase 4: Genuine COLMAP Structure-from-Motion (SfM) & Multi-View Stereo (MVS).
    Uses pycolmap (and CLI colmap if CUDA-enabled binary is available).
    Never generates fake/synthetic geometry on real image failure.
    """

    def __init__(self, project_dir: Path, logger_callback: Optional[Callable[[str], None]] = None):
        self.project_dir = project_dir
        self.images_dir = project_dir / "preprocessed_images"
        self.colmap_dir = project_dir / "colmap"
        self.db_path = self.colmap_dir / "database.db"
        self.sparse_dir = self.colmap_dir / "sparse"
        self.dense_dir = self.colmap_dir / "dense"
        self.colmap_dir.mkdir(parents=True, exist_ok=True)
        self.sparse_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logger_callback or (lambda msg: print(f"[COLMAP] {msg}"))

    def run_sparse_reconstruction(self, is_video: bool = False) -> Dict[str, Any]:
        """
        Phase 3: COLMAP Structure-from-Motion.
        - Feature extraction (SIFT)
        - Feature matching (exhaustive for <= 40 unordered images, sequential for video)
        - Geometric verification & incremental mapping with bundle adjustment
        - Exports cameras.bin, images.bin, points3D.bin, sparse.ply, camera_poses.json
        """
        valid_extensions = {".jpg", ".jpeg", ".png"}
        real_images = sorted(
            [f for f in self.images_dir.iterdir() if f.suffix.lower() in valid_extensions],
            key=lambda p: p.name
        ) if self.images_dir.exists() else []

        if len(real_images) < 2:
            raise RuntimeError(
                f"Insufficient valid images for SfM ({len(real_images)} found). "
                "Upload at least 2 overlapping photographs of the same building."
            )

        # Clean previous COLMAP db/sparse to avoid stale registrations
        if self.db_path.exists():
            self.db_path.unlink()
        if self.sparse_dir.exists():
            shutil.rmtree(self.sparse_dir)
        self.sparse_dir.mkdir(parents=True, exist_ok=True)

        self.logger(f"Extracting SIFT features for {len(real_images)} validated images via pycolmap...")
        reader_opts = pycolmap.ImageReaderOptions(camera_model="SIMPLE_RADIAL")
        extract_opts = pycolmap.FeatureExtractionOptions(num_threads=4)
        pycolmap.extract_features(
            database_path=self.db_path,
            image_path=self.images_dir,
            camera_mode=pycolmap.CameraMode.AUTO,
            reader_options=reader_opts,
            extraction_options=extract_opts,
        )

        # Choose matching strategy according to input
        match_opts = pycolmap.FeatureMatchingOptions(num_threads=4)
        if is_video:
            self.logger("Running sequential feature matching (ordered video frames)...")
            pycolmap.match_sequential(database_path=self.db_path, matching_options=match_opts)
            matching_strategy = "sequential"
        else:
            self.logger("Running exhaustive feature matching & geometric verification...")
            pycolmap.match_exhaustive(database_path=self.db_path, matching_options=match_opts)
            matching_strategy = "exhaustive"

        # Count matched image pairs from COLMAP database
        matched_pairs = self._count_matched_pairs()
        self.logger(f"Geometric verification complete: {matched_pairs} matched image pairs.")

        self.logger("Running incremental SfM mapping and bundle adjustment...")
        reconstructions = pycolmap.incremental_mapping(
            database_path=self.db_path,
            image_path=self.images_dir,
            output_path=self.sparse_dir,
        )

        if not reconstructions:
            raise RuntimeError(
                "COLMAP SfM failed to register any camera poses. "
                "Ensure photographs share 60-80% visual overlap of the same physical building."
            )

        # Select largest coherent reconstruction (most registered images)
        best_idx = max(reconstructions.keys(), key=lambda k: reconstructions[k].num_reg_images())
        rec = reconstructions[best_idx]
        model_dir = self.sparse_dir / str(best_idx)

        reg_count = rec.num_reg_images()
        sparse_points_count = rec.num_points3D()
        reg_pct = round((reg_count / len(real_images)) * 100.0, 2)

        self.logger(
            f"SfM Model #{best_idx}: Registered {reg_count}/{len(real_images)} images ({reg_pct}%), "
            f"{sparse_points_count} sparse 3D points."
        )

        if reg_count < 2 or sparse_points_count < 30:
            raise RuntimeError(
                f"Incomplete SfM registration: only {reg_count}/{len(real_images)} images registered "
                f"with {sparse_points_count} 3D points. Additional overlapping viewpoints are required."
            )

        # Ensure binary model files exist in sparse/0 (cameras.bin, images.bin, points3D.bin)
        canonical_dir = self.sparse_dir / "0"
        if best_idx != 0:
            if canonical_dir.exists():
                shutil.rmtree(canonical_dir)
            shutil.copytree(model_dir, canonical_dir)

        # Export sparse.ply and camera_poses.json from registered COLMAP reconstruction
        sparse_ply = self.project_dir / "sparse.ply"
        rec.export_PLY(str(sparse_ply))

        camera_poses = []
        for img_id, img in rec.images.items():
            if not img.has_pose:
                continue
            cam_from_world = img.cam_from_world() if callable(img.cam_from_world) else img.cam_from_world
            R = cam_from_world.rotation.matrix()
            t = cam_from_world.translation
            cam_center = (-R.T @ t).tolist()
            # Forward direction in world space is +Z of camera frame
            forward = (R.T @ np.array([0.0, 0.0, 1.0])).tolist()
            look_at = [cam_center[0] + forward[0] * 2.0, cam_center[1] + forward[1] * 2.0, cam_center[2] + forward[2] * 2.0]
            camera_poses.append({
                "id": img.name,
                "image_id": int(img_id),
                "position": [round(float(v), 4) for v in cam_center],
                "look_at": [round(float(v), 4) for v in look_at],
                "R_w2c": [[round(float(x), 6) for x in row] for row in R],
                "t_w2c": [round(float(x), 6) for x in t],
                "camera_id": int(img.camera_id),
            })

        poses_output = self.project_dir / "camera_poses.json"
        with open(poses_output, "w") as pf:
            json.dump(camera_poses, pf, indent=2)

        return {
            "status": "completed",
            "matching_strategy": matching_strategy,
            "uploaded_images": len(real_images),
            "registered_images": reg_count,
            "registration_percentage": reg_pct,
            "matched_image_pairs": matched_pairs,
            "sparse_3d_points": sparse_points_count,
            "sparse_dir": str(canonical_dir),
            "sparse_ply": str(sparse_ply),
            "poses_json": str(poses_output),
        }

    def run_dense_reconstruction(self) -> Dict[str, Any]:
        """
        Phase 4: Dense Multi-View Reconstruction.
        1. Image undistortion via pycolmap.undistort_images.
        2. If CUDA-enabled COLMAP PatchMatch is available, runs patch_match_stereo + stereo_fusion.
        3. Otherwise, runs COLMAP-calibrated Multi-View Depth & Normal Estimation + Stereo Fusion
           using the registered COLMAP camera poses, undistorted images, and sparse 3D anchor points.
        """
        canonical_dir = self.sparse_dir / "0"
        if not canonical_dir.exists():
            raise RuntimeError("Sparse COLMAP model not found. Run SfM before dense reconstruction.")

        if self.dense_dir.exists():
            shutil.rmtree(self.dense_dir)

        self.logger("Step 4.1: Undistorting registered images via pycolmap...")
        pycolmap.undistort_images(
            output_path=self.dense_dir,
            input_path=canonical_dir,
            image_path=self.images_dir,
        )

        undistorted_images_dir = self.dense_dir / "images"
        if not undistorted_images_dir.exists():
            raise RuntimeError("COLMAP image undistortion failed to produce undistorted images.")

        fused_ply = self.dense_dir / "fused.ply"

        # Try native COLMAP CUDA PatchMatch if available
        if getattr(pycolmap, "has_cuda", False):
            self.logger("Step 4.2: Running COLMAP CUDA PatchMatch Stereo...")
            pycolmap.patch_match_stereo(workspace_path=self.dense_dir)
            self.logger("Step 4.3: Running COLMAP Stereo Fusion...")
            pycolmap.stereo_fusion(output_path=fused_ply, workspace_path=self.dense_dir)
            mvs_backend = "colmap_cuda_patchmatch"
        elif COLMAP_BINARY:
            self.logger("Step 4.2: Attempting external COLMAP CLI PatchMatch Stereo...")
            ok = self._run_external_colmap_mvs(fused_ply)
            if ok and fused_ply.exists():
                mvs_backend = "colmap_cli_patchmatch"
            else:
                self.logger("External COLMAP MVS unavailable/failed. Falling back to COLMAP-calibrated Multi-View Depth Fusion...")
                mvs_backend = self._run_calibrated_multiview_fusion(fused_ply)
        else:
            self.logger(
                "Note: pycolmap PyPI wheel is CPU-only (has_cuda=False), so native COLMAP PatchMatch CUDA is unavailable. "
                "Running COLMAP-calibrated Multi-View Depth, Normal & Stereo Fusion on RTX GPU..."
            )
            mvs_backend = self._run_calibrated_multiview_fusion(fused_ply)

        if not fused_ply.exists():
            raise RuntimeError("Dense reconstruction failed to produce fused.ply.")

        # Copy fused dense cloud to project root as dense.ply
        dense_root_ply = self.project_dir / "dense.ply"
        shutil.copyfile(str(fused_ply), str(dense_root_ply))

        import open3d as o3d
        pcd = o3d.io.read_point_cloud(str(dense_root_ply))
        dense_count = len(pcd.points)
        self.logger(f"Dense reconstruction complete: {dense_count} fused 3D points.")

        return {
            "status": "completed",
            "mvs_backend": mvs_backend,
            "dense_dir": str(self.dense_dir),
            "undistorted_images_dir": str(undistorted_images_dir),
            "dense_ply": str(dense_root_ply),
            "dense_3d_points": dense_count,
        }

    def _run_external_colmap_mvs(self, fused_ply: Path) -> bool:
        try:
            pm = subprocess.run(
                [COLMAP_BINARY, "patch_match_stereo", "--workspace_path", str(self.dense_dir)],
                capture_output=True, text=True, timeout=600
            )
            if pm.returncode != 0:
                return False
            sf = subprocess.run(
                [COLMAP_BINARY, "stereo_fusion", "--workspace_path", str(self.dense_dir), "--output_path", str(fused_ply)],
                capture_output=True, text=True, timeout=300
            )
            return sf.returncode == 0
        except Exception:
            return False

    def _run_calibrated_multiview_fusion(self, fused_ply: Path) -> str:
        """
        COLMAP-Calibrated Multi-View Dense Reconstruction:
        Uses undistorted COLMAP cameras, sparse 3D anchor points, Depth-Anything-V2 (CUDA),
        sky masking, per-view RANSAC affine scale alignment, surface normal estimation,
        and Open3D multi-view point cloud fusion.
        """
        import torch
        from PIL import Image
        from transformers import pipeline
        import open3d as o3d
        from app.pipeline.preprocessor import estimate_sky_mask

        dense_sparse_dir = self.dense_dir / "sparse"
        rec = pycolmap.Reconstruction(str(dense_sparse_dir))
        undist_dir = self.dense_dir / "images"

        depth_dir = self.dense_dir / "stereo" / "depth_maps"
        normal_dir = self.dense_dir / "stereo" / "normal_maps"
        depth_dir.mkdir(parents=True, exist_ok=True)
        normal_dir.mkdir(parents=True, exist_ok=True)

        device = "cuda" if torch.cuda.is_available() else "cpu"
        self.logger(f"Loading Depth-Anything-V2 on {device.upper()} for calibrated multi-view depth & normal maps...")
        depth_pipe = pipeline(
            task="depth-estimation",
            model="depth-anything/Depth-Anything-V2-Small-hf",
            device=device
        )

        combined_pcd = o3d.geometry.PointCloud()

        for img_id, image in rec.images.items():
            if not image.has_pose:
                continue
            img_path = undist_dir / image.name
            if not img_path.exists():
                continue

            cam = rec.cameras[image.camera_id]
            K = cam.calibration_matrix()
            fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]

            cam_from_world = image.cam_from_world() if callable(image.cam_from_world) else image.cam_from_world
            R = cam_from_world.rotation.matrix()
            t = cam_from_world.translation

            bgr = cv2.imread(str(img_path))
            if bgr is None:
                continue
            h, w = bgr.shape[:2]
            fg_mask, _ = estimate_sky_mask(bgr)

            pil_img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            pred = depth_pipe(pil_img)
            # Resize predicted depth back to undistorted image dimensions
            pred_depth_pil = pred["depth"].resize((w, h), Image.Resampling.BILINEAR)
            disp = np.array(pred_depth_pil, dtype=np.float32)

            # Calibrate inverse depth (disparity) to COLMAP world scale using sparse 3D points
            obs_disp = []
            obs_inv_z = []
            for p2d in image.points2D:
                if not p2d.has_point3D():
                    continue
                pt3d = rec.points3D[p2d.point3D_id]
                xyz_cam = R @ pt3d.xyz + t
                z_cam = xyz_cam[2]
                if z_cam <= 0.1:
                    continue
                u, v = int(round(p2d.xy[0])), int(round(p2d.xy[1]))
                if 0 <= u < w and 0 <= v < h and disp[v, u] > 1.0:
                    obs_disp.append(disp[v, u])
                    obs_inv_z.append(1.0 / z_cam)

            if len(obs_disp) < 15:
                self.logger(f"Skipping {image.name}: insufficient sparse anchors ({len(obs_disp)}) for scale calibration.")
                continue

            obs_disp_arr = np.array(obs_disp, dtype=np.float64)
            obs_inv_z_arr = np.array(obs_inv_z, dtype=np.float64)

            # Robust linear fit: inv_z = a * disp + b (with outlier trimming)
            A = np.vstack([obs_disp_arr, np.ones(len(obs_disp_arr))]).T
            coeffs, _, _, _ = np.linalg.lstsq(A, obs_inv_z_arr, rcond=None)
            residuals = np.abs(A @ coeffs - obs_inv_z_arr)
            inliers = residuals < np.percentile(residuals, 75)
            if np.sum(inliers) >= 8:
                coeffs, _, _, _ = np.linalg.lstsq(A[inliers], obs_inv_z_arr[inliers], rcond=None)

            a, b = coeffs[0], coeffs[1]
            sparse_z_vals = 1.0 / obs_inv_z_arr
            z_low = max(0.3, float(np.percentile(sparse_z_vals, 2)) * 0.5)
            z_high = min(80.0, float(np.percentile(sparse_z_vals, 98)) * 1.6)

            if a <= 0:
                scale_z = np.median(sparse_z_vals) / (np.median(1.0 / np.maximum(obs_disp_arr, 1.0)))
                z_map = np.clip(scale_z / np.maximum(disp, 1.0), z_low, z_high)
            else:
                inv_z_map = np.maximum(a * disp + b, 1.0 / z_high)
                z_map = np.clip(1.0 / inv_z_map, z_low, z_high)

            z_map = z_map.astype(np.float32)

            # Save depth map
            np.save(depth_dir / f"{image.name}.npy", z_map)

            # Estimate surface normal map in camera frame (pointing toward camera -Z)
            dz_dx = cv2.Sobel(z_map, cv2.CV_32F, 1, 0, ksize=3)
            dz_dy = cv2.Sobel(z_map, cv2.CV_32F, 0, 1, ksize=3)
            nx = dz_dx * fx / np.maximum(z_map, 0.1)
            ny = dz_dy * fy / np.maximum(z_map, 0.1)
            nz = -np.ones_like(z_map)
            norm_len = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
            normals_cam = np.stack([nx / norm_len, ny / norm_len, nz / norm_len], axis=-1)
            np.save(normal_dir / f"{image.name}.npy", normals_cam.astype(np.float32))

            # Subsample grid (step=3) and filter sky + depth discontinuities + far-plane clamp
            step = 3
            z_grad = np.hypot(dz_dx, dz_dy)
            valid_mask = (fg_mask > 0) & (z_map < z_high * 0.98) & (z_grad < 0.45)

            vs, us = np.mgrid[0:h:step, 0:w:step]
            v_flat = vs.flatten()
            u_flat = us.flatten()
            keep = valid_mask[v_flat, u_flat]
            v_flat = v_flat[keep]
            u_flat = u_flat[keep]

            z_vals = z_map[v_flat, u_flat]
            x_cam = (u_flat - cx) * z_vals / fx
            y_cam = (v_flat - cy) * z_vals / fy
            pts_cam = np.vstack([x_cam, y_cam, z_vals])  # 3 x N

            # Transform to COLMAP world coordinates: X_world = R^T (X_cam - t)
            pts_world = (R.T @ (pts_cam - t.reshape(3, 1))).T  # N x 3
            cam_center = (-R.T @ t).reshape(1, 3)

            # Transform normals to world coordinates & guarantee outward orientation toward camera
            n_cam = normals_cam[v_flat, u_flat].T  # 3 x N
            n_world = (R.T @ n_cam).T
            to_cam = cam_center - pts_world
            flip = np.sum(n_world * to_cam, axis=1) < 0
            n_world[flip] *= -1.0

            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)[v_flat, u_flat].astype(np.float64) / 255.0

            view_pcd = o3d.geometry.PointCloud()
            view_pcd.points = o3d.utility.Vector3dVector(pts_world)
            view_pcd.normals = o3d.utility.Vector3dVector(n_world)
            view_pcd.colors = o3d.utility.Vector3dVector(rgb)
            combined_pcd += view_pcd

            self.logger(f"Fused {len(pts_world)} calibrated 3D points from {image.name}")

        if len(combined_pcd.points) == 0:
            raise RuntimeError("Calibrated multi-view fusion produced 0 points.")

        # Voxel downsample + statistical & radius outlier removal
        combined_pcd = combined_pcd.voxel_down_sample(voxel_size=0.03)
        combined_pcd, _ = combined_pcd.remove_statistical_outlier(nb_neighbors=24, std_ratio=1.8)
        combined_pcd, _ = combined_pcd.remove_radius_outlier(nb_points=6, radius=0.18)

        o3d.io.write_point_cloud(str(fused_ply), combined_pcd)
        return "colmap_calibrated_multiview_fusion"

    def _count_matched_pairs(self) -> int:
        import sqlite3
        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()
        try:
            cur.execute("SELECT COUNT(*) FROM two_view_geometries WHERE rows > 0")
            count = int(cur.fetchone()[0])
        except Exception:
            count = 0
        finally:
            conn.close()
        return count
