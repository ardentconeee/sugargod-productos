#!/usr/bin/env python3
"""Carga productos con formato de Itaobuy en Supabase y guarda sus fotos QC en R2.

Uso:
  python3 -I "App productos/scripts/cargar_productos.py" ARCHIVO.jsonl FUENTE [--max-fotos 4] [--sin-fotos]

ARCHIVO.jsonl: una línea por ejecución, {"items": [[productId, sourceType, cny, eur, nombre, url, peso], ...]}
               o una línea por producto con el diccionario tal cual lo da la API de Itaobuy.
FUENTE: de dónde viene (make_historial, itaobuy_api, telegram…). Se apunta en la tabla apariciones.

Todo es gratis: Itaobuy no cobra, Supabase y R2 están en su plan gratuito.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from r2 import subir  # noqa: E402

FFMPEG = os.environ.get("FFMPEG") or os.path.expanduser("~/.local/bin/ffmpeg")  # en GitHub: /usr/bin/ffmpeg
REF_USFANS = "CUPON"
# USFans: /product/<n>/<id>. Comprobado solo el 3 (Weidian); el resto se rellena cuando lo confirmemos.
USFANS_PLATAFORMA = {"1688": 1, "weidian": 3}  # Taobao/Tmall usan un ID cifrado: pendiente


def entorno():
    datos = dict(os.environ)  # en GitHub las claves llegan como variables de entorno
    ruta = os.path.join(RAIZ, ".env")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                nombre, _, valor = linea.strip().partition("=")
                if nombre and nombre not in datos:
                    datos[nombre] = valor.strip("\"' ")
    for k in ("SUPABASE_URL", "SUPABASE_SECRET_KEY", "ITAOBUY_TOKEN"):
        if not datos.get(k):
            sys.exit(f"Falta {k} en el .env")
    return datos


ENV = entorno()


# ---------- Normalizar productos ----------

def normalizar(item):
    """Devuelve (plataforma, id, enlace limpio) a partir de sourceType + productUrl."""
    pid, tipo, url = str(item["productId"]), item.get("sourceType", ""), item.get("productUrl", "")
    if tipo == "wd" or "weidian.com" in url:
        return "weidian", pid, f"https://weidian.com/item.html?itemID={pid}"
    if tipo == "alibaba" or "1688.com" in url:
        return "1688", pid, f"https://detail.1688.com/offer/{pid}.html"
    if "tmall.com" in url:
        return "tmall", pid, f"https://detail.tmall.com/item.htm?id={pid}"
    if tipo == "taobao" or "taobao.com" in url:
        return "taobao", pid, f"https://item.taobao.com/item.htm?id={pid}"
    return "otra", pid, re.sub(r"[&?](spider_token|inviteCode)=[^&]*", "", url)


def enlace_usfans(plataforma, pid):
    n = USFANS_PLATAFORMA.get(plataforma)
    return f"https://usfans.com/product/{n}/{pid}?ref={REF_USFANS}" if n else None


def leer(archivo):
    for linea in open(archivo, encoding="utf-8"):
        if not linea.strip():
            continue
        d = json.loads(linea)
        for it in d.get("items", [d]):
            if isinstance(it, list):
                pid, tipo, cny, eur, nombre, url, peso = it
                it = {"productId": pid, "sourceType": tipo, "cnyPrice": cny, "euroPrice": eur,
                      "productName": nombre, "productUrl": url, "weight": peso}
            yield it


# ---------- Supabase (API REST) ----------

def supa(metodo, ruta, cuerpo=None, prefer=None):
    cab = {"apikey": ENV["SUPABASE_SECRET_KEY"], "Content-Type": "application/json"}
    if prefer:
        cab["Prefer"] = prefer
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(f"{ENV['SUPABASE_URL']}/rest/v1/{ruta}", data=datos, method=metodo, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            texto = r.read().decode()
            return json.loads(texto) if texto else None
    except urllib.error.HTTPError as e:
        sys.exit(f"Supabase {metodo} {ruta} → {e.code}: {e.read().decode()[:300]}")


def num(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def guardar_producto(item, fuente):
    plataforma, pid, enlace = normalizar(item)
    filtro = f"plataforma=eq.{plataforma}&id_original=eq.{urllib.parse.quote(pid)}"
    existe = supa("GET", f"productos?{filtro}&select=id,veces_visto")
    if existe:
        prod = existe[0]
        supa("PATCH", f"productos?id=eq.{prod['id']}", {"veces_visto": prod["veces_visto"] + 1, "ultima_vez": datetime.datetime.now(datetime.timezone.utc).isoformat()})
        nuevo = False
    else:
        prod = supa("POST", "productos", {
            "plataforma": plataforma, "id_original": pid, "enlace": enlace,
            "enlace_usfans": enlace_usfans(plataforma, pid),
            "nombre_original": item.get("productName"),
            "precio_cny": num(item.get("cnyPrice")), "precio_eur": num(item.get("euroPrice")),
            "peso_g": num(item.get("weight")),
            "extra": {"url_itaobuy": item.get("productUrl")},
        }, prefer="return=representation")[0]
        nuevo = True
    datos = {k: v for k, v in item.items() if k != "imgList"}
    supa("POST", "apariciones", {"producto_id": prod["id"], "fuente": fuente, "datos": datos})
    return prod["id"], plataforma, pid, nuevo


# ---------- Fotos QC ----------

def fotos_qc(item):
    if item.get("imgList"):
        return item["imgList"]
    url = item.get("productUrl") or normalizar(item)[2]
    req = urllib.request.Request(
        "https://www.itaobuy.com/api/statistics/itemInfo/getQc?url=" + url,
        headers={"itb-token": ENV["ITAOBUY_TOKEN"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()).get("data") or []


def comprimir(origen, destino, lado):
    subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", origen, "-vf",
                    f"scale=w='min({lado},iw)':h='min({lado},ih)':force_original_aspect_ratio=decrease",
                    "-c:v", "libwebp", "-quality", "80" if lado > 1000 else "75", destino], check=True)


def medidas(ruta):
    r = subprocess.run([FFMPEG.replace("ffmpeg", "ffprobe"), "-v", "error", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", ruta], capture_output=True, text=True)
    try:
        a, h = r.stdout.strip().split(",")[:2]
        return int(a), int(h)
    except ValueError:
        return None, None


def guardar_fotos(producto_id, plataforma, pid, urls, max_fotos):
    ya = {f["url_origen"] for f in supa("GET", f"fotos?producto_id=eq.{producto_id}&select=url_origen") or []}
    hechas = 0
    with tempfile.TemporaryDirectory() as tmp:
        for orden, url in enumerate(urls[:max_fotos]):
            if url in ya:
                continue
            original = os.path.join(tmp, "o")
            try:
                urllib.request.urlretrieve(url, original)
            except Exception as e:  # una foto rota no para la carga
                print(f"    foto {orden} no se pudo bajar: {e}")
                continue
            grande, mini = os.path.join(tmp, "g.webp"), os.path.join(tmp, "m.webp")
            comprimir(original, grande, 2048)
            comprimir(original, mini, 400)
            ancho, alto = medidas(grande)
            base = f"productos/{plataforma}/{pid}/qc{orden + 1}"
            supa("POST", "fotos", {
                "producto_id": producto_id, "tipo": "qc", "orden": orden, "url_origen": url,
                "url_grande": subir(grande, base + ".webp"), "url_miniatura": subir(mini, base + "_min.webp"),
                "ancho": ancho, "alto": alto,
            })
            hechas += 1
    return hechas


def main():
    args = sys.argv[1:]
    if len(args) < 2:
        sys.exit(__doc__)
    archivo, fuente = args[0], args[1]
    max_fotos = int(args[args.index("--max-fotos") + 1]) if "--max-fotos" in args else 4
    sin_fotos = "--sin-fotos" in args
    total = nuevos = fotos = 0
    for item in leer(archivo):
        total += 1
        producto_id, plataforma, pid, nuevo = guardar_producto(item, fuente)
        nuevos += nuevo
        linea = f"{total:>4}. {plataforma:<8} {pid:<14} {'nuevo' if nuevo else 'repetido'}"
        if not sin_fotos:
            try:
                urls = fotos_qc(item)
            except Exception as e:
                urls = []
                linea += f"  (QC no disponible: {e})"
            n = guardar_fotos(producto_id, plataforma, pid, urls, max_fotos)
            fotos += n
            linea += f"  fotos {n}/{min(len(urls), max_fotos)}"
        print(linea, flush=True)
    print(f"\nHecho: {total} productos leídos, {nuevos} nuevos, {fotos} fotos subidas a R2.")


if __name__ == "__main__":
    main()
