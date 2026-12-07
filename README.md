# Catálogo de productos

Base de datos de productos del mercado chino (Weidian, Taobao, 1688) con fotos QC reales, para un feed tipo TikTok.

- **Recolector** (`supabase/functions/recolectar-itaobuy`): función de Supabase que se ejecuta cada hora y guarda los productos nuevos.
- **Procesador de fotos** (`scripts/procesar_fotos.py`): GitHub Actions lo ejecuta cada hora; comprime las fotos QC y las sube a Cloudflare R2.
- **Estructura** (`esquema.sql`) y **listas de atributos** (`taxonomia.md`).

Las claves nunca están en el código: van como secretos de GitHub o en un `.env` local que no se sube.
