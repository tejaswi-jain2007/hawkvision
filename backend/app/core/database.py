import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Any, Optional
from app.core.config import DB_PATH

def get_db_connection():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            environment_type TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            image_count INTEGER DEFAULT 0,
            has_video INTEGER DEFAULT 0,
            metrics TEXT DEFAULT '{}',
            stages TEXT DEFAULT '{}'
        )
    """)
    conn.commit()
    conn.close()

def create_project_record(project_id: str, name: str, environment_type: str) -> Dict[str, Any]:
    conn = get_db_connection()
    cursor = conn.cursor()
    created_at = datetime.utcnow().isoformat()
    initial_stages = {
        "preprocessing": "pending",
        "sfm": "pending",
        "gaussian_splatting": "pending",
        "geometry_mesh": "pending"
    }
    cursor.execute(
        "INSERT INTO projects (id, name, environment_type, status, created_at, stages) VALUES (?, ?, ?, ?, ?, ?)",
        (project_id, name, environment_type, "created", created_at, json.dumps(initial_stages))
    )
    conn.commit()
    conn.close()
    return {
        "id": project_id,
        "name": name,
        "environment_type": environment_type,
        "status": "created",
        "created_at": created_at,
        "image_count": 0,
        "stages": initial_stages
    }

def get_all_projects() -> List[Dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM projects ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d["metrics"] = json.loads(d["metrics"] or "{}")
        d["stages"] = json.loads(d["stages"] or "{}")
        result.append(d)
    return result

def get_project_record(project_id: str) -> Optional[Dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM projects WHERE id = ?", (project_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    d["metrics"] = json.loads(d["metrics"] or "{}")
    d["stages"] = json.loads(d["stages"] or "{}")
    return d

def update_project_status(project_id: str, status: str, stages: Optional[Dict[str, str]] = None, metrics: Optional[Dict[str, Any]] = None, image_count: Optional[int] = None):
    conn = get_db_connection()
    cursor = conn.cursor()
    fields = ["status = ?"]
    params = [status]

    if stages is not None:
        fields.append("stages = ?")
        params.append(json.dumps(stages))
    if metrics is not None:
        fields.append("metrics = ?")
        params.append(json.dumps(metrics))
    if image_count is not None:
        fields.append("image_count = ?")
        params.append(image_count)

    params.append(project_id)
    query = f"UPDATE projects SET {', '.join(fields)} WHERE id = ?"
    cursor.execute(query, tuple(params))
    conn.commit()
    conn.close()

