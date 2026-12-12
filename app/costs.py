"""Conservative estimated AI spending in DZD, not provider invoices."""
import math
import os
from datetime import datetime,timezone
from decimal import Decimal,ROUND_UP
from fastapi import HTTPException

PRICES={"empty_room":Decimal("0.02"),"depth_map":Decimal("0.005"),"metric_depth":Decimal("0.01"),"furniture_3d":Decimal("0.10"),"rank":Decimal("0.02")}
def rate():
    return Decimal(os.getenv("ARDOKA_DZD_PER_USD","250"))
def amount(kind):
    return int((PRICES[kind]*rate()*100).quantize(Decimal("1"),rounding=ROUND_UP))
def daily_cap():
    return int(Decimal(os.getenv("ARDOKA_DAILY_AI_LIMIT_DZD","1000"))*100)
def day():return datetime.now(timezone.utc).date().isoformat()
def reserve(db,ref,kind):
    cost=amount(kind)
    used=db.execute("SELECT COALESCE(SUM(estimate_minor),0) FROM ai_spend WHERE day=?",(day(),)).fetchone()[0]
    if used+cost>daily_cap():raise HTTPException(429,"Estimated daily AI spending limit reached")
    db.execute("INSERT INTO ai_spend VALUES(?,?,?,?,?)",(ref,kind,day(),cost,"reserved"))
def mark(db,ref,state):
    db.execute("UPDATE ai_spend SET state=? WHERE ref=?",(state,ref))
def register(app,database):
    with database() as db:
        db.execute("CREATE TABLE IF NOT EXISTS ai_spend(ref TEXT PRIMARY KEY,kind TEXT NOT NULL,day TEXT NOT NULL,estimate_minor INTEGER NOT NULL,state TEXT NOT NULL)")
    @app.get("/api/ai/spend")
    def spend():
        with database() as db:
            rows=[dict(r) for r in db.execute("SELECT kind,state,COUNT(*) AS count,SUM(estimate_minor) AS estimate_minor FROM ai_spend WHERE day=? GROUP BY kind,state",(day(),))]
        return {"currency":"DZD","day_utc":day(),"rate_assumption":float(rate()),"limit_minor":daily_cap(),"estimated_reserved_minor":sum(r["estimate_minor"] for r in rows),"breakdown":rows,"notice":"Conservative estimates including uncertain/failed requests; not actual provider billing. Rank allowance is not a hard provider spending cap."}
