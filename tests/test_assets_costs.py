import io,json,struct
from PIL import Image
import pytest
from app.assets import validate_glb,persist,allowed
from test_api import get_client
def glb(doc):
    data=json.dumps(doc).encode();data+=b" "*((-len(data))%4)
    return struct.pack("<4sIIII",b"glTF",2,20+len(data),len(data),0x4E4F534A)+data
def test_asset_validation(tmp_path):
    raw=glb({"asset":{"version":"2.0"},"meshes":[{}]})
    assert validate_glb(raw)["meshes"]
    with pytest.raises(ValueError):validate_glb(raw[:-1])
    with pytest.raises(ValueError):validate_glb(glb({"asset":{"version":"2.0"},"meshes":[{}],"images":[{"uri":"https://example.com/a.png"}]}))
    with pytest.raises(ValueError):allowed("https://127.0.0.1/asset")
    with pytest.raises(ValueError):allowed("https://cdn.wavespeed.ai.evil.example/asset")
    b=io.BytesIO();Image.new("RGB",(3,3)).save(b,format="PNG")
    class R:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def raise_for_status(self):pass
        def iter_bytes(self):yield b.getvalue()
    class C:
        def stream(self,*a,**k):return R()
    path=persist(C(),"https://cdn.wavespeed.ai/a.png","empty_room",tmp_path)
    assert (tmp_path/path.split("/")[-1]).is_file()
    assert persist(C(),"https://cdn.wavespeed.ai/b.png","depth_map",tmp_path)==path
def test_cost_limit(tmp_path,monkeypatch):
    c=get_client(tmp_path,monkeypatch)
    from app import main,costs
    monkeypatch.setenv("ARDOKA_DZD_PER_USD","250")
    monkeypatch.setenv("ARDOKA_DAILY_AI_LIMIT_DZD","25")
    with main.database() as db:
        db.execute("BEGIN IMMEDIATE")
        costs.reserve(db,"one","furniture_3d")
    assert c.get("/api/ai/spend").json()["estimated_reserved_minor"]==2500
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        with main.database() as db:
            db.execute("BEGIN IMMEDIATE");costs.reserve(db,"two","depth_map")
    assert e.value.status_code==429
