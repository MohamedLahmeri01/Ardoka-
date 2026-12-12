"""Local marketplace: transactional stock, quantity-tier group deals and orders.
No authentication or payments. All actors are unverified local pilot labels.
"""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
import json

from fastapi import HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

def now():
    return datetime.now(timezone.utc)

def fail(status, message):
    raise HTTPException(status, message)

def minor(value):
    return int((Decimal(str(value))*100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

class Stock(BaseModel):
    quantity: int = Field(ge=0, le=1000000)
    category: str = Field(default="Furniture", min_length=1, max_length=80)
    sku: str = Field(default="", max_length=100)
    listed: bool = True

class Tier(BaseModel):
    quantity: int = Field(ge=2, le=1000000)
    unit_price_minor: int = Field(gt=0, le=10000000000)

class Deal(BaseModel):
    product_id: str
    deadline: datetime
    tiers: list[Tier] = Field(min_length=1, max_length=10)
    @model_validator(mode="after")
    def validate_tiers(self):
        if self.deadline.utcoffset() is None or self.deadline <= now():
            raise ValueError("Deadline must be a future time with timezone")
        if self.deadline.timestamp() - now().timestamp() > 90*86400:
            raise ValueError("Maximum duration is 90 days")
        for a,b in zip(self.tiers,self.tiers[1:]):
            if b.quantity <= a.quantity or b.unit_price_minor >= a.unit_price_minor:
                raise ValueError("Tiers must increase in quantity and decrease in price")
        return self

class Buy(BaseModel):
    product_id: str
    buyer: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=1000)
    request_id: str = Field(min_length=8, max_length=100)

class Join(BaseModel):
    buyer: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=1000)
    request_id: str = Field(min_length=8, max_length=100)

class SceneCheckout(BaseModel):
    buyer: str = Field(min_length=1, max_length=100)
    request_id: str = Field(min_length=8, max_length=100)
    expected_total_minor: int = Field(ge=0)

class Action(BaseModel):
    action: str

def register(app, database, root):
    with database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS market_stock (
          product_id TEXT PRIMARY KEY REFERENCES products(id), available INTEGER NOT NULL CHECK(available>=0),
          category TEXT NOT NULL, sku TEXT NOT NULL, listed INTEGER NOT NULL CHECK(listed IN (0,1))
        );
        CREATE TABLE IF NOT EXISTS market_deals (
          id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id),
          deadline TEXT NOT NULL, tiers_json TEXT NOT NULL, status TEXT NOT NULL,
          final_price_minor INTEGER, created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_open_deal ON market_deals(product_id) WHERE status='open';
        CREATE TABLE IF NOT EXISTS market_pledges (
          id TEXT PRIMARY KEY, deal_id TEXT NOT NULL REFERENCES market_deals(id),
          buyer TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0),
          status TEXT NOT NULL, request_id TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS market_orders (
          id TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id),
          buyer TEXT NOT NULL, seller TEXT NOT NULL, product_name TEXT NOT NULL,
          quantity INTEGER NOT NULL CHECK(quantity>0), unit_price_minor INTEGER NOT NULL,
          status TEXT NOT NULL, deal_id TEXT REFERENCES market_deals(id),
          request_id TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS market_checkouts (
          request_id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
          buyer TEXT NOT NULL, total_minor INTEGER NOT NULL, order_ids_json TEXT NOT NULL
        );
        """)
    def row(db, sql, params=()):
        r=db.execute(sql,params).fetchone()
        return dict(r) if r else None

    def product(db,pid):
        p=row(db,"SELECT p.*,s.available,s.category,s.sku,s.listed FROM products p LEFT JOIN market_stock s ON s.product_id=p.id WHERE p.id=?",(pid,))
        if not p: fail(404,"Product not found")
        return p

    def reserve(db,pid,qty):
        if db.execute("UPDATE market_stock SET available=available-? WHERE product_id=? AND listed=1 AND available>=?",(qty,pid,qty)).rowcount != 1:
            fail(409,"Insufficient available inventory or listing disabled")

    def release(db,pid,qty):
        db.execute("UPDATE market_stock SET available=available+? WHERE product_id=?",(qty,pid))

    def order_dict(o):
        o["total_minor"]=o["quantity"]*o["unit_price_minor"]
        return o

    def campaign(db,did):
        d=row(db,"SELECT d.*,p.name AS product_name,p.seller,p.image_path,s.available FROM market_deals d JOIN products p ON p.id=d.product_id JOIN market_stock s ON s.product_id=p.id WHERE d.id=?",(did,))
        if not d: fail(404,"Deal not found")
        d["tiers"]=json.loads(d.pop("tiers_json"))
        d["committed_quantity"]=db.execute("SELECT COALESCE(SUM(quantity),0) FROM market_pledges WHERE deal_id=? AND status IN ('reserved','converted')",(did,)).fetchone()[0]
        d["current_price_minor"]=next((t["unit_price_minor"] for t in reversed(d["tiers"]) if t["quantity"]<=d["committed_quantity"]),None)
        d["next_tier"]=next((t for t in d["tiers"] if t["quantity"]>d["committed_quantity"]),None)
        d["expired"]=datetime.fromisoformat(d["deadline"])<=now()
        return d

    @app.get("/marketplace")
    def marketplace():
        return FileResponse(root/"app"/"static"/"marketplace.html")

    @app.get("/marketplace.js")
    def marketplace_js():
        return FileResponse(root/"app"/"static"/"marketplace.js",media_type="application/javascript")

    @app.get("/api/market/products")
    def catalog(q: str="", seller: str="", category: str="", include_unlisted: bool=False):
        with database() as db:
            sql="SELECT p.*,s.available,s.category,s.sku,s.listed FROM products p LEFT JOIN market_stock s ON p.id=s.product_id WHERE 1=1"
            args=[]
            if not include_unlisted: sql+=" AND s.listed=1"
            if q:
                sql+=" AND (p.name LIKE ? OR p.description LIKE ? OR p.style LIKE ?)"
                args.extend(["%"+q+"%"]*3)
            if seller: sql+=" AND p.seller=?"; args.append(seller)
            if category: sql+=" AND s.category=?"; args.append(category)
            return [dict(r) for r in db.execute(sql+" ORDER BY p.created_at DESC",args)]

    @app.put("/api/market/products/{pid}/stock")
    def set_stock(pid: str, payload: Stock):
        # quantity represents sellable, unreserved stock, not physical stock including holds.
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            product(db,pid)
            db.execute("""INSERT INTO market_stock(product_id,available,category,sku,listed) VALUES(?,?,?,?,?)
            ON CONFLICT(product_id) DO UPDATE SET available=excluded.available,category=excluded.category,sku=excluded.sku,listed=excluded.listed""",
                       (pid,payload.quantity,payload.category.strip() or "Furniture",payload.sku,payload.listed))
            return product(db,pid)

    @app.post("/api/market/orders",status_code=201)
    def purchase(payload: Buy):
        if payload.request_id.startswith(("deal:", "scene:")): fail(422,"Reserved request ID prefix")
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            existing=row(db,"SELECT * FROM market_orders WHERE request_id=?",(payload.request_id,))
            if existing:
                if (existing["product_id"],existing["buyer"],existing["quantity"],existing["deal_id"])!=(payload.product_id,payload.buyer,payload.quantity,None):
                    fail(409,"Request ID already used")
                return order_dict(existing)
            p=product(db,payload.product_id)
            if minor(p["price_dzd"])<=0: fail(422,"Product requires a positive price")
            reserve(db,payload.product_id,payload.quantity)
            oid=uuid4().hex
            db.execute("INSERT INTO market_orders VALUES(?,?,?,?,?,?,?,?,?,?,?)",(oid,p["id"],payload.buyer,p["seller"],p["name"],payload.quantity,minor(p["price_dzd"]),"confirmed",None,payload.request_id,now().isoformat()))
            return order_dict(row(db,"SELECT * FROM market_orders WHERE id=?",(oid,)))

    @app.get("/api/market/orders")
    def orders(buyer: str="", seller: str=""):
        if not buyer and not seller: fail(422,"Supply buyer or seller label")
        with database() as db:
            return [order_dict(dict(r)) for r in db.execute("SELECT * FROM market_orders WHERE (?='' OR buyer=?) AND (?='' OR seller=?) ORDER BY created_at DESC",(buyer,buyer,seller,seller))]

    @app.post("/api/market/orders/{oid}/action")
    def order_action(oid: str,payload: Action):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            o=row(db,"SELECT * FROM market_orders WHERE id=?",(oid,))
            if not o: fail(404,"Order not found")
            target={"cancel":"cancelled","fulfill":"fulfilled"}.get(payload.action)
            if not target: fail(422,"Unknown action")
            if o["status"]==target: return order_dict(o)
            if o["status"]!="confirmed": fail(409,"Order is not confirmed")
            if target=="cancelled": release(db,o["product_id"],o["quantity"])
            db.execute("UPDATE market_orders SET status=? WHERE id=?",(target,oid))
            return order_dict(row(db,"SELECT * FROM market_orders WHERE id=?",(oid,)))

    @app.post("/api/market/deals",status_code=201)
    def create_deal(payload: Deal):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            p=product(db,payload.product_id)
            if not p["listed"] or not p["available"]: fail(409,"List stocked product first")
            if payload.tiers[-1].quantity>p["available"]: fail(422,"Highest tier exceeds available inventory")
            if payload.tiers[0].unit_price_minor>=minor(p["price_dzd"]): fail(422,"Group price must be lower than retail")
            if row(db,"SELECT id FROM market_deals WHERE product_id=? AND status='open'",(p["id"],)): fail(409,"Product already has an open deal")
            did=uuid4().hex
            db.execute("INSERT INTO market_deals VALUES(?,?,?,?,?,?,?)",(did,p["id"],payload.deadline.astimezone(timezone.utc).isoformat(),json.dumps([t.model_dump() for t in payload.tiers]),"open",None,now().isoformat()))
            return campaign(db,did)

    @app.get("/api/market/deals")
    def deals(seller: str="", include_closed: bool=False):
        with database() as db:
            ids=db.execute("SELECT d.id FROM market_deals d JOIN products p ON p.id=d.product_id WHERE (?='' OR p.seller=?) AND (? OR d.status='open') ORDER BY d.created_at DESC",(seller,seller,include_closed)).fetchall()
            return [campaign(db,r[0]) for r in ids]

    @app.post("/api/market/deals/{did}/join",status_code=201)
    def join(did: str,payload: Join):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            old=row(db,"SELECT * FROM market_pledges WHERE request_id=?",(payload.request_id,))
            if old:
                if (old["deal_id"],old["buyer"],old["quantity"])!=(did,payload.buyer,payload.quantity): fail(409,"Request ID already used")
                return old
            d=campaign(db,did)
            if d["status"]!="open" or d["expired"]: fail(409,"Deal is closed or past deadline")
            reserve(db,d["product_id"],payload.quantity)
            pid=uuid4().hex
            db.execute("INSERT INTO market_pledges VALUES(?,?,?,?,?,?,?)",(pid,did,payload.buyer,payload.quantity,"reserved",payload.request_id,now().isoformat()))
            return row(db,"SELECT * FROM market_pledges WHERE id=?",(pid,))

    @app.get("/api/market/pledges")
    def pledges(buyer: str=Query(min_length=1,max_length=100)):
        with database() as db:
            return [dict(r) for r in db.execute("SELECT g.*,p.name AS product_name,d.deadline,d.status AS deal_status FROM market_pledges g JOIN market_deals d ON g.deal_id=d.id JOIN products p ON p.id=d.product_id WHERE g.buyer=? ORDER BY g.created_at DESC",(buyer,))]

    @app.post("/api/market/pledges/{pid}/cancel")
    def cancel_pledge(pid: str):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            p=row(db,"SELECT * FROM market_pledges WHERE id=?",(pid,))
            if not p: fail(404,"Reservation not found")
            if p["status"]=="cancelled": return p
            d=campaign(db,p["deal_id"])
            if p["status"]!="reserved" or d["status"]!="open" or d["expired"]: fail(409,"Reservation cannot be cancelled")
            release(db,d["product_id"],p["quantity"])
            db.execute("UPDATE market_pledges SET status='cancelled' WHERE id=?",(pid,))
            return row(db,"SELECT * FROM market_pledges WHERE id=?",(pid,))

    @app.post("/api/market/deals/{did}/action")
    def close_deal(did: str,payload: Action):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            d=campaign(db,did)
            if payload.action not in ("settle","cancel"): fail(422,"Unknown action")
            if d["status"]!="open": return d
            if payload.action=="settle" and not d["expired"] and d["committed_quantity"]<d["tiers"][-1]["quantity"]:
                fail(409,"Wait until deadline or highest tier is reached")
            price=d["current_price_minor"] if payload.action=="settle" else None
            holds=[dict(r) for r in db.execute("SELECT * FROM market_pledges WHERE deal_id=? AND status='reserved'",(did,))]
            for h in holds:
                if price is None:
                    release(db,d["product_id"],h["quantity"])
                    db.execute("UPDATE market_pledges SET status='cancelled' WHERE id=?",(h["id"],))
                else:
                    db.execute("INSERT INTO market_orders VALUES(?,?,?,?,?,?,?,?,?,?,?)",(uuid4().hex,d["product_id"],h["buyer"],d["seller"],d["product_name"],h["quantity"],price,"confirmed",did,"deal:"+h["id"],now().isoformat()))
                    db.execute("UPDATE market_pledges SET status='converted' WHERE id=?",(h["id"],))
            db.execute("UPDATE market_deals SET status=?,final_price_minor=? WHERE id=?",("settled" if price is not None else ("cancelled" if payload.action=="cancel" else "failed"),price,did))
            return campaign(db,did)


    def scene_quote(db,project_id):
        room=row(db,"SELECT id,name,scene_json FROM projects WHERE id=?",(project_id,))
        if not room: fail(404,"Project not found")
        counts={}
        for item in json.loads(room["scene_json"]):
            pid=item["product_id"]
            counts[pid]=counts.get(pid,0)+1
        lines=[]
        for pid,qty in sorted(counts.items()):
            p=product(db,pid)
            price=minor(p["price_dzd"])
            lines.append({"product_id":pid,"name":p["name"],"seller":p["seller"],"quantity":qty,"available":p["available"] or 0,"listed":bool(p["listed"]),"unit_price_minor":price,"total_minor":price*qty,"orderable":bool(p["listed"] and price>0 and (p["available"] or 0)>=qty)})
        return {"project_id":project_id,"project_name":room["name"],"items":lines,"total_minor":sum(x["total_minor"] for x in lines),"orderable":bool(lines) and all(x["orderable"] for x in lines)}

    @app.get("/api/market/projects/{project_id}/quote")
    def quote_project(project_id: str):
        with database() as db:
            db.execute("BEGIN")
            return scene_quote(db,project_id)

    @app.post("/api/market/projects/{project_id}/checkout",status_code=201)
    def checkout_project(project_id: str,payload: SceneCheckout):
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            prior=row(db,"SELECT * FROM market_checkouts WHERE request_id=?",(payload.request_id,))
            if prior:
                if (prior["project_id"],prior["buyer"],prior["total_minor"])!=(project_id,payload.buyer,payload.expected_total_minor):
                    fail(409,"Request ID already used")
                return {"project_id":project_id,"total_minor":prior["total_minor"],"orders":[order_dict(row(db,"SELECT * FROM market_orders WHERE id=?",(oid,))) for oid in json.loads(prior["order_ids_json"])]}
            q=scene_quote(db,project_id)
            if not q["orderable"]: fail(409,"One or more scene products are unavailable or the scene is empty")
            if q["total_minor"]!=payload.expected_total_minor: fail(409,"Quote changed. Refresh before ordering")
            ids=[]
            for line in q["items"]:
                reserve(db,line["product_id"],line["quantity"])
                oid=uuid4().hex
                db.execute("INSERT INTO market_orders VALUES(?,?,?,?,?,?,?,?,?,?,?)",(oid,line["product_id"],payload.buyer,line["seller"],line["name"],line["quantity"],line["unit_price_minor"],"confirmed",None,"scene:"+uuid4().hex,now().isoformat()))
                ids.append(oid)
            db.execute("INSERT INTO market_checkouts VALUES(?,?,?,?,?)",(payload.request_id,project_id,payload.buyer,q["total_minor"],json.dumps(ids)))
            return {"project_id":project_id,"total_minor":q["total_minor"],"orders":[order_dict(row(db,"SELECT * FROM market_orders WHERE id=?",(oid,))) for oid in ids]}
