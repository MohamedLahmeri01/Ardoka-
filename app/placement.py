"""Replacement point for the owner-selected placement algorithm.

This module deliberately delegates to the existing local heuristic. The caller
still verifies candidate geometry, product ID, finite values and collision
constraints; a future algorithm is not allowed to bypass those checks.
"""
import math
def propose_one(room,product,items,products):
    from app.design import position,fits
    item=position(room,product,items,products)
    if item is None:return None
    if item.get("product_id")!=product["id"] or not item.get("id") or any(item["id"]==x["id"] for x in items):
        raise ValueError("Placement adapter returned invalid object identity")
    if any(not isinstance(item.get(k),(int,float)) or not math.isfinite(item[k]) for k in ("x","z","rotation")):
        raise ValueError("Placement adapter returned invalid transform")
    if not fits(room,item,product,items,products):return None
    return item
