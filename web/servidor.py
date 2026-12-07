#!/usr/bin/env python3
"""Maqueta local de la app tipo TikTok de productos.

Uso:  python3 -I "App productos/web/servidor.py"   →   abre http://localhost:8787

El navegador nunca ve las claves: este servidor habla con Supabase usando el .env.
"""
import json
import os
import sys
import urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "scripts"))
from cargar_productos import supa  # noqa: E402

PUERTO = int(os.environ.get("PORT", "8787"))
ESTATICOS = os.path.join(AQUI, "static")
TIPOS_GESTO = {"vista", "pasar_rapido", "abrir_qc", "siguiente_foto", "like", "quitar_like", "guardar", "quitar_guardar",
               "compartir", "comprar", "sesion"}


class App(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ESTATICOS, **kw)

    def log_message(self, *a):  # silencio en la terminal
        pass

    def json(self, datos, codigo=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def leer(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    # ---------- GET ----------
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if url.path == "/api/feed":
                excluir = [int(x) for x in q.get("excluir", "").split(",") if x.isdigit()]
                datos = supa("POST", "rpc/feed", {"p_usuario": q["usuario"], "p_n": int(q.get("n", 8)),
                                                  "p_excluir": excluir})
                return self.json(datos)
            if url.path == "/api/guardados":
                filas = supa("GET", f"reacciones?usuario_id=eq.{q['usuario']}&tipo=eq.{q.get('tipo', 'guardar')}"
                                    "&select=producto_id&order=fecha.desc")
                ids = [f["producto_id"] for f in filas]
                if not ids:
                    return self.json([])
                prods = supa("GET", f"productos?id=in.({','.join(map(str, ids))})&select=id,titulo_es,nombre_original,"
                                    "precio_eur,enlace_usfans,fotos!fotos_producto_id_fkey(url_miniatura,orden)")
                orden = {i: n for n, i in enumerate(ids)}
                return self.json(sorted(prods, key=lambda p: orden[p["id"]]))
            if url.path == "/api/estadisticas":
                return self.json(supa("POST", "rpc/estadisticas_usuario", {"p_usuario": q["usuario"]}))
        except BaseException as e:  # noqa: BLE001  (supa() usa sys.exit si Supabase falla)
            return self.json({"error": str(e)[:300]}, 500)
        return super().do_GET()

    # ---------- POST ----------
    def do_POST(self):
        try:
            d = self.leer()
            if self.path == "/api/usuario":
                u = supa("POST", "usuarios", {"nombre": d.get("nombre") or "Prueba"}, prefer="return=representation")
                return self.json(u[0])
            if self.path == "/api/gestos":
                filas = [g for g in d.get("gestos", []) if g.get("tipo") in TIPOS_GESTO]
                if filas:
                    supa("POST", "interacciones", [{"usuario_id": d["usuario"], "producto_id": g.get("producto_id"),
                                                    "tipo": g["tipo"], "ms": g.get("ms"), "sesion": d.get("sesion"),
                                                    "extra": g.get("extra")} for g in filas])
                for g in filas:  # likes y guardados también como estado
                    base = {"usuario_id": d["usuario"], "producto_id": g.get("producto_id")}
                    if g["tipo"] in ("like", "guardar"):
                        supa("POST", "reacciones", {**base, "tipo": g["tipo"]},
                             prefer="resolution=ignore-duplicates")
                    elif g["tipo"] in ("quitar_like", "quitar_guardar"):
                        t = g["tipo"].split("_")[1]
                        supa("DELETE", f"reacciones?usuario_id=eq.{d['usuario']}&producto_id=eq.{g['producto_id']}"
                                       f"&tipo=eq.{t}")
                return self.json({"ok": len(filas)})
        except BaseException as e:  # noqa: BLE001  (supa() usa sys.exit si Supabase falla)
            return self.json({"error": str(e)[:300]}, 500)
        return self.json({"error": "ruta desconocida"}, 404)


if __name__ == "__main__":
    import socket
    try:
        s_ = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s_.connect(("8.8.8.8", 80)); ip = s_.getsockname()[0]; s_.close()
    except OSError:
        ip = "IP-del-Mac"
    print(f"Maqueta lista en http://localhost:{PUERTO}  ·  en el móvil (misma wifi): http://{ip}:{PUERTO}", flush=True)
    # 0.0.0.0 = también accesible desde el móvil en la misma wifi (las claves nunca salen del Mac)
    ThreadingHTTPServer(("0.0.0.0", PUERTO), App).serve_forever()
