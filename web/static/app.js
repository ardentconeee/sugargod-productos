// Maqueta tipo TikTok de productos.
// Gestos propios (no los del navegador): deslizar vertical = cambiar de producto, horizontal = fotos QC,
// toque = siguiente foto, doble toque = like, foto QC = visor a pantalla completa con zoom.
// Cada gesto se registra para el algoritmo.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const feed = $("#feed");
const pista = $("#pista");
const plantilla = $("#tpl-tarjeta");
const SESION = Math.random().toString(36).slice(2);
const INICIO_SESION = Date.now();
const productos = new Map(); // id → datos
let usuario = null;
let cargandoMas = false;
let indice = 0; // tarjeta visible

// ---------- que se comporte como una app: sin zoom de página, sin rebote ----------
["gesturestart", "gesturechange", "gestureend"].forEach((ev) =>
  document.addEventListener(ev, (e) => e.preventDefault(), { passive: false }));
document.addEventListener("dblclick", (e) => e.preventDefault(), { passive: false });
document.addEventListener("touchmove", (e) => {
  // solo dejamos desplazar de forma nativa las listas que lo necesitan
  if (!e.target.closest(".qc, #guardados, .hoja") || e.touches.length > 1) e.preventDefault();
}, { passive: false });
document.addEventListener("contextmenu", (e) => { if (e.target.tagName === "IMG") e.preventDefault(); });

// ---------- utilidades ----------
const guardarLocal = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
const leerLocal = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
function aviso(texto) {
  const a = $("#aviso"); a.textContent = texto; a.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => (a.hidden = true), 1400);
}
const precio = (p) => (p == null ? "" : `${Number(p).toFixed(2).replace(".", ",")} €`);
const nombrePlataforma = { weidian: "Weidian", taobao: "Taobao", tmall: "Tmall", "1688": "1688" };
const tarjetas = () => pista.children;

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
function empezarAMirar(id) { terminarDeMirar(); actual = { id, desde: Date.now() }; }
function terminarDeMirar() {
  if (!actual || actual.desde === null) { actual = null; return; }
  const ms = Date.now() - actual.desde;
  gesto(ms < 1000 ? "pasar_rapido" : "vista", actual.id, ms);
  actual = null;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    const id = actual && actual.id;
    terminarDeMirar(); gesto("sesion", null, Date.now() - INICIO_SESION); enviar(true);
    actual = id ? { id, desde: null } : null;
  } else if (actual && actual.desde === null) actual.desde = Date.now();
});
window.addEventListener("pagehide", () => { terminarDeMirar(); gesto("sesion", null, Date.now() - INICIO_SESION); enviar(true); });

// ---------- paginador vertical (como TikTok) ----------
const alto = () => feed.clientHeight;
function irA(i, animar = true) {
  const n = tarjetas().length;
  if (!n) return;
  i = Math.max(0, Math.min(n - 1, i));
  pista.style.transition = animar ? "transform .28s cubic-bezier(.2,.8,.2,1)" : "none";
  pista.style.transform = `translate3d(0, ${-i * alto()}px, 0)`;
  if (i !== indice || !actual) {
    const anterior = tarjetas()[indice];
    if (anterior && i !== indice) cerrarQC(anterior, false);
    indice = i;
    const t = tarjetas()[i];
    empezarAMirar(Number(t.dataset.id));
    cargarFotosCerca(i);
    if (n - i <= 3) cargarMas();
  }
}
window.addEventListener("resize", () => irA(indice, false));

// ---------- QC (panel a la derecha) ----------
function abrirQC(t, animar = true) {
  const c = $(".carrusel", t);
  c.style.transition = animar ? "transform .25s ease-out" : "none";
  c.style.transform = "translate3d(-100%,0,0)";
  t.classList.add("qc-abierto");
  const p = productos.get(Number(t.dataset.id));
  if (!t.dataset.qcVisto) {
    t.dataset.qcVisto = "1";
    gesto("abrir_qc", p.id, null, { fotos: (p.qc || []).length });
    const lista = $(".lista-qc", t);
    if (!(p.qc || []).length) lista.innerHTML = '<p class="vacio">Este producto aún no tiene fotos QC</p>';
    (p.qc || []).forEach((f, n) => {
      const img = new Image(); img.src = f.grande; img.alt = "Foto QC"; img.draggable = false;
      img.addEventListener("click", () => abrirVisor(p.qc, n, p.id));
      lista.append(img);
    });
  }
}
function cerrarQC(t, animar = true) {
  const c = $(".carrusel", t);
  c.style.transition = animar ? "transform .25s ease-out" : "none";
  c.style.transform = "translate3d(0,0,0)";
  t.classList.remove("qc-abierto");
}

// ---------- gestos táctiles del feed ----------
let g = null; // gesto en curso
feed.addEventListener("pointerdown", (e) => {
  if (e.button > 0 || g) return;
  const t = e.target.closest(".tarjeta");
  g = { id: e.pointerId, x0: e.clientX, y0: e.clientY, t0: performance.now(), eje: null, t,
        enQC: !!(t && t.classList.contains("qc-abierto")), objetivo: e.target, dx: 0, dy: 0 };
});
feed.addEventListener("pointermove", (e) => {
  if (!g || e.pointerId !== g.id) return;
  g.dx = e.clientX - g.x0; g.dy = e.clientY - g.y0;
  if (!g.eje && Math.hypot(g.dx, g.dy) > 6) g.eje = Math.abs(g.dx) > Math.abs(g.dy) ? "x" : "y";
  if (g.eje === "y" && !g.enQC) {
    const n = tarjetas().length;
    let dy = g.dy;
    if ((indice === 0 && dy > 0) || (indice === n - 1 && dy < 0)) dy *= 0.3; // resistencia en los extremos
    pista.style.transition = "none";
    pista.style.transform = `translate3d(0, ${-indice * alto() + dy}px, 0)`;
  } else if (g.eje === "x" && g.t) {
    const base = g.enQC ? -feed.clientWidth : 0;
    const x = Math.max(-feed.clientWidth, Math.min(0, base + g.dx));
    const c = $(".carrusel", g.t);
    c.style.transition = "none";
    c.style.transform = `translate3d(${x}px,0,0)`;
  }
});
function soltar(e) {
  if (!g || e.pointerId !== g.id) return;
  const dt = Math.max(1, performance.now() - g.t0);
  const vy = g.dy / dt, vx = g.dx / dt; // px/ms
  if (g.eje === "y" && !g.enQC) {
    // muy sensible: basta un gesto corto o rápido
    if (g.dy < -45 || vy < -0.35) irA(indice + 1);
    else if (g.dy > 45 || vy > 0.35) irA(indice - 1);
    else irA(indice);
  } else if (g.eje === "x" && g.t) {
    if (g.dx < -40 || vx < -0.35) abrirQC(g.t); else if (g.dx > 40 || vx > 0.35) cerrarQC(g.t);
    else (g.enQC ? abrirQC(g.t) : cerrarQC(g.t));
  } else if (!g.eje && dt < 350) {
    tocar(g.t, g.objetivo);
  }
  g = null;
}
feed.addEventListener("pointerup", soltar);
feed.addEventListener("pointercancel", (e) => { if (g && e.pointerId === g.id) { irA(indice); g = null; } });

// Teclado y rueda del ratón (para probar en el ordenador)
let ruedaBloqueada = false;
feed.addEventListener("wheel", (e) => {
  e.preventDefault();
  if (ruedaBloqueada || Math.abs(e.deltaY) < 15) return;
  ruedaBloqueada = true; setTimeout(() => (ruedaBloqueada = false), 450);
  irA(indice + (e.deltaY > 0 ? 1 : -1));
}, { passive: false });
document.addEventListener("keydown", (e) => {
  if ($("#visor").hidden === false) { if (e.key === "Escape") cerrarVisor(); return; }
  if (e.key === "ArrowDown") irA(indice + 1);
  if (e.key === "ArrowUp") irA(indice - 1);
  const t = tarjetas()[indice];
  if (t && e.key === "ArrowRight") abrirQC(t);
  if (t && e.key === "ArrowLeft") cerrarQC(t);
});

// Toques: botones al instante; en la foto, 1 toque = siguiente foto, 2 toques = like
let esperaToque = null;
function tocar(t, objetivo) {
  if (!t) return;
  const p = productos.get(Number(t.dataset.id));
  const boton = objetivo.closest("button");
  if (boton) {
    if (boton.classList.contains("like")) alternar(t, "like");
    else if (boton.classList.contains("guardar")) alternar(t, "guardar");
    else if (boton.classList.contains("compartir")) compartir(p);
    else if (boton.classList.contains("comprar") && p.enlace_usfans) {
      gesto("comprar", p.id); enviar(); window.open(p.enlace_usfans, "_blank", "noopener");
    }
    return;
  }
  if (objetivo.closest(".lista-qc img")) return; // lo abre su propio click (visor)
  if (!objetivo.closest(".principal")) return;
  if (esperaToque) {
    clearTimeout(esperaToque); esperaToque = null;
    if (!p.like) alternar(t, "like");
    const c = $(".corazon-grande", t); c.classList.add("ver"); setTimeout(() => c.classList.remove("ver"), 600);
    return;
  }
  esperaToque = setTimeout(() => {
    esperaToque = null;
    if (p.galeria.length < 2) return;
    p.indice = (p.indice + 1) % p.galeria.length;
    mostrarFoto(t, p);
    gesto("siguiente_foto", p.id, null, { foto: p.indice });
  }, 220);
}

// ---------- visor de fotos QC con zoom ----------
const visor = $("#visor"), visorImg = $("#visor-img");
let vz = { fotos: [], n: 0, s: 1, x: 0, y: 0 }, punteros = new Map(), pinza = null, ultimoToqueVisor = 0;
function abrirVisor(fotos, n, productoId) {
  vz = { fotos, n, s: 1, x: 0, y: 0 };
  pintarVisor();
  visor.hidden = false;
  gesto("ver_qc_grande", productoId, null, { foto: n });
}
function cerrarVisor() { visor.hidden = true; punteros.clear(); pinza = null; }
function pintarVisor(animar = false) {
  visorImg.src = vz.fotos[vz.n].grande;
  visorImg.style.transition = animar ? "transform .2s ease-out" : "none";
  visorImg.style.transform = `translate3d(${vz.x}px, ${vz.y}px, 0) scale(${vz.s})`;
  $("#visor-num").textContent = `${vz.n + 1} / ${vz.fotos.length}`;
}
function limitar() {
  const maxX = (vz.s - 1) * visor.clientWidth / 2, maxY = (vz.s - 1) * visor.clientHeight / 2;
  vz.x = Math.max(-maxX, Math.min(maxX, vz.x)); vz.y = Math.max(-maxY, Math.min(maxY, vz.y));
}
$("#visor-cerrar").addEventListener("click", cerrarVisor);
visor.addEventListener("pointerdown", (e) => {
  if (e.target.closest("button")) return;
  visor.setPointerCapture(e.pointerId);
  punteros.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, t0: performance.now() });
  if (punteros.size === 2) {
    const [a, b] = [...punteros.values()];
    pinza = { d0: Math.hypot(a.x - b.x, a.y - b.y), s0: vz.s };
  }
});
visor.addEventListener("pointermove", (e) => {
  const p = punteros.get(e.pointerId);
  if (!p) return;
  const dx = e.clientX - p.x, dy = e.clientY - p.y;
  p.x = e.clientX; p.y = e.clientY;
  if (punteros.size === 2 && pinza) {
    const [a, b] = [...punteros.values()];
    vz.s = Math.max(1, Math.min(5, pinza.s0 * Math.hypot(a.x - b.x, a.y - b.y) / pinza.d0));
    limitar(); pintarVisor();
  } else if (punteros.size === 1 && vz.s > 1) {
    vz.x += dx; vz.y += dy; limitar(); pintarVisor();
  }
});
function soltarVisor(e) {
  const p = punteros.get(e.pointerId);
  if (!p) return;
  punteros.delete(e.pointerId);
  if (punteros.size < 2) pinza = null;
  if (vz.s <= 1.01 && punteros.size === 0) {
    const dx = e.clientX - p.x0, dy = e.clientY - p.y0;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy)) { // deslizar = otra foto QC
      vz.n = (vz.n + (dx < 0 ? 1 : -1) + vz.fotos.length) % vz.fotos.length; vz.s = 1; vz.x = vz.y = 0; pintarVisor();
      return;
    }
    if (dy > 90) { cerrarVisor(); return; } // deslizar hacia abajo = cerrar
  }
  if (performance.now() - p.t0 < 250 && Math.hypot(e.clientX - p.x0, e.clientY - p.y0) < 8) {
    const ahora = performance.now();
    if (ahora - ultimoToqueVisor < 300) { // doble toque = ampliar / volver
      vz.s = vz.s > 1 ? 1 : 2.5; vz.x = vz.y = 0; pintarVisor(true); ultimoToqueVisor = 0;
    } else ultimoToqueVisor = ahora;
  }
}
visor.addEventListener("pointerup", soltarVisor);
visor.addEventListener("pointercancel", soltarVisor);
visor.addEventListener("wheel", (e) => {
  e.preventDefault();
  vz.s = Math.max(1, Math.min(5, vz.s * (e.deltaY < 0 ? 1.15 : 0.87))); limitar(); pintarVisor();
}, { passive: false });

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
  // Fotos del feed: las del vendedor (catálogo). Si aún no tiene, la primera QC.
  p.galeria = (p.catalogo && p.catalogo.length) ? p.catalogo : (p.qc || []).slice(0, 1);
  p.indice = 0;
  if (p.galeria.length > 1) $(".puntos", t).innerHTML = p.galeria.map((_, i) => `<i class="${i ? "" : "activo"}"></i>`).join("");
  t.querySelectorAll("img").forEach((i) => (i.draggable = false));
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
  const b = $(`.${tipo}`, t); b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop");
  if (navigator.vibrate) navigator.vibrate(8);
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
// Fotos de la tarjeta actual y las dos siguientes (y precarga de su galería)
function cargarFotosCerca(i) {
  for (let k = i; k < i + 3 && k < tarjetas().length; k++) {
    const t = tarjetas()[k], p = productos.get(Number(t.dataset.id));
    if (p && !$(".foto", t).src && p.galeria.length) {
      mostrarFoto(t, p);
      for (const f of p.galeria.slice(1)) { const im = new Image(); im.src = f.grande; }
    }
  }
}
function mostrarFoto(t, p) {
  const f = p.galeria[p.indice];
  $(".foto", t).src = f.grande;
  $(".fondo", t).src = f.mini || f.grande;
  t.querySelectorAll(".puntos i").forEach((d, i) => d.classList.toggle("activo", i === p.indice));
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
    const primera = tarjetas().length === 0;
    for (const p of lista) pista.append(crearTarjeta(p));
    if (primera && tarjetas().length) irA(0, false);
    if (!lista.length && !productos.size) pista.innerHTML = '<div class="cargando">Todavía no hay productos con fotos</div>';
  } catch (e) {
    aviso("Error cargando productos");
    console.error(e);
  } finally {
    cargandoMas = false;
  }
}

// ---------- guardados y perfil ----------
async function verGuardados() {
  const lista = await (await fetch(`/api/guardados?usuario=${usuario}`)).json();
  const rejilla = $("#rejilla");
  rejilla.innerHTML = lista.length ? "" : '<p class="vacio">Aún no has guardado nada. Pulsa 🔖 en un producto.</p>';
  for (const p of lista) {
    const foto = (p.fotos || []).sort((a, b) => a.orden - b.orden)[0];
    const d = document.createElement("a");
    d.className = "mini"; d.href = p.enlace_usfans || "#"; d.target = "_blank"; d.rel = "noopener";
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
document.querySelectorAll(".pestana").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".pestana").forEach((x) => x.classList.toggle("activa", x === b));
  const enFeed = b.dataset.vista === "feed";
  feed.hidden = !enFeed; $("#guardados").hidden = enFeed;
  if (enFeed) { const t = tarjetas()[indice]; if (t) empezarAMirar(Number(t.dataset.id)); irA(indice, false); }
  else { terminarDeMirar(); verGuardados(); }
}));
$("#btn-perfil").addEventListener("click", verPerfil);
$("#cerrar-perfil").addEventListener("click", () => ($("#perfil").hidden = true));

// ---------- arranque ----------
(async function () {
  pista.innerHTML = '<div class="cargando">Cargando productos…</div>';
  usuario = leerLocal("usuario_id");
  if (!usuario) {
    const r = await fetch("/api/usuario", { method: "POST", body: JSON.stringify({ nombre: "Prueba" }) });
    usuario = (await r.json()).id;
    guardarLocal("usuario_id", usuario);
  }
  cargarMas();
})();
