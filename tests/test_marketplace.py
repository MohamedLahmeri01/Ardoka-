from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from test_api import get_client, new_image

def setup(tmp_path, monkeypatch, stock=10):
    c=get_client(tmp_path,monkeypatch)
    p=c.post('/api/products',json={'name':'Test chair','seller':'Test shop','image_path':new_image(c),'width':.6,'depth':.6,'height':.9,'price_dzd':10000}).json()
    assert c.get('/api/market/products').json()==[]
    assert c.put('/api/market/products/'+p['id']+'/stock',json={'quantity':stock,'category':'Furniture','sku':'CHAIR','listed':True}).status_code==200
    return c,p['id']

def create(c,pid):
    r=c.post('/api/market/deals',json={'product_id':pid,'deadline':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),'tiers':[{'quantity':3,'unit_price_minor':900000},{'quantity':5,'unit_price_minor':800000}]})
    assert r.status_code==201,r.text
    return r.json()['id']

def stock(c):
    return c.get('/api/market/products').json()[0]['available']

def test_purchase_idempotency_and_cancel(tmp_path,monkeypatch):
    c,pid=setup(tmp_path,monkeypatch)
    payload={'product_id':pid,'buyer':'buyer','quantity':2,'request_id':'order-1234'}
    r=c.post('/api/market/orders',json=payload)
    assert r.status_code==201,r.text
    o=r.json()
    assert o['total_minor']==2000000
    assert c.post('/api/market/orders',json=payload).json()['id']==o['id']
    assert stock(c)==8
    assert c.post('/api/market/orders',json={**payload,'request_id':'order-5678','quantity':9}).status_code==409
    assert c.post('/api/market/orders/'+o['id']+'/action',json={'action':'cancel'}).status_code==200
    assert c.post('/api/market/orders/'+o['id']+'/action',json={'action':'cancel'}).status_code==200
    assert stock(c)==10

def test_group_uniform_price_and_inventory(tmp_path,monkeypatch):
    c,pid=setup(tmp_path,monkeypatch)
    did=create(c,pid)
    url='/api/market/deals/'+did
    a={'buyer':'A','quantity':2,'request_id':'pledge-123'}
    assert c.post(url+'/join',json=a).status_code==201
    assert c.post(url+'/join',json=a).status_code==201
    assert stock(c)==8
    assert c.post(url+'/action',json={'action':'settle'}).status_code==409
    assert c.post(url+'/join',json={'buyer':'B','quantity':3,'request_id':'pledge-456'}).status_code==201
    assert stock(c)==5
    r=c.post(url+'/action',json={'action':'settle'})
    assert r.status_code==200,r.text
    assert r.json()['final_price_minor']==800000
    orders=c.get('/api/market/orders',params={'seller':'Test shop'}).json()
    assert len(orders)==2 and all(o['unit_price_minor']==800000 for o in orders)
    assert c.post(url+'/action',json={'action':'settle'}).status_code==200
    assert len(c.get('/api/market/orders',params={'seller':'Test shop'}).json())==2
    assert stock(c)==5

def test_cancellation_and_expired_minimum(tmp_path,monkeypatch):
    c,pid=setup(tmp_path,monkeypatch)
    did=create(c,pid)
    url='/api/market/deals/'+did
    r=c.post(url+'/join',json={'buyer':'A','quantity':1,'request_id':'pledge-abc'})
    assert r.status_code==201
    assert stock(c)==9
    assert c.post('/api/market/pledges/'+r.json()['id']+'/cancel').status_code==200
    assert stock(c)==10
    assert c.post(url+'/join',json={'buyer':'A','quantity':1,'request_id':'pledge-def'}).status_code==201
    from app import main
    with main.database() as db:
        db.execute("UPDATE market_deals SET deadline=? WHERE id=?",((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),did))
    assert c.post(url+'/join',json={'buyer':'B','quantity':1,'request_id':'pledge-ghi'}).status_code==409
    assert c.post(url+'/action',json={'action':'settle'}).json()['status']=='failed'
    assert stock(c)==10
    assert c.get('/api/market/orders',params={'buyer':'A'}).json()==[]

def test_concurrent_purchase(tmp_path,monkeypatch):
    c,pid=setup(tmp_path,monkeypatch,stock=1)
    def buy(i):
        return c.post('/api/market/orders',json={'product_id':pid,'buyer':str(i),'quantity':1,'request_id':'concurrent-'+str(i)}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(buy,range(2)))==[201,409]
    assert stock(c)==0

def test_marketplace_assets(tmp_path,monkeypatch):
    c=get_client(tmp_path,monkeypatch)
    assert c.get('/marketplace').status_code==200
    assert c.get('/marketplace.js').status_code==200


def test_scene_quote_and_atomic_checkout(tmp_path,monkeypatch):
    c,pid=setup(tmp_path,monkeypatch,stock=3)
    room=c.post('/api/projects',json={'name':'Shopping room','image_path':new_image(c)}).json()
    rid=room['id']
    items=[{'id':'chair1','product_id':pid,'x':-1,'z':0},{'id':'chair2','product_id':pid,'x':1,'z':0}]
    assert c.put('/api/projects/'+rid+'/scene',json={'items':items}).status_code==200
    url='/api/market/projects/'+rid
    quote=c.get(url+'/quote').json()
    assert quote['orderable'] and quote['total_minor']==2000000
    assert quote['items'][0]['quantity']==2
    payload={'buyer':'buyer','request_id':'scene-order-1','expected_total_minor':2000000}
    assert c.post(url+'/checkout',json={**payload,'expected_total_minor':1}).status_code==409
    assert stock(c)==3
    r=c.post(url+'/checkout',json=payload)
    assert r.status_code==201,r.text
    assert stock(c)==1
    assert c.post(url+'/checkout',json=payload).json()['orders'][0]['id']==r.json()['orders'][0]['id']
    assert stock(c)==1
    assert c.post(url+'/checkout',json={**payload,'request_id':'scene-order-2'}).status_code==409
    assert stock(c)==1
