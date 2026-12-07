#!/usr/bin/env python3
"""Añade a cada producto las fotos de catálogo y los datos de USFans (gratis).

Uso:  python3 -I "App productos/scripts/enriquecer_usfans.py" [--max 5000] [--hilos 4]

Usa https://usfans.com/api/goods/info?channel=N&goodsId=ID (channel 1 = 1688, 2 = Taobao/Tmall, 3 = Weidian).
Para Taobao/Tmall el goodsId es el código cifrado que ya está en enlace_usfans.
- Fotos de catálogo → tabla fotos (tipo 'catalogo'), enlazadas a los servidores de Alibaba/Weidian (no ocupan R2).
- La primera foto de catálogo pasa a ser la portada del producto.
- Título en inglés, tienda, categoría de USFans y ventas → titulo_en y extra.usfans.
"""
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cargar_productos import supa  # noqa: E402

CANAL = {"1688": 1, "taobao": 2, "tmall": 2, "weidian": 3}
PAUSA = 4.0  # segundos entre consultas: USFans bloquea si vamos rápido (probado 7 dic 2026)


class FrenoUsfans(Exception):
    pass


def goods_id(p):
    if p["plataforma"] in ("taobao", "tmall"):
        m = re.search(r"/product/2/([^?]+)", p.get("enlace_usfans") or "")
        return m.group(1) if m else None
    return p["id_original"]


def pedir(canal, gid):
    url = f"https://usfans.com/api/goods/info?channel={canal}&goodsId={gid}&refresh=false&queryDelivery=false&activityId="
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for intento in range(3):
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=40).read())
            if d.get("code") == 90000:  # "search risk error": USFans nos frena por ir rápido
                raise FrenoUsfans()
            return d.get("data") or {}
        except FrenoUsfans:
            raise
        except Exception:
            time.sleep(2 * (intento + 1))
    return {}


def enriquecer(p):
    canal, gid = CANAL.get(p["plataforma"]), goods_id(p)
    if not canal or not gid:
        return "sin_id"
    g = pedir(canal, gid)
    imagenes = [i for i in (g.get("images") or []) if isinstance(i, str) and i.startswith("http")]
    extra = dict(p.get("extra") or {})
    extra["usfans"] = {k: g.get(k) for k in ("shopName", "shopNameEn", "categoryName", "salesVolume", "stock", "title")}
    extra["usfans"]["revisado"] = time.strftime("%Y-%m-%d")
    cambios = {"extra": extra}
    if g.get("titleEn"):
        cambios["titulo_en"] = g["titleEn"][:300]
    if imagenes:
        filas = [{"producto_id": p["id"], "tipo": "catalogo", "orden": i, "url_origen": u,
                  "url_grande": u, "url_miniatura": u} for i, u in enumerate(imagenes[:6])]
        supa("POST", "fotos?on_conflict=producto_id,url_origen", filas, prefer="resolution=ignore-duplicates")
        portada = supa("GET", f"fotos?producto_id=eq.{p['id']}&tipo=eq.catalogo&order=orden&limit=1&select=id")
        if portada:
            cambios["foto_portada_id"] = portada[0]["id"]
    supa("PATCH", f"productos?id=eq.{p['id']}", cambios)
    return "con_fotos" if imagenes else "sin_fotos"


def main():
    args = sys.argv[1:]
    maximo = int(args[args.index("--max") + 1]) if "--max" in args else 5000
    hilos = int(args[args.index("--hilos") + 1]) if "--hilos" in args else 4
    # Solo los que aún no se han revisado en USFans
    productos = supa("GET", "productos?select=id,plataforma,id_original,enlace_usfans,extra"
                            f"&extra->usfans=is.null&order=id&limit={maximo}")
    print(f"{len(productos)} productos por revisar en USFans", flush=True)
    cuenta, inicio = {}, time.time()
    for n, p in enumerate(productos, 1):
        try:
            r = enriquecer(p)
        except FrenoUsfans:
            print(f"USFans ha frenado las consultas tras {n - 1}. Se para y se retoma más tarde.", flush=True)
            break
        except BaseException as e:  # noqa: BLE001
            r = "error"
            print("  error:", str(e)[:150], flush=True)
        cuenta[r] = cuenta.get(r, 0) + 1
        if n % 50 == 0:
            print(f"{n} hechos {cuenta} ({(time.time() - inicio) / 60:.1f} min)", flush=True)
        time.sleep(PAUSA)
    print(f"\nHecho: {cuenta} en {(time.time() - inicio) / 60:.1f} min")


if __name__ == "__main__":
    main()
