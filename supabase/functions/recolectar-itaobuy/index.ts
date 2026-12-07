// Recolector de Itaobuy: vacía las colas de productos nuevos y los guarda en la base.
// Lo lanza el reloj programado de Supabase (pg_cron) con la cabecera x-cron-secret.
// Las fotos se guardan como "pendientes" (url_grande vacía); otro proceso las comprime y sube a R2.
import { createClient } from "npm:@supabase/supabase-js@2.49.4";

const supa = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
// Cada código tiene su propia cola, que empieza desde el principio del listado de Itaobuy.
// Usamos uno propio para no quitar productos a los escenarios de Make (sugargod y WCK7UUPF).
const CODIGOS_POR_DEFECTO = ["sugargod-app"];
const MAX_FOTOS = 4; // decidido el 7 dic 2026: 4 fotos QC por producto
const LIMITE_BASE_MB = 450; // el plan gratis de Supabase llega a 500 MB
const LIMITE_PRODUCTOS = 5000; // tope acordado el 7 dic 2026: ~5.000 productos caben con fotos en los 10 GB gratis de R2
const LIMITE_MS = 110_000; // las funciones de Supabase cortan a los 150 s
const REF_USFANS = "CUPON"; // el código que dice en los vídeos
const USFANS_PLATAFORMA: Record<string, number> = { "1688": 1, weidian: 3 }; // Taobao/Tmall: ID cifrado (ver enlaceUsfans)

// Enlace de compra en USFans con el código de Sugargod. Taobao/Tmall usan un ID cifrado que da
// el propio USFans al pegar el enlace (/api/goods/short-link/parser, el mismo que usa su buscador).
async function enlaceUsfans(plataforma: string, id: string): Promise<string | null> {
  const n = USFANS_PLATAFORMA[plataforma];
  if (n) return `https://usfans.com/product/${n}/${id}?ref=${REF_USFANS}`;
  if (plataforma !== "taobao" && plataforma !== "tmall") return null;
  try {
    const r = await fetch("https://usfans.com/api/goods/short-link/parser", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: `https://item.taobao.com/item.htm?id=${id}` }),
    });
    const d = (await r.json())?.data;
    return d?.channelType === 2 && d?.itemNo ? `https://usfans.com/product/2/${d.itemNo}?ref=${REF_USFANS}` : null;
  } catch { return null; }
}

type Item = {
  productId: string; sourceType: string; cnyPrice: number | null; euroPrice: number | null;
  productName: string; productUrl: string; imgList?: string[]; weight: number | null;
};

async function secreto(nombre: string): Promise<string> {
  const { data, error } = await supa.rpc("leer_secreto", { nombre });
  if (error || !data) throw new Error(`No se pudo leer el secreto ${nombre}`);
  return data as string;
}

function normalizar(it: Item): [string, string, string] {
  const id = String(it.productId), url = it.productUrl || "";
  if (it.sourceType === "wd" || url.includes("weidian.com")) return ["weidian", id, `https://weidian.com/item.html?itemID=${id}`];
  if (it.sourceType === "alibaba" || url.includes("1688.com")) return ["1688", id, `https://detail.1688.com/offer/${id}.html`];
  if (url.includes("tmall.com")) return ["tmall", id, `https://detail.tmall.com/item.htm?id=${id}`];
  if (it.sourceType === "taobao" || url.includes("taobao.com")) return ["taobao", id, `https://item.taobao.com/item.htm?id=${id}`];
  return ["otra", id, url.replace(/[&?](spider_token|inviteCode)=[^&]*/g, "")];
}

async function guardar(it: Item, codigo: string): Promise<{ nuevo: boolean; fotos: number }> {
  const [plataforma, id, enlace] = normalizar(it);
  const ahora = new Date().toISOString();
  const { data: existe } = await supa.from("productos").select("id, veces_visto")
    .eq("plataforma", plataforma).eq("id_original", id).maybeSingle();
  let productoId: number, nuevo = false;
  if (existe) {
    productoId = existe.id;
    await supa.from("productos").update({ veces_visto: existe.veces_visto + 1, ultima_vez: ahora }).eq("id", productoId);
  } else {
    const { data, error } = await supa.from("productos").insert({
      plataforma, id_original: id, enlace,
      enlace_usfans: await enlaceUsfans(plataforma, id),
      nombre_original: it.productName, precio_cny: it.cnyPrice, precio_eur: it.euroPrice, peso_g: it.weight,
      extra: { url_itaobuy: it.productUrl },
    }).select("id").single();
    if (error) throw new Error(`Insertar producto ${plataforma}/${id}: ${error.message}`);
    productoId = data.id; nuevo = true;
  }
  const { imgList, ...datos } = it;
  await supa.from("apariciones").insert({ producto_id: productoId, fuente: `itaobuy_api:${codigo}`, datos });
  const fotos = (imgList || []).slice(0, MAX_FOTOS).map((url, orden) => ({ producto_id: productoId, tipo: "qc", orden, url_origen: url }));
  if (fotos.length) {
    await supa.from("fotos").upsert(fotos, { onConflict: "producto_id,url_origen", ignoreDuplicates: true });
  }
  return { nuevo, fotos: fotos.length };
}

async function vaciarCola(codigo: string, token: string, maxLlamadas: number, maxProductos: number) {
  const r = { codigo, llamadas: 0, productos: 0, nuevos: 0, fotos: 0, error: null as string | null };
  const inicio = Date.now();
  let vaciasSeguidas = 0;
  try {
    // Itaobuy a veces devuelve una lista vacía aunque queden productos: solo paramos tras varias seguidas.
    // El tope se mira ANTES de pedir: lo que Itaobuy entrega ya no vuelve a salir en la cola.
    while (r.llamadas < maxLlamadas && r.productos < maxProductos && Date.now() - inicio < LIMITE_MS) {
      r.llamadas++;
      const res = await fetch(`https://www.itaobuy.com/api/statistics/itemInfo/syncNewItem?code=${encodeURIComponent(codigo)}`,
        { headers: { "itb-token": token } });
      if (!res.ok) throw new Error(`Itaobuy respondió ${res.status}`);
      const j = await res.json();
      const items: Item[] = j?.data?.itemList || [];
      if (!items.length) {
        if (++vaciasSeguidas >= 4) break; // ahora sí parece vacía
        await new Promise((ok) => setTimeout(ok, 1500));
        continue;
      }
      vaciasSeguidas = 0;
      for (const it of items) {
        const g = await guardar(it, codigo);
        r.productos++; r.nuevos += g.nuevo ? 1 : 0; r.fotos += g.fotos;
      }
      await new Promise((ok) => setTimeout(ok, 300)); // sin agobiar a Itaobuy
    }
  } catch (e) {
    r.error = String(e instanceof Error ? e.message : e);
  }
  await supa.from("recolecciones").insert(r);
  return r;
}

Deno.serve(async (req) => {
  if (req.headers.get("x-cron-secret") !== await secreto("cron_secret")) {
    return new Response("No autorizado", { status: 401 });
  }
  const cuerpo = await req.json().catch(() => ({}));
  const codigos: string[] = cuerpo.codigos || CODIGOS_POR_DEFECTO;
  const maxLlamadas: number = cuerpo.max_llamadas || 1000;
  // Freno: Sugargod no quiere pagar Supabase (500 MB gratis). Se para a los 450 MB y queda apuntado.
  const { data: mb } = await supa.rpc("tamano_base_mb");
  if (Number(mb) >= LIMITE_BASE_MB) {
    await supa.from("recolecciones").insert({ codigo: "freno", error: `FRENO: la base ocupa ${mb} MB (límite ${LIMITE_BASE_MB} MB)` });
    return new Response(JSON.stringify({ freno: true, mb }), { status: 200, headers: { "Content-Type": "application/json" } });
  }
  const { count } = await supa.from("productos").select("id", { count: "exact", head: true });
  if ((count ?? 0) >= LIMITE_PRODUCTOS) {
    await supa.from("recolecciones").insert({ codigo: "freno", error: `FRENO: ya hay ${count} productos (tope ${LIMITE_PRODUCTOS})` });
    return new Response(JSON.stringify({ freno: true, productos: count }), { status: 200, headers: { "Content-Type": "application/json" } });
  }
  const token = await secreto("itaobuy_token");
  const resultados = [];
  for (const c of codigos) resultados.push(await vaciarCola(c, token, maxLlamadas, LIMITE_PRODUCTOS - (count ?? 0)));
  return new Response(JSON.stringify(resultados), { headers: { "Content-Type": "application/json" } });
});
