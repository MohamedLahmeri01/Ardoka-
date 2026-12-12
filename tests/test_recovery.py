from test_api import get_client,new_image
def test_recheck_existing_prediction(tmp_path,monkeypatch):
    c=get_client(tmp_path,monkeypatch)
    from app import main,assets
    room=c.post('/api/projects',json={'name':'Recovery room','image_path':new_image(c)}).json()
    with main.database() as db:
        db.execute("INSERT INTO jobs (id,kind,project_id,status,prediction_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",("recover","depth_map",room["id"],"needs_recheck","provider-123",main.utcnow(),main.utcnow()))
    monkeypatch.setenv("WAVESPEED_API_KEY","test")
    class R:
        def raise_for_status(self):pass
        def json(self):return {"data":{"status":"completed","outputs":["https://cdn.wavespeed.ai/depth.png"]}}
    class C:
        def __init__(self,*a,**k):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def get(self,url,**kw):
            assert url.endswith("/provider-123/result")
            return R()
        def post(self,*a,**k):raise AssertionError("Recovery must not submit a new task")
    monkeypatch.setattr(main.httpx,"Client",C)
    monkeypatch.setattr(assets,"persist",lambda *a:"/media/recovered.png")
    class Thread:
        def __init__(self,target,args,**kw):self.target=target;self.args=args
        def start(self):self.target(*self.args)
    monkeypatch.setattr(main.threading,"Thread",Thread)
    # Call endpoint directly: replacing threading.Thread must not affect TestClient internals.
    assert main.recheck_prediction("recover")["status"]=="completed"
    assert main.one("projects",room["id"])["depth_image_path"]=="/media/recovered.png"
