#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EL CORRESPONSAL - tu periódico diario

Cada vez que ejecutas este script (doble clic):
  1. Descarga los titulares del día de medios de referencia (El País, BBC,
     The Guardian, DW, ...).
  2. Los ordena por secciones: España, Internacional, Política, Economía y
     Deportes, con sus imágenes.
  3. Genera el archivo "periodico.html" (junto a este script) y lo abre en
     tu navegador.

Solo usa la librería estándar de Python: no hay que instalar nada.
Necesita conexión a Internet.
"""

import html
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# ======================================================================
#  AJUSTES (puedes cambiarlos)
# ======================================================================
NOMBRE_PERIODICO = "NewsSpain"
LEMA = "Las noticias del día, según los mejores medios del mundo"
ARCHIVO_SALIDA = Path(__file__).resolve().parent / "periodico.html"
NOTICIAS_POR_SECCION = 10          # 1 destacada + 9 en rejilla
MAX_ANTIGUEDAD = timedelta(days=3)  # se ignoran noticias más viejas
TIEMPO_ESPERA = 15                  # segundos máximos por descarga
AGENTE = "Mozilla/5.0 (compatible; ElCorresponsal/1.0; lector RSS personal)"

# ======================================================================
#  FUENTES
#  feed(nombre, dirección, idioma, máximo de noticias, ¿filtrar política?)
#  Si una fuente falla, el periódico sigue funcionando sin ella.
#  Puedes añadir o quitar líneas libremente.
# ======================================================================
Feed = namedtuple("Feed", "fuente url idioma maximo filtro")


def feed(fuente, url, idioma="es", maximo=6, filtro=False):
    return Feed(fuente, url, idioma, maximo, filtro)


EP = "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/"
EM = "https://e00-elmundo.uecdn.es/elmundo/rss/"
BBC = "https://feeds.bbci.co.uk/"
GU = "https://www.theguardian.com/"
DW = "https://rss.dw.com/rdf/rss-sp-all"

SECCIONES = [
    ("espana", "España", [
        feed("El País", EP + "espana/portada", maximo=7),
        feed("El Mundo", EM + "espana.xml", maximo=5),
    ]),
    ("internacional", "Internacional", [
        feed("El País", EP + "internacional/portada", maximo=5),
        feed("BBC Mundo", BBC + "mundo/rss.xml", maximo=4),
        feed("DW", DW, maximo=3),
        feed("BBC News", BBC + "news/world/rss.xml", "en", maximo=3),
        feed("The Guardian", GU + "world/rss", "en", maximo=3),
    ]),
    ("politica", "Política", [
        feed("El País", EP + "espana/portada", maximo=5, filtro=True),
        feed("El País", EP + "internacional/portada", maximo=3, filtro=True),
        feed("El Mundo", EM + "portada.xml", maximo=3, filtro=True),
        feed("BBC Mundo", BBC + "mundo/rss.xml", maximo=3, filtro=True),
        feed("DW", DW, maximo=2, filtro=True),
        feed("BBC News", BBC + "news/politics/rss.xml", "en", maximo=3),
        feed("The Guardian", GU + "politics/rss", "en", maximo=3),
    ]),
    ("economia", "Economía", [
        feed("El País", EP + "economia/portada", maximo=5),
        feed("Cinco Días", "https://feeds.elpais.com/mrss-s/pages/ep/site/cincodias.elpais.com/portada", maximo=4),
        feed("El Mundo", EM + "economia.xml", maximo=3),
        feed("BBC News", BBC + "news/business/rss.xml", "en", maximo=3),
        feed("The Guardian", GU + "uk/business/rss", "en", maximo=3),
    ]),
    ("deportes", "Deportes", [
        feed("El País", EP + "deportes/portada", maximo=5),
        feed("El Mundo", EM + "deportes.xml", maximo=4),
        feed("BBC Sport", BBC + "sport/rss.xml", "en", maximo=3),
        feed("The Guardian", GU + "uk/sport/rss", "en", maximo=3),
    ]),
]

# Orden en el que se reparten las noticias para evitar repetidas:
# la política primero (para que no se quede sin noticias propias).
ORDEN_REPARTO = ["politica", "espana", "internacional", "economia", "deportes"]
ORDEN_PORTADA = ["espana", "internacional", "politica", "economia", "deportes"]

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


# ======================================================================
#  UTILIDADES DE TEXTO
# ======================================================================
def normalizar(texto):
    """Minúsculas y sin acentos, para comparar."""
    texto = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def limpiar_html(texto):
    """Quita etiquetas HTML y entidades; deja texto plano."""
    texto = re.sub(r"<[^>]+>", " ", texto or "")
    texto = html.unescape(texto)
    return re.sub(r"\s+", " ", texto).strip()


def recortar(texto, limite=210):
    if len(texto) <= limite:
        return texto
    corte = texto[:limite].rsplit(" ", 1)[0].rstrip(",;:.-")
    return corte + "…"


PALABRAS_POLITICA = re.compile(
    r"\b(gobierno|president[ea]s?|ministr[oa]s?|elecciones|electoral(es)?|"
    r"parlament\w*|congreso|senado|diputad[oa]s?|partidos?|pp|psoe|vox|sumar|"
    r"podemos|junts|erc|pnv|feijoo|sanchez|abascal|trump|biden|putin|zelenski|"
    r"macron|merz|meloni|starmer|von der leyen|otan|ue|union europea|"
    r"comision europea|coalicion|oposicion|mocion|reforma|leyes?|decreto|"
    r"votacion|votar|politic[oa]s?|casa blanca|kremlin|moncloa|referendum|"
    r"candidat[oa]s?|alcald[ei]\w*|embajad\w*|sanciones|diplomatic\w*|"
    r"legislatura|presupuestos|investidura)\b"
)


def es_politica(item):
    return bool(PALABRAS_POLITICA.search(normalizar(item["titulo"] + " " + item["resumen"])))


# ======================================================================
#  LECTURA DE FEEDS (RSS 2.0, RSS 1.0/RDF y Atom)
# ======================================================================
def nombre_local(el):
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def parsear_fecha(texto):
    if not texto:
        return None
    texto = texto.strip()
    try:
        fecha = parsedate_to_datetime(texto)
    except (TypeError, ValueError, IndexError):
        try:
            fecha = datetime.fromisoformat(texto.replace("Z", "+00:00"))
        except ValueError:
            return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(timezone.utc)


def direccion_valida(url):
    if not url:
        return None
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    return url if re.match(r"https?://", url, re.I) else None


def mejorar_imagen(url):
    """BBC publica miniaturas pequeñas: pedimos la versión grande."""
    if "ichef.bbci.co.uk" in url:
        grande = re.sub(r"/(\d{2,4})/(?=cpsprodpb|amz)", "/800/", url, count=1)
        if grande != url:
            return grande
    return None


def buscar_imagen(el, textos_html):
    candidatas = []
    for hijo in el.iter():
        nombre = nombre_local(hijo)
        url = None
        if nombre in ("content", "thumbnail", "enclosure"):
            url = hijo.get("url")
        elif nombre == "link" and hijo.get("rel") == "enclosure":
            url = hijo.get("href")
        url = direccion_valida(url)
        if not url:
            continue
        tipo = (hijo.get("type") or hijo.get("medium") or "").lower()
        if nombre != "thumbnail":
            if tipo and not tipo.startswith("image"):
                continue
            if not tipo and not re.search(r"\.(jpe?g|png|webp|gif)(\?|$)", url, re.I):
                continue
        try:
            ancho = int(hijo.get("width") or 0)
        except ValueError:
            ancho = 0
        candidatas.append((ancho, url))
    if candidatas:
        return max(candidatas, key=lambda c: c[0])[1]
    for bruto in textos_html:
        for url in re.findall(r"<img[^>]+src=[\"']([^\"']+)", bruto or "", re.I):
            url = direccion_valida(html.unescape(url))
            if url and not re.search(r"pixel|1x1|feedburner|tracking", url, re.I):
                return url
    return None


def parsear_feed(contenido, fuente, idioma):
    raiz = ET.fromstring(contenido)
    noticias = []
    for el in raiz.iter():
        if nombre_local(el) not in ("item", "entry"):
            continue
        t = {}
        for hijo in el:
            n = nombre_local(hijo)
            if n == "link":
                href = hijo.get("href")
                if href:
                    if hijo.get("rel", "alternate") == "alternate":
                        t.setdefault("link", href)
                elif hijo.text and hijo.text.strip():
                    t.setdefault("link", hijo.text.strip())
            elif n == "content" and not hijo.get("url"):
                t.setdefault("content", "".join(hijo.itertext()))
            elif n in ("title", "description", "summary", "encoded",
                       "pubDate", "published", "updated", "date"):
                t.setdefault(n, "".join(hijo.itertext()).strip())
        titulo = limpiar_html(t.get("title"))
        enlace = direccion_valida(t.get("link"))
        if not titulo or not enlace:
            continue
        bruto_resumen = t.get("description") or t.get("summary") or t.get("content") or ""
        resumen = limpiar_html(bruto_resumen)
        if normalizar(resumen) == normalizar(titulo) or len(resumen) < 25:
            resumen = ""
        imagen = buscar_imagen(el, [bruto_resumen, t.get("encoded"), t.get("content")])
        fecha = parsear_fecha(t.get("pubDate") or t.get("published")
                              or t.get("updated") or t.get("date"))
        noticias.append({
            "titulo": titulo,
            "enlace": enlace,
            "resumen": recortar(resumen),
            "imagen": imagen,
            "imagen_hd": mejorar_imagen(imagen) if imagen else None,
            "fecha": fecha,
            "fuente": fuente,
            "idioma": idioma,
        })
    return noticias


def descargar(url):
    peticion = urllib.request.Request(url, headers={
        "User-Agent": AGENTE,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    })
    with urllib.request.urlopen(peticion, timeout=TIEMPO_ESPERA) as respuesta:
        return respuesta.read()


def cargar_todos(descargador):
    """Descarga cada dirección una sola vez, en paralelo."""
    direcciones = {}
    for _, _, feeds in SECCIONES:
        for f in feeds:
            direcciones.setdefault(f.url, f)

    def tarea(f):
        try:
            return f.url, parsear_feed(descargador(f.url), f.fuente, f.idioma), None
        except Exception as error:  # noqa: BLE001 - cualquier fallo se salta
            return f.url, [], error

    cache = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for url, noticias, error in pool.map(tarea, direcciones.values()):
            cache[url] = noticias
            nombre = f"{direcciones[url].fuente} ({url.split('//', 1)[-1][-42:]})"
            if error:
                print(f"  [--] {nombre}: no disponible ({type(error).__name__})")
            else:
                print(f"  [OK] {nombre}: {len(noticias)} noticias")
    return cache


# ======================================================================
#  SELECCIÓN DE NOTICIAS
# ======================================================================
def es_reciente(item):
    return item["fecha"] is None or datetime.now(timezone.utc) - item["fecha"] <= MAX_ANTIGUEDAD


def armar_seccion(feeds, cache, usados, limite):
    """Mezcla las fuentes por turnos respetando el orden de importancia
    que cada medio da a sus noticias, sin repetir."""
    listas = []
    for f in feeds:
        items = cache.get(f.url, [])
        items = [i for i in items if es_reciente(i)] or items
        if f.filtro:
            items = [i for i in items if es_politica(i)]
        listas.append(items)
    posicion = [0] * len(feeds)
    tomadas = [0] * len(feeds)
    elegidas = []
    avanzo = True
    while avanzo and len(elegidas) < limite:
        avanzo = False
        for k, f in enumerate(feeds):
            while posicion[k] < len(listas[k]) and tomadas[k] < f.maximo:
                item = listas[k][posicion[k]]
                posicion[k] += 1
                clave = normalizar(item["titulo"])[:60]
                if item["enlace"] in usados or clave in usados:
                    continue
                usados.update((item["enlace"], clave))
                elegidas.append(item)
                tomadas[k] += 1
                avanzo = True
                break
            if len(elegidas) >= limite:
                break
    return elegidas


def elegir_destacada(items):
    for item in items[:3]:
        if item["imagen"]:
            return item
    return items[0]


# ======================================================================
#  HTML
# ======================================================================
def esc(texto):
    return html.escape(texto or "", quote=True)


def hace(fecha):
    if not fecha:
        return ""
    minutos = int((datetime.now(timezone.utc) - fecha).total_seconds() // 60)
    if minutos < 1:
        return "ahora"
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 1440:
        return f"hace {minutos // 60} h"
    return f"hace {minutos // 1440} d"


def meta(item):
    partes = [esc(item["fuente"])]
    if item["idioma"] != "es":
        partes.append("en inglés")
    tiempo = hace(item["fecha"])
    if tiempo:
        partes.append(tiempo)
    return " · ".join(partes)


def foto(item):
    if not item["imagen"]:
        return ""
    src = item["imagen_hd"] or item["imagen"]
    respaldo = ""
    if item["imagen_hd"] and item["imagen_hd"] != item["imagen"]:
        respaldo = f' data-f="{esc(item["imagen"])}"'
    return (
        f'<figure class="foto"><a href="{esc(item["enlace"])}" target="_blank" '
        f'rel="noopener noreferrer"><img src="{esc(src)}"{respaldo} alt="{esc(item["titulo"])}" '
        f'loading="lazy" referrerpolicy="no-referrer" onerror="fallo(this)"></a></figure>'
    )


def articulo(item, clase, nivel=3, con_resumen=True):
    resumen = f'<p class="resumen">{esc(item["resumen"])}</p>' if con_resumen and item["resumen"] else ""
    return (
        f'<article class="{clase}">{foto(item)}'
        f'<div class="texto"><span class="fuente">{meta(item)}</span>'
        f'<h{nivel}><a href="{esc(item["enlace"])}" target="_blank" rel="noopener noreferrer">'
        f'{esc(item["titulo"])}</a></h{nivel}>{resumen}</div></article>'
    )


def bloque_seccion(id_, titulo, items):
    if not items:
        cuerpo = '<p class="vacio">No hay noticias disponibles en este momento.</p>'
    else:
        destacada = elegir_destacada(items)
        resto = [i for i in items if i is not destacada]
        cuerpo = articulo(destacada, "destacada", nivel=3)
        if resto:
            cuerpo += '<div class="rejilla">' + "".join(
                articulo(i, "nota", nivel=4) for i in resto) + "</div>"
    return (f'<section id="{id_}"><h2 class="seccion"><span>{esc(titulo)}</span></h2>'
            f"{cuerpo}</section>")


def bloque_portada(principal, secundarias):
    if not principal:
        return ""
    laterales = "".join(articulo(i, "lateral", nivel=3, con_resumen=False) for i in secundarias)
    return (
        '<section id="portada" class="portada">'
        f'<div class="principal">{articulo(principal, "principal", nivel=2)}</div>'
        f'<aside class="laterales"><h2 class="mini">También hoy</h2>{laterales}</aside>'
        "</section>"
    )


CSS = """
:root{--papel:#f5f0e6;--fondo:#e8e1cf;--tinta:#1b1b1b;--suave:#6a6256;--linea:#cfc5ae;--acento:#7a1f1f}
*{box-sizing:border-box}
body{margin:0;background:var(--fondo);color:var(--tinta);font-family:Georgia,"Times New Roman",Times,serif;line-height:1.45}
a{color:inherit;text-decoration:none}
a:hover{text-decoration:underline}
.hoja{max-width:1140px;margin:22px auto;background:var(--papel);padding:26px 38px 34px;box-shadow:0 3px 22px rgba(0,0,0,.2)}
.barra{display:flex;justify-content:space-between;gap:12px;font-size:12.5px;text-transform:uppercase;letter-spacing:.09em;color:var(--suave);border-bottom:1px solid var(--tinta);padding-bottom:7px}
.nombre{text-align:center;margin:16px 0 4px;font-family:"Playfair Display","Didot","Bodoni MT","Times New Roman",Georgia,serif;font-weight:900;font-size:clamp(42px,9vw,94px);line-height:1;letter-spacing:.01em}
.lema{text-align:center;font-style:italic;color:var(--suave);margin:0 0 14px;font-size:15px}
nav{position:sticky;top:0;z-index:5;background:var(--papel);display:flex;flex-wrap:wrap;justify-content:center;gap:6px 30px;padding:10px 0;border-top:3px double var(--tinta);border-bottom:1px solid var(--tinta);text-transform:uppercase;letter-spacing:.15em;font-size:13.5px;font-weight:bold}
nav a:hover{color:var(--acento);text-decoration:none}
.fuente{display:block;font-size:11.5px;text-transform:uppercase;letter-spacing:.09em;color:var(--acento);margin-bottom:4px;font-family:Arial,Helvetica,sans-serif}
h2,h3,h4{margin:0;line-height:1.15}
.foto{margin:0 0 10px}
.foto img{display:block;width:100%;aspect-ratio:3/2;object-fit:cover;background:#ddd5c0;filter:sepia(.12) contrast(1.03)}
.resumen{margin:8px 0 0;color:#333;font-size:15.5px}
.portada{display:grid;grid-template-columns:2fr 1fr;gap:0;padding:22px 0;border-bottom:3px double var(--tinta)}
.principal{padding-right:28px;border-right:1px solid var(--linea)}
.principal h2{font-size:clamp(28px,4vw,44px);font-weight:900;margin-bottom:6px}
.principal .resumen{font-size:18px}
.laterales{padding-left:24px}
.mini{font-size:13px;text-transform:uppercase;letter-spacing:.16em;border-bottom:1px solid var(--tinta);padding-bottom:6px;margin-bottom:6px;font-family:Arial,Helvetica,sans-serif}
.lateral{display:grid;grid-template-columns:118px 1fr;gap:14px;align-items:start;padding:13px 0;border-bottom:1px solid var(--linea)}
.lateral:not(:has(.foto)){grid-template-columns:1fr}
.lateral:last-child{border-bottom:none}
.lateral h3{font-size:18px}
.lateral .foto{margin:0}
.lateral .foto img{aspect-ratio:1/1}
section[id]{scroll-margin-top:52px}
.seccion{display:flex;align-items:center;gap:18px;margin:34px 0 18px;text-transform:uppercase;letter-spacing:.22em;font-size:20px;font-weight:900}
.seccion::before,.seccion::after{content:"";flex:1;border-top:3px double var(--tinta)}
.destacada{display:grid;grid-template-columns:1.25fr 1fr;gap:26px;align-items:start;padding-bottom:18px}
.destacada:not(:has(.foto)){grid-template-columns:1fr}
.destacada .foto{margin:0}
.destacada h3{font-size:clamp(24px,3vw,34px);font-weight:900}
.rejilla{display:grid;grid-template-columns:repeat(3,1fr)}
.nota{padding:16px 20px 18px;border-left:1px solid var(--linea);border-top:1px solid var(--linea)}
.nota:nth-child(3n+1){border-left:none;padding-left:0}
.nota:nth-child(3n){padding-right:0}
.nota h4{font-size:19px}
.nota .resumen{font-size:14.5px}
.vacio{text-align:center;color:var(--suave);font-style:italic}
footer{margin-top:34px;padding-top:12px;border-top:3px double var(--tinta);text-align:center;font-size:12.5px;color:var(--suave)}
footer p{margin:4px 0}
@media (max-width:880px){
 .hoja{margin:0;padding:18px 16px 28px}
 .barra{flex-direction:column;align-items:center;gap:2px}
 .portada{grid-template-columns:1fr}
 .principal{padding-right:0;border-right:none;padding-bottom:18px;border-bottom:1px solid var(--linea)}
 .laterales{padding-left:0;padding-top:14px}
 .destacada{grid-template-columns:1fr}
 .rejilla{grid-template-columns:1fr 1fr}
 .nota,.nota:nth-child(3n+1),.nota:nth-child(3n){padding:14px 12px;border-left:1px solid var(--linea)}
 .nota:nth-child(odd){border-left:none;padding-left:0}
 nav{gap:6px 16px;font-size:12px;letter-spacing:.1em}
}
@media (max-width:560px){.rejilla{grid-template-columns:1fr}.nota,.nota:nth-child(odd){border-left:none;padding:14px 0}}
"""

JS = """
function fallo(img){
  var f=img.getAttribute('data-f');
  if(f){img.removeAttribute('data-f');img.src=f;}
  else{var fig=img.closest('figure');if(fig){fig.remove();}}
}
"""


def construir_html(secciones, portada, fuentes, ahora):
    fecha = f"{DIAS[ahora.weekday()].capitalize()}, {ahora.day} de {MESES[ahora.month - 1]} de {ahora.year}"
    enlaces = "".join(f'<a href="#{id_}">{esc(titulo)}</a>' for id_, titulo, _ in secciones)
    cuerpo = bloque_portada(*portada)
    cuerpo += "".join(bloque_seccion(id_, titulo, items) for id_, titulo, items in secciones)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(NOMBRE_PERIODICO)} · {esc(fecha)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="hoja">
<header>
<div class="barra"><span>Edición n.º {ahora.timetuple().tm_yday}</span><span>{esc(fecha)}</span><span>Actualizado a las {ahora.strftime("%H:%M")}</span></div>
<h1 class="nombre">{esc(NOMBRE_PERIODICO)}</h1>
<p class="lema">{esc(LEMA)}</p>
<nav><a href="#portada">Portada</a>{enlaces}</nav>
</header>
<main>
{cuerpo}
</main>
<footer>
<p>Titulares, resúmenes e imágenes pertenecen a sus medios de origen; pulsa en un titular para leer la noticia completa en su fuente.</p>
<p>Fuentes: {esc(", ".join(sorted(fuentes)))}.</p>
</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""


# ======================================================================
#  PROGRAMA PRINCIPAL
# ======================================================================
def generar(descargador=descargar):
    """Devuelve (html, número de noticias)."""
    print("Descargando las noticias de hoy...")
    cache = cargar_todos(descargador)

    config = {id_: (titulo, feeds) for id_, titulo, feeds in SECCIONES}
    usados = set()
    datos = {}

    for id_ in ORDEN_REPARTO:
        datos[id_] = armar_seccion(
            config[id_][1],
            cache,
            usados,
            NOTICIAS_POR_SECCION + 1
        )

    # Portada: la destacada de cada sección; la mejor con foto es la principal.
    candidatas = [
        (id_, elegir_destacada(datos[id_]))
        for id_ in ORDEN_PORTADA
        if datos[id_]
    ]

    principal = None
    secundarias = []

    if candidatas:
        elegida = next(
            (c for c in candidatas if c[1]["imagen"]),
            candidatas[0]
        )

        principal = elegida[1]
        secundarias = [
            c[1] for c in candidatas if c is not elegida
        ][:4]

        retiradas = [principal] + secundarias

        for id_ in datos:
            datos[id_] = [
                i for i in datos[id_]
                if all(i is not r for r in retiradas)
            ]

    secciones = [
        (id_, titulo, datos[id_][:NOTICIAS_POR_SECCION])
        for id_, titulo, _ in SECCIONES
    ]

    total = (
        sum(len(items) for _, _, items in secciones)
        + (1 + len(secundarias) if principal else 0)
    )

    mostradas = (
        ([principal] if principal else [])
        + secundarias
        + [
            i
            for _, _, items in secciones
            for i in items
        ]
    )

    fuentes = {i["fuente"] for i in mostradas}

    return construir_html(
        secciones,
        (principal, secundarias),
        fuentes,
        datetime.now()
    ), total


def avisar(mensaje):
    """Muestra un aviso: en la consola si la hay; si no (modo .pyw), en una ventanita."""
    if sys.stdin is not None and sys.stdout is not None:
        print("\n" + mensaje)
        input("Pulsa Enter para salir...")
        return

    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0,
            mensaje,
            NOMBRE_PERIODICO,
            0x10
        )
    except Exception:  # noqa: BLE001
        pass


def buscar_chrome():
    """Devuelve la ruta de Google Chrome si está instalado, o None."""
    candidatas = []

    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
        base = os.environ.get(variable)

        if base:
            candidatas.append(
                os.path.join(
                    base,
                    "Google",
                    "Chrome",
                    "Application",
                    "chrome.exe"
                )
            )

    for ruta in candidatas:
        if os.path.isfile(ruta):
            return ruta

    for nombre in (
        "google-chrome",
        "google-chrome-stable",
        "chrome"
    ):
        ruta = shutil.which(nombre)

        if ruta:
            return ruta

    return None


def abrir_navegador(direccion):
    """Abre el periódico en Google Chrome; si no está, en el navegador por defecto."""
    chrome = buscar_chrome()

    if chrome:
        try:
            subprocess.Popen([chrome, direccion])
            return
        except OSError:
            pass

    webbrowser.open(direccion)


def main():
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass

    pagina, total = generar()

    if total == 0:
        avisar(
            "No se ha podido descargar ninguna noticia. "
            "Revisa tu conexión a Internet."
        )
        return

    ARCHIVO_SALIDA.write_text(pagina, encoding="utf-8")

    print(
        f"\nListo: {total} noticias. "
        "Abriendo el periódico en tu navegador..."
    )

    # En GitHub Actions no se intenta abrir un navegador.
    if os.environ.get("GITHUB_ACTIONS") != "true":
        abrir_navegador(ARCHIVO_SALIDA.as_uri())


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001
        avisar(
            f"Ha ocurrido un error: "
            f"{type(error).__name__}: {error}"
        )
