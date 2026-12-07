#!/usr/bin/env python3
"""Analiza productos con Gemini (fotos QC + nombre) usando las listas cerradas de taxonomia.md.

Uso:
  python3 -I "App productos/scripts/analizar_gemini.py" MODELO [--limite N] [--fotos 3] [--guardar]

MODELO: gemini-3.5-flash-lite o gemini-3.8-flash
Sin --guardar solo escribe el resultado en App productos/datos/analisis_<modelo>.json (prueba).
Con --guardar además lo escribe en Supabase (campos ia_* y atributos).
CUESTA DINERO: cada ejecución necesita el permiso de Sugargod. El coste se apunta en App productos/costes.csv.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(AQUI)
RAIZ = os.path.dirname(APP)
sys.path.insert(0, os.path.join(RAIZ, "Herramientas", "historias_ia"))
sys.path.insert(0, AQUI)
import comun  # noqa: E402
from cargar_productos import supa, FFMPEG  # noqa: E402

CATEGORIAS = {
    "ropa_arriba": ["camiseta", "polo", "camisa", "sudadera", "sudadera con capucha", "jersey/punto", "chaqueta",
                    "cazadora", "abrigo", "plumífero", "chaleco", "top", "camiseta de fútbol"],
    "ropa_abajo": ["vaqueros", "pantalón", "pantalón de chándal", "cargo", "pantalón corto", "falda"],
    "conjuntos": ["chándal", "conjunto", "pijama"],
    "calzado": ["zapatillas", "botas", "zapatos", "mocasines", "chanclas/sandalias"],
    "bolsos": ["bolso", "mochila", "riñonera", "bandolera", "cartera", "tarjetero"],
    "accesorios": ["gorra", "gorro", "gafas de sol", "cinturón", "bufanda", "guantes", "calcetines"],
    "joyeria_relojes": ["reloj", "collar", "pulsera", "anillo", "pendientes"],
    "electronica": ["auriculares", "funda de móvil", "otros electrónica"],
    "hogar_otros": ["perfume", "decoración", "otros"],
}
ESTILOS = ["streetwear", "old money", "quiet luxury", "opium / dark", "y2k", "gorpcore", "techwear", "minimal / clean",
           "deportivo / athleisure", "gym", "vintage / retro", "skater", "grunge", "preppy", "workwear", "blokecore",
           "trap / rap", "logomanía de lujo", "coquette", "clean girl", "cani", "mdlr", "clean cani"]
PERFILES = ["chaval streetwear", "hype / resell", "amante del lujo", "old money / pijo", "opium / rapero / underground",
            "cani", "mdlr", "clean cani", "gymbro", "futbolero", "outdoor / montaña", "minimalista",
            "chica tendencia", "chica lujo", "trabajador clásico", "coleccionista de zapatillas", "regalo"]
COLORES = ["negro", "blanco", "gris", "beige / crema", "marrón", "azul marino", "azul", "verde", "verde oliva", "rojo",
           "burdeos", "rosa", "morado", "amarillo", "naranja", "multicolor", "plateado", "dorado"]


def lista(valores, maximo=None):
    d = {"type": "ARRAY", "items": {"type": "STRING", "enum": valores}}
    if maximo:
        d["maxItems"] = maximo
    return d


def enum(valores):
    return {"type": "STRING", "enum": valores}


ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "categoria": enum(list(CATEGORIAS)),
        "tipo": enum(sorted({t for ts in CATEGORIAS.values() for t in ts})),
        "genero": enum(["hombre", "mujer", "unisex"]),
        "marca": {"type": "STRING", "description": "Marca que imita, nombre exacto, o 'sin marca'"},
        "modelo": {"type": "STRING", "description": "Modelo concreto si se reconoce (p. ej. 'Jordan 4 Black Cat'), si no vacío"},
        "nivel_marca": enum(["lujo", "diseñador / hype", "streetwear", "deportiva", "outdoor / técnica",
                             "premium casual", "sin marca"]),
        "estilo_principal": enum(ESTILOS),
        "estilos_secundarios": lista(ESTILOS, 2),
        "perfil_usuario": lista(PERFILES, 2),
        "edad": enum(["14-17", "18-24", "25-34", "35+"]),
        "color_principal": enum(COLORES),
        "colores_secundarios": lista(COLORES, 3),
        "estampado": enum(["liso", "logo pequeño", "logo grande", "monograma", "gráfico / dibujo", "letras / texto",
                           "camuflaje", "rayas", "cuadros", "degradado / tie-dye", "animal print", "otro"]),
        "logo_visible": enum(["llamativo", "discreto", "sin logo"]),
        "corte": enum(["oversize / ancho", "normal", "ajustado", "cropped", "no aplica"]),
        "ocasion": lista(["diario", "fiesta / noche", "gym / deporte", "formal / evento", "viaje", "casa", "trabajo"], 3),
        "temporada": lista(["verano", "invierno", "entretiempo", "todo el año"], 2),
        "materiales": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": 3},
        "calidad_fotos": {"type": "INTEGER", "description": "1-10: se ve bien el producto, luz, nitidez"},
        "atractivo_viral": {"type": "INTEGER", "description": "1-10: algo 'wow' que para el scroll (10) o un básico (1)"},
        "mejor_foto": {"type": "INTEGER", "description": "Número de la foto (1, 2, 3…) mejor para portada"},
        "famoso_o_tendencia": {"type": "STRING", "description": "Famoso o tendencia asociada si es claro, si no vacío"},
        "titulo_es": {"type": "STRING", "description": "Título corto y limpio en español, p. ej. 'Sudadera Corteiz Alcatraz gris'"},
        "titulo_en": {"type": "STRING"},
        "palabras_clave": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": 12,
                           "description": "Sinónimos y búsquedas en español e inglés"},
    },
    "required": ["categoria", "tipo", "genero", "marca", "nivel_marca", "estilo_principal", "perfil_usuario", "edad",
                 "color_principal", "estampado", "logo_visible", "corte", "ocasion", "temporada", "calidad_fotos",
                 "atractivo_viral", "mejor_foto", "titulo_es", "titulo_en", "palabras_clave"],
}

INSTRUCCIONES = """Eres un experto en moda y en el mercado chino de réplicas (Taobao, Weidian, 1688) para un público joven de España.
Analiza este producto a partir de sus fotos QC (fotos reales del almacén) y de su nombre original (traducido a máquina, puede tener ruido o marcas escritas con asteriscos, p. ej. "Pa*lm Ang*els" = Palm Angels).
Rellena cada campo eligiendo SOLO entre los valores permitidos. Si una marca no se ve ni se deduce del nombre, pon "sin marca".
Notas de estilo: "mdlr" = estilo calle francés (chándal, TN, bandolera, gorra); "cani" = estilo cani español; "clean cani" = cani más limpio y cuidado.
Datos del producto:
- Nombre original: {nombre}
- Plataforma: {plataforma}
- Precio: {precio} €
- Peso: {peso} g
Las fotos van numeradas en orden (foto 1, foto 2…)."""


def preparar_fotos(urls, carpeta):
    partes = []
    for i, url in enumerate(urls, 1):
        orig, reducida = os.path.join(carpeta, f"{i}.webp"), os.path.join(carpeta, f"{i}.jpg")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})  # r2.dev bloquea el agente de Python
        open(orig, "wb").write(urllib.request.urlopen(req, timeout=60).read())
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-i", orig, "-vf", "scale=1024:-2", "-q:v", "4", reducida],
                       check=True)
        partes += [{"text": f"Foto {i}:"}, comun.parte_archivo(reducida)]
    return partes


def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    modelo = args[0]
    limite = int(args[args.index("--limite") + 1]) if "--limite" in args else 1000
    n_fotos = int(args[args.index("--fotos") + 1]) if "--fotos" in args else 3
    guardar = "--guardar" in args

    productos = supa("GET", f"productos?select=id,plataforma,id_original,nombre_original,precio_eur,peso_g&order=id&limit={limite}")
    salida_json = os.path.join(APP, "datos", f"analisis_{modelo}.json")
    resultados = json.load(open(salida_json)) if os.path.exists(salida_json) else {}
    antes = comun.resumen_costes(APP)[1]

    for p in productos:
        if str(p["id"]) in resultados:
            continue
        fotos = supa("GET", f"fotos?producto_id=eq.{p['id']}&tipo=eq.qc&order=orden&limit={n_fotos}&select=url_grande")
        with tempfile.TemporaryDirectory() as tmp:
            partes = [{"text": INSTRUCCIONES.format(nombre=p["nombre_original"], plataforma=p["plataforma"],
                                                   precio=p["precio_eur"], peso=p["peso_g"])}]
            partes += preparar_fotos([f["url_grande"] for f in fotos], tmp)
            r = comun.gemini_json(modelo, partes, ESQUEMA, carpeta=APP, paso="analisis_ia", plano=str(p["id"]))
        resultados[str(p["id"])] = r
        json.dump(resultados, open(salida_json, "w"), ensure_ascii=False, indent=1)
        print(f"{p['id']:>4} {r.get('titulo_es')}  | {r.get('estilo_principal')} | {', '.join(r.get('perfil_usuario', []))}",
              flush=True)
        if guardar:
            from guardar_analisis import guardar as guardar_en_base, costes
            guardar_en_base(p["id"], r, modelo, costes(modelo).get(str(p["id"])))
    print(f"\nCoste de esta ejecución: {comun.resumen_costes(APP)[1] - antes:.4f} $")


if __name__ == "__main__":
    main()
