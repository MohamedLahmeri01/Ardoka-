"""Persist provider output locally; validate content and refuse untrusted hosts."""
import hashlib
import io
import json
import os
import struct
from urllib.parse import urlparse
from PIL import Image

def allowed(url):
    u=urlparse(url)
    host=(u.hostname or "").lower()
    extra={x.strip().lower() for x in os.getenv("WAVESPEED_ASSET_HOSTS","").split(",") if x.strip()}
    if u.scheme!="https" or u.username or u.password or u.port not in (None,443) or not (host=="wavespeed.ai" or host.endswith(".wavespeed.ai") or host in extra):
        raise ValueError("Unapproved asset host; verify provider output hostname and configure WAVESPEED_ASSET_HOSTS")
    return url

def validate_glb(raw):
    if len(raw)<20:raise ValueError("Invalid GLB")
    magic,version,total=struct.unpack_from("<4sII",raw)
    if magic!=b"glTF" or version!=2 or total!=len(raw):raise ValueError("Invalid GLB header")
    offset=12;doc=None
    while offset<len(raw):
        if offset+8>len(raw):raise ValueError("Invalid GLB chunk")
        length,kind=struct.unpack_from("<II",raw,offset);offset+=8
        if length%4 or offset+length>len(raw):raise ValueError("Invalid GLB chunk size")
        if kind==0x4E4F534A:
            if doc is not None:raise ValueError("Duplicate GLB JSON")
            doc=json.loads(raw[offset:offset+length].decode("utf8").strip(" \x00"))
        offset+=length
    if not isinstance(doc,dict) or doc.get("asset",{}).get("version")!="2.0" or not doc.get("meshes"):raise ValueError("GLB has no mesh")
    # Require self-contained assets; prohibit arbitrary external fetches by browser.
    for entry in (doc.get("buffers",[])+doc.get("images",[])):
        if "uri" in entry and not str(entry["uri"]).startswith("data:"):raise ValueError("GLB has external dependencies")
    return doc

def persist(client,url,kind,media):
    url=allowed(url)
    limit=45*1024*1024 if kind in {"furniture_3d","metric_exr"} else 18*1024*1024
    content=bytearray()
    with client.stream("GET",url,follow_redirects=False) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            content.extend(chunk)
            if len(content)>limit:raise ValueError("Generated asset exceeds size limit")
    raw=bytes(content)
    if kind=="furniture_3d":
        validate_glb(raw);ext=".glb"
    elif kind=="metric_exr":
        if len(raw)<16 or raw[:4]!=b"\x76\x2f\x31\x01":raise ValueError("Invalid OpenEXR header")
        ext=".exr"
    else:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>36_000_000:raise ValueError("Generated image too large")
            im.verify()
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("PNG","JPEG","WEBP"):raise ValueError("Unsupported generated image format")
            ext={"PNG":".png","JPEG":".jpg","WEBP":".webp"}[im.format]
    name=hashlib.sha256(raw).hexdigest()+ext
    dest=media/name
    if not dest.exists():
        import tempfile
        with tempfile.NamedTemporaryFile(dir=media,delete=False) as f:
            temp=f.name
            f.write(raw)
        try:os.replace(temp,dest)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    return "/media/"+name
