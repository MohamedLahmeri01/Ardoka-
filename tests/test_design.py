from test_api import get_client,new_image
from app.design import overlaps

def fixture(tmp_path,monkeypatch):
    c=get_client(tmp_path,monkeypatch)
    path=new_image(c)
    def product(name,style,price,width=.7,depth=.7,height=.9,stock=5,listed=True):
        p=c.post('/api/products',json={'name':name,'seller':'Shop','image_path':path,'width':width,'depth':depth,'height':height,'price_dzd':price,'style':style}).json()
        assert c.put('/api/market/products/'+p['id']+'/stock',json={'quantity':stock,'category':'Furniture','listed':listed}).status_code==200
        return p
    room=c.post('/api/projects',json={'name':'Room','image_path':path,'prompt':'Modern oak living room','width':4,'depth':5,'height':2.8}).json()
    return c,product,room

def test_local_budget_geometry_and_inventory(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    a=p('Oak sofa','Modern oak',40000,1.8,.8)
    b=p('Oak chair','Modern oak',15000)
    d=p('Oak lamp','Modern oak',5000,.3,.3,1.2)
    p('Huge bed','Modern oak',1000,10,10)
    p('Unavailable table','Modern oak',1000,stock=0)
    p('Unlisted cabinet','Modern oak',1000,listed=False)
    url='/api/projects/'+room['id']+'/design/plan'
    assert c.post(url,json={'use_ai':False}).json()['items']==[]
    r=c.post(url,json={'use_ai':False,'allow_previews':True,'budget_dzd':45000})
    assert r.status_code==200,r.text
    q=r.json()
    assert q['method']=='local_catalog_heuristic' and q['total_minor']<=4500000
    assert q['items'] and q['candidate_count']==3
    byid={x['id']:x for x in (a,b,d)}
    for i,x in enumerate(q['items']):
        for y in q['items'][i+1:]:
            assert not overlaps(x,byid[x['product_id']],y,byid[y['product_id']])
    assert c.put('/api/projects/'+room['id']+'/scene',json={'items':q['items']}).status_code==200

def test_replacements_preserve_pose_filter_budget_and_stock(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    old=p('Old sofa','Modern',50000,1.5,.8)
    new=p('Oak sofa','Modern oak',30000,1.4,.7)
    p('Wide sofa','Modern',10000,3.8,2)
    p('Wrong category chair','Modern',1000)
    p('Out of stock sofa','Modern',1000,stock=0)
    other=p('Table','Modern',5000)
    items=[{'id':'old','product_id':old['id'],'x':0,'z':0,'rotation':0},{'id':'table','product_id':other['id'],'x':1.3,'z':0,'rotation':0}]
    r=c.post('/api/projects/'+room['id']+'/design/replacements',json={'items':items,'item_id':'old','allow_previews':True,'budget_dzd':40000,'cheaper_only':True})
    assert r.status_code==200,r.text
    opts=r.json()['options']
    assert [x['product_id'] for x in opts]==[new['id']]
    assert opts[0]['item']=={**items[0],'product_id':new['id']}
    assert opts[0]['savings_minor']==2000000
    assert opts[0]['scene_total_minor']==3500000
    assert c.get('/api/projects/'+room['id']).json()['scene']==[]

def test_wavespeed_rank_cache_and_validation(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    a=p('Oak chair','Modern',10000)
    from app import design
    monkeypatch.setenv('WAVESPEED_API_KEY','fake-key')
    calls=[]
    class R:
        def raise_for_status(self): pass
        def json(self): return {'choices':[{'message':{'content':'{"product_ids":["'+a['id']+'"]}'}}],'usage':{'prompt_tokens':123,'completion_tokens':12}}
    def post(url,**kwargs):
        assert url==design.ENDPOINT
        assert kwargs['headers']['Authorization']=='Bearer fake-key'
        assert kwargs['json']['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,')
        calls.append(url)
        return R()
    monkeypatch.setattr(design.httpx,'post',post)
    url='/api/projects/'+room['id']+'/design/plan'
    payload={'use_ai':True,'allow_previews':True,'budget_dzd':20000}
    first=c.post(url,json=payload)
    assert first.status_code==200,first.text
    assert first.json()['method']=='wavespeed_vision_catalog' and first.json()['usage']['prompt_tokens']==123
    second=c.post(url,json=payload)
    assert second.json()['method']=='wavespeed_cached' and len(calls)==1
    class Bad(R):
        def json(self): return {'choices':[{'message':{'content':'{"product_ids":["nonexistent"]}'}}]}
    monkeypatch.setattr(design.httpx,'post',lambda *a,**k:Bad())
    assert c.post(url,json={**payload,'budget_dzd':21000}).status_code==502
    monkeypatch.delenv('WAVESPEED_API_KEY')
    assert c.post(url,json=payload).status_code==503

def test_reuse_existing_paid_asset(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    from app import main
    monkeypatch.setenv('WAVESPEED_API_KEY','fake-key')
    with main.database() as db:
        db.execute("UPDATE projects SET empty_image_path=? WHERE id=?",('https://example.net/empty.png',room['id']))
    r=c.post('/api/jobs',json={'kind':'empty_room','project_id':room['id']})
    assert r.status_code==409
    assert c.get('/api/jobs').json()==[]


def test_manual_scene_rejects_overlaps_and_tall_products(tmp_path,monkeypatch):
    c,p,room=fixture(tmp_path,monkeypatch)
    chair=p('Chair','Modern',1000)
    tall=p('Tall lamp','Modern',1000,height=3.5)
    url='/api/projects/'+room['id']+'/scene'
    a={'id':'a','product_id':chair['id'],'x':0,'z':0,'rotation':0}
    assert c.put(url,json={'items':[a,{**a,'id':'b','x':.1}]}).status_code==422
    assert c.put(url,json={'items':[{**a,'product_id':tall['id']}]}).status_code==422
    assert c.put(url,json={'items':[a,{**a,'id':'b','x':1.2}]}).status_code==200
