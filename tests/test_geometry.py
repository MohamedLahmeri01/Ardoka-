from test_design import fixture

def test_architecture_validation_and_clearance(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    chair=p("Chair","Modern",1000)
    url="/api/projects/"+room["id"]
    arch={"openings":[{"wall":"north","kind":"door","offset":1.5,"width":1,"bottom":0,"height":2}],"obstacles":[{"kind":"column","x":1,"z":0,"width":.5,"depth":.5,"height":2.8}],"confirmed":True}
    r=c.put(url+"/architecture",json=arch)
    assert r.status_code==200,r.text
    assert c.get(url).json()["architecture"]["confirmed"]
    assert c.get("/api/projects").json()[0]["architecture"]["confirmed"]
    assert c.put(url+"/architecture",json={**arch,"openings":[{**arch["openings"][0],"offset":4}]}).status_code==422
    for x,z in [(0,-2),(1,0)]:
        assert c.put(url+"/scene",json={"items":[{"id":"chair","product_id":chair["id"],"x":x,"z":z,"rotation":0}]}).status_code==422
    assert c.put(url+"/scene",json={"items":[{"id":"chair","product_id":chair["id"],"x":0,"z":0,"rotation":0}]}).status_code==200
    assert c.put(url+"/architecture",json={**arch,"obstacles":[{**arch["obstacles"][0],"x":0}]}).status_code==409
