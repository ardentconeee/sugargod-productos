#!/usr/bin/env python3
"""Guarda en Supabase los análisis de Gemini ya hechos (gratis: no llama a Gemini).

Uso:
  python3 -I "App productos/scripts/guardar_analisis.py" MODELO

Lee App productos/datos/analisis_<MODELO>.json y, por cada producto:
- añade una fila al historial (tabla analisis_ia) con la respuesta completa y su coste,
- rellena las columnas del producto (marca, estilos, perfiles, colores, puntuaciones, portada…).
La base rechaza cualquier valor que no esté en la tabla taxonomia.
"""
import csv
import datetime
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
from cargar_productos import supa  # noqa: E402

VERSION_TAXONOMIA = "v1-2026-12-07"


def costes(modelo):
    ruta = os.path.join(APP, "costes.csv")
    total = {}
    if os.path.exists(ruta):
        for f in csv.DictReader(open(ruta, encoding="utf-8")):
            if f["modelo"] == modelo and f["paso"] == "analisis_ia":
                total[f["plano"]] = total.get(f["plano"], 0) + float(f["coste_usd"])
    return total


def guardar(producto_id, r, modelo, coste=None):
    # El historial guarda la respuesta completa; solo el último análisis queda como "elegido".
    supa("PATCH", f"analisis_ia?producto_id=eq.{producto_id}&elegido=eq.true", {"elegido": False})
    supa("POST", "analisis_ia", {"producto_id": producto_id, "modelo": modelo, "version_taxonomia": VERSION_TAXONOMIA,
                                 "resultado": r, "coste_usd": coste, "elegido": True})
    portada = None
    if r.get("mejor_foto"):
        f = supa("GET", f"fotos?producto_id=eq.{producto_id}&tipo=eq.qc&order=orden&select=id")
        if f and 1 <= r["mejor_foto"] <= len(f):
            portada = f[r["mejor_foto"] - 1]["id"]
    marca = r.get("marca") or None
    supa("PATCH", f"productos?id=eq.{producto_id}", {
        "titulo_es": r.get("titulo_es"), "titulo_en": r.get("titulo_en"),
        "marca": None if marca and marca.lower() == "sin marca" else marca,
        "modelo": r.get("modelo") or None, "nivel_marca": r.get("nivel_marca"),
        "categoria": r.get("categoria"), "tipo": r.get("tipo"), "genero": r.get("genero"),
        "estilo_principal": r.get("estilo_principal"),
        "estilos": [r["estilo_principal"]] + [e for e in r.get("estilos_secundarios", []) if e != r["estilo_principal"]],
        "perfil_usuario": r.get("perfil_usuario"), "edad": r.get("edad"),
        "colores": [r["color_principal"]] + [c for c in r.get("colores_secundarios", []) if c != r["color_principal"]],
        "estampado": r.get("estampado"), "logo_visible": r.get("logo_visible"), "corte": r.get("corte"),
        "ocasion": r.get("ocasion"), "temporada": r.get("temporada"), "materiales": r.get("materiales"),
        "calidad_fotos": r.get("calidad_fotos"), "atractivo_viral": r.get("atractivo_viral"),
        "foto_portada_id": portada, "famoso_tendencia": r.get("famoso_o_tendencia") or None,
        "palabras_clave": r.get("palabras_clave"),
        "ia_atributos": r, "ia_modelo": modelo, "ia_version": VERSION_TAXONOMIA,
        "ia_analizado": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    modelo = sys.argv[1]
    datos = json.load(open(os.path.join(APP, "datos", f"analisis_{modelo}.json"), encoding="utf-8"))
    c = costes(modelo)
    for pid, r in datos.items():
        guardar(int(pid), r, modelo, c.get(pid))
        print(f"{pid:>4} guardado: {r.get('titulo_es')}")
    print(f"\nHecho: {len(datos)} análisis guardados con el modelo {modelo}.")


if __name__ == "__main__":
    main()
