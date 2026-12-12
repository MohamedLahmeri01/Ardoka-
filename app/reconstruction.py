"""Calibrated point-cloud reference from estimated metric depth, not a room survey."""
import math
from pathlib import Path
import numpy as np
import OpenEXR
from PIL import Image,ImageOps
from fastapi import HTTPException
from pydantic import BaseModel,Field

class Calibration(BaseModel):
    horizontal_fov:float=Field(ge=25,le=125,default=65)
    camera_height:float=Field(gt=0,le=5,default=1.5)
    camera_x:float=Field(ge=-15,le=15,default=0)
    camera_z:float=Field(ge=-15,le=15,default=0)
    pitch:float=Field(ge=-80,le=80,default=0)
    yaw:float=Field(ge=-180,le=180,default=0)
    scale:float=Field(ge=.1,le=10,default=1)

def load_depth(path):
    with OpenEXR.File(str(path),header_only=True) as f:
        if len(f.parts)!=1:raise ValueError("Expected one EXR part")
        lo,hi=f.header()["dataWindow"];w,h=map(int,hi-lo+1)
        if min(w,h)<2 or w*h>12_000_000:raise ValueError("Unsupported EXR dimensions")
        if f.header()["type"]!=OpenEXR.scanlineimage:raise ValueError("Expected scanline EXR")
    with OpenEXR.File(str(path),separate_channels=True) as f:
        channels=f.channels()
        if len(channels)!=1:raise ValueError("Expected single-channel metric depth")
        values=next(iter(channels.values())).pixels
        if values.shape!=(h,w) or values.dtype.kind!="f":raise ValueError("Invalid metric depth channel")
        return values.astype(np.float32)

def project(depth,cal,rgb=None):
    h,w=depth.shape
    step=max(1,math.ceil(math.sqrt(w*h/20000)))
    ys,xs=np.mgrid[0:h:step,0:w:step]
    d=depth[ys,xs]*cal.scale
    valid=np.isfinite(d)&(d>.05)&(d<=50)
    f=(w/2)/math.tan(math.radians(cal.horizontal_fov)/2)
    x=(xs[valid]-(w-1)/2)*d[valid]/f
    y=((h-1)/2-ys[valid])*d[valid]/f
    z=-d[valid]
    p=math.radians(cal.pitch);a=math.radians(cal.yaw)
    y,z=math.cos(p)*y-math.sin(p)*z,math.sin(p)*y+math.cos(p)*z
    x,z=math.cos(a)*x+math.sin(a)*z,-math.sin(a)*x+math.cos(a)*z
    xyz=np.column_stack((x+cal.camera_x,y+cal.camera_height,z+cal.camera_z))
    colors=rgb[ys[valid],xs[valid]] if rgb is not None else np.full(xyz.shape,180,dtype=np.uint8)
    return {"positions":np.round(xyz,4).ravel().tolist(),"colors":colors.ravel().tolist(),"point_count":len(xyz)}

def register(app,database,media,one):
    with database() as db:
        cols={r[1] for r in db.execute("PRAGMA table_info(projects)")}
        if "metric_depth_path" not in cols:db.execute("ALTER TABLE projects ADD COLUMN metric_depth_path TEXT")
    @app.post("/api/projects/{pid}/point-cloud")
    def cloud(pid:str,cal:Calibration):
        room=one("projects",pid)
        path=room.get("metric_depth_path")
        if not path or not path.startswith("/media/"):raise HTTPException(409,"Generate metric depth first")
        try:
            depth=load_depth(media/Path(path).name)
            h,w=depth.shape
            with Image.open(media/Path(room["image_path"]).name) as im:
                im=ImageOps.exif_transpose(im).convert("RGB")
                if abs(im.width/im.height-w/h)>.02:raise ValueError("Source and depth orientation differ")
                rgb=np.asarray(im.resize((w,h)))
            result=project(depth,cal,rgb)
            if not result["point_count"]:raise ValueError("No finite depth points")
            return {**result,"notice":"Estimated visible surfaces only. Camera parameters and scale must be calibrated; hidden surfaces are absent."}
        except (ValueError,OSError,RuntimeError) as exc:raise HTTPException(422,"Cannot decode/calibrate metric depth: "+str(exc)[:200]) from exc
