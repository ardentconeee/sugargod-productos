#!/usr/bin/env python3
"""Procesa las fotos QC pendientes: las descarga, las comprime (2048 px + miniatura 400 px) y las sube a R2.

Uso:
  python3 -I "App productos/scripts/procesar_fotos.py" [--max 2000] [--hilos 8]

Una foto está "pendiente" cuando en la tabla fotos tiene url_grande vacía (el recolector solo guarda el enlace).
Trabaja con varias fotos a la vez. Gratis: Itaobuy no cobra y R2 está en el plan gratuito.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from cargar_productos import supa, comprimir, medidas  # noqa: E402
from r2 import subir  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0"}


def procesar(f):
    p = f["productos"]
    base = f"productos/{p['plataforma']}/{p['id_original']}/qc{f['orden'] + 1}"
    with tempfile.TemporaryDirectory() as tmp:
        original = os.path.join(tmp, "o")
        for intento in range(3):
            try:
                req = urllib.request.Request(f["url_origen"], headers=UA)
                open(original, "wb").write(urllib.request.urlopen(req, timeout=90).read())
                break
            except Exception:
                if intento == 2:
                    raise
                time.sleep(3 * (intento + 1))
        grande, mini = os.path.join(tmp, "g.webp"), os.path.join(tmp, "m.webp")
        comprimir(original, grande, 2048)
        comprimir(original, mini, 400)
        ancho, alto = medidas(grande)
        cambios = {"url_grande": subir(grande, base + ".webp"), "url_miniatura": subir(mini, base + "_min.webp"),
                   "ancho": ancho, "alto": alto}
    supa("PATCH", f"fotos?id=eq.{f['id']}", cambios)
    return f["id"]


def main():
    args = sys.argv[1:]
    maximo = int(args[args.index("--max") + 1]) if "--max" in args else 2000
    hilos = int(args[args.index("--hilos") + 1]) if "--hilos" in args else 8
    # Freno: Sugargod no quiere pagar R2. El bucket entero (fotos + vídeos de Metricool) debe quedar
    # por debajo de los 10 GB gratis. Si se acerca, no sube nada y avisa (GitHub manda un correo al fallar).
    from r2 import uso
    ocupado = sum(uso().values()) / 1e9
    limite = float(os.environ.get("LIMITE_R2_GB", "9.0"))
    if ocupado >= limite:
        sys.exit(f"FRENO R2: el bucket ocupa {ocupado:.2f} GB (límite {limite} GB de 10 GB gratis). "
                 "No se sube nada hasta que Sugargod decida.")
    margen = int((limite - ocupado) * 1e9 / 420_000)  # ~420 KB por foto (grande + miniatura)
    maximo = min(maximo, margen)
    print(f"R2 ocupa {ocupado:.2f} GB; caben unas {margen} fotos más antes del límite.", flush=True)
    inicio = time.time()
    hechas = fallos = 0
    while hechas + fallos < maximo:
        lote = supa("GET", "fotos?url_grande=is.null&select=id,orden,url_origen,productos!fotos_producto_id_fkey(plataforma,id_original)"
                           f"&order=id&limit={min(200, maximo - hechas - fallos)}")
        if not lote:
            break
        with ThreadPoolExecutor(hilos) as ex:
            futuros = {ex.submit(procesar, f): f for f in lote}
            for fut in as_completed(futuros):
                try:
                    fut.result()
                    hechas += 1
                except BaseException as e:  # r2_subir usa sys.exit si R2 falla
                    fallos += 1
                    f = futuros[fut]
                    print(f"  fallo foto {f['id']}: {str(e)[:150]}", flush=True)
                    # se marca para no reintentarla en bucle; queda apuntado el error
                    supa("PATCH", f"fotos?id=eq.{f['id']}", {"url_grande": "", "url_miniatura": None})
        mins = (time.time() - inicio) / 60
        print(f"{hechas} fotos subidas, {fallos} fallos, {mins:.1f} min ({hechas / max(mins, 0.01):.0f} fotos/min)", flush=True)
        if fallos and len(lote) and fallos >= len(lote):
            break
    print(f"\nHecho: {hechas} fotos subidas a R2 y {fallos} fallos en {(time.time() - inicio) / 60:.1f} min.")


if __name__ == "__main__":
    main()
