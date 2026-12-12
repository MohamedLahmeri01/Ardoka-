"""Bounded, fixed-pose catalog substitution. Does not perform spatial placement."""
from fastapi import HTTPException
from pydantic import BaseModel,Field
from app.design import ObjectItem,minor,kind,score,fits

class Optimize(BaseModel):
    items:list[ObjectItem]=Field(min_length=1,max_length=20)
    budget_dzd:int=Field(ge=1,le=100000000)
    locked_ids:list[str]=Field(default_factory=list,max_length=20)
    allow_previews:bool=False

def optimize(room,items,products,budget,locked,previews,max_nodes=30000):
    if len({x["id"] for x in items})!=len(items):raise HTTPException(422,"Duplicate item IDs")
    if any(x["product_id"] not in products for x in items):raise HTTPException(422,"Unknown product")
    if not set(locked)<={x["id"] for x in items}:raise HTTPException(422,"Unknown locked item")
    options=[]
    catalog_limited=False
    for item in items:
        original=products[item["product_id"]]
        original_price=minor(original["price_dzd"])
        candidates=[]
        for p in products.values():
            if item["id"] in locked and p["id"]!=original["id"]:continue
            if kind(p)!=kind(original) or not p.get("listed") or not p.get("available") or p["price_dzd"]<=0 or minor(p["price_dzd"])>original_price:continue
            if not previews and not p.get("model_path"):continue
            proposed={**item,"product_id":p["id"]}
            if not fits(room,proposed,p,[],products,gap=0):continue
            quality=score(p,room["prompt"],original["style"])+int(p["id"]==original["id"])
            candidates.append((proposed,minor(p["price_dzd"]),quality))
        candidates.sort(key=lambda x:(-x[2],x[1],x[0]["product_id"]))
        if len(candidates)>8:
            catalog_limited=True
            cheapest=min(candidates,key=lambda x:x[1])
            candidates=candidates[:7]+[cheapest] if cheapest not in candidates[:7] else candidates[:8]
        if not candidates:return {"status":"no_candidate","items":[],"catalog_limited":catalog_limited,"search_truncated":False,"nodes":0}
        options.append(candidates)
    order=sorted(range(len(items)),key=lambda i:len(options[i]))
    groups=[options[i] for i in order]
    min_remaining=[0]*(len(groups)+1)
    max_quality=[0]*(len(groups)+1)
    for i in range(len(groups)-1,-1,-1):
        min_remaining[i]=min_remaining[i+1]+min(c[1] for c in groups[i])
        max_quality[i]=max_quality[i+1]+max(c[2] for c in groups[i])
    best=None;best_key=None;nodes=0;truncated=False
    def walk(i,placed,counts,total,quality):
        nonlocal best,best_key,nodes,truncated
        if nodes>=max_nodes:truncated=True;return
        nodes+=1
        if total+min_remaining[i]>budget:return
        if best_key and quality+max_quality[i]<best_key[0]:return
        if i==len(groups):
            key=(quality,-total)
            if best_key is None or key>best_key:best_key=key;best=(list(placed),total,quality)
            return
        for obj,cost,q in groups[i]:
            pid=obj["product_id"];p=products[pid]
            if counts.get(pid,0)>=p["available"] or total+cost>budget:continue
            if not fits(room,obj,p,placed,products,gap=0):continue
            counts[pid]=counts.get(pid,0)+1;placed.append(obj)
            walk(i+1,placed,counts,total+cost,quality+q)
            placed.pop();counts[pid]-=1
            if truncated:return
    walk(0,[],{},0,0)
    result={"catalog_limited":catalog_limited,"search_truncated":truncated,"nodes":nodes}
    if best is None:return {**result,"status":"no_solution_found","items":[]}
    lookup={x["id"]:x for x in best[0]}
    old=sum(minor(products[x["product_id"]]["price_dzd"]) for x in items)
    return {**result,"status":"proposal","items":[lookup[x["id"]] for x in items],"total_minor":best[1],"savings_minor":old-best[1],"changed_count":sum(lookup[x["id"]]["product_id"]!=x["product_id"] for x in items),"method":"bounded_fixed_pose_substitution","notice":"Retail prices only; group discounts are conditional. Local visual/style score is approximate. Not a guarantee of global optimality."}

def register(app,database,one):
    @app.post("/api/projects/{pid}/design/optimize-budget")
    def optimize_budget(pid:str,payload:Optimize):
        room=one("projects",pid)
        with database() as db:
            products={p["id"]:p for p in map(dict,db.execute("SELECT p.*,s.category,s.available,s.listed FROM products p LEFT JOIN market_stock s ON s.product_id=p.id"))}
        return optimize(room,[x.model_dump() for x in payload.items],products,payload.budget_dzd*100,set(payload.locked_ids),payload.allow_previews)
