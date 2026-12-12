"""Editable architectural geometry. AI proposals are not measured survey data."""
import json
import math
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from fastapi import HTTPException

class Opening(BaseModel):
    wall: Literal["north","south","west","east"]
    kind: Literal["door","window"]
    offset: float = Field(ge=0,le=30)
    width: float = Field(gt=0,le=30)
    bottom: float = Field(ge=0,le=8)
    height: float = Field(gt=0,le=8)

class Obstacle(BaseModel):
    kind: Literal["stairs","column","fixed"]
    x: float = Field(ge=-15,le=15)
    z: float = Field(ge=-15,le=15)
    width: float = Field(gt=0,le=30)
    depth: float = Field(gt=0,le=30)
    height: float = Field(gt=0,le=8)

class Architecture(BaseModel):
    openings: list[Opening] = Field(default_factory=list,max_length=30)
    obstacles: list[Obstacle] = Field(default_factory=list,max_length=30)
    confirmed: bool = False
    floor_color: str = Field(default="#d4c6ae",pattern=r"^#[0-9a-fA-F]{6}$")
    wall_color: str = Field(default="#f9f9f5",pattern=r"^#[0-9a-fA-F]{6}$")

def validate(room,architecture):
    for i,a in enumerate(architecture.openings):
        length=room["width"] if a.wall in ("north","south") else room["depth"]
        if a.offset+a.width>length+1e-7 or a.bottom+a.height>room["height"]+1e-7:
            raise HTTPException(422,"Opening exceeds wall dimensions")
        if a.kind=="door" and a.bottom!=0: raise HTTPException(422,"Door must begin at floor")
        for b in architecture.openings[:i]:
            if a.wall==b.wall and a.offset<b.offset+b.width and b.offset<a.offset+a.width and a.bottom<b.bottom+b.height and b.bottom<a.bottom+a.height:
                raise HTTPException(422,"Wall openings overlap")
    for a in architecture.obstacles:
        if abs(a.x)+a.width/2>room["width"]/2 or abs(a.z)+a.depth/2>room["depth"]/2 or a.height>room["height"]:
            raise HTTPException(422,"Obstacle exceeds room dimensions")

def blocked(room,item,p):
    """Floor obstacles and a conservative 0.8m door-clearance rectangle."""
    from app.design import overlaps
    arch=room.get("architecture") or {}
    for o in arch.get("obstacles",[]):
        if overlaps(item,p,{"x":o["x"],"z":o["z"],"rotation":0},o): return True
    for o in arch.get("openings",[]):
        if o["kind"]!="door":continue
        c=o["offset"]+o["width"]/2
        wall=o["wall"]; w,d=room["width"],room["depth"]
        if wall in ("north","south"):
            rect={"x":c-w/2,"z":(-d/2+.4 if wall=="north" else d/2-.4),"rotation":0}
            shape={"width":o["width"],"depth":.8}
        else:
            rect={"x":(-w/2+.4 if wall=="west" else w/2-.4),"z":c-d/2,"rotation":0}
            shape={"width":.8,"depth":o["width"]}
        if overlaps(item,p,rect,shape):return True
    return False

def register(app,database,one):
    with database() as db:
        columns={r[1] for r in db.execute("PRAGMA table_info(projects)")}
        if "architecture_json" not in columns:db.execute("ALTER TABLE projects ADD COLUMN architecture_json TEXT NOT NULL DEFAULT '{}'")
        if "depth_image_path" not in columns:db.execute("ALTER TABLE projects ADD COLUMN depth_image_path TEXT")
    @app.get("/api/projects/{pid}/architecture")
    def get_arch(pid:str):
        p=one("projects",pid)
        return Architecture.model_validate(p.get("architecture",{}))
    @app.put("/api/projects/{pid}/architecture")
    def put_arch(pid:str,payload:Architecture):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            r=db.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
            if not r:raise HTTPException(404,"Project not found")
            room=dict(r);validate(room,payload)
            room["architecture"]=payload.model_dump()
            products={r["id"]:dict(r) for r in db.execute("SELECT * FROM products")}
            for item in json.loads(room["scene_json"]):
                if blocked(room,item,products[item["product_id"]]):raise HTTPException(409,"Existing furniture obstructs architecture; move it first")
            db.execute("UPDATE projects SET architecture_json=? WHERE id=?",(payload.model_dump_json(),pid))
        return payload
