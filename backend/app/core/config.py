import os
from pathlib import Path

# Base Paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR.parent / "data"
PROJECTS_DIR = DATA_DIR / "projects"
SAMPLES_DIR = DATA_DIR / "samples"
DB_PATH = DATA_DIR / "hawkvision.db"

# Ensure directories exist
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

# Hardware & Tool Configuration
DEFAULT_BLUR_THRESHOLD = 80.0  # Laplacian variance threshold
VIDEO_FRAME_EXTRACTION_FPS = 1.0  # Extract 1 frame per second by default
MAX_IMAGE_DIMENSION = 1920  # Max dimension for COLMAP & training (GPU optimization)

# COLMAP detection (looks in PATH and common Windows install directories)
def get_colmap_binary():
    import shutil
    found = shutil.which("colmap")
    if found:
        return found
    common_win_paths = [
        Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "COLMAP" / "COLMAP.bat",
        Path("C:/COLMAP/COLMAP.bat"),
        Path("C:/COLMAP/colmap.exe"),
        Path(os.path.expanduser("~")) / "COLMAP" / "COLMAP.bat"
    ]
    for p in common_win_paths:
        if p.exists():
            return str(p)
    return None

COLMAP_BINARY = get_colmap_binary()

# Dedicated Gaussian Splatting (Nerfstudio + GSplat) environment paths
GSPLAT_ENV_DIR = BASE_DIR.parent / "gsplat_env"
NS_TRAIN_BINARY = str(GSPLAT_ENV_DIR / "Scripts" / "ns-train.exe") if (GSPLAT_ENV_DIR / "Scripts" / "ns-train.exe").exists() else None
NS_EXPORT_BINARY = str(GSPLAT_ENV_DIR / "Scripts" / "ns-export.exe") if (GSPLAT_ENV_DIR / "Scripts" / "ns-export.exe").exists() else None


