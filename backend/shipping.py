"""Courier options at checkout: Biteship (instant + regular, from the branch pin to the buyer's address pin) plus the
store's own couriers and "Ambil di toko". Without a buyer pin or when Biteship is off, the manual tariffs are used."""
from typing import Dict, List, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

MANUAL_REGULAR = ("jne", "jnt", "sicepat")  # manual tariffs replaced by Biteship when it answers


class OriginIn(BaseModel):
    id: int = Field(gt=0)
    label: str = Field(default="", max_length=200)


class ShippingSettingsIn(BaseModel):
    enabled: bool = True
    default_weight_grams: int = Field(default=1000, ge=1, le=100000)
    origins: Dict[str, OriginIn] = {}


class RatesIn(BaseModel):
    store_id: str
    address_id: Optional[str] = None


def register(api, db, require_admin, get_owner, official_ids, couriers_of, bs_rates):

    async def settings() -> dict:
        return await db.settings.find_one({"key": "shipping_api"}, {"_id": 0}) or {}

    @api.get("/admin/shipping-settings")
    async def get_shipping_settings(_=Depends(require_admin)):
        s = await settings()
        return {"enabled": s.get("enabled", True), "default_weight_grams": s.get("default_weight_grams", 1000), "origins": s.get("origins", {})}

    @api.put("/admin/shipping-settings")
    async def put_shipping_settings(body: ShippingSettingsIn, _=Depends(require_admin)):
        await db.settings.update_one({"key": "shipping_api"}, {"$set": {
            "key": "shipping_api", "enabled": body.enabled, "default_weight_grams": body.default_weight_grams,
            "origins": {k: v.model_dump() for k, v in body.origins.items() if k in official_ids}}}, upsert=True)
        return await get_shipping_settings()

    async def cart_rules(items: List[dict]) -> tuple:
        """Billable weight (grams; volumetric L×W×H/6000 kg when bigger) and the courier rules of the products."""
        s = await settings()
        default_w = int(s.get("default_weight_grams", 1000))
        ids = [i["product_id"] for i in items]
        prods = {p["product_id"]: p for p in await db.products.find({"product_id": {"$in": ids}}, {
            "_id": 0, "product_id": 1, "weight_grams": 1, "length_cm": 1, "width_cm": 1, "height_cm": 1,
            "couriers": 1, "ship_regular": 1, "ship_cargo": 1}).to_list(len(ids) or 1)}
        weight, allowed, regular, cargo = 0, None, True, bool(items)
        for i in items:
            p = prods.get(i["product_id"], {})
            vol = (p.get("length_cm") or 0) * (p.get("width_cm") or 0) * (p.get("height_cm") or 0) / 6  # cm³/6000 kg -> grams
            weight += max(int(p.get("weight_grams") or default_w), int(vol)) * max(1, i["quantity"])
            if p.get("couriers"):
                allowed = set(p["couriers"]) if allowed is None else allowed & set(p["couriers"])
            regular = regular and p.get("ship_regular", True)
            cargo = cargo and p.get("ship_cargo", False)
        return max(1, weight), allowed, regular, cargo

    async def quote(store: dict, dest: Optional[dict], items: List[dict], value: int = 0) -> tuple:
        """(courier options, billable grams). Products can limit couriers; cargo couriers only when every product allows cargo."""
        weight, allowed, regular, cargo = await cart_rules(items)

        def ok(c: dict) -> bool:
            if c["code"] == "pickup":
                return True
            if allowed is not None and c["code"] not in allowed:
                return False
            return cargo if is_cargo(c) else regular
        manual = [dict(c, source="manual") for c in couriers_of(store) if c.get("active", True) and ok(c)]
        live = await bs_rates(store, dest, weight, value) if dest and regular else None
        if live is None:
            return manual, weight
        live = [c for c in live if allowed is None or c["company"] in allowed]
        return [c for c in manual if c["code"] not in MANUAL_REGULAR] + live, weight

    async def buyer_address(owner: str, address_id: Optional[str]) -> Optional[dict]:
        if not address_id or not owner.startswith("user:"):
            return None
        return await db.addresses.find_one({"user_id": owner[5:], "address_id": address_id}, {"_id": 0})

    @api.post("/shipping/rates")
    async def rates(body: RatesIn, owner: str = Depends(get_owner)):
        store = await db.stores.find_one({"store_id": body.store_id, "status": "active"})
        if not store:
            raise HTTPException(status_code=404, detail="Toko tidak ditemukan")
        cart = await db.carts.find_one({"owner": owner}) or {}
        items = [i for i in cart.get("items", []) if i.get("store_id", "pgs-official") == body.store_id]
        return (await quote(store, await buyer_address(owner, body.address_id), items))[0]

    async def origin_label(store_id: str) -> Optional[str]:
        return ((await settings()).get("origins") or {}).get(store_id, {}).get("label")

    return quote, origin_label, buyer_address


def is_cargo(c: dict) -> bool:
    """Cargo couriers are recognised by name/code (e.g. 'JNE Trucking (JTR)', 'Indah Cargo', 'Kargo')."""
    t = f"{c.get('code', '')} {c.get('name', '')}".lower()
    return any(w in t for w in ("cargo", "kargo", "trucking", "jtr"))
