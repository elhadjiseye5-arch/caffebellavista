#!/usr/bin/env python3
"""
Caffe Bella Vista — serveur de commande en ligne.
Aucune dépendance : Python 3.8+ uniquement.

Lancer :  python3 server.py            (port 8080 par défaut)
          PORT=80 python3 server.py

Pages :
  /                 site client (menu du jour, commande, suivi)
  /gerant.html      espace gérant (cuisine, menu, zones, livreurs, caisse)
  /livreur.html     espace livreur (lien personnel donné par le gérant)
"""
import base64
import json
import os
import queue
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
DATA = os.path.join(ROOT, "data")
DB_FILE = os.path.join(DATA, "db.json")
SEED_FILE = os.path.join(ROOT, "seed.json")
MEDIA = os.path.join(DATA, "media")
UPLOADS = os.path.join(PUBLIC, "uploads")
MAX_BODY = 10 * 1024 * 1024

os.makedirs(MEDIA, exist_ok=True)
os.makedirs(UPLOADS, exist_ok=True)

LOCK = threading.RLock()
SUBSCRIBERS = []  # queues des écrans gérant connectés (temps réel)

STATUSES = ["nouvelle", "preparation", "prete", "livraison", "livree", "annulee"]


# ---------------------------------------------------------------- base de données
def load_db():
    src = DB_FILE if os.path.exists(DB_FILE) else SEED_FILE
    with open(src, encoding="utf-8") as f:
        return json.load(f)


DB = load_db()


def save_db():
    tmp = DB_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(DB, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DB_FILE)


def notify(kind, order_id=None):
    msg = json.dumps({"type": kind, "id": order_id})
    for q in list(SUBSCRIBERS):
        try:
            q.put_nowait(msg)
        except Exception:
            pass


def now_ms():
    return int(time.time() * 1000)


def new_id():
    return secrets.token_hex(6)


def find(items, item_id):
    return next((x for x in items if x.get("id") == item_id), None)


def save_data_url(data_url, folder, allowed):
    """Enregistre un fichier envoyé en data:URL. Retourne le nom du fichier."""
    m = re.match(r"^data:([\w/+.-]+)(;[^,]*)?;base64,(.+)$", data_url or "", re.S)
    if not m:
        raise ValueError("fichier invalide")
    mime = m.group(1).lower()
    ext = allowed.get(mime.split(";")[0])
    if not ext:
        raise ValueError("type de fichier non accepté : " + mime)
    raw = base64.b64decode(m.group(3))
    name = secrets.token_hex(8) + ext
    with open(os.path.join(folder, name), "wb") as f:
        f.write(raw)
    return name


AUDIO_TYPES = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a",
               "audio/mpeg": ".mp3", "audio/aac": ".aac", "audio/wav": ".wav",
               "audio/x-m4a": ".m4a"}
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


# ---------------------------------------------------------------- vues
def public_settings():
    s = DB["settings"]
    return {k: s.get(k) for k in (
        "name", "slogan", "phone", "whatsapp", "address", "hours", "isOpen",
        "waveLink", "waveNumber", "omNumber", "omUssd", "acceptPrepay",
        "heroImage", "minOrder")}


def driver_public(d):
    return {"name": d["name"], "phone": d["phone"]} if d else None


def order_public(o):
    d = find(DB["drivers"], o.get("driverId"))
    return {
        "id": o["id"], "code": o["code"], "status": o["status"],
        "items": o["items"], "subtotal": o["subtotal"], "fee": o["fee"],
        "total": o["total"], "zone": o["zoneName"], "payment": o["payment"],
        "paymentState": o["paymentState"], "createdAt": o["createdAt"],
        "history": o["history"], "driver": driver_public(d) if o["status"] in ("livraison", "livree") else None,
        "pickup": o.get("pickup", False),
    }


def driver_balances():
    """Ce que chaque livreur doit au restaurant (positif) ou que le restaurant lui doit (négatif)."""
    out = {}
    for d in DB["drivers"]:
        out[d["id"]] = {"owes": 0, "fees": 0, "cash": 0, "orders": 0}
    for o in DB["orders"]:
        if o["status"] != "livree" or o.get("settled") or not o.get("driverId"):
            continue
        b = out.setdefault(o["driverId"], {"owes": 0, "fees": 0, "cash": 0, "orders": 0})
        b["orders"] += 1
        b["fees"] += o["fee"]
        collected = o.get("collected", 0)
        b["cash"] += collected
        # le livreur garde ses frais ; il reverse le reste de ce qu'il a encaissé
        b["owes"] += collected - o["fee"]
    return out


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "BellaVista/1.0"

    def log_message(self, fmt, *args):
        pass

    # --- utilitaires
    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def error(self, msg, code=400):
        self.send_json({"error": msg}, code)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("envoi trop volumineux")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def is_admin(self, qs=None):
        pin = self.headers.get("X-Pin") or (qs or {}).get("pin", [""])[0]
        return bool(pin) and secrets.compare_digest(str(pin), str(DB["settings"]["adminPin"]))

    def driver_from(self, qs):
        key = qs.get("k", [""])[0]
        return next((d for d in DB["drivers"] if key and secrets.compare_digest(d["key"], key)), None)

    def serve_file(self, base, rel):
        path = os.path.realpath(os.path.join(base, rel.lstrip("/")))
        if not path.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(path):
            return self.error("introuvable", 404)
        ext = os.path.splitext(path)[1].lower()
        ctype = {
            ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8", ".json": "application/json",
            ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".webp": "image/webp", ".mp4": "video/mp4",
            ".webm": "audio/webm", ".ogg": "audio/ogg", ".m4a": "audio/mp4",
            ".mp3": "audio/mpeg", ".aac": "audio/aac", ".wav": "audio/wav",
            ".ico": "image/x-icon", ".webmanifest": "application/manifest+json",
        }.get(ext, "application/octet-stream")
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        cache = "no-cache" if ext in (".html", ".js", ".css") else "public, max-age=604800"
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    # --- routage
    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        p = u.path
        try:
            if p == "/api/public":
                with LOCK:
                    return self.send_json({
                        "settings": public_settings(),
                        "menu": [m for m in DB["menu"] if m.get("available", True)],
                        "categories": DB["categories"],
                        "zones": DB["zones"],
                    })
            m = re.match(r"^/api/orders/(\w+)$", p)
            if m:
                with LOCK:
                    o = find(DB["orders"], m.group(1))
                    if not o or o["trackToken"] != qs.get("t", [""])[0]:
                        return self.error("commande introuvable", 404)
                    return self.send_json(order_public(o))
            if p == "/api/admin/state":
                if not self.is_admin():
                    return self.error("code PIN incorrect", 401)
                with LOCK:
                    return self.send_json({
                        "settings": DB["settings"], "menu": DB["menu"],
                        "categories": DB["categories"], "zones": DB["zones"],
                        "drivers": DB["drivers"], "orders": DB["orders"][-400:],
                        "settlements": DB["settlements"][-100:],
                        "balances": driver_balances(),
                    })
            if p == "/api/admin/stream":
                if not self.is_admin(qs):
                    return self.error("code PIN incorrect", 401)
                return self.stream()
            if p == "/api/driver":
                with LOCK:
                    d = self.driver_from(qs)
                    if not d:
                        return self.error("lien livreur invalide", 401)
                    mine = [o for o in DB["orders"] if o.get("driverId") == d["id"]
                            and (o["status"] in ("prete", "livraison") or
                                 (o["status"] == "livree" and not o.get("settled")))]
                    return self.send_json({
                        "driver": {"name": d["name"], "phone": d["phone"]},
                        "orders": mine, "balance": driver_balances().get(d["id"]),
                        "restaurant": {"name": DB["settings"]["name"], "phone": DB["settings"]["phone"]},
                    })
            if p.startswith("/media/"):
                return self.serve_file(MEDIA, p[len("/media/"):])
            if p == "/":
                p = "/index.html"
            return self.serve_file(PUBLIC, p)
        except BrokenPipeError:
            pass
        except Exception as e:  # pragma: no cover
            self.error(str(e), 500)

    def do_POST(self):
        self.mutate()

    def do_PUT(self):
        self.mutate()

    def mutate(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        p = u.path
        try:
            data = self.body()
        except Exception as e:
            return self.error(str(e))
        try:
            with LOCK:
                # ---- client : nouvelle commande
                if p == "/api/orders":
                    return self.create_order(data)
                m = re.match(r"^/api/orders/(\w+)/paid$", p)
                if m:
                    o = find(DB["orders"], m.group(1))
                    if not o or o["trackToken"] != qs.get("t", [""])[0]:
                        return self.error("commande introuvable", 404)
                    o["paymentRef"] = str(data.get("ref", ""))[:60]
                    o["paymentState"] = "declaree"
                    o["history"].append({"at": now_ms(), "label": "Paiement signalé par le client"})
                    save_db(); notify("order", o["id"])
                    return self.send_json(order_public(o))

                # ---- livreur
                m = re.match(r"^/api/driver/orders/(\w+)$", p)
                if m:
                    d = self.driver_from(qs)
                    o = find(DB["orders"], m.group(1))
                    if not d or not o or o.get("driverId") != d["id"]:
                        return self.error("non autorisé", 401)
                    action = data.get("action")
                    if action == "pickup" and o["status"] in ("prete", "livraison"):
                        self.set_status(o, "livraison", "Récupérée par " + d["name"])
                    elif action == "delivered" and o["status"] in ("prete", "livraison"):
                        o["collected"] = max(0, int(data.get("collected", 0)))
                        self.set_status(o, "livree", "Livrée — %s FCFA encaissés par %s" % (o["collected"], d["name"]))
                        if o["collected"] >= o["total"] and o["payment"] == "cash":
                            o["paymentState"] = "payee"
                    else:
                        return self.error("action impossible")
                    save_db(); notify("order", o["id"])
                    return self.send_json({"ok": True})

                # ---- gérant
                if not p.startswith("/api/admin/"):
                    return self.error("introuvable", 404)
                if not self.is_admin():
                    return self.error("code PIN incorrect", 401)
                return self.admin(p, data)
        except ValueError as e:
            return self.error(str(e))

    # ---------------------------------------------------------------- logique
    def set_status(self, o, status, label):
        o["status"] = status
        o["history"].append({"at": now_ms(), "status": status, "label": label})

    def create_order(self, data):
        s = DB["settings"]
        if not s.get("isOpen", True):
            return self.error("Le restaurant est fermé pour le moment.")
        name = str(data.get("name", "")).strip()[:60]
        phone = re.sub(r"[^\d+]", "", str(data.get("phone", "")))[:16]
        if not name or len(re.sub(r"\D", "", phone)) < 9:
            return self.error("Nom et numéro de téléphone obligatoires.")
        lines, subtotal = [], 0
        for it in data.get("items", [])[:40]:
            m = find(DB["menu"], it.get("id"))
            qty = max(1, min(50, int(it.get("qty", 1))))
            if not m or not m.get("available", True):
                continue
            lines.append({"id": m["id"], "name": m["name"], "price": m["price"], "qty": qty})
            subtotal += m["price"] * qty
        if not lines:
            return self.error("Votre panier est vide.")
        if subtotal < int(s.get("minOrder") or 0):
            return self.error("Commande minimum : %s FCFA." % s["minOrder"])
        pickup = bool(data.get("pickup"))
        zone = None if pickup else find(DB["zones"], data.get("zoneId"))
        if not pickup and not zone:
            return self.error("Choisissez votre quartier de livraison.")
        fee = 0 if pickup else int(zone["fee"])
        payment = data.get("payment") if data.get("payment") in ("cash", "wave", "om") else "cash"
        voice = None
        if data.get("voice"):
            voice = "/media/" + save_data_url(data["voice"], MEDIA, AUDIO_TYPES)
        gps = data.get("gps") or None
        if gps:
            gps = {"lat": float(gps["lat"]), "lng": float(gps["lng"]), "acc": int(gps.get("acc") or 0)}
        DB["counter"] += 1
        o = {
            "id": new_id(), "code": "BV-%04d" % DB["counter"], "trackToken": secrets.token_urlsafe(9),
            "createdAt": now_ms(), "status": "nouvelle",
            "name": name, "phone": phone,
            "pickup": pickup, "zoneId": zone["id"] if zone else None,
            "zoneName": zone["name"] if zone else "À emporter (sur place)",
            "landmark": str(data.get("landmark", ""))[:240], "note": str(data.get("note", ""))[:240],
            "gps": gps, "voice": voice,
            "items": lines, "subtotal": subtotal, "fee": fee, "total": subtotal + fee,
            "payment": payment, "paymentState": "a_la_livraison" if payment == "cash" else "en_attente",
            "paymentRef": "", "driverId": None, "collected": 0, "settled": False,
            "history": [{"at": now_ms(), "status": "nouvelle", "label": "Commande reçue"}],
        }
        DB["orders"].append(o)
        save_db(); notify("new", o["id"])
        return self.send_json({"id": o["id"], "code": o["code"], "t": o["trackToken"]})

    def admin(self, p, data):
        m = re.match(r"^/api/admin/orders/(\w+)$", p)
        if m:
            o = find(DB["orders"], m.group(1))
            if not o:
                return self.error("commande introuvable", 404)
            if "driverId" in data:
                d = find(DB["drivers"], data["driverId"])
                o["driverId"] = d["id"] if d else None
                if d:
                    o["history"].append({"at": now_ms(), "label": "Confiée à " + d["name"]})
            if data.get("paymentState") in ("payee", "en_attente", "a_la_livraison", "declaree"):
                o["paymentState"] = data["paymentState"]
                if data["paymentState"] == "payee":
                    o["history"].append({"at": now_ms(), "label": "Paiement confirmé par le restaurant"})
            st = data.get("status")
            if st in STATUSES and st != o["status"]:
                labels = {"preparation": "En préparation en cuisine", "prete": "Prête",
                          "livraison": "Partie en livraison", "livree": "Livrée",
                          "annulee": "Commande annulée", "nouvelle": "Remise en attente"}
                if st == "livree" and "collected" in data:
                    o["collected"] = max(0, int(data["collected"]))
                    if o["payment"] == "cash" and o["collected"] >= o["total"]:
                        o["paymentState"] = "payee"
                self.set_status(o, st, labels[st])
            save_db(); notify("order", o["id"])
            return self.send_json(o)

        if p == "/api/admin/menu":
            DB["menu"] = [self.clean_item(x) for x in data.get("menu", [])]
            if isinstance(data.get("categories"), list):
                DB["categories"] = [str(c)[:30] for c in data["categories"] if str(c).strip()]
        elif p == "/api/admin/zones":
            DB["zones"] = [{"id": z.get("id") or new_id(), "name": str(z["name"])[:50],
                            "fee": max(0, int(z.get("fee") or 0))}
                           for z in data.get("zones", []) if str(z.get("name", "")).strip()]
        elif p == "/api/admin/drivers":
            out = []
            for d in data.get("drivers", []):
                if not str(d.get("name", "")).strip():
                    continue
                old = find(DB["drivers"], d.get("id"))
                out.append({"id": d.get("id") or new_id(), "name": str(d["name"])[:40],
                            "phone": str(d.get("phone", ""))[:20],
                            "key": old["key"] if old else secrets.token_urlsafe(10)})
            DB["drivers"] = out
        elif p == "/api/admin/settings":
            allowed = ("name", "slogan", "phone", "whatsapp", "address", "hours", "isOpen",
                       "waveLink", "waveNumber", "omNumber", "omUssd", "acceptPrepay",
                       "heroImage", "minOrder", "adminPin")
            for k in allowed:
                if k in data:
                    DB["settings"][k] = data[k]
            if not str(DB["settings"].get("adminPin", "")).strip():
                DB["settings"]["adminPin"] = "1234"
        elif p == "/api/admin/upload":
            name = save_data_url(data.get("file"), UPLOADS, IMAGE_TYPES)
            return self.send_json({"url": "/uploads/" + name})
        elif re.match(r"^/api/admin/drivers/\w+/settle$", p):
            did = p.split("/")[4]
            b = driver_balances().get(did)
            ids = [o["id"] for o in DB["orders"] if o.get("driverId") == did and o["status"] == "livree" and not o.get("settled")]
            for o in DB["orders"]:
                if o["id"] in ids:
                    o["settled"] = True
            d = find(DB["drivers"], did)
            DB["settlements"].append({"at": now_ms(), "driverId": did, "driver": d["name"] if d else "?",
                                      "orders": len(ids), "amount": b["owes"] if b else 0,
                                      "fees": b["fees"] if b else 0})
        else:
            return self.error("introuvable", 404)
        save_db(); notify("config")
        return self.send_json({"ok": True})

    def clean_item(self, x):
        cat = str(x.get("category", ""))[:30]
        return {"id": x.get("id") or new_id(), "name": str(x.get("name", ""))[:60],
                "desc": str(x.get("desc", ""))[:200], "price": max(0, int(x.get("price") or 0)),
                "category": cat, "image": str(x.get("image", ""))[:300],
                "today": bool(x.get("today")), "available": bool(x.get("available", True)),
                "emoji": str(x.get("emoji", ""))[:4]}

    # ---------------------------------------------------------------- temps réel
    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        q = queue.Queue()
        SUBSCRIBERS.append(q)
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=20)
                    self.wfile.write(("data: %s\n\n" % msg).encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except Exception:
            pass
        finally:
            SUBSCRIBERS.remove(q)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    print("Caffe Bella Vista en ligne : http://localhost:%d  (gérant : /gerant.html)" % port)
    srv.serve_forever()
