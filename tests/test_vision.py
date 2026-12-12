from test_design import fixture
def test_architecture_proposal_requires_review_and_reuses_cache(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    from app import vision
    monkeypatch.setenv("WAVESPEED_API_KEY","test")
    calls=[]
    def fake(*a):
        calls.append(a);return {"confirmed":True,"openings":[{"kind":"window","wall":"north","offset":.5,"width":1,"bottom":1,"height":1}],"obstacles":[]}
    monkeypatch.setattr(vision,"request_json",fake)
    u="/api/projects/"+room["id"]+"/architecture/proposal"
    r=c.post(u)
    assert r.status_code==200,r.text
    assert r.json()["architecture"]["confirmed"] is False
    assert c.get("/api/projects/"+room["id"]).json()["architecture"]=={}
    assert c.post(u).json()["cached"] is True and len(calls)==1
def test_visual_tags_persist(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    product=p("Chair","Modern",1000)
    from app import vision
    monkeypatch.setenv("WAVESPEED_API_KEY","test")
    monkeypatch.setattr(vision,"request_json",lambda *a:{"colors":["Beige"],"materials":["apparent fabric"],"styles":["Scandinavian"],"description":"Beige upholstered chair"})
    url="/api/products/"+product["id"]+"/visual-analysis"
    assert c.post(url).status_code==200
    assert c.post(url).json()["cached"]
    assert "Beige" in c.get("/api/products").json()[0]["visual_json"]
