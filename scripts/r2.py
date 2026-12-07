#!/usr/bin/env python3
"""Sube un archivo a Cloudflare R2 y escribe su URL pública.

Uso: python3 -I Herramientas/r2_subir.py ARCHIVO NOMBRE/EN/R2.mp4
Lee R2_ACCOUNT_ID, R2_BUCKET, R2_PUBLIC_URL, R2_ACCESS_KEY_ID y R2_SECRET_ACCESS_KEY del .env de la raíz.
"""
import datetime
import hashlib
import hmac
import mimetypes
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

# Esta copia vive en App productos/scripts: busca el .env en la raíz del proyecto o usa variables de entorno (GitHub).
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def entorno():
    datos = {k: v for k, v in os.environ.items() if k.startswith("R2_")}
    ruta = os.path.join(RAIZ, ".env")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                nombre, _, valor = linea.strip().partition("=")
                if nombre.startswith("R2_") and nombre not in datos:
                    datos[nombre] = valor.strip("\"' ")
    faltan = [k for k in ("R2_ACCOUNT_ID", "R2_BUCKET", "R2_PUBLIC_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY") if not datos.get(k)]
    if faltan:
        sys.exit(f"Faltan en el .env: {', '.join(faltan)}")
    return datos


def firma(clave, texto):
    return hmac.new(clave, texto.encode(), hashlib.sha256).digest()


def subir(ruta, destino):
    e = entorno()
    host = f"{e['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
    camino = "/" + urllib.parse.quote(f"{e['R2_BUCKET']}/{destino}")
    ahora = datetime.datetime.now(datetime.timezone.utc)
    amz, dia = ahora.strftime("%Y%m%dT%H%M%SZ"), ahora.strftime("%Y%m%d")
    tipo = mimetypes.guess_type(ruta)[0] or "application/octet-stream"
    cabeceras = f"content-type:{tipo}\nhost:{host}\nx-amz-content-sha256:UNSIGNED-PAYLOAD\nx-amz-date:{amz}\n"
    firmadas = "content-type;host;x-amz-content-sha256;x-amz-date"
    peticion = f"PUT\n{camino}\n\n{cabeceras}\n{firmadas}\nUNSIGNED-PAYLOAD"
    ambito = f"{dia}/auto/s3/aws4_request"
    texto = f"AWS4-HMAC-SHA256\n{amz}\n{ambito}\n{hashlib.sha256(peticion.encode()).hexdigest()}"
    k = firma(firma(firma(firma(("AWS4" + e["R2_SECRET_ACCESS_KEY"]).encode(), dia), "auto"), "s3"), "aws4_request")
    autor = (f"AWS4-HMAC-SHA256 Credential={e['R2_ACCESS_KEY_ID']}/{ambito}, SignedHeaders={firmadas}, "
             f"Signature={hmac.new(k, texto.encode(), hashlib.sha256).hexdigest()}")
    with open(ruta, "rb") as f:
        req = urllib.request.Request(f"https://{host}{camino}", data=f, method="PUT", headers={
            "Content-Type": tipo, "Content-Length": str(os.path.getsize(ruta)), "x-amz-content-sha256": "UNSIGNED-PAYLOAD",
            "x-amz-date": amz, "Authorization": autor})
        try:
            urllib.request.urlopen(req, timeout=600).read()
        except urllib.error.HTTPError as err:
            sys.exit(f"R2 respondió {err.code}: {err.read().decode(errors='replace')[:300]}")
    return f"{e['R2_PUBLIC_URL'].rstrip('/')}/{urllib.parse.quote(destino)}"


def borrar(destino):
    """Borra un archivo del bucket (irreversible). Devuelve el código HTTP (204 = borrado)."""
    e = entorno()
    host = f"{e['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
    camino = "/" + urllib.parse.quote(f"{e['R2_BUCKET']}/{destino}")
    ahora = datetime.datetime.now(datetime.timezone.utc)
    amz, dia = ahora.strftime("%Y%m%dT%H%M%SZ"), ahora.strftime("%Y%m%d")
    vacio = hashlib.sha256(b"").hexdigest()
    cabeceras = f"host:{host}\nx-amz-content-sha256:{vacio}\nx-amz-date:{amz}\n"
    firmadas = "host;x-amz-content-sha256;x-amz-date"
    peticion = f"DELETE\n{camino}\n\n{cabeceras}\n{firmadas}\n{vacio}"
    ambito = f"{dia}/auto/s3/aws4_request"
    texto = f"AWS4-HMAC-SHA256\n{amz}\n{ambito}\n{hashlib.sha256(peticion.encode()).hexdigest()}"
    k = firma(firma(firma(firma(("AWS4" + e["R2_SECRET_ACCESS_KEY"]).encode(), dia), "auto"), "s3"), "aws4_request")
    autor = (f"AWS4-HMAC-SHA256 Credential={e['R2_ACCESS_KEY_ID']}/{ambito}, SignedHeaders={firmadas}, "
             f"Signature={hmac.new(k, texto.encode(), hashlib.sha256).hexdigest()}")
    req = urllib.request.Request(f"https://{host}{camino}", method="DELETE", headers={
        "x-amz-content-sha256": vacio, "x-amz-date": amz, "Authorization": autor})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status


def uso():
    """Devuelve {prefijo: bytes} de todo el bucket (lo que cuenta para los 10 GB gratis de R2)."""
    import re
    e = entorno()
    host = f"{e['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com"
    total, token = {}, None
    while True:
        params = {"list-type": "2", "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        consulta = "&".join(f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}" for k, v in sorted(params.items()))
        camino = "/" + urllib.parse.quote(e["R2_BUCKET"])
        ahora = datetime.datetime.now(datetime.timezone.utc)
        amz, dia = ahora.strftime("%Y%m%dT%H%M%SZ"), ahora.strftime("%Y%m%d")
        vacio = hashlib.sha256(b"").hexdigest()
        cabeceras = f"host:{host}\nx-amz-content-sha256:{vacio}\nx-amz-date:{amz}\n"
        firmadas = "host;x-amz-content-sha256;x-amz-date"
        peticion = f"GET\n{camino}\n{consulta}\n{cabeceras}\n{firmadas}\n{vacio}"
        ambito = f"{dia}/auto/s3/aws4_request"
        texto = f"AWS4-HMAC-SHA256\n{amz}\n{ambito}\n{hashlib.sha256(peticion.encode()).hexdigest()}"
        k = firma(firma(firma(firma(("AWS4" + e["R2_SECRET_ACCESS_KEY"]).encode(), dia), "auto"), "s3"), "aws4_request")
        autor = (f"AWS4-HMAC-SHA256 Credential={e['R2_ACCESS_KEY_ID']}/{ambito}, SignedHeaders={firmadas}, "
                 f"Signature={hmac.new(k, texto.encode(), hashlib.sha256).hexdigest()}")
        req = urllib.request.Request(f"https://{host}{camino}?{consulta}", headers={
            "x-amz-content-sha256": vacio, "x-amz-date": amz, "Authorization": autor})
        xml = urllib.request.urlopen(req, timeout=120).read().decode()
        for clave, tam in re.findall(r"<Key>(.*?)</Key>.*?<Size>(\d+)</Size>", xml, re.S):
            prefijo = clave.split("/")[0] if "/" in clave else "(raíz)"
            total[prefijo] = total.get(prefijo, 0) + int(tam)
        m = re.search(r"<NextContinuationToken>(.*?)</NextContinuationToken>", xml)
        if "<IsTruncated>true</IsTruncated>" not in xml or not m:
            return total
        token = m.group(1)


if __name__ == "__main__":
    if sys.argv[1:] == ["--uso"]:
        u = uso()
        for p, b in sorted(u.items(), key=lambda x: -x[1]):
            print(f"{p:<30} {b / 1e9:.2f} GB")
        print(f"{'TOTAL':<30} {sum(u.values()) / 1e9:.2f} GB de 10 GB gratis")
        sys.exit()
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(subir(sys.argv[1], sys.argv[2]))
