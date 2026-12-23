import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Any, Callable, Optional

from app.core.config import NS_TRAIN_BINARY, NS_EXPORT_BINARY


def check_gsplat_availability() -> Dict[str, Any]:
    ns_train = NS_TRAIN_BINARY or shutil.which("ns-train")
    ns_export = NS_EXPORT_BINARY or shutil.which("ns-export")
    if not ns_train or not ns_export:
        return {
            "available": False,
            "reason": "Nerfstudio (ns-train / ns-export) not found in gsplat_env or PATH.",
            "ns_train": ns_train,
            "ns_export": ns_export,
        }
    return {
        "available": True,
        "ns_train": ns_train,
        "ns_export": ns_export,
    }


class GaussianRunner:
    """
    Phase 7: Dedicated Photorealistic Gaussian Splatting (Nerfstudio Splatfacto + GSplat).
    Runs in the isolated gsplat_env (PyTorch 2.4.1+cu124 + gsplat 1.5.3 + nerfstudio 1.1.0),
    saves checkpoints, handles GPU OOM errors, and exports splat.ply.
    """

    def __init__(self, project_dir: Path, logger_callback: Optional[Callable[[str], None]] = None):
        self.project_dir = project_dir
        self.output_dir = project_dir / "splats"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.splat_ply = self.project_dir / "splat.ply"
        self.logger = logger_callback or (lambda msg: print(f"[3DGS] {msg}"))

    def run_training(self, max_iterations: int = 3000) -> Dict[str, Any]:
        colmap_sparse = self.project_dir / "colmap" / "sparse" / "0"
        if not colmap_sparse.exists():
            return {
                "status": "skipped",
                "reason": "COLMAP sparse reconstruction (colmap/sparse/0) not found.",
                "splat_file": None,
            }

        avail = check_gsplat_availability()
        if not avail["available"]:
            self.logger(avail["reason"])
            return {
                "status": "unavailable_dependency",
                "reason": avail["reason"],
                "splat_file": None,
            }

        ns_train = avail["ns_train"]
        ns_export = avail["ns_export"]

        env = os.environ.copy()
        env["TORCH_CUDA_ARCH_LIST"] = "8.9"

        save_step = min(500, max(100, max_iterations // 2))
        self.logger(f"Launching Nerfstudio Splatfacto ({max_iterations} iters, save_step={save_step}, downscale=2 for 6GB VRAM)...")
        train_cmd = [
            ns_train, "splatfacto",
            "--data", str(self.project_dir),
            "--output-dir", str(self.output_dir),
            "--experiment-name", "splatfacto_run",
            "--timestamp", "latest",
            "--max-num-iterations", str(max_iterations),
            "--steps-per-save", str(save_step),
            "--pipeline.model.sh-degree", "2",
            "--pipeline.model.cull-alpha-thresh", "0.005",
            "--save-only-latest-checkpoint", "True",
            "--viewer.quit-on-train-completion", "True",
            "colmap",
            "--images-path", "preprocessed_images",
            "--colmap-path", "colmap/sparse/0",
            "--downscale-factor", "2",
        ]

        try:
            proc = subprocess.run(train_cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            reason = "ns-train splatfacto timed out after 300s."
            self.logger(reason)
            return {
                "status": "failed",
                "reason": reason,
                "splat_file": None,
            }
        if proc.returncode != 0:
            err_tail = (proc.stderr or proc.stdout or "")[-800:]
            if "out of memory" in err_tail.lower():
                reason = "CUDA Out of Memory during Splatfacto training. Try fewer images or higher downscale factor."
            else:
                reason = f"ns-train splatfacto failed: {err_tail}"
            self.logger(reason)
            return {
                "status": "failed",
                "reason": reason,
                "splat_file": None,
            }

        config_yml = self.output_dir / "splatfacto_run" / "splatfacto" / "latest" / "config.yml"
        if not config_yml.exists():
            return {
                "status": "failed",
                "reason": "Splatfacto training finished but config.yml checkpoint was not found.",
                "splat_file": None,
            }

        self.logger("Exporting trained Splatfacto Gaussians to splat.ply...")
        export_cmd = [
            ns_export, "gaussian-splat",
            "--load-config", str(config_yml),
            "--output-dir", str(self.project_dir),
            "--output-filename", "splat.ply",
        ]
        exp_proc = subprocess.run(export_cmd, env=env, input="y\n", capture_output=True, text=True)
        if exp_proc.returncode != 0 or not self.splat_ply.exists():
            err_tail = (exp_proc.stderr or exp_proc.stdout or "")[-600:]
            return {
                "status": "failed",
                "reason": f"ns-export gaussian-splat failed: {err_tail}",
                "splat_file": None,
            }

        # Count exported Gaussians from PLY header
        gaussian_count = 0
        with open(self.splat_ply, "rb") as f:
            for _ in range(30):
                line = f.readline().decode("ascii", errors="ignore").strip()
                if line.startswith("element vertex"):
                    gaussian_count = int(line.split()[-1])
                    break
                if line == "end_header":
                    break

        self.logger(f"Gaussian Splatting complete: {gaussian_count} Gaussians exported to {self.splat_ply.name}")
        return {
            "status": "completed",
            "splat_file": str(self.splat_ply),
            "gaussian_count": gaussian_count,
            "config_yml": str(config_yml),
        }
