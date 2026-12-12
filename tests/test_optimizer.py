from test_design import fixture
def test_fixed_pose_budget_optimizer(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    sofa=p("Oak sofa","Modern oak",50000,1.4,.7)
    alternative=p("Oak budget sofa","Modern oak",30000,1.3,.7)
    chair=p("Chair","Modern",20000)
    cheapchair=p("Chair budget","Modern",10000)
    items=[{"id":"a","product_id":sofa["id"],"x":-1,"z":0,"rotation":0},{"id":"b","product_id":chair["id"],"x":1,"z":0,"rotation":0}]
    url="/api/projects/"+room["id"]+"/design/optimize-budget"
    body={"items":items,"budget_dzd":50000,"locked_ids":["b"],"allow_previews":True}
    r=c.post(url,json=body)
    assert r.status_code==200,r.text
    result=r.json()
    assert result["status"]=="proposal" and result["total_minor"]==5000000
    assert result["items"]==[{**items[0],"product_id":alternative["id"]},items[1]]
    assert result["savings_minor"]==2000000
    assert c.post(url,json={**body,"budget_dzd":40000}).json()["status"]=="no_solution_found"
    assert c.get("/api/projects/"+room["id"]).json()["scene"]==[]
