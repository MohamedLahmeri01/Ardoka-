from test_design import fixture
def test_atomic_resize_and_versions(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    sofa=p("Sofa","Modern",1000,1.5,.8)
    url="/api/projects/"+room["id"]
    a={"id":"sofa","product_id":sofa["id"],"x":1,"z":0,"rotation":0}
    assert c.put(url+"/scene",json={"items":[a]}).status_code==200
    assert c.put(url+"/room",json={"width":2,"depth":5,"height":2.8}).status_code==422
    assert c.get(url).json()["width"]==4
    assert c.put(url+"/scene",json={"items":[{**a,"x":0}]}).status_code==200
    history=c.get(url+"/versions").json()
    assert len(history)==2 and history[0]["item_count"]==1
    assert c.post(url+"/versions/"+history[0]["id"]+"/restore").json()["scene"]==[a]
    other=c.post("/api/projects",json={"name":"Other room","image_path":room["image_path"]}).json()
    assert c.post("/api/projects/"+other["id"]+"/versions/"+history[0]["id"]+"/restore").status_code==404
