"""Ardoka single-machine pilot: SQLite, static UI, WaveSpeedAI integration.

Security scope: local development only, WITHOUT authentication/tenancy. Do not
publish this service to the internet until authentication and authorization exist.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv("ARDOKA_DATA_DIR", str(ROOT / "data"))).resolve()
MEDIA = DATA / "media"
DB = DATA / "ardoka.sqlite3"
MEDIA.mkdir(parents=True, exist_ok=True)
API = "https://api.wavespeed.ai/api/v3"
EDIT_MODEL = "wavespeed-ai/qwen-image/edit-plus"
MESH_MODEL = "wavespeed-ai/trellis-2/image-to-3d"
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_GLTF_BYTES = 45 * 1024 * 1024
FINISHED = {"completed", "failed", "cancelled", "timeout", "deleted"}

app = FastAPI(title="Ardoka Pilot", version="0.1.0", description="Local, no-login interior design prototype")
app.mount("/media", StaticFiles(directory=str(MEDIA)), name="media")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database():
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize() -> None:
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS products (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, seller TEXT NOT NULL,
          description TEXT NOT NULL DEFAULT '', style TEXT NOT NULL DEFAULT '',
          price_dzd REAL NOT NULL DEFAULT 0, width REAL NOT NULL,
          depth REAL NOT NULL, height REAL NOT NULL,
          image_path TEXT NOT NULL, model_path TEXT,
          status TEXT NOT NULL DEFAULT 'image_only', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS projects (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, prompt TEXT NOT NULL DEFAULT '',
          image_path TEXT NOT NULL, empty_image_path TEXT,
          width REAL NOT NULL DEFAULT 4, depth REAL NOT NULL DEFAULT 5,
          height REAL NOT NULL DEFAULT 2.8,
          scene_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS scene_versions (
          id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), items_json TEXT NOT NULL,
          created_at TEXT NOT NULL, label TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL, project_id TEXT,
          product_id TEXT, status TEXT NOT NULL, prediction_id TEXT,
          output_url TEXT, error TEXT, created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          FOREIGN KEY(project_id) REFERENCES projects(id),
          FOREIGN KEY(product_id) REFERENCES products(id)
        );
        """)


initialize()


def one(table: str, item_id: str) -> dict:
    if table not in {"projects", "products", "jobs"}:
        raise ValueError("Invalid table")
    with database() as db:
        row = db.execute(f"SELECT * FROM {table} WHERE id=?", (item_id,)).fetchone()
    if not row:
        raise HTTPException(404, f"{table[:-1].capitalize()} not found")
    result = dict(row)
    if table == "projects":
        result["scene"] = json.loads(result.pop("scene_json"))
        result["architecture"] = json.loads(result.pop("architecture_json", "{}"))
    return result


def all_rows(table: str) -> list[dict]:
    if table not in {"projects", "products", "jobs"}:
        raise ValueError("Invalid table")
    with database() as db:
        rows = db.execute(f"SELECT * FROM {table} ORDER BY created_at DESC").fetchall()
    results = [dict(r) for r in rows]
    if table == "projects":
        for result in results:
            result["scene"] = json.loads(result.pop("scene_json"))
            result["architecture"] = json.loads(result.pop("architecture_json", "{}"))
    return results


async def save_image(file: UploadFile) -> str:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(422, "Use PNG, JPG or WebP images")
    raw = await file.read(MAX_IMAGE_BYTES + 1)
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image must be 1 byte to 12 MB")
    # Validate actual file data, not the MIME type supplied by the browser.
    from io import BytesIO
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(BytesIO(raw)) as img:
            img.verify()
        with Image.open(BytesIO(raw)) as img:
            if img.width * img.height > 36_000_000:
                raise HTTPException(413, "Image pixel dimensions are too large")
            fmt = img.format
    except (UnidentifiedImageError, ValueError, OSError):
        raise HTTPException(422, "Invalid image data") from None
    expected = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
    if fmt != expected[ext]:
        raise HTTPException(422, "File extension does not match image format")
    name = f"{uuid.uuid4().hex}{ext}"
    (MEDIA / name).write_bytes(raw)
    return f"/media/{name}"


class ProductCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    seller: str = Field(default="Local seller", min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    style: str = Field(default="modern", max_length=80)
    price_dzd: float = Field(ge=0, le=100_000_000, default=0)
    width: float = Field(gt=0, le=15)
    depth: float = Field(gt=0, le=15)
    height: float = Field(gt=0, le=10)
    image_path: str

    @field_validator("image_path")
    @classmethod
    def validate_image(cls, path: str) -> str:
        if not path.startswith("/media/") or not (MEDIA / Path(path).name).is_file():
            raise ValueError("Upload the image first")
        return path


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    prompt: str = Field(default="", max_length=1000)
    width: float = Field(gt=1, le=30, default=4)
    depth: float = Field(gt=1, le=30, default=5)
    height: float = Field(gt=1.5, le=8, default=2.8)
    image_path: str

    @field_validator("image_path")
    @classmethod
    def validate_image(cls, path: str) -> str:
        return ProductCreate.validate_image(path)


class RoomUpdate(BaseModel):
    width: float = Field(gt=1, le=30)
    depth: float = Field(gt=1, le=30)
    height: float = Field(gt=1.5, le=8)


class SceneItem(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    product_id: str
    x: float = Field(ge=-30, le=30)
    z: float = Field(ge=-30, le=30)
    rotation: float = Field(ge=-1000, le=1000, default=0)


class SceneSave(BaseModel):
    items: list[SceneItem] = Field(max_length=300)


@app.get("/api/health")
def health():
    return {"status": "ok", "database": "sqlite", "ai_configured": bool(os.getenv("WAVESPEED_API_KEY")), "auth_enabled": False}


@app.post("/api/uploads")
async def upload(file: UploadFile = File(...)):
    path = await save_image(file)
    return {"path": path}


@app.get("/api/products")
def products():
    return all_rows("products")


@app.post("/api/products", status_code=201)
def add_product(info: ProductCreate):
    item_id = uuid.uuid4().hex
    with database() as db:
        db.execute("""INSERT INTO products (id,name,seller,description,style,price_dzd,width,depth,height,image_path,created_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (item_id, info.name, info.seller, info.description,
                      info.style, info.price_dzd, info.width, info.depth, info.height, info.image_path, utcnow()))
    return one("products", item_id)


@app.get("/api/projects")
def projects():
    return all_rows("projects")


@app.post("/api/projects", status_code=201)
def add_project(info: ProjectCreate):
    item_id = uuid.uuid4().hex
    with database() as db:
        db.execute("""INSERT INTO projects (id,name,prompt,width,depth,height,image_path,created_at,updated_at)
                      VALUES (?,?,?,?,?,?,?,?,?)""", (item_id, info.name, info.prompt, info.width, info.depth, info.height,
                      info.image_path, utcnow(), utcnow()))
    return one("projects", item_id)


@app.get("/api/projects/{project_id}")
def get_project(project_id: str):
    return one("projects", project_id)


def validate_scene(project, placed, by_id):
    from app.design import overlaps, extent
    from app.geometry import blocked
    if len({item["id"] for item in placed}) != len(placed):
        raise HTTPException(422, "Scene item IDs must be unique")
    for item in placed:
        product = by_id.get(item["product_id"])
        if not product:
            raise HTTPException(422, "Unknown scene product")
        if blocked(project,item,product):
            raise HTTPException(422,"Furniture obstructs fixed architecture or door clearance")
        if product["height"] > project["height"]:
            raise HTTPException(422, f"{product['name']} exceeds room height")
        half_x,half_z=extent(product,item["rotation"])
        if abs(item["x"]) + half_x > project["width"] / 2 + 1e-6 or abs(item["z"]) + half_z > project["depth"] / 2 + 1e-6:
            raise HTTPException(422, f"{product['name']} is outside room boundaries")
    for i,a in enumerate(placed):
        for b in placed[i+1:]:
            if overlaps(a,by_id[a["product_id"]],b,by_id[b["product_id"]]):
                raise HTTPException(422,"Furniture footprints overlap")

def project_in_transaction(db,pid):
    row=db.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
    if not row:raise HTTPException(404,"Project not found")
    p=dict(row)
    p["architecture"]=json.loads(p.pop("architecture_json","{}"))
    p["scene"]=json.loads(p.pop("scene_json"))
    return p

def write_scene(db,project,items):
    products={r["id"]:dict(r) for r in db.execute("SELECT * FROM products")}
    validate_scene(project,items,products)
    if project["scene"]!=items:
        db.execute("INSERT INTO scene_versions VALUES(?,?,?,?,?)",(uuid.uuid4().hex,project["id"],json.dumps(project["scene"]),utcnow(),"Previous saved layout"))
        db.execute("DELETE FROM scene_versions WHERE project_id=? AND id NOT IN (SELECT id FROM scene_versions WHERE project_id=? ORDER BY created_at DESC LIMIT 50)",(project["id"],project["id"]))
    db.execute("UPDATE projects SET scene_json=?,updated_at=? WHERE id=?",(json.dumps(items),utcnow(),project["id"]))

@app.put("/api/projects/{project_id}/room")
def edit_room(project_id: str, info: RoomUpdate):
    from app.geometry import Architecture, validate
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current=project_in_transaction(db,project_id)
        changed={**current,**info.model_dump()}
        validate(changed,Architecture.model_validate(current["architecture"]))
        products={r["id"]:dict(r) for r in db.execute("SELECT * FROM products")}
        validate_scene(changed,current["scene"],products)
        db.execute("UPDATE projects SET width=?,depth=?,height=?,updated_at=? WHERE id=?",(info.width,info.depth,info.height,utcnow(),project_id))
    return one("projects",project_id)

@app.put("/api/projects/{project_id}/scene")
def save_scene(project_id: str, payload: SceneSave):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current=project_in_transaction(db,project_id)
        write_scene(db,current,[p.model_dump() for p in payload.items])
    return one("projects",project_id)

@app.get("/api/projects/{project_id}/versions")
def scene_versions(project_id:str):
    one("projects",project_id)
    with database() as db:
        return [{"id":r["id"],"created_at":r["created_at"],"label":r["label"],"item_count":len(json.loads(r["items_json"]))} for r in db.execute("SELECT * FROM scene_versions WHERE project_id=? ORDER BY created_at DESC",(project_id,))]

@app.post("/api/projects/{project_id}/versions/{version_id}/restore")
def restore_scene(project_id:str,version_id:str):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        room=project_in_transaction(db,project_id)
        version=db.execute("SELECT * FROM scene_versions WHERE id=? AND project_id=?",(version_id,project_id)).fetchone()
        if not version:raise HTTPException(404,"Scene version not found")
        items=SceneSave.model_validate({"items":json.loads(version["items_json"])}).items
        write_scene(db,room,[p.model_dump() for p in items])
    return one("projects",project_id)


@app.get("/api/projects/{project_id}/recommendations")
def recommend(project_id: str):
    project = one("projects", project_id)
    prompt = project["prompt"].lower()
    candidates = all_rows("products")
    def score(p: dict) -> float:
        words = (p["name"] + " " + p["style"] + " " + p["description"]).lower().split()
        return sum(1 for w in words if w.strip(",.") in prompt.split())
    # Explicitly a heuristic, NOT a WaveSpeed LLM or spatial planning model.
    return {"method": "local_keyword_heuristic", "products": sorted(candidates, key=score, reverse=True)}


def update_job(job_id: str, **fields):
    if not fields:
        return
    keys = list(fields) + ["updated_at"]
    args = [fields[k] for k in fields] + [utcnow(), job_id]
    with database() as db:
        db.execute("UPDATE jobs SET " + ",".join(f"{k}=?" for k in keys) + " WHERE id=?", args)


def ws_key():
    key = os.getenv("WAVESPEED_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, "Set WAVESPEED_API_KEY in your local environment first")
    return key


def media_file(local_path: str) -> Path:
    return MEDIA / Path(local_path).name


def wavespeed_upload(client: httpx.Client, file_path: Path, key: str) -> str:
    # Use WaveSpeed's short-lived direct-upload ticket. Never send API key to signed storage URL.
    size = file_path.stat().st_size
    content_type = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[file_path.suffix.lower()]
    ticket_resp = client.post(f"{API}/media/uploads", json={"filename": file_path.name, "size": size,
                                   "content_type": content_type}, headers={"Authorization": f"Bearer {key}"})
    ticket_resp.raise_for_status()
    ticket = ticket_resp.json()["data"]
    # Buffered here because the local pilot caps image uploads at 12 MB;
    # a fixed Content-Length is compatible with signed object-store PUTs.
    upload_resp = client.request(ticket["upload"].get("method", "PUT"), ticket["upload"]["url"],
                                 headers=ticket["upload"].get("headers", {}), content=file_path.read_bytes())
    upload_resp.raise_for_status()
    return ticket["download_url"]



def complete_job(client, job, data):
    """Retain provider result and attach validated asset atomically."""
    from app.assets import persist
    from app.costs import mark
    outputs = data.get("outputs") or []
    output = outputs[0] if outputs else None
    if isinstance(output, dict):
        output = output.get("url") or output.get("model") or output.get("glb")
    if not isinstance(output, str) or not output.startswith("https://"):
        raise ValueError("Provider returned no HTTPS output asset")
    update_job(job["id"], output_url=output)
    local = persist(client, output, job["kind"], MEDIA)
    metric = None
    if job["kind"]=="metric_depth":
        if len(outputs)<2:raise ValueError("Metric EXR missing")
        exr=outputs[1]
        if isinstance(exr,dict):exr=exr.get("url")
        if not isinstance(exr,str):raise ValueError("Metric EXR URL missing")
        metric=persist(client,exr,"metric_exr",MEDIA)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if job["kind"] == "empty_room":
            db.execute("UPDATE projects SET empty_image_path=?,updated_at=? WHERE id=?", (local,utcnow(),job["project_id"]))
        elif job["kind"] == "depth_map":
            db.execute("UPDATE projects SET depth_image_path=?,updated_at=? WHERE id=?", (local,utcnow(),job["project_id"]))
        elif job["kind"] == "metric_depth":
            db.execute("UPDATE projects SET depth_image_path=?,metric_depth_path=?,updated_at=? WHERE id=?",(local,metric,utcnow(),job["project_id"]))
        else:
            db.execute("UPDATE products SET model_path=?,status='generated_unverified' WHERE id=?", (local,job["product_id"]))
        db.execute("UPDATE jobs SET status='completed',error=NULL,updated_at=? WHERE id=?",(utcnow(),job["id"]))
        mark(db,job["id"],"completed")

def recheck_job(job_id):
    try:
        job=one("jobs",job_id)
        key=ws_key()
        with httpx.Client(timeout=httpx.Timeout(100.0,connect=15.0),follow_redirects=False) as client:
            result=client.get(f"{API}/predictions/{job['prediction_id']}/result",headers={"Authorization":f"Bearer {key}"})
            result.raise_for_status()
            body=result.json(); data=body.get("data",body)
            status=data.get("status","running")
            if status=="completed":
                complete_job(client,job,data)
            elif status in FINISHED:
                update_job(job_id,status="failed",error=str(data.get("error") or status)[:800])
            else:
                update_job(job_id,status="needs_recheck",error="Prediction still processing; recheck later without resubmitting.")
    except Exception as exc:
        update_job(job_id,status="needs_recheck",error=f"{type(exc).__name__}: {str(exc)[:700]}")

@app.post("/api/jobs/{job_id}/recheck",status_code=202)
def recheck_prediction(job_id:str):
    ws_key()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        job=db.execute("SELECT * FROM jobs WHERE id=?",(job_id,)).fetchone()
        if not job:raise HTTPException(404,"Job not found")
        if job["status"]=="completed":return dict(job)
        if job["status"]!="needs_recheck" or not job["prediction_id"]:
            raise HTTPException(409,"Only interrupted jobs with a known prediction ID can be rechecked; inspect WaveSpeed History otherwise.")
        db.execute("UPDATE jobs SET status='running',updated_at=? WHERE id=?",(utcnow(),job_id))
    threading.Thread(target=recheck_job,args=(job_id,),daemon=True).start()
    return one("jobs",job_id)


def process_job(job_id: str):
    """Development-only worker thread. No POST retries (to avoid duplicate billing)."""
    try:
        job = one("jobs", job_id)
        key = ws_key()
        if job["kind"] in {"empty_room","depth_map","metric_depth"}:
            project = one("projects", job["project_id"])
            file_path = media_file(project["image_path"])
            model = {"empty_room":EDIT_MODEL,"depth_map":"wavespeed-ai/depth-anything-v3/image","metric_depth":"wavespeed-ai/depth-pro-2/image"}[job["kind"]]
        else:
            product = one("products", job["product_id"])
            file_path = media_file(product["image_path"])
            model = MESH_MODEL
        with httpx.Client(timeout=httpx.Timeout(100.0, connect=15.0), follow_redirects=False) as client:
            update_job(job_id, status="uploading")
            upload_url = wavespeed_upload(client, file_path, key)
            if job["kind"] == "empty_room":
                payload = {"prompt": "Remove ALL movable furniture, rugs, lighting accessories and decorations. Keep the EXACT original camera position and preserve walls, windows, doors, stairs, floors, ceilings, architecture and structural dimensions. A completely empty, clean room. Do not add new architecture.", "images": [upload_url], "output_format": "png"}
            elif job["kind"] in {"depth_map","metric_depth"}:
                payload = {"image": upload_url,"colormap":"grayscale","output_format":"png"}
                if job["kind"]=="metric_depth":payload["metric_depth"]=True
            else:
                payload = {"image": upload_url, "resolution": "512", "texture_size": 1024,
                           "target_face_count": 50000, "remove_background": True}
            update_job(job_id, status="submitting")
            # IMPORTANT: Never automatically retry a POST that can create a billed task.
            response = client.post(f"{API}/{model}", json=payload, headers={"Authorization": f"Bearer {key}"})
            response.raise_for_status()
            task = response.json().get("data", response.json())
            task_id = task.get("id")
            if not task_id:
                raise ValueError("Provider did not return prediction ID; inspect WaveSpeed History before resubmitting")
            update_job(job_id, status="running", prediction_id=task_id)
            for _ in range(75):  # up to approx 8 min, depending on request latencies
                time.sleep(4)
                result = client.get(f"{API}/predictions/{task_id}/result", headers={"Authorization": f"Bearer {key}"})
                if result.status_code in {429, 500, 502, 503, 504}:
                    continue
                result.raise_for_status()
                data = result.json().get("data", result.json())
                status = data.get("status", "running")
                if status == "completed":
                    complete_job(client, job, data)
                    return
                if status in FINISHED:
                    update_job(job_id, status="failed", error=str(data.get("error") or status)[:800])
                    return
            update_job(job_id, status="needs_recheck", error="Polling timed out. Prediction may still be running; do not resubmit blindly.")
    except Exception as exc:
        # Ambiguous submit errors must be checked in WaveSpeed History before retrying.
        update_job(job_id, status="needs_recheck", error=f"{type(exc).__name__}: {str(exc)[:700]}")


class JobStart(BaseModel):
    force: bool = False
    kind: Literal["empty_room", "furniture_3d", "depth_map", "metric_depth"]
    project_id: str | None = None
    product_id: str | None = None


@app.post("/api/jobs", status_code=202)
def start_job(payload: JobStart):
    ws_key()
    if payload.kind in {"empty_room","depth_map","metric_depth"}:
        if not payload.project_id:
            raise HTTPException(422, "project_id required")
        one("projects", payload.project_id)
    else:
        if not payload.product_id:
            raise HTTPException(422, "product_id required")
        one("products", payload.product_id)
    item_id = uuid.uuid4().hex
    target_kind = "project_id" if payload.kind in {"empty_room","depth_map","metric_depth"} else "product_id"
    target_id = payload.project_id if payload.kind in {"empty_room","depth_map","metric_depth"} else payload.product_id
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        target_table = "projects" if payload.kind in {"empty_room","depth_map","metric_depth"} else "products"
        asset_column = {"empty_room":"empty_image_path","depth_map":"depth_image_path","metric_depth":"metric_depth_path","furniture_3d":"model_path"}[payload.kind]
        existing_asset = db.execute(f"SELECT {asset_column} FROM {target_table} WHERE id=?", (target_id,)).fetchone()
        if existing_asset and existing_asset[0] and not payload.force:
            raise HTTPException(409, "Asset already exists. Reuse it or explicitly request regeneration.")
        running = db.execute(f"SELECT id FROM jobs WHERE {target_kind}=? AND kind=? AND status IN ('queued','uploading','submitting','running','needs_recheck')",
                             (target_id, payload.kind)).fetchone()
        if running:
            raise HTTPException(409, "A job already exists; inspect its status before creating another paid task")
        from app.costs import reserve
        reserve(db,item_id,payload.kind)
        db.execute("""INSERT INTO jobs (id,kind,project_id,product_id,status,created_at,updated_at)
                      VALUES (?,?,?,?,?,?,?)""", (item_id, payload.kind, payload.project_id, payload.product_id,
                      "queued", utcnow(), utcnow()))
    thread = threading.Thread(target=process_job, args=(item_id,), daemon=True)
    thread.start()
    return one("jobs", item_id)


@app.get("/api/jobs")
def jobs():
    return all_rows("jobs")


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    return one("jobs", job_id)


@app.get("/")
def index():
    return FileResponse(ROOT / "app" / "static" / "index.html")


@app.get("/app.js")
def app_js():
    return FileResponse(ROOT / "app" / "static" / "app.js", media_type="application/javascript")


@app.get("/styles.css")
def styles():
    return FileResponse(ROOT / "app" / "static" / "styles.css", media_type="text/css")


# Marketplace is a separate local pilot module.
from app.marketplace import register as register_marketplace
register_marketplace(app, database, ROOT)

from app.design import register as register_design
register_design(app, database, MEDIA, one)

from app.geometry import register as register_geometry
register_geometry(app, database, one)

from app.costs import register as register_costs
register_costs(app, database)
# Single-process local pilot: recover interrupted records without submitting a new billed task.
with database() as db:
    db.execute("UPDATE jobs SET status='needs_recheck',error='Server restarted; recheck existing prediction or inspect provider history.' WHERE status IN ('queued','uploading','submitting','running')")

from app.vision import register as register_vision
register_vision(app,database,MEDIA,one)

from app.reconstruction import register as register_reconstruction
register_reconstruction(app,database,MEDIA,one)

from app.optimizer import register as register_optimizer
register_optimizer(app,database,one)
