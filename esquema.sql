-- Base de datos de productos de la app de Sugargod (Supabase / PostgreSQL)
-- Solo son obligatorios la plataforma, el ID del producto y el enlace.
-- Todo lo demás puede quedar vacío según de dónde venga el producto.

create extension if not exists vector with schema extensions;

-- 1. PRODUCTOS: una fila por producto (plataforma + id = único)
create table if not exists productos (
  id               bigint generated always as identity primary key,
  plataforma       text not null check (plataforma in ('weidian','taobao','1688','tmall','otra')),
  id_original      text not null,
  enlace           text not null,          -- enlace original limpio (sin códigos de otros agentes)
  enlace_usfans    text,                   -- enlace de compra con su afiliado

  nombre_original  text,                   -- tal cual viene (inglés o chino)
  precio_cny       numeric(10,2),
  precio_eur       numeric(10,2),
  peso_g           numeric(10,1),

  -- Lo rellenará la IA más adelante (solo con su permiso)
  titulo_es        text,
  titulo_en        text,
  marca            text,
  tipo             text,                   -- sudadera, zapatillas, bolso…
  colores          text[],
  estilos          text[],                 -- old money, streetwear…
  palabras_clave   text[],
  embedding        extensions.vector(512), -- vector de la foto para "productos parecidos"
  categoria        text,                   -- ropa, calzado, accesorios, bolsos, joyería, electrónica…
  genero           text,                   -- hombre, mujer, unisex
  perfil_usuario   text[],                 -- prototipo de comprador final (p. ej. "chico streetwear 18-25")
  temporada        text[],                 -- verano, invierno, todo el año
  ocasion          text[],                 -- diario, gym, fiesta, formal…
  materiales       text[],
  ia_atributos     jsonb,                  -- respuesta completa de Gemini (por si añadimos campos)
  ia_modelo        text,                   -- qué modelo lo analizó
  ia_analizado     timestamptz,            -- cuándo (vacío = pendiente de analizar)

  veces_visto      integer not null default 1,  -- cuántas veces ha aparecido (≈ "lo más comprado")
  primera_vez      timestamptz not null default now(),
  ultima_vez       timestamptz not null default now(),
  visible          boolean not null default true,
  extra            jsonb not null default '{}',  -- campos propios de cada fuente

  unique (plataforma, id_original)
);

-- 2. FOTOS: una fila por foto
create table if not exists fotos (
  id               bigint generated always as identity primary key,
  producto_id      bigint not null references productos(id) on delete cascade,
  tipo             text not null check (tipo in ('qc','catalogo','spreadsheet')),
  orden            smallint not null default 0,
  url_origen       text not null,          -- de dónde salió (Itaobuy, Taobao, su hoja…)
  url_grande       text,                   -- copia propia en R2 (2048 px)
  url_miniatura    text,                   -- copia propia en R2 (400 px)
  ancho            integer,
  alto             integer,
  creada           timestamptz not null default now(),
  unique (producto_id, url_origen)
);

-- 3. APARICIONES: cada vez que un producto entra por alguna fuente
create table if not exists apariciones (
  id               bigint generated always as identity primary key,
  producto_id      bigint not null references productos(id) on delete cascade,
  fuente           text not null,          -- itaobuy_api, telegram, spreadsheet…
  fecha            timestamptz not null default now(),
  datos            jsonb                   -- respuesta original, por si hace falta en el futuro
);

create index if not exists productos_tipo_idx      on productos (tipo);
create index if not exists productos_marca_idx     on productos (marca);
create index if not exists productos_veces_idx     on productos (veces_visto desc);
create index if not exists fotos_producto_idx      on fotos (producto_id, tipo, orden);
create index if not exists apariciones_prod_idx    on apariciones (producto_id, fecha desc);

-- Nadie de fuera puede leer ni escribir hasta que lo decidamos (la app tendrá sus propias reglas).
alter table productos   enable row level security;
alter table fotos       enable row level security;
alter table apariciones enable row level security;

-- El proyecto no da acceso automático a tablas nuevas: solo la clave secreta (scripts) puede usarlas.
grant usage on schema public to service_role;
grant all on productos, fotos, apariciones to service_role;
