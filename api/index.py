"""
Caffe Bella Vista — API de commande (fonction Vercel, Python sans dépendance).

Sur Vercel : les données sont dans Upstash Redis (variables d'environnement
KV_REST_API_URL / KV_REST_API_TOKEN, ou UPSTASH_REDIS_REST_URL / UPSTASH_REDIS_REST_TOKEN).
En local (python3 dev.py) : les données sont dans data/db.json.
"""
import base64
import json
import os
import re
import secrets
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

MAX_BODY = 4 * 1024 * 1024          # limite Vercel : 4,5 Mo par requête
VOICE_TTL = 30 * 24 * 3600          # les vocaux clients sont effacés après 30 jours
STATUSES = ["nouvelle", "preparation", "prete", "livraison", "livree", "annulee"]
AUDIO_TYPES = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3",
               "audio/aac": ".aac", "audio/wav": ".wav", "audio/x-m4a": ".m4a"}
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def now_ms():
    return int(time.time() * 1000)


def new_id():
    return secrets.token_hex(6)


def find(items, item_id):
    return next((x for x in items if x.get("id") == item_id), None)


class ApiError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


# ===================================================================== stockage
class RedisStore:
    """Upstash Redis via son API REST (aucune librairie à installer)."""

    def __init__(self, url, token):
        self.url, self.token = url.rstrip("/"), token

    def _post(self, path, payload):
        req = urllib.request.Request(self.url + path, data=json.dumps(payload).encode(),
                                     headers={"Authorization": "Bearer " + self.token,
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())

    def cmd(self, *args):
        res = self._post("", [str(a) for a in args])
        if "error" in res:
            raise ApiError("Base de données : " + res["error"], 500)
        return res["result"]

    def pipe(self, *cmds):
        res = self._post("/pipeline", [[str(a) for a in c] for c in cmds])
        return [r.get("result") for r in res]

    # -- configuration (réglages, menu, zones, livreurs)
    def get_config(self):
        raw = self.cmd("GET", "bv:config")
        if raw:
            return json.loads(raw)
        cfg = default_config()
        self.cmd("SET", "bv:config", json.dumps(cfg, ensure_ascii=False), "NX")
        return json.loads(self.cmd("GET", "bv:config"))

    def set_config(self, cfg):
        self.cmd("SET", "bv:config", json.dumps(cfg, ensure_ascii=False))

    # -- commandes
    def next_counter(self):
        return int(self.cmd("INCR", "bv:counter"))

    def get_order(self, oid):
        raw = self.cmd("GET", "bv:o:" + oid) if re.match(r"^\w+$", oid or "") else None
        return json.loads(raw) if raw else None

    def put_order(self, o):
        cmds = [["SET", "bv:o:" + o["id"], json.dumps(o, ensure_ascii=False)],
                ["ZADD", "bv:idx", o["createdAt"], o["id"]]]
        if o["status"] == "livree" and o.get("driverId") and not o.get("settled"):
            cmds.append(["SADD", "bv:unsettled", o["id"]])
        else:
            cmds.append(["SREM", "bv:unsettled", o["id"]])
        self.pipe(*cmds)

    def _many(self, ids):
        if not ids:
            return []
        return [json.loads(x) for x in self.cmd("MGET", *["bv:o:" + i for i in ids]) if x]

    def recent_orders(self, since_ms, limit=300):
        ids = self.cmd("ZRANGE", "bv:idx", "+inf", since_ms, "BYSCORE", "REV", "LIMIT", 0, limit)
        return list(reversed(self._many(ids)))

    def unsettled_orders(self):
        return self._many(self.cmd("SMEMBERS", "bv:unsettled"))

    def count_since(self, since_ms):
        return int(self.cmd("ZCOUNT", "bv:idx", since_ms, "+inf"))

    # -- versements des livreurs
    def add_settlement(self, s):
        raw = json.dumps(s, ensure_ascii=False)
        self.pipe(["LPUSH", "bv:settlements", raw], ["LTRIM", "bv:settlements", 0, 199],
                  ["ZADD", "bv:settle", s["at"], raw])      # historique complet, pour les bilans

    def orders_between(self, t0, t1, limit=6000):
        ids = self.cmd("ZRANGE", "bv:idx", t0, t1, "BYSCORE", "LIMIT", 0, limit)
        out = []
        for i in range(0, len(ids), 300):
            out += self._many(ids[i:i + 300])
        return out

    def settlements_between(self, t0, t1):
        rows = [json.loads(x) for x in self.cmd("ZRANGE", "bv:settle", t0, t1, "BYSCORE")]
        seen = {(r["at"], r["driverId"]) for r in rows}
        for x in self.cmd("LRANGE", "bv:settlements", 0, -1):   # anciens versements (avant l'historique complet)
            r = json.loads(x)
            if t0 <= r["at"] <= t1 and (r["at"], r["driverId"]) not in seen:
                rows.append(r)
        return sorted(rows, key=lambda r: r["at"])

    def settlements(self):
        return list(reversed([json.loads(x) for x in self.cmd("LRANGE", "bv:settlements", 0, 99)]))

    # -- photos et vocaux
    def put_media(self, name, mime, b64, ttl=None):
        args = ["SET", "bv:m:" + name, json.dumps({"m": mime, "d": b64})]
        if ttl:
            args += ["EX", ttl]
        self.cmd(*args)

    def get_media(self, name):
        raw = self.cmd("GET", "bv:m:" + name)
        return json.loads(raw) if raw else None


class FileStore:
    """Stockage local pour tester sur son ordinateur (python3 dev.py)."""
    LOCK = threading.RLock()

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def _load(self):
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        return {"config": default_config(), "counter": 0, "orders": {}, "settlements": [], "media": {}}

    def _save(self, db):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def _tx(self, fn):
        with self.LOCK:
            db = self._load()
            out = fn(db)
            self._save(db)
            return out

    def get_config(self):
        with self.LOCK:
            return self._load()["config"]

    def set_config(self, cfg):
        self._tx(lambda db: db.__setitem__("config", cfg))

    def next_counter(self):
        def f(db):
            db["counter"] += 1
            return db["counter"]
        return self._tx(f)

    def get_order(self, oid):
        with self.LOCK:
            return self._load()["orders"].get(oid)

    def put_order(self, o):
        self._tx(lambda db: db["orders"].__setitem__(o["id"], o))

    def recent_orders(self, since_ms, limit=300):
        with self.LOCK:
            L = sorted((o for o in self._load()["orders"].values() if o["createdAt"] >= since_ms), key=lambda o: o["createdAt"])
            return L[-limit:]

    def count_since(self, since_ms):
        with self.LOCK:
            return sum(1 for o in self._load()["orders"].values() if o["createdAt"] >= since_ms)

    def unsettled_orders(self):
        with self.LOCK:
            return [o for o in self._load()["orders"].values()
                    if o["status"] == "livree" and o.get("driverId") and not o.get("settled")]

    def add_settlement(self, s):
        self._tx(lambda db: db["settlements"].append(s))

    def settlements(self):
        with self.LOCK:
            return self._load()["settlements"][-100:]

    def orders_between(self, t0, t1, limit=6000):
        with self.LOCK:
            L = sorted((o for o in self._load()["orders"].values() if t0 <= o["createdAt"] <= t1), key=lambda o: o["createdAt"])
            return L[:limit]

    def settlements_between(self, t0, t1):
        with self.LOCK:
            return [r for r in self._load()["settlements"] if t0 <= r["at"] <= t1]

    def put_media(self, name, mime, b64, ttl=None):
        self._tx(lambda db: db["media"].__setitem__(name, {"m": mime, "d": b64}))

    def get_media(self, name):
        with self.LOCK:
            return self._load()["media"].get(name)


_STORE = None


def redis_credentials():
    """Trouve la base Upstash quel que soit le préfixe choisi lors de la connexion sur Vercel
    (KV_..., UPSTASH_REDIS_..., STORAGE_..., ou seulement REDIS_URL)."""
    env = os.environ
    for name, url in env.items():
        for suffix in ("REST_API_URL", "REDIS_REST_URL"):
            if name.endswith(suffix) and url.startswith("https://"):
                token = env.get(name[: -len("URL")] + "TOKEN")
                if token:
                    return url, token
    for name, url in env.items():   # repli : rediss://default:MOTDEPASSE@hote:6379 (le mot de passe sert de jeton REST)
        if name.endswith("REDIS_URL") or name.endswith("KV_URL"):
            m = re.match(r"^rediss?://[^:]*:([^@]+)@([^:/]+)", url or "")
            if m and "upstash.io" in m.group(2):
                return "https://" + m.group(2), m.group(1)
    return None, None


def store():
    global _STORE
    if _STORE is None:
        url, token = redis_credentials()
        if url and token:
            _STORE = RedisStore(url, token)
        elif os.environ.get("VERCEL"):
            seen = sorted(n for n in os.environ if re.search(r"REDIS|KV|UPSTASH", n))
            raise ApiError("Base de données non connectée : ajoutez Upstash Redis au projet Vercel puis redéployez (voir LISEZMOI)."
                           + (" Variables trouvées : " + ", ".join(seen) if seen else " Aucune variable Redis trouvée."), 503)
        else:
            _STORE = FileStore(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "db.json"))
    return _STORE


# ===================================================================== logique
def public_settings(s):
    return {k: s.get(k) for k in ("name", "slogan", "phone", "whatsapp", "address", "hours", "isOpen",
                                  "waveLink", "waveNumber", "omNumber", "omUssd", "acceptPrepay",
                                  "heroImage", "minOrder", "deliveryTime")}


def order_public(o, cfg):
    d = find(cfg["drivers"], o.get("driverId"))
    show_driver = d and o["status"] in ("livraison", "livree")
    return {"id": o["id"], "code": o["code"], "status": o["status"], "items": o["items"],
            "subtotal": o["subtotal"], "fee": o["fee"], "total": o["total"], "zone": o["zoneName"],
            "payment": o["payment"], "paymentState": o["paymentState"], "createdAt": o["createdAt"],
            "history": o["history"], "pickup": o.get("pickup", False),
            "driver": {"name": d["name"], "phone": d["phone"]} if show_driver else None}


def driver_balances(cfg, unsettled):
    """Ce que chaque livreur doit au restaurant (positif) ou que le restaurant lui doit (négatif)."""
    out = {d["id"]: {"owes": 0, "fees": 0, "cash": 0, "orders": 0} for d in cfg["drivers"]}
    for o in unsettled:
        b = out.setdefault(o["driverId"], {"owes": 0, "fees": 0, "cash": 0, "orders": 0})
        b["orders"] += 1
        b["fees"] += o["fee"]
        b["cash"] += o.get("collected", 0)
        b["owes"] += o.get("collected", 0) - o["fee"]   # il garde ses frais, reverse le reste
    return out


def media_from_data_url(data_url, allowed, ttl=None):
    m = re.match(r"^data:([\w/+.-]+)(;[^,]*)?;base64,(.+)$", data_url or "", re.S)
    if not m:
        raise ApiError("fichier invalide")
    mime = m.group(1).lower()
    ext = allowed.get(mime)
    if not ext:
        raise ApiError("type de fichier non accepté : " + mime)
    b64 = re.sub(r"\s", "", m.group(3))
    base64.b64decode(b64, validate=True)
    name = secrets.token_hex(8) + ext
    store().put_media(name, mime, b64, ttl)
    return "/api/media/" + name


def set_status(o, status, label):
    o["status"] = status
    o["history"].append({"at": now_ms(), "status": status, "label": label})


def create_order(data):
    cfg = store().get_config()
    s = cfg["settings"]
    if not s.get("isOpen", True):
        raise ApiError("Le restaurant est fermé pour le moment.")
    name = str(data.get("name", "")).strip()[:60]
    phone = re.sub(r"[^\d+]", "", str(data.get("phone", "")))[:16]
    if not name or len(re.sub(r"\D", "", phone)) < 9:
        raise ApiError("Nom et numéro de téléphone obligatoires.")
    lines, subtotal = [], 0
    for it in (data.get("items") or [])[:40]:
        m = find(cfg["menu"], it.get("id"))
        if not m or not m.get("available", True):
            continue
        qty = max(1, min(50, int(it.get("qty", 1))))
        lines.append({"id": m["id"], "name": m["name"], "price": m["price"], "qty": qty})
        subtotal += m["price"] * qty
    if not lines:
        raise ApiError("Votre panier est vide.")
    if subtotal < int(s.get("minOrder") or 0):
        raise ApiError("Commande minimum : %s FCFA." % s["minOrder"])
    pickup = bool(data.get("pickup"))
    zone = None if pickup else find(cfg["zones"], data.get("zoneId"))
    if not pickup and not zone:
        raise ApiError("Choisissez votre quartier de livraison.")
    fee = 0 if pickup else int(zone["fee"])
    payment = data.get("payment") if data.get("payment") in ("cash", "wave", "om") else "cash"
    voice = media_from_data_url(data["voice"], AUDIO_TYPES, VOICE_TTL) if data.get("voice") and not pickup else None
    gps = data.get("gps") if not pickup else None
    if gps:
        gps = {"lat": float(gps["lat"]), "lng": float(gps["lng"]), "acc": int(gps.get("acc") or 0)}
    o = {
        "id": new_id(), "code": "BV-%04d" % store().next_counter(), "trackToken": secrets.token_urlsafe(9),
        "createdAt": now_ms(), "status": "nouvelle", "name": name, "phone": phone,
        "pickup": pickup, "zoneId": zone["id"] if zone else None,
        "zoneName": zone["name"] if zone else "À emporter (sur place)",
        "landmark": str(data.get("landmark", ""))[:240], "note": str(data.get("note", ""))[:240],
        "gps": gps, "voice": voice, "items": lines, "subtotal": subtotal, "fee": fee, "total": subtotal + fee,
        "payment": payment, "paymentState": "a_la_livraison" if payment == "cash" else "en_attente",
        "paymentRef": "", "driverId": None, "collected": 0, "settled": False,
        "history": [{"at": now_ms(), "status": "nouvelle", "label": "Commande reçue"}],
    }
    store().put_order(o)
    return {"id": o["id"], "code": o["code"], "t": o["trackToken"]}


def clean_item(x):
    return {"id": x.get("id") or new_id(), "name": str(x.get("name", ""))[:60], "desc": str(x.get("desc", ""))[:200],
            "price": max(0, int(x.get("price") or 0)), "category": str(x.get("category", ""))[:30],
            "image": str(x.get("image", ""))[:300], "today": bool(x.get("today")),
            "available": bool(x.get("available", True)), "emoji": str(x.get("emoji", ""))[:4]}


def admin_update_order(oid, data, cfg):
    o = store().get_order(oid)
    if not o:
        raise ApiError("commande introuvable", 404)
    if "driverId" in data:
        d = find(cfg["drivers"], data["driverId"])
        o["driverId"] = d["id"] if d else None
        if d:
            o["history"].append({"at": now_ms(), "label": "Confiée à " + d["name"]})
    if data.get("paymentState") in ("payee", "en_attente", "a_la_livraison", "declaree"):
        o["paymentState"] = data["paymentState"]
        if data["paymentState"] == "payee":
            o["history"].append({"at": now_ms(), "label": "Paiement confirmé par le restaurant"})
    st = data.get("status")
    if st in STATUSES and st != o["status"]:
        labels = {"preparation": "En préparation en cuisine", "prete": "Prête", "livraison": "Partie en livraison",
                  "livree": "Livrée", "annulee": "Commande annulée", "nouvelle": "Remise en attente"}
        if st == "livree" and "collected" in data:
            o["collected"] = max(0, int(data["collected"]))
            if o["payment"] == "cash" and o["collected"] >= o["total"]:
                o["paymentState"] = "payee"
        set_status(o, st, labels[st])
    store().put_order(o)
    return o


def admin_save(kind, data, cfg):
    if kind == "menu":
        cfg["menu"] = [clean_item(x) for x in data.get("menu", [])]
        if isinstance(data.get("categories"), list):
            cfg["categories"] = [str(c)[:30] for c in data["categories"] if str(c).strip()]
    elif kind == "zones":
        cfg["zones"] = [{"id": z.get("id") or new_id(), "name": str(z["name"])[:50], "fee": max(0, int(z.get("fee") or 0))}
                        for z in data.get("zones", []) if str(z.get("name", "")).strip()]
    elif kind == "drivers":
        out = []
        for d in data.get("drivers", []):
            if not str(d.get("name", "")).strip():
                continue
            old = find(cfg["drivers"], d.get("id"))
            out.append({"id": d.get("id") or new_id(), "name": str(d["name"])[:40], "phone": str(d.get("phone", ""))[:20],
                        "key": old["key"] if old else secrets.token_urlsafe(10)})
        cfg["drivers"] = out
    elif kind == "settings":
        for k in ("name", "slogan", "phone", "whatsapp", "address", "hours", "isOpen", "waveLink", "waveNumber",
                  "omNumber", "omUssd", "acceptPrepay", "heroImage", "minOrder", "adminPin", "deliveryTime"):
            if k in data:
                cfg["settings"][k] = data[k]
        if not str(cfg["settings"].get("adminPin", "")).strip():
            cfg["settings"]["adminPin"] = "1234"
    store().set_config(cfg)


def settle_driver(did, cfg):
    unsettled = [o for o in store().unsettled_orders() if o.get("driverId") == did]
    b = driver_balances(cfg, unsettled).get(did, {"owes": 0, "fees": 0})
    for o in unsettled:
        o["settled"] = True
        store().put_order(o)
    d = find(cfg["drivers"], did)
    store().add_settlement({"at": now_ms(), "driverId": did, "driver": d["name"] if d else "?",
                            "orders": len(unsettled), "amount": b["owes"], "fees": b["fees"],
                            "cash": b.get("cash", 0), "codes": [o["code"] for o in unsettled]})



def day_of(ms):
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))   # Dakar = UTC toute l'année


def parse_day(txt, end=False):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", txt or "")
    if not m:
        raise ApiError("Date invalide : utilisez AAAA-MM-JJ.")
    import calendar
    t = calendar.timegm((int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0)) * 1000
    return t + 86400000 - 1 if end else t


def build_report(t0, t1, cfg):
    """Bilan d'une période : ventes, encaissements par moyen de paiement, versements des livreurs."""
    orders = store().orders_between(t0, t1)
    drivers = {d["id"]: d["name"] for d in cfg["drivers"]}
    ok = [o for o in orders if o["status"] != "annulee"]
    cancelled = [o for o in orders if o["status"] == "annulee"]
    sales = sum(o["subtotal"] for o in ok)
    fees = sum(o["fee"] for o in ok)

    pay = {}
    for key in ("cash", "wave", "om"):
        L = [o for o in ok if o["payment"] == key]
        paid = [o for o in L if o["paymentState"] == "payee"]
        pay[key] = {"count": len(L), "total": sum(o["total"] for o in L),
                    "paid": sum(o["total"] for o in paid), "pending": sum(o["total"] for o in L if o["paymentState"] != "payee")}

    days = {}
    t = t0
    while t <= t1 and len(days) < 400:
        days[day_of(t)] = {"day": day_of(t), "count": 0, "sales": 0, "fees": 0}
        t += 86400000
    for o in ok:
        d = days.setdefault(day_of(o["createdAt"]), {"day": day_of(o["createdAt"]), "count": 0, "sales": 0, "fees": 0})
        d["count"] += 1; d["sales"] += o["subtotal"]; d["fees"] += o["fee"]

    dishes, zones = {}, {}
    for o in ok:
        for i in o["items"]:
            x = dishes.setdefault(i["name"], {"name": i["name"], "qty": 0, "total": 0})
            x["qty"] += i["qty"]; x["total"] += i["qty"] * i["price"]
        z = zones.setdefault(o["zoneName"], {"name": o["zoneName"], "count": 0, "fees": 0, "total": 0})
        z["count"] += 1; z["fees"] += o["fee"]; z["total"] += o["total"]

    settle = store().settlements_between(t0, t1)
    per_driver = {}
    for r in settle:
        x = per_driver.setdefault(r["driverId"], {"driver": r["driver"], "count": 0, "orders": 0, "amount": 0, "fees": 0})
        x["count"] += 1; x["orders"] += r["orders"]; x["amount"] += r["amount"]; x["fees"] += r["fees"]

    rows = [{"code": o["code"], "at": o["createdAt"], "name": o["name"], "phone": o["phone"], "zone": o["zoneName"],
             "items": ", ".join("%d× %s" % (i["qty"], i["name"]) for i in o["items"]),
             "subtotal": o["subtotal"], "fee": o["fee"], "total": o["total"], "payment": o["payment"],
             "paymentState": o["paymentState"], "status": o["status"], "driver": drivers.get(o.get("driverId"), ""),
             "settled": bool(o.get("settled"))} for o in orders]
    return {
        "from": day_of(t0), "to": day_of(t1), "truncated": len(orders) >= 6000,
        "summary": {"orders": len(ok), "cancelled": len(cancelled), "delivered": sum(1 for o in ok if o["status"] == "livree"),
                    "pickup": sum(1 for o in ok if o.get("pickup")), "sales": sales, "fees": fees, "total": sales + fees,
                    "average": round(sales / len(ok)) if ok else 0,
                    "cancelledValue": sum(o["subtotal"] for o in cancelled)},
        "payments": pay,
        "days": sorted(days.values(), key=lambda d: d["day"]),
        "dishes": sorted(dishes.values(), key=lambda d: -d["total"]),
        "zones": sorted(zones.values(), key=lambda z: -z["count"]),
        "settlements": settle, "settlementsByDriver": list(per_driver.values()),
        "settledTotal": sum(r["amount"] for r in settle), "settledFees": sum(r["fees"] for r in settle),
        "outstanding": driver_balances(cfg, store().unsettled_orders()),
        "orders": rows,
    }

# ===================================================================== HTTP
class handler(BaseHTTPRequestHandler):
    """Point d'entrée Vercel : toutes les adresses /api/* arrivent ici (voir vercel.json)."""

    def log_message(self, fmt, *args):
        pass

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        path = qs.pop("__route", [u.path])[0]     # chemin d'origine transmis par la réécriture Vercel
        if not path.startswith("/"):
            path = "/" + path
        return path, qs

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ApiError("Envoi trop volumineux.")
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            raise ApiError("Données invalides.")

    def is_admin(self, cfg):
        pin = self.headers.get("X-Pin") or ""
        return bool(pin) and secrets.compare_digest(str(pin), str(cfg["settings"]["adminPin"]))

    def driver_from(self, qs, cfg):
        key = qs.get("k", [""])[0]
        return next((d for d in cfg["drivers"] if key and secrets.compare_digest(d["key"], key)), None)

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("POST")

    def dispatch(self, method):
        try:
            path, qs = self.route()
            if method == "GET":
                return self.get(path, qs)
            return self.post(path, qs, self.body())
        except ApiError as e:
            self.send_json({"error": str(e)}, e.code)
        except Exception as e:  # erreur inattendue : message lisible plutôt qu'une page blanche
            self.send_json({"error": "Erreur serveur : %s" % e}, 500)

    # ------------------------------------------------------------- lecture
    def get(self, p, qs):
        m = re.match(r"^/api/media/([\w.]+)$", p)
        if m:
            f = store().get_media(m.group(1))
            if not f:
                raise ApiError("fichier introuvable", 404)
            raw = base64.b64decode(f["d"])
            self.send_response(200)
            self.send_header("Content-Type", f["m"])
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            self.end_headers()
            self.wfile.write(raw)
            return
        cfg = store().get_config()
        if p == "/api/public":
            return self.send_json({"settings": public_settings(cfg["settings"]),
                                   "menu": [x for x in cfg["menu"] if x.get("available", True)],
                                   "categories": cfg["categories"], "zones": cfg["zones"],
                                   "todayCount": store().count_since(int(time.time() // 86400) * 86400000)})
        m = re.match(r"^/api/orders/(\w+)$", p)
        if m:
            o = store().get_order(m.group(1))
            if not o or not secrets.compare_digest(o["trackToken"], qs.get("t", [""])[0]):
                raise ApiError("commande introuvable", 404)
            return self.send_json(order_public(o, cfg))
        if p == "/api/admin/state":
            if not self.is_admin(cfg):
                raise ApiError("code PIN incorrect", 401)
            recent = store().recent_orders(now_ms() - 3 * 24 * 3600 * 1000)
            return self.send_json({"settings": cfg["settings"], "menu": cfg["menu"], "categories": cfg["categories"],
                                   "zones": cfg["zones"], "drivers": cfg["drivers"], "orders": recent,
                                   "settlements": store().settlements(),
                                   "balances": driver_balances(cfg, store().unsettled_orders())})
        if p == "/api/admin/report":
            if not self.is_admin(cfg):
                raise ApiError("code PIN incorrect", 401)
            t0 = parse_day(qs.get("from", [""])[0])
            t1 = parse_day(qs.get("to", [""])[0], end=True)
            if t1 < t0:
                raise ApiError("La date de fin est avant la date de début.")
            if t1 - t0 > 400 * 86400000:
                raise ApiError("Période trop longue : 400 jours au maximum.")
            return self.send_json(build_report(t0, t1, cfg))
        if p == "/api/driver":
            d = self.driver_from(qs, cfg)
            if not d:
                raise ApiError("lien livreur invalide", 401)
            mine = [o for o in store().recent_orders(now_ms() - 3 * 24 * 3600 * 1000)
                    if o.get("driverId") == d["id"] and o["status"] in ("prete", "livraison")]
            mine += [o for o in store().unsettled_orders() if o.get("driverId") == d["id"]]
            return self.send_json({"driver": {"name": d["name"], "phone": d["phone"]}, "orders": mine,
                                   "balance": driver_balances(cfg, store().unsettled_orders()).get(d["id"]),
                                   "restaurant": {"name": cfg["settings"]["name"], "phone": cfg["settings"]["phone"]}})
        raise ApiError("introuvable", 404)

    # ------------------------------------------------------------- écriture
    def post(self, p, qs, data):
        if p == "/api/orders":
            return self.send_json(create_order(data))
        cfg = store().get_config()
        m = re.match(r"^/api/orders/(\w+)/paid$", p)
        if m:
            o = store().get_order(m.group(1))
            if not o or not secrets.compare_digest(o["trackToken"], qs.get("t", [""])[0]):
                raise ApiError("commande introuvable", 404)
            o["paymentRef"] = str(data.get("ref", ""))[:60]
            o["paymentState"] = "declaree"
            o["history"].append({"at": now_ms(), "label": "Paiement signalé par le client"})
            store().put_order(o)
            return self.send_json(order_public(o, cfg))
        m = re.match(r"^/api/driver/orders/(\w+)$", p)
        if m:
            d = self.driver_from(qs, cfg)
            o = store().get_order(m.group(1))
            if not d or not o or o.get("driverId") != d["id"]:
                raise ApiError("non autorisé", 401)
            action = data.get("action")
            if action == "pickup" and o["status"] in ("prete", "livraison"):
                set_status(o, "livraison", "Récupérée par " + d["name"])
            elif action == "delivered" and o["status"] in ("prete", "livraison"):
                o["collected"] = max(0, int(data.get("collected", 0)))
                set_status(o, "livree", "Livrée — %s FCFA encaissés par %s" % (o["collected"], d["name"]))
                if o["payment"] == "cash" and o["collected"] >= o["total"]:
                    o["paymentState"] = "payee"
            else:
                raise ApiError("action impossible")
            store().put_order(o)
            return self.send_json({"ok": True})

        if not p.startswith("/api/admin/"):
            raise ApiError("introuvable", 404)
        if not self.is_admin(cfg):
            raise ApiError("code PIN incorrect", 401)
        m = re.match(r"^/api/admin/orders/(\w+)$", p)
        if m:
            return self.send_json(admin_update_order(m.group(1), data, cfg))
        m = re.match(r"^/api/admin/drivers/(\w+)/settle$", p)
        if m:
            settle_driver(m.group(1), cfg)
            return self.send_json({"ok": True})
        if p == "/api/admin/upload":
            return self.send_json({"url": media_from_data_url(data.get("file"), IMAGE_TYPES)})
        kind = p[len("/api/admin/"):]
        if kind in ("menu", "zones", "drivers", "settings"):
            admin_save(kind, data, cfg)
            return self.send_json({"ok": True})
        raise ApiError("introuvable", 404)


# ===================================================================== données de départ
def default_config():
    cfg = json.loads(SEED_JSON)
    # chaque installation reçoit des liens livreurs secrets et uniques
    for d in cfg["drivers"]:
        d["key"] = secrets.token_urlsafe(10)
    return cfg


SEED_JSON = r"""{
 "settings": {
  "name": "Caffe Bella Vista",
  "slogan": "Le menu du jour, cuisiné ce matin",
  "phone": "+221 77 000 00 00",
  "whatsapp": "221770000000",
  "address": "Dakar, Sénégal",
  "hours": "Tous les jours · 11h – 23h",
  "isOpen": true,
  "waveLink": "",
  "waveNumber": "77 000 00 00",
  "omNumber": "77 000 00 00",
  "omUssd": "#144#",
  "acceptPrepay": true,
  "heroImage": "",
  "minOrder": 2000,
  "deliveryTime": "35 à 45 min",
  "adminPin": "1234"
 },
 "categories": [
  "Plats",
  "Pizzas",
  "Grillades",
  "Boissons",
  "Desserts"
 ],
 "menu": [
  {
   "id": "m1",
   "name": "Thiéboudienne du jour",
   "desc": "Riz au poisson, légumes frais, sauce rouge maison",
   "price": 3500,
   "category": "Plats",
   "image": "",
   "today": true,
   "available": true,
   "emoji": "🐟"
  },
  {
   "id": "m2",
   "name": "Yassa poulet",
   "desc": "Poulet mariné citron-oignons, riz blanc",
   "price": 3000,
   "category": "Plats",
   "image": "",
   "today": true,
   "available": true,
   "emoji": "🍗"
  },
  {
   "id": "m3",
   "name": "Mafé bœuf",
   "desc": "Sauce arachide onctueuse, riz blanc",
   "price": 3000,
   "category": "Plats",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🥜"
  },
  {
   "id": "m4",
   "name": "Pizza Bella Vista",
   "desc": "Mozzarella, jambon de dinde, champignons, olives",
   "price": 6000,
   "category": "Pizzas",
   "image": "",
   "today": true,
   "available": true,
   "emoji": "🍕"
  },
  {
   "id": "m5",
   "name": "Pizza Margherita",
   "desc": "Tomate, mozzarella, basilic",
   "price": 4500,
   "category": "Pizzas",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🍕"
  },
  {
   "id": "m6",
   "name": "Dibi agneau",
   "desc": "Agneau grillé, oignons, moutarde, frites ou attiéké",
   "price": 5000,
   "category": "Grillades",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🔥"
  },
  {
   "id": "m7",
   "name": "Brochettes de poulet",
   "desc": "3 brochettes, frites, sauce maison",
   "price": 4000,
   "category": "Grillades",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🍢"
  },
  {
   "id": "m8",
   "name": "Bissap frais (50 cl)",
   "desc": "Fait maison, menthe",
   "price": 1000,
   "category": "Boissons",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🌺"
  },
  {
   "id": "m9",
   "name": "Bouye (50 cl)",
   "desc": "Jus de pain de singe crémeux",
   "price": 1200,
   "category": "Boissons",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🥤"
  },
  {
   "id": "m10",
   "name": "Café Touba",
   "desc": "Café épicé au djar",
   "price": 500,
   "category": "Boissons",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "☕"
  },
  {
   "id": "m11",
   "name": "Thiakry",
   "desc": "Couscous de mil, lait caillé sucré",
   "price": 1500,
   "category": "Desserts",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🍮"
  },
  {
   "id": "m12",
   "name": "Tiramisu maison",
   "desc": "La recette italienne de la maison",
   "price": 2500,
   "category": "Desserts",
   "image": "",
   "today": false,
   "available": true,
   "emoji": "🍰"
  }
 ],
 "zones": [
  {
   "id": "z1",
   "name": "Plateau",
   "fee": 1000
  },
  {
   "id": "z2",
   "name": "Médina / Fann / Point E",
   "fee": 1000
  },
  {
   "id": "z3",
   "name": "Mermoz / Sacré-Cœur",
   "fee": 1500
  },
  {
   "id": "z4",
   "name": "Ouakam / Ngor",
   "fee": 1500
  },
  {
   "id": "z5",
   "name": "Almadies / Mamelles",
   "fee": 2000
  },
  {
   "id": "z6",
   "name": "Liberté / Dieuppeul / Grand Yoff",
   "fee": 1500
  },
  {
   "id": "z7",
   "name": "Parcelles Assainies",
   "fee": 2000
  },
  {
   "id": "z8",
   "name": "HLM / Grand Dakar / Hann",
   "fee": 1500
  },
  {
   "id": "z9",
   "name": "Pikine / Guédiawaye",
   "fee": 2500
  },
  {
   "id": "z10",
   "name": "Keur Massar / Rufisque",
   "fee": 3000
  }
 ],
 "drivers": [
  {
   "id": "d1",
   "name": "Moussa",
   "phone": "77 111 11 11",
   "key": ""
  },
  {
   "id": "d2",
   "name": "Ibou",
   "phone": "78 222 22 22",
   "key": ""
  }
 ]
}"""
