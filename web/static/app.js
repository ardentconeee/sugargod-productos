// Maqueta tipo TikTok de productos: feed vertical, QC deslizando a la izquierda,
// like / guardar / compartir / comprar, y registro de cada gesto para el algoritmo.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const feed = $("#feed");
const plantilla = $("#tpl-tarjeta");
const SESION = Math.random().toString(36).slice(2);
const INICIO_SESION = Date.now();
const productos = new Map(); // id → datos
let usuario = null;
let cargandoMas = false;

// ---------- utilidades ----------
const guardarLocal = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
const leerLocal = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
function aviso(texto) {
  const a = $("#aviso"); a.textContent = texto; a.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => (a.hidden = true), 1600);
}
const precio = (p) => (p == null ? "" : `${Number(p).toFixed(2).replace(".", ",")} €`);
const nombrePlataforma = { weidian: "Weidian", taobao: "Taobao", tmall: "Tmall", "1688": "1688" };

// ---------- registro de gestos (se envían en lotes) ----------
const cola = [];
function gesto(tipo, producto_id, ms, extra) { cola.push({ tipo, producto_id, ms, extra }); }
function enviar(final = false) {
  if (!cola.length || !usuario) return;
  const cuerpo = JSON.stringify({ usuario, sesion: SESION, gestos: cola.splice(0) });
  if (final && navigator.sendBeacon) navigator.sendBeacon("/api/gestos", cuerpo);
  else fetch("/api/gestos", { method: "POST", body: cuerpo, keepalive: true }).catch(() => {});
}
setInterval(enviar, 3000);

// ---------- tiempo mirando cada producto ----------
let actual = null; // { id, desde }
function empezarAMirar(id) {
  terminarDeMirar();
  actual = { id, desde: Date.now() };
}
function terminarDeMirar() {
  if (!actual) return;
  const ms = Date.now() - actual.desde;
  gesto(ms < 1000 ? "pasar_rapido" : "vista", actual.id, ms);
  actual = null;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    const id = actual && actual.id;
    terminarDeMirar();
    gesto("sesion", null, Date.now() - INICIO_SESION);
    enviar(true);
    actual = id ? { id, desde: null } : null; // se reanuda al volver
  } else if (actual && actual.desde === null) {
    actual.desde = Date.now();
  }
});
window.addEventListener("pagehide", () => { terminarDeMirar(); gesto("sesion", null, Date.now() - INICIO_SESION); enviar(true); });

const observador = new IntersectionObserver((entradas) => {
  for (const e of entradas) {
    if (e.isIntersecting && e.intersectionRatio > 0.6) {
      const tarjeta = e.target;
      empezarAMirar(Number(tarjeta.dataset.id));
      cargarFotosCerca(tarjeta);
      if (tarjeta.nextElementSibling === null || tarjeta.nextElementSibling.nextElementSibling === null
          || tarjeta.nextElementSibling.nextElementSibling.nextElementSibling === null) cargarMas();
    }
  }
}, { root: feed, threshold: [0.6] });

// ---------- tarjetas ----------
function crearTarjeta(p) {
  productos.set(p.id, p);
  const t = plantilla.content.firstElementChild.cloneNode(true);
  t.dataset.id = p.id;
  $(".plataforma", t).textContent = [nombrePlataforma[p.plataforma] || p.plataforma, p.marca].filter(Boolean).join(" · ");
  $(".titulo", t).textContent = p.titulo || "Producto";
  $(".precio", t).textContent = precio(p.precio_eur);
  const comprar = $(".comprar", t);
  if (!p.enlace_usfans) { comprar.disabled = true; comprar.textContent = "Enlace USFans pendiente"; }
  pintarReaccion(t, "like", p.like);
  pintarReaccion(t, "guardar", p.guardado);
  $(".pista", t).hidden = (p.fotos || []).length < 2;

  // QC al deslizar a la izquierda
  const carrusel = $(".carrusel", t);
  let qcAbierto = false;
  carrusel.addEventListener("scroll", () => {
    if (!qcAbierto && carrusel.scrollLeft > carrusel.clientWidth / 2) {
      qcAbierto = true; gesto("abrir_qc", p.id, null, { fotos: (p.fotos || []).length });
      const lista = $(".lista-qc", t);
      if (!lista.childElementCount) for (const f of p.fotos || []) {
        const img = new Image(); img.loading = "lazy"; img.src = f.grande; img.alt = "Foto QC"; lista.append(img);
      }
    }
  }, { passive: true });
  $(".ver-qc", t).onclick = () => carrusel.scrollTo({ left: carrusel.clientWidth, behavior: "smooth" });

  // doble toque = like (como TikTok)
  let ultimoToque = 0;
  $(".principal", t).addEventListener("click", () => {
    const ahora = Date.now();
    if (ahora - ultimoToque < 300) {
      if (!productos.get(p.id).like) alternar(t, "like");
      const c = $(".corazon-grande", t); c.classList.add("ver"); setTimeout(() => c.classList.remove("ver"), 600);
    }
    ultimoToque = ahora;
  });
  $(".like", t).onclick = () => alternar(t, "like");
  $(".guardar", t).onclick = () => alternar(t, "guardar");
  $(".compartir", t).onclick = () => compartir(p);
  comprar.onclick = () => { gesto("comprar", p.id); enviar(); window.open(p.enlace_usfans, "_blank", "noopener"); };
  return t;
}

function pintarReaccion(t, tipo, activo) {
  const b = $(`.${tipo}`, t);
  b.classList.toggle("activo", !!activo);
  if (tipo === "like") $(".ico", b).textContent = activo ? "♥" : "♡";
}
function alternar(t, tipo) {
  const p = productos.get(Number(t.dataset.id));
  const campo = tipo === "like" ? "like" : "guardado";
  p[campo] = !p[campo];
  pintarReaccion(t, tipo, p[campo]);
  gesto(p[campo] ? tipo : `quitar_${tipo}`, p.id);
  if (tipo === "guardar") aviso(p[campo] ? "Guardado 🔖" : "Quitado de guardados");
  enviar();
}
async function compartir(p) {
  const url = p.enlace_usfans || location.href;
  gesto("compartir", p.id);
  try {
    if (navigator.share) await navigator.share({ title: p.titulo, url });
    else { await navigator.clipboard.writeText(url); aviso("Enlace copiado"); }
  } catch (_) {}
}

// Solo se cargan las fotos de la tarjeta actual y las dos siguientes
function cargarFotosCerca(tarjeta) {
  let t = tarjeta;
  for (let i = 0; i < 3 && t; i++, t = t.nextElementSibling) {
    const p = productos.get(Number(t.dataset.id));
    const foto = $(".foto", t);
    if (p && !foto.src && p.fotos && p.fotos[0]) { foto.src = p.fotos[0].grande; $(".fondo", t).src = p.fotos[0].mini || p.fotos[0].grande; }
  }
}

async function cargarMas() {
  if (cargandoMas) return;
  cargandoMas = true;
  try {
    const excluir = [...productos.keys()].slice(-300).join(",");
    const r = await fetch(`/api/feed?usuario=${usuario}&n=8&excluir=${excluir}`);
    const lista = await r.json();
    if (lista.error) throw new Error(lista.error);
    $(".cargando", feed)?.remove();
    for (const p of lista) { const t = crearTarjeta(p); feed.append(t); observador.observe(t); }
    if (!lista.length && !productos.size) feed.innerHTML = '<div class="cargando">Todavía no hay productos con fotos</div>';
  } catch (e) {
    aviso("Error cargando productos");
    console.error(e);
  } finally {
    cargandoMas = false;
  }
}

// ---------- guardados y perfil ----------
async function verGuardados() {
  const r = await fetch(`/api/guardados?usuario=${usuario}`);
  const lista = await r.json();
  const rejilla = $("#rejilla");
  rejilla.innerHTML = lista.length ? "" : '<p class="vacio">Aún no has guardado nada. Pulsa 🔖 en un producto.</p>';
  for (const p of lista) {
    const foto = (p.fotos || []).sort((a, b) => a.orden - b.orden)[0];
    const d = document.createElement("a");
    d.className = "mini";
    d.href = p.enlace_usfans || "#"; d.target = "_blank"; d.rel = "noopener";
    d.innerHTML = `<img alt=""><span></span>`;
    if (foto) d.querySelector("img").src = foto.url_miniatura;
    d.querySelector("span").textContent = precio(p.precio_eur);
    rejilla.append(d);
  }
}
async function verPerfil() {
  enviar();
  const s = await (await fetch(`/api/estadisticas?usuario=${usuario}`)).json();
  const filas = [["vistos", "productos vistos"], ["segundos_mirando", "segundos mirando"], ["pasados_rapido", "pasados rápido"],
    ["qc_abiertos", "QC abiertos"], ["likes", "likes"], ["guardados", "guardados"], ["compartidos", "compartidos"],
    ["clics_comprar", "clics en comprar"]];
  $("#stats").innerHTML = "";
  for (const [k, txt] of filas) {
    const d = document.createElement("div");
    d.innerHTML = "<b></b><small></small>";
    d.querySelector("b").textContent = s[k] ?? 0;
    d.querySelector("small").textContent = txt;
    $("#stats").append(d);
  }
  $("#perfil").hidden = false;
}

document.querySelectorAll(".pestana").forEach((b) => b.onclick = () => {
  document.querySelectorAll(".pestana").forEach((x) => x.classList.toggle("activa", x === b));
  const enFeed = b.dataset.vista === "feed";
  feed.hidden = !enFeed; $("#guardados").hidden = enFeed;
  if (enFeed) { if (actual === null) { const t = [...feed.children].find((c) => c.getBoundingClientRect().top >= -10); if (t) empezarAMirar(Number(t.dataset.id)); } }
  else { terminarDeMirar(); verGuardados(); }
});
$("#btn-perfil").onclick = verPerfil;
$("#cerrar-perfil").onclick = () => ($("#perfil").hidden = true);

// ---------- arranque ----------
(async function () {
  feed.innerHTML = '<div class="cargando">Cargando productos…</div>';
  usuario = leerLocal("usuario_id");
  if (!usuario) {
    const r = await fetch("/api/usuario", { method: "POST", body: JSON.stringify({ nombre: "Prueba" }) });
    usuario = (await r.json()).id;
    guardarLocal("usuario_id", usuario);
  }
  cargarMas();
})();
