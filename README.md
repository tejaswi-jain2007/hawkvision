# HAWKVISION
**AI-Powered 3D Reconstruction and Virtual Environment Exploration Platform**  
*Academic Minor Project (Version 1.0)*

---

## 🦅 Overview

HAWKVISION transforms multi-view photographs or video recordings into realistic, navigable 3D digital environments. It combines:
- **Image Preprocessing:** Laplacian variance blur detection, aspect-ratio preserving resizing, and video frame extraction.
- **Structure-from-Motion (SfM):** Automated camera pose estimation and feature matching via COLMAP.
- **3D Gaussian Splatting (3DGS):** Dense visual representation optimized for GPU memory constraints.
- **Geometric Meshing & Collision Boundaries:** Ground plane extraction (RANSAC) and spatial axis-aligned wall/obstacle bounding volumes.
- **Interactive First-Person Exploration:** Three.js WebGL canvas featuring human eye-level (~1.65m) WASD movement, mouse-look via PointerLockControls, and real-time collision prevention.

---

## 📁 Project Structure

```text
hawkvision/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── routes_projects.py     # Project listing and creation
│   │   │   ├── routes_upload.py       # Image/Video upload and blur filtering
│   │   │   └── routes_reconstruct.py  # SfM, 3DGS, and mesh pipeline trigger
│   │   ├── core/
│   │   │   ├── config.py              # Directory paths and COLMAP auto-discovery
│   │   │   └── database.py            # SQLite project metadata store
│   │   ├── pipeline/
│   │   │   ├── preprocessor.py        # OpenCV blur detection and video frame extraction
│   │   │   ├── colmap_runner.py       # COLMAP SfM execution with graceful fallback
│   │   │   ├── gaussian_runner.py     # 3D Gaussian Splatting runner
│   │   │   └── mesh_extractor.py      # Open3D floor level & collision boundaries
│   │   └── main.py                    # FastAPI entrypoint & static assets mount
│   ├── requirements.txt
│   └── run_backend.bat
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── HawkViewer.jsx         # Three.js 3D viewer + WASD + collision engine
│   │   │   ├── Dashboard.jsx          # Project cards, status, metrics
│   │   │   ├── UploadModal.jsx        # Image/Video dropzone & scan setup
│   │   │   └── ProgressTracker.jsx    # Real-time pipeline status & terminal log
│   │   ├── App.jsx
│   │   └── index.css
│   ├── package.json
│   ├── vite.config.js
│   └── run_frontend.bat
└── data/
    └── projects/
        └── sample-room/               # Pre-generated academic demo room
```

---

## 🚀 Quickstart Guide

### 1. Set Active Workspace
In Antigravity IDE, open the folder:
`C:\Users\tejas\.gemini\antigravity\scratch\hawkvision`

### 2. Start the Backend (FastAPI)
Run `backend\run_backend.bat` or:
```bash
cd backend
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
API Documentation will be live at: [http://localhost:8000/docs](http://localhost:8000/docs)

### 3. Start the Frontend (Vite + Three.js)
Run `frontend\run_frontend.bat` or:
```bash
cd frontend
npm run dev
```
Open your browser at: [http://localhost:5173](http://localhost:5173)

---

## 🎮 First-Person Controls

| Control | Action |
| :--- | :--- |
| **Click Canvas** | Lock mouse cursor to enter First-Person Mode |
| **W / A / S / D** | Walk Forward / Left / Backward / Right |
| **Shift** | Sprint (faster movement) |
| **Mouse** | Look around (Yaw & Pitch) |
| **ESC** | Unlock cursor |
| **View Toggle Button** | Switch between FPS Walkthrough and Orbit Overview |

### Collision Detection
The engine evaluates the player's bounding sphere against room bounds and interior obstacles (e.g. walls and the center desk). Attempting to walk into solid boundaries blocks movement and triggers the on-screen **"COLLISION OBSTACLE BLOCKED"** HUD indicator.

