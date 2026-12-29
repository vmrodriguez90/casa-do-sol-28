#!/usr/bin/env python3
"""Arma la casa en 3D con Blender a partir de data/casa.json y planos/*.svg y la renderiza.

    pip install bpy shapely          # Blender como módulo de Python (Python 3.13)
    python3 tools/render_blender.py frente --salida renders
    python3 tools/render_blender.py patio --ancho 640 --muestras 16   # prueba rápida

    python3 tools/render_blender.py web                   # actualiza data/modelo3d.json, que usa 3d.html

Vistas de la casa:     frente, patio, aerea, comedor, corte-pb, corte-pa
Vistas de proyectos:   pasillo, pasillo-arriba, pasillo-red, pasillo-tv, altillo, cocina, cocina-vitrina, cocina-planta, dormitorio, dormitorio-planta
Las de proyectos toman las posiciones de los 'overlay' de data/proyectos.json.  Con --blend guarda también el .blend.
Lo que NO está en los datos (alturas de aberturas, altura de PA, colores) son los supuestos de abajo.
"""
import argparse, json, math, random, re, sys
from pathlib import Path
import bpy
from mathutils import Vector
from mathutils.geometry import tessellate_polygon
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

RAIZ = Path(__file__).resolve().parent.parent
CASA = json.loads((RAIZ / "data/casa.json").read_text())
PROYECTOS = {p["id"]: p for p in json.loads((RAIZ / "data/proyectos.json").read_text())["proyectos"]}
PROYECTO = None     # id del proyecto que se dibuja como si ya estuviera hecho
SIN_VITRINA = False

# ---------- supuestos (m) ----------
PISO_PB, PISO_ENT, PISO_PA = 0.10, 2.45, 2.85   # cotas de casa.json
LOSA = 0.20                 # espesor de losa de PA
CUMBRERA_PB = 5.00          # sale de "altura libre arriba ~2,45 en el centro" del proyecto pasillo-pa
TECHO_PA_BAJO = 2.55        # altura sobre el piso de PA en la medianera (sin medir)
QUINCHO_ALTO = 3.30         # techo del quincho contra la medianera (sin medir)
DINTEL, ANTEPECHO, ANTEPECHO_COCINA = 2.05, 0.90, 1.05   # sobre el piso (sin medir)
CARGA = 0.20                # muro medianero por encima del techo


def techo_pb(x, y): return CUMBRERA_PB - 0.30 * abs(y - 1151) / 100
def techo_pa(x, y): return PISO_PA + TECHO_PA_BAJO + 0.15 * (242 - abs(x - 858)) / 100
def techo_q(x, y): return QUINCHO_ALTO - 0.15 * (x - 15) / 100


# ---------- materiales ----------
def material(nombre, color, rug=0.6, metal=0.0, ruido=0.0, escala=6, bump=0.0, placas=None, vidrio=False, trans=0.0):
    m = bpy.data.materials.new(nombre)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    col = (*color, 1)
    b.inputs["Base Color"].default_value = col
    b.inputs["Roughness"].default_value = rug
    b.inputs["Metallic"].default_value = metal
    if vidrio:   # refleja según el ángulo y deja pasar la luz sin cáusticas
        out = n["Material Output"]
        t, g, mx, f = (n.new("ShaderNode" + k) for k in ("BsdfTransparent", "BsdfGlossy", "MixShader", "LayerWeight"))
        t.inputs[0].default_value = col
        g.inputs["Roughness"].default_value = 0.02
        f.inputs["Blend"].default_value = 0.5       # 'Facing' no confunde la cara de atrás del vidrio con un espejo
        pot = n.new("ShaderNodeMath"); pot.operation = "POWER"; pot.inputs[1].default_value = 4
        l.new(f.outputs["Facing"], pot.inputs[0]); l.new(pot.outputs[0], mx.inputs[0]); l.new(t.outputs[0], mx.inputs[1]); l.new(g.outputs[0], mx.inputs[2])
        l.new(mx.outputs[0], out.inputs["Surface"])
        return m
    if trans:
        b.inputs["Subsurface Weight"].default_value = trans
    if not (ruido or bump or placas):
        return m
    tc = n.new("ShaderNodeTexCoord")
    ult = None
    if placas:
        w, h, desf = placas
        br = n.new("ShaderNodeTexBrick")
        br.offset = desf
        for k, v in (("Scale", 1), ("Brick Width", w), ("Row Height", h), ("Mortar Size", 0.004), ("Mortar Smooth", 0.1)):
            br.inputs[k].default_value = v
        br.inputs["Color1"].default_value = col
        br.inputs["Color2"].default_value = (*[c * 0.86 for c in color], 1)
        br.inputs["Mortar"].default_value = (*[c * 0.5 for c in color], 1)
        l.new(tc.outputs["Object"], br.inputs["Vector"])
        ult = br.outputs["Color"]
    if ruido or bump:
        nz = n.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = escala
        nz.inputs["Detail"].default_value = 6
        l.new(tc.outputs["Object"], nz.inputs["Vector"])
        if ruido:
            hs = n.new("ShaderNodeHueSaturation")
            hs.inputs["Color"].default_value = col
            if ult: l.new(ult, hs.inputs["Color"])
            mr = n.new("ShaderNodeMapRange")
            mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.3, 0.7
            mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1 - ruido, 1 + ruido
            l.new(nz.outputs[0], mr.inputs["Value"]); l.new(mr.outputs[0], hs.inputs["Value"])
            ult = hs.outputs[0]
        if bump:
            bp = n.new("ShaderNodeBump")
            bp.inputs["Strength"].default_value = bump
            bp.inputs["Distance"].default_value = 0.01
            l.new(nz.outputs[0], bp.inputs["Height"]); l.new(bp.outputs[0], b.inputs["Normal"])
    if ult: l.new(ult, b.inputs["Base Color"])
    return m


def crear_materiales():
    global M
    M = dict(
        muro=material("Revoque", (.80, .77, .71), .9, ruido=.04, escala=3, bump=.15),
        corte=material("Corte", (.07, .07, .08), .9),
        chapa=material("Chapa prepintada", (.13, .14, .15), .38, .3),
        madera=material("Madera", (.36, .19, .09), .5, ruido=.15, escala=9),
        machimbre=material("Machimbre", (.50, .30, .15), .55, placas=(2.4, .10, .5)),
        parquet=material("Piso de madera", (.42, .26, .14), .4, placas=(1.2, .14, .5)),
        ceramica=material("Piso cerámico", (.62, .58, .52), .3, placas=(.60, .60, 0)),
        bano=material("Piso baño", (.40, .43, .45), .25, placas=(.30, .30, 0)),
        cemento=material("Cemento", (.42, .41, .39), .85, ruido=.1, escala=2, bump=.2),
        vereda=material("Vereda 46x46", (.46, .42, .37), .8, placas=(.46, .46, 0), ruido=.08, escala=2),
        vecino=material("Vecino (esquemático)", (.45, .45, .45), .95),
        asfalto=material("Asfalto", (.075, .075, .08), .9, ruido=.15, escala=30, bump=.4),
        tierra=material("Césped base", (.09, .12, .035), 1, ruido=.35, escala=1.5),
        pasto=material("Pasto", (.17, .24, .06), .7, ruido=.3, escala=2),
        hoja=material("Hojas de tilo", (.10, .22, .035), .6, ruido=.35, escala=3),
        tronco=material("Tronco", (.13, .09, .06), .95, bump=.8, escala=25),
        alu=material("Aluminio", (.045, .045, .05), .4, .5),
        hierro=material("Reja", (.03, .03, .033), .45, .5),
        vidrio=material("Vidrio", (.86, .92, .91), vidrio=True),
        mueble=material("Melamina", (.70, .68, .64), .45),
        granito=material("Granito", (.10, .10, .11), .15, ruido=.5, escala=120),
        acero=material("Acero", (.55, .55, .56), .25, 1),
        loza=material("Loza", (.85, .85, .84), .1),
        ladrillo=material("Ladrillo", (.42, .17, .10), .85, ruido=.2, escala=12),
        piso_comedor=material("Piso comedor", (.47, .34, .23), .4, placas=(.45, .45, 0), ruido=.08, escala=3),
        piedra=material("Revestimiento de piedra", (.085, .08, .078), .85, ruido=.35, escala=9),
        piedra2=material("Piedra clara", (.13, .12, .115), .85, ruido=.35, escala=9),
        piedra3=material("Piedra rojiza", (.12, .085, .07), .85, ruido=.35, escala=9),
        esmerilado=material("Vidrio esmerilado", (.62, .68, .62), .5),
        frente=material("Frente blanco", (.78, .78, .76), .3),
        roble=material("Roble", (.50, .33, .19), .42, placas=(1.2, .19, .5), ruido=.08, escala=5),
        cuerda=material("Red", (.78, .74, .66), .9),
        rollo=material("Lona roja", (.42, .05, .025), .85, ruido=.06, escala=40, bump=.2),
        azul=material("Tela azul", (.05, .09, .25), .9, ruido=.06, escala=40, bump=.2),
        tela=material("Tapizado", (.20, .25, .24), .95, ruido=.08, escala=60, bump=.3),
        ropa=material("Ropa de cama", (.78, .75, .70), .95, bump=.4, escala=8),
        manta=material("Manta", (.45, .20, .10), .95, bump=.4, escala=30),
        negro=material("Vidrio negro", (.01, .01, .012), .08),
    )


# ---------- geometría: entra en cm del plano, sale en m de Blender (x → este, −y → norte) ----------
CORTE = None    # altura de corte activa
WEB = None      # con la vista 'web': {(nivel, material): [vértices, triángulos]} en lugar de mallas de Blender
NIVEL = "exterior"


def P(x, y, z): return (x / 100, -y / 100, z)


def malla(nombre, verts, caras, mat, idx=None, suave=False):
    if WEB is not None:
        m = mat[0] if isinstance(mat, list) else mat
        V, T = WEB.setdefault((NIVEL, m.name), ([], []))
        k = len(V) // 3
        V += [round(c * 1000) for v in verts for c in v]            # milímetros
        T += [k + i for c in caras for j in range(1, len(c) - 1) for i in (c[0], c[j], c[j + 1])]
        return
    me = bpy.data.meshes.new(nombre)
    me.from_pydata(verts, [], caras)
    for m in (mat if isinstance(mat, list) else [mat]): me.materials.append(m)
    if idx: me.polygons.foreach_set("material_index", idx)
    if suave: me.polygons.foreach_set("use_smooth", [True] * len(caras))
    me.update()
    o = bpy.data.objects.new(nombre, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def prisma(nombre, pol, z0, z1, mat, quiebres=()):
    """Extruye un polígono; z0/z1 pueden ser funciones (techos inclinados). quiebres: ('x'|'y', valor)."""
    if pol.is_empty: return
    piezas = [pol]
    for eje, v in quiebres:
        G = 1e5
        a, b = (box(-G, -G, v, G), box(v, -G, G, G)) if eje == "x" else (box(-G, -G, G, v), box(-G, v, G, G))
        piezas = [p.intersection(q) for p in piezas for q in (a, b)]
    f0 = z0 if callable(z0) else (lambda x, y: z0)
    f1 = z1 if callable(z1) else (lambda x, y: z1)
    V, F, I = [], [], []
    for pz in piezas:
        for g in getattr(pz, "geoms", [pz]):
            if g.geom_type != "Polygon" or g.area < 0.5: continue
            anillos = [list(r.coords)[:-1] for r in (g.exterior, *g.interiors)]
            pts = [p for r in anillos for p in r]
            zs = [(f0(*p), f1(*p)) for p in pts]
            cortada = False
            if CORTE is not None:
                if min(a for a, _ in zs) >= CORTE: continue
                cortada = mat is M["muro"] and max(b for _, b in zs) > CORTE   # solo los muros van en negro
                zs = [(a, min(b, CORTE)) for a, b in zs]
            k, n = len(V), len(pts)
            V += [P(*p, a) for p, (a, _) in zip(pts, zs)] + [P(*p, b) for p, (_, b) in zip(pts, zs)]
            for t in tessellate_polygon([[Vector((x, -y, 0)) for x, y in r] for r in anillos]):
                (ax, ay), (bx, by), (cx, cy) = (pts[i] for i in t)
                if (bx - ax) * -(cy - ay) + (by - ay) * (cx - ax) < 0: t = t[::-1]
                F += [[k + n + i for i in t], [k + i for i in t[::-1]]]; I += [1 if cortada else 0, 0]
            j = 0
            for r in anillos:
                m = len(r)
                ar = sum(r[i][0] * -r[(i + 1) % m][1] + r[(i + 1) % m][0] * r[i][1] for i in range(m))
                for i in range(m):
                    a, b = k + j + i, k + j + (i + 1) % m
                    F.append([a, b, b + n, a + n] if (ar > 0) == (r is anillos[0]) else [b, a, a + n, b + n]); I.append(0)
                j += m
    if V: return malla(nombre, V, F, [mat, M["corte"]], I)


def caja(nombre, x0, y0, x1, y1, z0, z1, mat):
    return prisma(nombre, box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), z0, z1, mat)


def barra(nombre, a, b, ancho, z0, z1, mat):
    """Caja a lo largo del segmento a→b (cm), con espesor 'ancho'."""
    from shapely.geometry import LineString
    return prisma(nombre, LineString([a, b]).buffer(ancho / 2, cap_style="flat"), z0, z1, mat)


def cilindro(nombre, x, y, r, z0, z1, mat, r2=None, n=20):
    c = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
    r2 = r if r2 is None else r2
    V = [P(x + r * a, y - r * b, z0) for a, b in c] + [P(x + r2 * a, y - r2 * b, z1) for a, b in c]
    return malla(nombre, V, [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)] + [list(range(n, 2 * n))], mat)


def chapa(nombre, u0, u1, vs, z, eje, huecos=()):
    """Chapa trapezoidal: nervios cada 25 cm a lo largo de la pendiente (v)."""
    perfil, u = [], u0
    while u < u1:
        for d, h in ((0, 0), (15, 0), (17.5, .035), (22.5, .035)):
            if u + d < u1: perfil.append((u + d, h))
        u += 25
    perfil.append((u1, 0))
    for a, b, c, d in huecos:                              # cortes en los bordes de las ventanas de techo (solo eje 'y')
        for w in (a, c):
            i = next(i for i, q in enumerate(perfil) if q[0] > w)
            (ua, ha), (ub, hb) = perfil[i - 1], perfil[i]
            perfil.insert(i, (w, ha + (hb - ha) * (w - ua) / (ub - ua)))
        vs = sorted({*vs, b, d})
    dentro = lambda u, v: any(a < u < c and b < v < d for a, b, c, d in huecos)
    V, F, m = [], [], len(perfil)
    for v in vs:
        for u, h in perfil:
            x, y = (u, v) if eje == "y" else (v, u)
            V.append(P(x, y, z(x, y) + h))
    for s in range(len(vs) - 1):
        for i in range(m - 1):
            if dentro((perfil[i][0] + perfil[i + 1][0]) / 2, (vs[s] + vs[s + 1]) / 2): continue
            q = [s * m + i, (s + 1) * m + i, (s + 1) * m + i + 1, s * m + i + 1]
            F.append(q if eje == "y" else q[::-1])
    return malla(nombre, V, F, M["chapa"])


# ---------- muros ----------
def muros_svg(nivel, archivo):
    txt = (RAIZ / "planos" / archivo).read_text()
    bloque = re.search(r'<g id="muros".*?</g>', txt, re.S).group(0)
    ps = []
    for d in re.findall(r' d="([^"]*)"', bloque):
        pts = [tuple(map(float, p)) for p in re.findall(r"(-?[\d.]+),(-?[\d.]+)", d)]
        ps.append(Polygon(pts).buffer(0))
    u = unary_union(ps).buffer(.3, join_style="mitre").buffer(-.3, join_style="mitre")
    for c in CASA["correcciones"]:     # en orden: algunas quitan y otras agregan
        if c["nivel"] != nivel: continue
        x, y, w, h = c["rect"]
        if c["tipo"] == "quitar-muro": u = u.difference(box(x, y, x + w, y + h))
        if c["tipo"] == "agregar-muro": u = u.union(box(x, y, x + w, y + h))
    return u.buffer(-1, join_style="mitre").buffer(1, join_style="mitre")   # sin láminas de milímetros


QPB, QPA = [("y", 1151)], [("x", 858)]


def sofito(x, y):
    """Altura de la cara de abajo de la escalera de H°A°."""
    e = CASA["escaleras"][1]
    p, r = (e["y_inicio"] - e["y_fin"]) / e["pedadas"], (PISO_PA - PISO_PB) / 15
    return max(PISO_PB, min(1.90, PISO_PB + (e["y_inicio"] - y) / p * r - .25))


QESC = [("y", next(y for y in range(1000, 1460) if sofito(0, y) < 1.90 - 1e-6) - 1)]    # donde deja de subir


def revestimiento_piedra(x, y0, y1, z0, z1):
    """Piedra partida del comedor: hiladas de piezas irregulares (en la web, un plano con textura)."""
    if WEB:
        caja("piedra", x, y0, x + 2, y1, z0, z1, M["piedra"]); return
    az, z = random.Random(28), z0
    while z < z1 - .01:
        alto, y = min(az.uniform(.06, .12), z1 - z), y0
        while y < y1:
            largo = az.uniform(12, 38)
            fin = y1 if y1 - y - largo < 10 else y + largo
            caja("piedra", x, y, x + az.uniform(1.2, 4), fin - .3, z, z + alto - .003, M[az.choice(("piedra", "piedra", "piedra2", "piedra3"))])
            y = fin
        z += alto


def muros_pb():
    u = muros_svg("pb", "planta-baja.svg")
    for h in CASA.get("huecos_escalera", ()):       # la pared sigue solo por arriba de la escalera
        x, y, w, a = h["muro"]
        tramo = box(x, y, x + w, y + a)
        u = u.difference(tramo)
        if PROYECTO == "pasillo-pa":                # debajo del vano nuevo el muro llega hasta el pasillo
            prisma("muro bajo vano", tramo.intersection(VANO), sofito, PISO_PASILLO - .02, M["muro"], QESC)
            tramo = tramo.difference(VANO)
        prisma("muro sobre hueco", tramo, sofito, PISO_PA - LOSA, M["muro"], QESC)
        caja("cierre hueco", x + w, y + a, h["fondo"], y + a + 8, 0, sofito(x, y + a), M["muro"])
    R = lambda *a: u.intersection(box(*a))
    prisma("muro quincho", R(15, 15, 330, 685), 0, lambda x, y: techo_q(x, y) - .05, M["muro"])
    prisma("medianera quincho", u.intersection(unary_union([box(-15, -15, 15, 685), box(-15, -15, 330, 15)])), 0,
           lambda x, y: techo_q(15, y) + CARGA, M["muro"])
    prisma("muro garage", R(-15, 685, 290, 1480), 0, PISO_ENT, M["muro"])
    prisma("medianera frente", R(-15, 1480, 15, 1620), 0, lambda x, y: techo_pb(x, y) + CARGA, M["muro"])
    tabique = unary_union([box(359, 1054, 376, 1391), box(290.5, 1054, 376, 1070.5)])
    if PROYECTO != "pasillo-pa":
        prisma("tabique escalera", u.intersection(tabique), 0, 2.70, M["muro"])
        caja("dintel escalera", 360, 1390, 375, 1460, 2.15, 2.70, M["muro"])
        revestimiento_piedra(375, 1055, 1390, PISO_PB, 2.70)
    resto = u.intersection(box(290, 685, 650, 1480)).difference(tabique)
    prisma("muro comedor", resto, 0, lambda x, y: techo_pb(x, y) - .05, M["muro"], QPB)
    prisma("muro pb", R(650, 685, 1115, 1620), 0, PISO_PA - LOSA, M["muro"])


def muros_ent():
    u = muros_svg("ent", "entrepiso.svg")
    if PROYECTO == "pasillo-pa":        # se cierra la salida a la escalera de madera y se abre la del pasillo
        _, y0, _, y1 = ov("Pasillo +2,48 ·").bounds
        u = u.union(box(275, 1070, 290, 1140)).difference(box(274, y0, 291, y1))
        _, a, _, b = ov("Hueco con barra").bounds       # sin marco ni vidrio, con mesada; arriba sigue la pendiente del techo
        z0, z1, h = PISO_ENT + .95, lambda x, y: techo_pb(x, y) - .25, M["hierro"]
        u = u.difference(box(274, a, 291, b))
        caja("antepecho", 275, a, 290, b, PISO_ENT - .1, z0 - .04, M["muro"])
        caja("barra entrepiso", 246, a + .2, 306, b - .2, z0 - .04, z0, M["roble"])
        prisma("dintel hueco", box(275, a, 290, b), z1, lambda x, y: techo_pb(x, y) - .05, M["muro"])
        for y in (a + 45, a + 115):                     # banquetas: ambientación
            cilindro("banqueta", 222, y, 16, PISO_ENT + .62, PISO_ENT + .66, M["roble"])
            cilindro("banqueta", 222, y, 2, PISO_ENT, PISO_ENT + .62, h); cilindro("banqueta", 222, y, 15, PISO_ENT, PISO_ENT + .015, h)
    prisma("medianera entrepiso", u.intersection(box(-15, 685, 15, 1480)), PISO_ENT, lambda x, y: techo_pb(x, y) + CARGA, M["muro"], QPB)
    prisma("muro entrepiso", u.intersection(box(15, 685, 290, 1480)), PISO_ENT, lambda x, y: techo_pb(x, y) - .05, M["muro"], QPB)


def muros_pa():
    u = muros_svg("pa", "planta-alta.svg")
    if PROYECTO == "pasillo-pa":
        prisma("dintel vano", u.intersection(VANO), PISO_PASILLO + DINTEL, lambda x, y: techo_pa(x, y) - .05, M["muro"])
        u = u.difference(VANO)
    prisma("muro pa", u.intersection(box(650, 685, 1085, 1620)), PISO_PA - .04, lambda x, y: techo_pa(x, y) - .05, M["muro"], QPA)
    prisma("medianera pa", u.intersection(box(1085, 685, 1115, 1620)), PISO_PA - .04, lambda x, y: techo_pa(1085, y) + CARGA, M["muro"])


# ---------- aberturas ----------
def ventana(a, piso):
    (x0, y0), (x1, y1) = a["p1"], a["p2"]
    vertical = x0 == x1         # sobre un muro que corre de fondo a frente: se intercambian los ejes
    if vertical: x0, y0, x1, y1 = y0, x0, y1, x1

    def caja(nombre, u0, v0, u1, v1, *resto):
        return globals()["caja"](nombre, *((v0, u0, v1, u1) if vertical else (u0, v0, u1, v1)), *resto)

    e = a["espesor"] / 2
    if a["espesor"] == 15 and not vertical: y0 += .5     # el eje está redondeado: el muro va de 685 a 700 (o de 805 a 820)
    pv = a["id"].startswith("pv")
    z0 = piso if pv else piso + (ANTEPECHO_COCINA if a["id"] == "v-cocina" else ANTEPECHO)
    z1 = piso + DINTEL
    if not pv:
        caja("antepecho", x0, y0 - e, x1, y0 + e, piso - (.04 if a["nivel"] == "pa" else .1), z0, M["muro"])
        fuera = -1 if y0 < 1000 else 1
        caja("alféizar", x0 - 3, y0, x1 + 3, y0 + fuera * (e + 4), z0 - .03, z0 + .01, M["cemento"])
    dintel(box(y0 - e, x0, y0 + e, x1) if vertical else box(x0, y0 - e, x1, y0 + e), z1, a["nivel"])
    m, al = 5, M["alu"]
    caja("marco", x0, y0 - 5, x1, y0 + 5, z0, z0 + .05, al)
    caja("marco", x0, y0 - 5, x1, y0 + 5, z1 - .05, z1, al)
    xm = (x0 + x1) / 2
    for h, (p, q, d) in enumerate(((x0, xm + 3, -2), (xm - 3, x1, 2))):
        for x in (p, q - m): caja("hoja", x, y0 + d - 2, x + m, y0 + d + 2, z0 + .05, z1 - .05, al)
        for z in (z0 + .05, z1 - .11): caja("hoja", p, y0 + d - 2, q, y0 + d + 2, z, z + .06, al)
        caja("vidrio", p + m, y0 + d - .3, q - m, y0 + d + .3, z0 + .1, z1 - .1, M["vidrio"])


def dintel(pol, z, nivel):
    x, y = pol.centroid.x, pol.centroid.y
    if nivel == "pa": prisma("dintel", pol, z, lambda x, y: techo_pa(x, y) - .05, M["muro"], QPA)
    elif y < 685: prisma("dintel", pol, z, lambda x, y: techo_q(x, y) - .05, M["muro"])
    elif x > 645: prisma("dintel", pol, z, PISO_PA - LOSA, M["muro"])
    elif x < 290: prisma("dintel", pol, z, PISO_ENT, M["muro"])
    else: prisma("dintel", pol, z, lambda x, y: techo_pb(x, y) - .05, M["muro"], QPB)


def aberturas(nivel):
    piso = PISO_PA if nivel == "pa" else PISO_PB
    ext = {"pb": muros_svg("pb", "planta-baja.svg"), "pa": muros_svg("pa", "planta-alta.svg")}[nivel]
    for a in CASA["aberturas"]:
        if a["nivel"] != nivel: continue
        if a["tipo"] == "ventana": ventana(a, piso); continue
        (x0, y0), (x1, y1) = a["linea"]
        z1 = piso + DINTEL
        esp = {"porton": 20, "puerta-plegadiza": 15, "puerta-vaiven": 20}.get(a["tipo"], 15 if a["id"] == "puerta-entrada" else 10)
        from shapely.geometry import LineString
        L = math.hypot(x1 - x0, y1 - y0)
        ex, ey = (x1 - x0) / L * 5, (y1 - y0) / L * 5
        vano = LineString([(x0 - ex, y0 - ey), (x1 + ex, y1 + ey)]).buffer(esp / 2, cap_style="flat").difference(ext.buffer(.2))
        dintel(vano, z1, nivel)
        if a["tipo"] == "porton":
            for i in range(14):
                z = piso - .05 + i * (DINTEL + .05) / 14
                caja("portón", x0, y0 - 3, x1, y0 + 3 - (i % 2) * .8, z, z + (DINTEL + .05) / 14 - .008, M["madera"])
        elif a["tipo"] == "puerta-plegadiza":
            for i in range(a["modulos"]):
                p = x0 + i * (x1 - x0) / 4
                w = (x1 - x0) / 4
                for x in (p, p + w - 7): caja("módulo", x, y0 - 2, x + 6, y0 + 2, piso, z1, M["alu"])
                for z in (piso, z1 - .08): caja("módulo", p, y0 - 2, p + w - 1, y0 + 2, z, z + .08, M["alu"])
                caja("vidrio", p + 6, y0 - .3, p + w - 7, y0 + .3, piso + .08, z1 - .08, M["vidrio"])
        else:
            global NIVEL
            antes, NIVEL = NIVEL, "puertas"      # capa aparte: la web las abre al recorrer la casa por dentro
            if a["tipo"] == "puerta-vaiven":         # marco de madera con vidrio esmerilado
                y0, y1 = sorted((y0, y1))
                for b in (y0, y1 - 10): caja("puerta", x0 - 2.2, b, x0 + 2.2, b + 10, piso + .01, z1, M["madera"])
                for z in (piso + .01, z1 - .11): caja("puerta", x0 - 2.2, y0 + 10, x0 + 2.2, y1 - 10, z, z + .11, M["madera"])
                caja("vidrio puerta", x0 - .5, y0 + 10, x0 + .5, y1 - 10, piso + .12, z1 - .11, M["esmerilado"])
            else: barra("puerta", (x0, y0), (x1, y1), 4.5, piso + .01, z1, M["madera"])
            NIVEL = antes


# ---------- losas, escaleras, techos ----------
def pisos(nivel):
    puesto = Polygon()      # los pisos vecinos no se enciman
    for a in CASA["ambientes"]:
        if a["nivel"] != nivel or not a.get("cota_piso"): continue
        z = float(a["cota_piso"])
        m = "bano" if "bano" in a["id"] else "parquet" if nivel != "pb" or a["id"] == "estar" else \
            "cemento" if a["id"] in ("garage", "quincho") else \
            "piso_comedor" if a["id"] in ("comedor", "circulacion-pb") else "ceramica"
        pol = Polygon(a["poligono"]).buffer(5, join_style="mitre")
        if nivel == "pa": pol = pol.difference(HUECO).difference(box(650, 1000, 765, 1330))
        pol, puesto = pol.difference(puesto), puesto.union(pol)
        prisma("piso " + a["nombre"], pol, z - .04, z, M[m])


HUECO = unary_union([box(665, 1010, 765, 1320), box(765, 1010, 790, 1100)])


def losa_pa():
    losa = box(650, 685, 1115, 1620).difference(HUECO)
    if PROYECTO == "pasillo-pa": losa = losa.difference(VANO)
    prisma("losa", losa, PISO_PA - LOSA, PISO_PA - .04, M["muro"])
    for x0, y0, x1, y1 in ((765, 1100, 769, 1320),):       # baranda del hueco
        caja("baranda", x0, y0, x1, y1, PISO_PA + .92, PISO_PA + .96, M["madera"])
        for y in range(y0, y1 + 1, 11): caja("baranda", x0 + 1, y, x0 + 2.5, y + 1.5, PISO_PA, PISO_PA + .92, M["hierro"])


def escaleras():
    e1, e2 = CASA["escaleras"]
    if PROYECTO != "pasillo-pa": escalera_madera(e1)
    escalera_hormigon(e2)


def escalera_madera(e1):            # 12 pedadas + descanso
    n, r = e1["pedadas"], (PISO_ENT - PISO_PB) / (e1["pedadas"] + 1)
    p = (e1["y_inicio"] - e1["y_fin"]) / n
    for i in range(n):
        y, z = e1["y_inicio"] - i * p, PISO_PB + (i + 1) * r
        caja("escalón", e1["x0"], y, e1["x1"], y - p - 2, z - .04, z, M["madera"])
    for x in (e1["x0"] + 1, e1["x1"] - 6):                 # zancas
        prisma("zanca", box(x, e1["y_fin"], x + 5, e1["y_inicio"]),
               lambda x, y: max(PISO_PB, PISO_PB + (e1["y_inicio"] - y) / p * r - .18),
               lambda x, y: PISO_PB + (e1["y_inicio"] - y) / p * r + .02, M["madera"])
    x, y, w, h = e1["descanso"]
    caja("descanso", x, y, x + w, y + h, PISO_ENT - .1, PISO_ENT, M["madera"])


def escalera_hormigon(e2):          # 10 pedadas, 3 compensadas que giran al este y una última hasta el piso de PA
    n, k = e2["pedadas"], e2["compensados"]
    r = (PISO_PA - PISO_PB) / (n + k + 2)
    p = (e2["y_inicio"] - e2["y_fin"]) / n
    for i in range(n):
        y, z = e2["y_inicio"] - i * p, PISO_PB + (i + 1) * r
        caja("escalón", e2["x0"], y, e2["x1"], y - p, max(PISO_PB, z - .24), z, M["cemento"])
    prisma("sofito", box(e2["x0"], e2["y_tope"], e2["x1"], 1318), sofito, lambda x, y: sofito(x, y) + .05, M["muro"], QESC)
    X0, X1, Y0, Y1 = e2["x0"], e2["x1"], e2["y_tope"], e2["y_fin"]
    c = (X1, Y1)
    for i, pol in enumerate(([c, (X0, Y1), (X0, Y1 - 52)], [c, (X0, Y1 - 52), (X0, Y0), (X1 - 52, Y0)], [c, (X1 - 52, Y0), (X1, Y0)])):
        z = PISO_PB + (n + 1 + i) * r
        prisma("escalón compensado", Polygon(pol), 1.92, z, M["cemento"])
    caja("escalón", 765, Y0, 790, Y1, PISO_PA - r - .2, PISO_PA - r, M["cemento"])


def faldon(nombre, pol, z, quiebres):
    prisma(nombre, pol, lambda x, y: z(x, y) - .05, lambda x, y: z(x, y) - .004, M["machimbre"], quiebres)


def ventanas_techo():
    """Claraboyas que existen y, con el proyecto del pasillo, la nueva sobre la red: (x0, y0, x1, y1)."""
    res = [(x, y, x + w, y + h) for x, y, w, h in (c["rect"] for c in CASA["claraboyas"])]
    return res + ([ov("Ventana de techo").bounds] if PROYECTO == "pasillo-pa" else [])


def techos_bajos():
    if PROYECTO != "pasillo-pa":    # el comedor hoy tiene cielorraso plano; la altura es estimada
        caja("cielorraso", 290, 820, 650, 1055, 2.65, 2.67, M["muro"])
        caja("cielorraso", 375, 1055, 655, 1460, 2.65, 2.67, M["muro"])
    luces = ventanas_techo()
    chapa("techo pb", 15, 650, (649, 1151, 1654), techo_pb, "y", luces)
    faldon("machimbre pb", box(15, 649, 650, 1654).difference(unary_union([box(*l) for l in luces])), techo_pb, QPB)
    for l in luces:                                        # marco y vidrio
        e, v = box(*l), box(*l).buffer(-5, join_style="mitre")
        prisma("marco ventana de techo", e.difference(v), lambda x, y: techo_pb(x, y) - .055, lambda x, y: techo_pb(x, y) + .11, M["hierro"])
        prisma("vidrio ventana de techo", v, lambda x, y: techo_pb(x, y) + .075, lambda x, y: techo_pb(x, y) + .087, M["vidrio"])
    caja("cumbrera pb", 15, 1138, 650, 1164, CUMBRERA_PB - .01, CUMBRERA_PB + .05, M["chapa"])
    z = techo_pb(0, 1654)
    caja("canaleta", 15, 1654, 650, 1664, z - .10, z + .01, M["chapa"])
    caja("canaleta", 330, 639, 650, 649, z - .10, z + .01, M["chapa"])
    caja("viga frente", 15, 1600, 650, 1614, techo_pb(0, 1607) - .30, techo_pb(0, 1614) - .05, M["madera"])
    caja("viga galería", 330, 692, 650, 704, techo_pb(0, 698) - .28, techo_pb(0, 692) - .05, M["madera"])
    for x in range(60, 650, 75):                           # tirantes a la vista en los aleros
        for y0, y1 in ((1480, 1652), (651, 805)):
            if y0 < 1000 and x < 335: continue
            prisma("tirante", box(x, y0, x + 6, y1), lambda x, y: techo_pb(x, y) - .17, lambda x, y: techo_pb(x, y) - .05, M["madera"])
    chapa("techo quincho", 15, 684, (15, 400), techo_q, "x")
    faldon("machimbre quincho", box(15, 15, 400, 684), techo_q, ())
    z = techo_q(400, 0)
    caja("canaleta", 400, 15, 410, 684, z - .10, z + .01, M["chapa"])
    x, y, w, h = CASA["chimeneas"][0]["rect"]
    caja("chimenea", x, y, x + w, y + h, 0.9, 4.3, M["ladrillo"])
    caja("sombrero", x - 6, y - 6, x + w + 6, y + h + 6, 4.42, 4.48, M["cemento"])
    for a, b in ((x, y), (x + w - 6, y), (x, y + h - 6), (x + w - 6, y + h - 6)): caja("chimenea", a, b, a + 6, b + 6, 4.3, 4.42, M["ladrillo"])


def techo_alto():
    chapa("techo pa", 649, 1654, (616, 858, 1085), techo_pa, "x")
    faldon("machimbre pa", box(616, 649, 1085, 1654), techo_pa, QPA)
    caja("cumbrera pa", 845, 649, 871, 1654, techo_pa(858, 0) - .01, techo_pa(858, 0) + .05, M["chapa"])
    z = techo_pa(616, 0)
    caja("canaleta", 606, 649, 616, 1654, z - .10, z + .01, M["chapa"])
    for y0, y1 in ((649, 652), (1651, 1654)):              # cenefas
        prisma("cenefa", box(616, y0, 1085, y1), lambda x, y: techo_pa(x, y) - .16, lambda x, y: techo_pa(x, y) + .03, M["chapa"], QPA)
    for y in (1114, 1137, 1160):                           # CH TT y CV sobre la medianera
        cilindro("caño", 1095, y, 5.5, techo_pa(1085, 0), techo_pa(1085, 0) + 1.0, M["acero"])


# ---------- equipamiento del plano ----------
def sanitario(m, piso):
    x, y = m["pos"]
    def g(dx, dy):  # pos = centro de la taza; el fondo del artefacto mira a la pared (rot 0: pared hacia +y)
        t = math.radians(m["rot"])
        return x + dx * math.cos(t) - dy * math.sin(t), y + dx * math.sin(t) + dy * math.cos(t)
    n = 24
    taza = [g(17 * math.cos(2 * math.pi * i / n), 23 * math.sin(2 * math.pi * i / n) - 6) for i in range(n)]
    prisma(m["nombre"], Polygon(taza), piso, piso + .40, M["loza"])
    hueco = [g(11 * math.cos(2 * math.pi * i / n), 16 * math.sin(2 * math.pi * i / n) - 7) for i in range(n)]
    prisma("asiento", Polygon(hueco), piso + .40, piso + .403, M["cemento"])
    if m["tipo"] == "inodoro": prisma("mochila", Polygon([g(-19, 12), g(19, 12), g(19, 27), g(-19, 27)]), piso, piso + .78, M["loza"])


def equipamiento(nivel):
    piso = PISO_PA if nivel == "pa" else PISO_PB
    for m in CASA["equipamiento"]:
        if m["nivel"] != nivel or (PROYECTO == "cocina-muebles" and m["id"] in SALE_COCINA): continue
        t, nom = m["tipo"], m["nombre"]
        if "rect" in m:
            x, y, w, h = m["rect"]; r = (x, y, x + w, y + h)
        c = lambda z0, z1, mat, d=0: caja(nom, r[0] + d, r[1] + d, r[2] - d, r[3] - d, piso + z0, piso + z1, M[mat])
        if t in ("inodoro", "bidet"): sanitario(m, piso)
        elif t == "parrilla":
            caja(nom, r[0], r[1], r[2], r[3], piso, piso + .80, M["ladrillo"])
            caja(nom, r[0] + 8, r[1] + 8, r[2] - 8, r[3] - 2, piso + .80, piso + .82, M["negro"])
            for i in range(24): caja("hierros", r[0] + 10 + i * 5.6, r[1] + 8, r[0] + 11.2 + i * 5.6, r[3] - 4, piso + .92, piso + .935, M["acero"])
            for a, b in ((r[0], r[0] + 8), (r[2] - 8, r[2])): caja(nom, a, r[1], b, r[3], piso + .8, piso + 1.75, M["ladrillo"])
            prisma("campana", box(r[0], r[1], r[2], r[3]), piso + 1.75, lambda x, y: techo_q(x, y) - .05, M["ladrillo"])
        elif t == "mesada":
            alto = .82 if "bano" in m["id"] else .88
            c(.08, alto, "mueble", 1); c(alto, alto + .03, "granito")
        elif t == "barra": c(0, 1.0, "mueble", 2); c(1.0, 1.03, "granito")
        elif t == "mesa" and "sillas" in m: mesa_comedor(*r, piso, m["sillas"])
        elif t == "mesa":
            c(.72, .76, "madera")
            for a in (r[0] + 3, r[2] - 8):
                for b in (r[1] + 3, r[3] - 8): caja("pata", a, b, a + 5, b + 5, piso, piso + .72, M["madera"])
        elif t == "bacha":
            z = .85 if "bano" in m["id"] or "lavatorio" in m["id"] else .91
            c(z, z + .012, "loza" if z < .9 else "acero"); c(z + .012, z + .014, "corte" if z < .9 else "alu", 4)
        elif t == "anafe":
            c(.91, .918, "negro")
            for a in (.28, .72):
                for b in (.28, .72): cilindro("hornalla", x + w * a, y + h * b, 7, piso + .918, piso + .935, M["acero"])
        elif t == "horno": c(0, 2.1, "mueble"); caja(nom, r[0] - .5, r[1] + 5, r[0], r[3] - 5, piso + .8, piso + 1.4, M["negro"])
        elif t == "heladera": c(0, 1.85, "acero", 3)
        elif t == "mueble-alto":
            caja(nom, r[0], r[1], 655, r[3], piso, 2.65, M["mueble"])
            caja(nom, 655, r[1], r[2], r[3], piso, 1.90, M["mueble"])
        elif t == "rack":
            caja("zócalo", r[0] + 5, r[1], r[2], r[3], piso, piso + .07, M["negro"])
            caja(nom, r[0], r[1], r[2], r[3], piso + .07, piso + .42, M["mueble"])
            caja("tapa rack", r[0] - 1, r[1], r[2], r[3], piso + .42, piso + .45, M["frente"])
            n = 4
            for i in range(n):
                a, b = r[1] + (r[3] - r[1]) * i / n, r[1] + (r[3] - r[1]) * (i + 1) / n
                caja("frente rack", r[0] - 1.6, a + .3, r[0], b - .3, piso + .08, piso + .41, M["frente"])
        elif t == "sillon":     # sin el tabique (proyecto del pasillo) se corre hasta la pared del garage
            d = 88 if PROYECTO == "pasillo-pa" else 0
            sillon_l(r[0] - d, r[1], r[2] - d, r[3], piso)
        elif t == "tv":
            caja(nom, r[0], r[1], r[2], r[3], piso + .51, piso + 1.05, M["negro"])
            for b in (r[1] + 15, r[3] - 18): caja("pie", r[0] - 8, b, r[2] + 8, b + 3, piso + .45, piso + .52, M["negro"])
        elif t == "lavarropas": pass                       # va debajo de la mesada
        elif t == "placard":
            c(0, 2.3, "mueble")
        elif t == "ducha": prisma(nom, Polygon(m["poligono"]), piso, piso + .06, M["loza"])
        elif t == "ducha-panel":
            c(0, .03, "loza"); barra("panel", *m["panel"], 1, piso + .03, piso + 1.95, M["vidrio"])


# ---------- proyectos ----------
def ov(etiqueta, proyecto=None):
    """Polígono de un overlay de proyectos.json, buscado por el comienzo de su etiqueta."""
    return next(Polygon(o["puntos"]) for o in PROYECTOS[proyecto or PROYECTO]["overlay"]
                if o.get("etiqueta", "").startswith(etiqueta) and o["tipo"] == "poligono")


PISO_PASILLO = 2.48
_, _y0, _, _y1 = ov("Pasillo +2,48 ·", "pasillo-pa").bounds
VANO = box(648, _y0, 667, _y1)
SALE_COCINA = {"barra-cocina", "mesa-cocina", "heladera", "mesada-cocina-fondo", "mesada-cocina-lateral"}


def punto(etiqueta):
    return next(o["puntos"][0] for o in PROYECTOS[PROYECTO]["overlay"] if o.get("etiqueta") == etiqueta)


def blando(o, radio, seg=4):
    if o is None: return            # exportación web: sin objetos de Blender
    b = o.modifiers.new("b", "BEVEL"); b.width = radio; b.segments = seg; b.limit_method = "ANGLE"
    o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    return o


def mesa_comedor(x0, y0, x1, y1, z, sillas):
    """Mesa con sillas; cada silla es [x, y, dx, dy]: centro del asiento y hacia dónde queda el respaldo."""
    blando(caja("mesa", x0, y0, x1, y1, z + .72, z + .76, M["roble"]), .006)
    for x in (x0 + 7, x1 - 14):
        for y in (y0 + 7, y1 - 14): caja("pata", x, y, x + 7, y + 7, z, z + .72, M["roble"])
    for a, b, dx, dy in sillas:
        blando(caja("asiento", a - 20, b - 20, a + 20, b + 20, z + .43, z + .47, M["tela"]), .012)
        (u0, u1), (v0, v1) = [(d * 18, d * 21) if d else (-20, 20) for d in (dx, dy)]
        blando(caja("respaldo", a + u0, b + v0, a + u1, b + v1, z + .55, z + .85, M["tela"]), .012)
        for u in (-18, 16):
            for v in (-18, 16): caja("pata", a + u, b + v, a + u + 2, b + v + 2, z, z + (.85 if u * dx + v * dy > 0 else .43), M["hierro"])


def sillon(a0, b0, a1, b1, z, mira):
    """Sillón de dos cuerpos; mira = 1 al este, -1 al oeste."""
    X = lambda d: a1 - d if mira < 0 else a0 + d            # d: distancia desde el respaldo
    f = abs(a1 - a0)
    blando(caja("sillón base", X(2), b0 + 2, X(f - 4), b1 - 2, z + .12, z + .30, M["tela"]), .03)
    blando(caja("sillón respaldo", X(2), b0 + 2, X(22), b1 - 2, z + .25, z + .80, M["tela"]), .06)
    for u in (b0, b1 - 16): blando(caja("apoyabrazos", X(2), u, X(f - 2), u + 16, z + .12, z + .58, M["tela"]), .05)
    w = (b1 - b0 - 32) / 2
    for i in range(2): blando(caja("almohadón", X(20), b0 + 16 + i * w, X(f), b0 + 16 + (i + 1) * w, z + .28, z + .45, M["tela"]), .05)
    for d in (8, f - 10):
        for v in (b0 + 6, b1 - 9): caja("pata", X(d), v, X(d + 3), v + 3, z, z + .13, M["hierro"])


def sillon_l(a0, b0, a1, b1, z, f=90):
    """Sillón de 5 cuerpos en L: respaldo contra la pared oeste y la punta de la L del lado del fondo."""
    t, h = M["tela"], M["hierro"]
    blando(caja("sillón base", a0 + 4, b0 + 4, a0 + f - 4, b1 - 3, z + .12, z + .30, t), .03)
    blando(caja("sillón base", a0 + f - 6, b0 + 4, a1 - 3, b0 + f - 4, z + .12, z + .30, t), .03)
    blando(caja("sillón respaldo", a0 + 2, b0 + 2, a0 + 22, b1 - 2, z + .25, z + .80, t), .06)
    blando(caja("sillón respaldo", a0 + 18, b0 + 2, a1 - 4, b0 + 22, z + .25, z + .80, t), .06)
    blando(caja("apoyabrazos", a0 + 3, b1 - 16, a0 + f - 2, b1, z + .12, z + .58, t), .05)
    blando(caja("apoyabrazos", a1 - 16, b0 + 3, a1, b0 + f - 2, z + .12, z + .58, t), .05)
    blando(caja("almohadón", a0 + 20, b0 + 20, a0 + f, b0 + f, z + .28, z + .45, t), .05)            # esquina
    w = (b1 - 16 - b0 - f) / 3
    for i in range(3): blando(caja("almohadón", a0 + 20, b0 + f + i * w, a0 + f, b0 + f + (i + 1) * w, z + .28, z + .45, t), .05)
    blando(caja("almohadón", a0 + f, b0 + 20, a1 - 16, b0 + f, z + .28, z + .45, t), .05)
    for x, y in ((a0 + 8, b0 + 8), (a0 + 8, b1 - 12), (a0 + f - 12, b1 - 12), (a1 - 12, b0 + 8), (a1 - 12, b0 + f - 12)):
        caja("pata", x, y, x + 3, y + 3, z, z + .13, h)


def tubos(nombre, lineas, radio, mat, res=0):
    """Sogas o rollos: cada línea es una lista de puntos (x, y en cm; z en m)."""
    c = bpy.data.curves.new(nombre, "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution, c.use_fill_caps = "3D", radio, res, True
    for l in lineas:
        t = c.splines.new("POLY"); t.points.add(len(l) - 1)
        for k, q in zip(t.points, l): k.co = (*P(*q), 1)
        t.use_smooth = res > 0
    o = bpy.data.objects.new(nombre, c); bpy.context.scene.collection.objects.link(o); c.materials.append(mat)


def red(limites):
    """Red horizontal hasta la pared: soga estructural, malla fina, rollos acolchados en el borde y almohadones."""
    x0, y0, x1, y1 = limites
    zm = 2.44
    for a in ((x0, y0, x1, y0 + 6), (x0, y1 - 6, x1, y1), (x0, y0 + 6, x0 + 6, y1 - 6), (x1 - 6, y0 + 6, x1, y1 - 6)):
        caja("marco red", *a, zm - .06, zm, M["hierro"])
    # rollos: van sobre el marco, partidos en tramos
    for a, b, n in (((x0 + 19, y0 + 9), (x1 - 19, y0 + 9), 3), ((x0 + 19, y1 - 9), (x1 - 19, y1 - 9), 3),
                    ((x0 + 9, y0), (x0 + 9, y1), 2), ((x1 - 9, y0), (x1 - 9, y1), 2)):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        q = lambda d: (a[0] + (b[0] - a[0]) * d / L, a[1] + (b[1] - a[1]) * d / L, zm + .07)
        tubos("rollo", [[q(L * i / n + .7), q(L * (i + 1) / n - .7)] for i in range(n)], .085, M["rollo"], 8)
    x0, y0, x1, y1 = x0 + 5, y0 + 5, x1 - 5, y1 - 5
    A, B = x1 - x0, y1 - y0
    z = lambda x, y, d=0: zm - .02 - d - .10 * 16 * (x - x0) * (x1 - x) * (y - y0) * (y1 - y) / (A * B) ** 2
    def cuerda(x, y, u, v, d): return [(x + (u - x) * k / 14, y + (v - y) * k / 14, z(x + (u - x) * k / 14, y + (v - y) * k / 14, d)) for k in range(15)]
    n, m = round(A / 10), round(B / 10)
    tubos("soga", [cuerda(x0 + A * i / n, y0, x0 + A * i / n, y1, 0) for i in range(1, n)] +
                  [cuerda(x0, y0 + B * i / m, x1, y0 + B * i / m, 0) for i in range(1, m)], .0045, M["negro"])
    fina = []                                              # malla fina en diagonal, debajo de la soga
    for k in range(1, int((A + B) / 5)):
        d = k * 5
        a, b = (x0 + max(0, d - B), y0 + min(d, B)), (x0 + min(d, A), y0 + max(0, d - A))
        fina += [cuerda(*a, *b, .012), cuerda(x0 + x1 - a[0], a[1], x0 + x1 - b[0], b[1], .012)]
    tubos("malla", fina, .0011, M["cuerda"])
    for x, y, g, c in ((345, 1262, 20, "azul"), (398, 1408, 75, "azul"), (560, 1418, 100, "rollo"), (470, 1330, 40, "rollo"), (600, 1290, 140, "azul")):
        u, v = 21 * math.cos(math.radians(g)), 21 * math.sin(math.radians(g))
        blando(barra("almohadón red", (x - u, y - v), (x + u, y + v), 42, z(x, y) + .005, z(x, y) + .125, M[c]), .055, 6)


def pasillo():
    x0, y0, x1, y1 = ov("Pasillo +2,48 ·").bounds
    h = M["hierro"]
    for y in (y0 + 5, y1 - 5):                          # IPN 140: alma y alas
        caja("ipn", 278, y - .3, 650, y + .3, 2.31, 2.45, h)
        for z in (2.31, 2.441): caja("ipn", 278, y - 3.3, 650, y + 3.3, z, z + .009, h)
    for i in range(10): caja("vigueta", x0 + 2 + i * 39, y0 + 5, x0 + 6 + i * 39, y1 - 5, 2.385, 2.445, h)
    caja("fenólico", 276, y0, 667, y1, 2.45, 2.468, M["machimbre"])
    caja("piso pasillo", 276, y0, 667, y1, 2.468, PISO_PASILLO, M["roble"])
    ap = [punto("P2"), punto("P1")]                     # postes en las puntas del hueco de la TV, con una viga que los une
    for u, v in ap: caja("poste", u - 5, v - 5, u + 5, v + 5, PISO_PB, 2.312, h)
    x, a, b = ap[0][0], ap[0][1] - 5, ap[1][1] + 5
    caja("viga de apoyo", x - .3, a, x + .3, b, 2.312, 2.448, h)
    for z in (2.312, 2.4392): caja("viga de apoyo", x - 3.2, a, x + 3.2, b, z, z + .0088, h)
    red(ov("Red").bounds)
    z = PISO_PASILLO                                    # barandas; la del frente deja un paso de 80 cm a la red
    for y, desde in ((y0 + 2, x0), (y1 - 2, x0 + 84)):
        caja("pasamanos", desde, y - 2, 650, y + 2, z + .96, z + 1.0, h)
        caja("travesaño", desde, y - 1, 650, y + 1, z + .08, z + .12, h)
        for i in range(4):
            x = desde + 2 + i * (650 - desde - 4) / 3
            caja("parante", x - 2, y - 2, x + 2, y + 2, 2.40, z + .96, h)
        n = round((650 - desde) / 11.25)
        for i in range(1, n):
            x = desde + i * (650 - desde) / n
            caja("barrote", x - 1, y - 1, x + 1, y + 1, z + .12, z + .96, h)


def modulo(x0, y0, x1, y1, z0, z1, mira, frentes, mat, zocalo=True):
    """Bajo mesada con zócalo; frentes: anchos relativos y cantidad de cajones (0 = puerta)."""
    caja("cuerpo", x0, y0, x1, y1, z0 + .08, z1, mat)
    dx, dy = dict(sur=(0, 1), oeste=(-1, 0), norte=(0, -1))[mira]
    if zocalo: caja("zócalo", x0 + max(-dx * 5, 0), y0 + max(-dy * 5, 0), x1 - max(dx * 5, 0), y1 - max(dy * 5, 0), z0, z0 + .08, M["negro"])
    largo = (x1 - x0) if dy else (y1 - y0)
    u = x0 if dy else y0
    for ancho, cajones in frentes:
        w = ancho / sum(a for a, _ in frentes) * largo
        n = cajones or 1
        for i in range(n):
            a, b = z0 + .09 + (z1 - z0 - .10) * i / n, z0 + .09 + (z1 - z0 - .10) * (i + 1) / n - .005
            def hoja(u0, u1, d0, d1, c, d, m):
                if dy: yy = y1 if dy > 0 else y0; caja("frente", u0, yy + dy * d0, u1, yy + dy * d1, c, d, m)
                else: caja("frente", x0 + dx * d0, u0, x0 + dx * d1, u1, c, d, m)
            hoja(u + .3, u + w - .3, 0, 1.8, a, b, M["frente"])
            hoja(u + w / 2 - 8, u + w / 2 + 8, 1.8, 3.4, b - .045, b - .035, M["hierro"])
        u += w


def cocina():
    z, zm = PISO_PB, PISO_PB + .88
    for i in ("mesada-cocina-fondo", "mesada-cocina-lateral"):   # el granito actual se reusa
        x, y, w, h = next(m["rect"] for m in CASA["equipamiento"] if m["id"] == i)
        caja("granito", x, y, x + w, y + h, zm, zm + .03, M["granito"])
    x0, y0, x1, y1 = ov("80 bajo pileta").bounds
    modulo(x0, y0, x1, y1, z, zm, "sur", [(1, 0), (1, 0)], M["frente"])
    caja("relleno", x1, y0, 1027, y1 + 1.8, z, zm, M["frente"])
    x0, y0, x1, y1 = ov("esquinero").bounds
    caja("esquinero", x0, y0, x1, 760, z + .08, zm, M["frente"])
    modulo(x0, 760, x1, y1, z, zm, "oeste", [(1, 0)], M["frente"])
    x0, y0, x1, _ = ov("120: puertas").bounds
    y1 = ov("y cajones").bounds[3]
    modulo(x0, y0, x1, y1, z, zm, "oeste", [(40, 0), (40, 0), (40, 3)], M["frente"])
    caja("relleno", x0, y1, x1, 926, z, zm, M["frente"])
    x0, y0, x1, y1 = ov("Heladera").bounds
    blando(caja("heladera", x0 + 1, y0 + 3, x1 - 1, y1 - 5, z + .02, z + 1.78, M["acero"]), .01)
    for a, b in ((.05, .60), (.615, 1.77)): blando(caja("puerta heladera", x0 + 1, y1 - 5, x1 - 1, y1, z + a, z + b, M["acero"]), .01)
    for a, b in ((.40, .57), (.65, 1.05)): caja("manija", x0 + 5, y1, x0 + 7, y1 + 3, z + a, z + b, M["alu"])
    x0, y0, x1, y1 = ov("Isla").bounds                   # a la altura de la mesada: las ruedas van en lugar del zócalo
    for a in (x0 + 8, x1 - 8):
        for b in (y1 - 45, y1 - 8): cilindro("rueda", a, b, 2.5, z, z + .055, M["negro"])
    caja("base", x0 + 1, y1 - 52, x1 - 1, y1 - 2, z + .055, z + .08, M["negro"])
    modulo(x0 + 1, y1 - 52, x1 - 1, y1 - 2, z, zm, "sur", [(40, 0), (40, 0), (40, 3)], M["frente"], False)
    caja("tapa isla", x0, y0, x1, y1, zm, zm + .03, M["granito"])
    for x in (x0 + 32, x0 + 88):                         # banquetas
        cilindro("banqueta", x, y0 + 2, 17, z + .60, z + .64, M["roble"], n=32)
        for a in (-11, 11):
            for b in (-11, 11): caja("pata", x + a - 1, y0 + 2 + b - 1, x + a + 1, y0 + 2 + b + 1, z, z + .60, M["hierro"])
    if not SIN_VITRINA: vitrina(*ov("Vitrina").bounds, z)      # en la vista de frente queda de espaldas, tapando la cámara


def vitrina(x0, y0, x1, y1, z, alto=1.90):
    """Mueble alto blanco con dos puertas de madera y vidrio, patas inclinadas; mira al fondo (norte)."""
    b, R, F = z + .15, M["roble"], M["frente"]
    for a, c in ((x0, x0 + 2), (x1 - 2, x1)): caja("lateral", a, y0 + 2.2, c, y1, b, z + alto, F)
    for c in (b, z + alto - .02): caja("tapa", x0 + 2, y0 + 2.2, x1 - 2, y1, c, c + .02, F)
    caja("fondo", x0 + 2, y1 - 1, x1 - 2, y1, b + .02, z + alto - .02, F)
    h = (alto - .19) / 5
    estantes = [b + .02 + h * i for i in range(5)]
    for c in estantes[1:]: caja("estante", x0 + 2, y0 + 5, x1 - 2, y1 - 1, c - .018, c, F)
    m, c0, c1 = (x0 + x1) / 2, b + .005, z + alto - .005
    for u0, u1, t in ((x0 + .4, m - .15, m - 4.2), (m + .15, x1 - .4, m + 2.2)):
        for a in (u0, u1 - 6): caja("puerta", a, y0, a + 6, y0 + 2, c0, c1, R)
        for c in (c0, c1 - .06): caja("puerta", u0 + 6, y0, u1 - 6, y0 + 2, c, c + .06, R)
        caja("vidrio vitrina", u0 + 6, y0 + .8, u1 - 6, y0 + 1.2, c0 + .06, c1 - .06, M["vidrio"])
        caja("tirador", t, y0 - 2, t + 2, y0, z + .95, z + 1.09, R)
    for a, sx in ((x0 + 5, -1), (x1 - 5, 1)):
        for c, sy in ((y0 + 7, -1), (y1 - 5, 1)): tubos("pata", [[(a + sx * 3, c + sy * 2, z), (a, c, b)]], .016, R, 3)
    for i, dx, rad, al, mat in ((1, 16, 5, .16, "loza"), (1, 27, 4, .10, "rollo"), (2, 50, 7, .07, "loza"), (3, 18, 6, .13, "azul"),
                                (3, 52, 4, .20, "loza"), (4, 24, 7, .09, "loza"), (0, 20, 8, .12, "loza")):      # vajilla: ambientación
        cilindro("vajilla", x0 + dx, (y0 + y1) / 2 + 3, rad, estantes[i], estantes[i] + al, M[mat], rad * .75, 28)
    for i, dx in ((2, 14), (0, 46)):
        for k in range(3): caja("libro", x0 + dx, y0 + 12, x0 + dx + 19 - k, y0 + 27, estantes[i] + k * .03, estantes[i] + k * .03 + .027, M[("azul", "frente", "tela")[k]])


def dormitorio():
    z, alto = PISO_PA, .60
    x0, y0, x1, y1 = ov("Tarima").bounds
    caja("tarima", x0 + 1, y0, x1, y1, z, z + alto - .03, M["frente"])
    caja("tapa tarima", x0 - 1, y0, x1, y1, z + alto - .03, z + alto, M["roble"])
    a0, b0, a1, b1 = ov("2 escalones").bounds
    m = (a0 + a1) / 2
    for u0, u1, h in ((a0, m, .20), (m, a1, .40)):       # escalones con cajón
        caja("escalón", u0, b0, u1, b1, z, z + h - .025, M["frente"])
        caja("huella", u0 - 1.5, b0, u1, b1 + 1, z + h - .025, z + h, M["roble"])
        caja("cajón", u0 + 2, b1, u1 - 2, b1 + 1.6, z + h - .18, z + h - .035, M["roble"])
        caja("manija", (u0 + u1) / 2 - 7, b1 + 1.6, (u0 + u1) / 2 + 7, b1 + 3, z + h - .11, z + h - .10, M["hierro"])
    t = z + alto
    a0, b0, a1, b1 = ov("Cama").bounds
    caja("respaldo cama", a0, b1 - 5, a1, b1 + 2, t, t + .95, M["roble"])
    caja("base cama", a0 + 3, b0 + 3, a1 - 3, b1 - 5, t, t + .10, M["roble"])
    blando(caja("colchón", a0 + 2, b0 + 2, a1 - 2, b1 - 5, t + .10, t + .33, M["ropa"]), .05)
    blando(caja("acolchado", a0 - 1, b0, a1 + 1, b1 - 62, t + .14, t + .37, M["ropa"]), .05)
    blando(caja("manta", a0 - 1.6, b0 + 12, a1 + 1.6, b0 + 62, t + .16, t + .385, M["manta"]), .05)
    for u in (a0 + 8, a0 + 83): blando(caja("almohada", u, b1 - 50, u + 68, b1 - 10, t + .32, t + .46, M["ropa"]), .06)
    caja("mesa de luz", 1040, 742, 1080, 780, t, t + .42, M["roble"])
    cilindro("velador", 1060, 761, 9, t + .55, t + .75, M["ropa"], 6); cilindro("velador", 1060, 761, 1, t + .42, t + .55, M["hierro"])
    a0, b0, a1, b1 = ov("Sillón").bounds
    caja("baranda baja", x0 - 1, b0, x0 + 4, y1, t, t + .30, M["roble"])   # la que recomienda la nota, detrás del sillón
    sillon(a0, b0, a1, b1, z, -1)


# ---------- exterior ----------
def hojas(nombre, puntos, mat, tam, rnd, erguidas=False):
    V, F = [], []
    for x, y, z in puntos:
        a, t = rnd.uniform(0, 2 * math.pi), tam * rnd.uniform(.6, 1.3)
        k = len(V)
        if erguidas:      # brizna: triángulo parado con algo de inclinación
            dx, dy = math.cos(a) * .004, math.sin(a) * .004
            V += [(x - dx, y - dy, z), (x + dx, y + dy, z), (x + rnd.gauss(0, .3) * t, y + rnd.gauss(0, .3) * t, z + t)]
            F.append((k, k + 1, k + 2))
        else:
            u = Vector((math.cos(a), math.sin(a), rnd.uniform(-.5, .5))) * t
            v = Vector((-math.sin(a), math.cos(a), rnd.uniform(-.9, .9))) * t * .8
            c = Vector((x, y, z))
            V += [c - u, c - v * .5, c + u, c + v * .5]; F.append((k, k + 1, k + 2, k + 3))
    return malla(nombre, V, F, mat)


def cesped(pol, dens, rnd):
    if WEB is not None: return      # en la web alcanza con la textura
    x0, y0, x1, y1 = pol.bounds
    n = int((x1 - x0) * (y1 - y0) / 1e4 * dens)
    hojas("pasto", [P(rnd.uniform(x0 + 1, x1 - 1), rnd.uniform(y0 + 1, y1 - 1), .02) for _ in range(n)], M["pasto"], .055, rnd, True)


def arbol(x, y, rnd):
    cilindro("tronco", x, y, 9, 0, 2.6, M["tronco"], 6)
    pts = []
    for _ in range(5200 * 3 if WEB is None else 2600):  # copa ovoide de tilo, más densa hacia afuera
        d = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized() * rnd.uniform(.45, 1.0) ** .6
        k = 1 + .16 * math.sin(5 * d.x + 3 * d.z + x) * math.cos(4 * d.y - 2 * d.z)
        pts.append((x / 100 + d.x * 1.0 * k * (1 - .3 * max(d.z, 0)), -y / 100 + d.y * 1.0 * k * (1 - .3 * max(d.z, 0)), 4.0 + d.z * 1.5 * k))
    hojas("copa", pts, M["hoja"], .055 if WEB is None else .13, rnd)
    cilindro("tronco", x, y, 6, 2.6, 4.6, M["tronco"], 2)


def exterior(vista):
    rnd = random.Random(28)
    Z = {z["id"]: Polygon(z["poligono"]) for z in CASA["zonas"]}
    prisma("terreno", box(-15, -15, 1115, 1830), -.3, 0, M["cemento"])
    prisma("césped", Z["patio"], 0, .02, M["tierra"])
    prisma("galería", Z["galeria"].buffer(0), 0, .08, M["ceramica"])
    prisma("frente", Z["frente"].difference(box(650, 685, 1115, 1620)), 0, .03, M["vereda"])
    cantero = Z["cantero-vereda"]
    prisma("vereda", box(-15, 1830, 1115, 2230).difference(cantero), -.3, 0, M["vereda"])
    prisma("cantero", cantero, -.3, 0, M["tierra"])
    cesped(Z["patio"], 2600, rnd); cesped(cantero, 1500, rnd)
    if vista in ("frente", "aerea", "web"):
        for a in CASA["elementos_exteriores"]:
            if a["tipo"] == "arbol": arbol(*a["centro"], rnd)
    G = 200 if vista.startswith("corte") or vista == "web" else 3500
    prisma("cordón", box(-G, 2230, 1100 + G, 2245), -.3, 0, M["cemento"])
    if vista.startswith("corte") or vista == "web": prisma("calle", box(-15 if vista != "web" else -200, 2245, 1115 if vista != "web" else 1300, 2300 if vista != "web" else 2700), -.3, -.13, M["asfalto"])
    else:
        prisma("calle", box(-G, 2245, 1100 + G, 3100), -.3, -.13, M["asfalto"])
        prisma("vereda vecina", box(-G, 1830, -15, 2230).union(box(1115, 1830, 1100 + G, 2230)), -.3, 0, M["vereda"])
        prisma("lotes vecinos", box(-G, -G, 1100 + G, 1830).difference(box(-15, -15, 1115, 1830)), -.3, -.01, M["vecino"])
    if vista == "frente":      # volúmenes esquemáticos: no representan a los vecinos reales
        for x0, x1, h in ((-1400, -16, 3.1), (1116, 2600, 3.4)): caja("vecino", x0, 900, x1, 1700, 0, h, M["vecino"])
    for a in CASA["elementos_exteriores"]:
        if a["tipo"] == "cerco":
            from shapely.geometry import LineString
            prisma("cerco", LineString(a["linea"]).buffer(7.5, cap_style="square", join_style="mitre").difference(box(-15, -15, 330, 685)), 0, 2.0, M["muro"])
        if a["tipo"] in ("reja", "porton"):
            (x0, y), (x1, _) = a["linea"]
            d = .06 if a["tipo"] == "porton" else 0
            for z in (.12, 1.0, 1.72): caja("reja", x0, y - 1.5, x1, y + 1.5, z, z + .04, M["hierro"])
            n = round((x1 - x0) / 11)
            for i in range(n + 1):
                x = x0 + (x1 - x0) * i / n
                caja("reja", x - .8, y - .8, x + .8, y + .8, .08, 1.80, M["hierro"])
            for x in (x0 + 3, x1 - 3): caja("poste", x - 3, y - 3, x + 3, y + 3, 0, 1.85, M["hierro"])
    for x0, x1 in ((-15, 15), (1085, 1115)): caja("muro lateral frente", x0, 1620, x1, 1830, 0, 2.0, M["muro"])


# ---------- luz, cámara y render ----------
VISTAS = {  # cámara y objetivo en cm del plano + altura en m; sol: azimut desde el norte y elevación
    "frente":   dict(cam=(640, 3080, 1.65), mira=(560, 1500), lente=30, shift=.10, sol=(118, 26), exp=.35),
    "patio":    dict(cam=(1050, 45, 1.75), mira=(530, 600), lente=18, shift=.06, sol=(48, 48), exp=.35),
    "aerea":    dict(cam=(-900, 3000, 13.5), mira=(520, 1080, 1.2), lente=35, sol=(300, 45), exp=.2),
    "corte-pb": dict(aspecto=1.25, cam=(560, 2900, 34), mira=(550, 965, 0), lente=62, sol=(310, 60), exp=.35),
    "corte-pa": dict(aspecto=1, cam=(1060, 2050, 21), mira=(870, 1165, 2.7), lente=58, sol=(60, 60), exp=.35),
    "comedor":  dict(cam=(400, 900, 2.45), mira=(610, 1235, 1.0), lente=17, sol=(25, 50), exp=.7, luces=[(450, 1000, 2.6, 45), (500, 1300, 2.6, 45), (735, 1080, 1.6, 5, (1, .10, .55)), (735, 1185, .85, 3, (1, .16, .05))]),
    # proyectos: 'recorte' (m) deja fuera de cámara lo que está más cerca, por ejemplo la pared que queda delante
    "pasillo":           dict(proyecto="pasillo-pa", cam=(472, 1800, 1.55), mira=(472, 1000), recorte=3.405, lente=31.6, shift=.13, aspecto=1.1, sol=(25, 50), exp=.7,
                              luces=[(470, 1330, 3.6, 80), (470, 960, 3.3, 60), (720, 1180, 4.9, 40)]),
    "pasillo-arriba":    dict(proyecto="pasillo-pa", cam=(268, 1172, 4.08), mira=(650, 1118, 3.05), lente=17, sol=(25, 50), exp=.7,
                              luces=[(470, 1330, 3.6, 80), (470, 960, 3.3, 60), (760, 1180, 4.9, 60), (150, 1151, 4.6, 40)]),
    "pasillo-red":       dict(proyecto="pasillo-pa", cam=(625, 1125, 4.1), mira=(330, 1400, 2.75), lente=18, sol=(25, 50), exp=.7,
                              luces=[(470, 1330, 3.9, 60), (470, 960, 3.3, 60), (150, 1330, 3.7, 35)]),
    "pasillo-tv":        dict(proyecto="pasillo-pa", cam=(312, 1425, 1.65), mira=(600, 1100, 1.25), lente=19, sol=(25, 50), exp=.7,
                              luces=[(470, 1330, 3.6, 80), (470, 960, 3.3, 60), (735, 1080, 1.6, 5, (1, .10, .55)), (735, 1185, .85, 3, (1, .16, .05))]),
    "altillo":           dict(proyecto="pasillo-pa", cam=(42, 965, 3.95), mira=(262, 1330, 3.95), lente=17, sol=(25, 50), exp=.7,
                              luces=[(470, 1330, 3.6, 60), (150, 1050, 4.4, 45)]),
    "cocina":            dict(proyecto="cocina-muebles", cam=(852, 1360, 1.5), mira=(852, 700), recorte=3.64, sin_vitrina=True, lente=36.8, shift=-.03, sol=(20, 42), exp=.6,
                              luces=[(800, 880, 2.6, 45), (960, 850, 2.6, 45)]),
    "cocina-vitrina":    dict(proyecto="cocina-muebles", cam=(862, 785, 1.62), mira=(925, 1000, 1.05), lente=17, sol=(330, 42), exp=.6,
                              luces=[(800, 880, 2.6, 45), (960, 850, 2.6, 45)]),
    "cocina-planta":     dict(proyecto="cocina-muebles", cam=(876, 1030, 7.8), mira=(876, 852, .4), lente=46, sol=(300, 62), exp=.35),
    "dormitorio":        dict(proyecto="dormitorio-tarima", cam=(300, 985, 4.4), mira=(1000, 985), recorte=4.22, lente=51, shift=-.155, shift_x=-.45, aspecto=.72, sol=(-30, 40), exp=.6,
                              luces=[(830, 850, 5.2, 45)]),
    "dormitorio-planta": dict(proyecto="dormitorio-tarima", cam=(876, 1040, 10.6), mira=(876, 846, 3.1), lente=49, sol=(300, 62), exp=.35),
}


def escena(v, ancho, alto, muestras, hilos):
    s = bpy.context.scene
    az, el = map(math.radians, v["sol"])
    sol = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    lz = bpy.data.lights.new("Sol", "SUN"); lz.energy = 4.2; lz.angle = .012; lz.color = (1, .93, .82)
    o = bpy.data.objects.new("Sol", lz); s.collection.objects.link(o)
    o.rotation_euler = sol.to_track_quat("Z", "Y").to_euler()
    w = bpy.data.worlds.new("Cielo"); s.world = w; w.use_nodes = True
    n, l = w.node_tree.nodes, w.node_tree.links
    bg = n["Background"]
    tc, sep, rampa = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
    l.new(tc.outputs["Generated"], sep.inputs[0]); l.new(sep.outputs[2], rampa.inputs[0]); l.new(rampa.outputs[0], bg.inputs[0])
    e = rampa.color_ramp.elements
    e[0].position, e[0].color = 0.0, (.78, .85, .92, 1)
    e[1].position, e[1].color = .55, (.16, .34, .68, 1)
    bg.inputs[1].default_value = 1.0
    c = bpy.data.cameras.new("Cámara"); c.lens = v["lente"]; c.clip_end = 500
    co = bpy.data.objects.new("Cámara", c); s.collection.objects.link(co); s.camera = co
    co.location = P(*v["cam"])
    m = v["mira"]
    obj = Vector(P(*m)) if len(m) == 3 else Vector(P(*m, v["cam"][2]))   # sin altura: cámara nivelada, verticales rectas
    co.rotation_euler = (obj - co.location).to_track_quat("-Z", "Y").to_euler()
    c.shift_y, c.shift_x = v.get("shift", 0), v.get("shift_x", 0)
    c.clip_start = v.get("recorte", .05)
    for x, y, z, w, *color in v.get("luces", ()):                # luz cálida de ambiente, que no se ve en la imagen
        a = bpy.data.lights.new("Luz", "AREA"); a.energy = w; a.size = .3 if color else 1.2; a.color = color[0] if color else (1, .92, .82)
        q = bpy.data.objects.new("Luz", a); s.collection.objects.link(q)
        q.location = P(x, y, z); q.visible_camera = q.visible_glossy = False
    r = s.render
    r.engine = "CYCLES"; r.resolution_x, r.resolution_y, r.resolution_percentage = ancho, alto, 100
    if hilos: r.threads_mode = "FIXED"; r.threads = hilos
    cy = s.cycles
    cy.device = "CPU"; cy.samples = muestras; cy.use_adaptive_sampling = True; cy.adaptive_threshold = .02
    cy.use_denoising = True; cy.denoiser = "OPENIMAGEDENOISE"
    cy.max_bounces = 6; cy.diffuse_bounces = 3; cy.glossy_bounces = 3; cy.transparent_max_bounces = 12
    cy.sample_clamp_indirect = 5
    s.view_settings.view_transform = "AgX"; s.view_settings.look = "AgX - Medium High Contrast"
    s.view_settings.exposure = v["exp"]


def puntos_de_vista():
    """Para cada ambiente, desde dónde pararse y hacia dónde mirar para ver lo más posible."""
    from shapely.geometry import LineString
    res = []
    lugares = [(a["nombre"], a["nivel"], float(a["cota_piso"]), a["poligono"]) for a in CASA["ambientes"]
               if "placard" not in a["id"] and "-nh-" not in a["id"]]
    lugares += [("Patio", "pb", 0, z["poligono"]) for z in CASA["zonas"] if z["id"] == "patio"]
    for nom, nivel, z, pol in lugares:
        libre = Polygon(pol)
        for m in CASA["equipamiento"]:
            if m["nivel"] == nivel and "rect" in m:
                x, y, w, h = m["rect"]; libre = libre.difference(box(x, y, x + w, y + h))
        if "escalera" in nom: libre = libre.difference(HUECO.buffer(5)).difference(box(665, 1010, 775, 1353))
        for margen in (45, 30, 20, 10):
            u = libre.buffer(-margen)
            if u.is_empty: continue
            u = max(getattr(u, "geoms", [u]), key=lambda g: g.area)
            c = [p for p in u.exterior.segmentize(40).coords]
            a, b = max(((a, b) for a in c for b in c if u.buffer(1).contains(LineString([a, b]))),
                       key=lambda q: math.dist(*q), default=(c[0], c[0]))
            if math.dist(a, b) > 40: break
        if b[1] > a[1]: a, b = b, a       # mirando al fondo (norte), con el sol del patio de frente
        if nom == "Comedor": a, b = (520, 1380), (560, 1080)      # se ven juntos el sillón y la TV
        if nom == "Entrepiso": a, b = (200, 935), (125, 1240)      # de frente a la claraboya
        res.append(dict(nombre=nom, nivel=nivel, ojo=[a[0] / 100, -a[1] / 100, z], mira=[b[0] / 100, -b[1] / 100]))
    return res


def exportar_web():
    global WEB, NIVEL
    WEB = {}
    exterior("web")
    for NIVEL, pasos in (("pb", (lambda: pisos("pb"), muros_pb, lambda: aberturas("pb"), lambda: equipamiento("pb"), escaleras)),
                         ("ent", (lambda: pisos("ent"), muros_ent)),
                         ("pa", (losa_pa, lambda: pisos("pa"), muros_pa, lambda: aberturas("pa"), lambda: equipamiento("pa"))),
                         ("techo-bajo", (techos_bajos,)), ("techo-alto", (techo_alto,))):
        for f in pasos: f()
    mats = {}
    for m in M.values():
        b = m.node_tree.nodes["Principled BSDF"].inputs
        mats[m.name] = dict(color=[round(c, 4) for c in b["Base Color"].default_value[:3]],
                            rug=round(b["Roughness"].default_value, 2), metal=round(b["Metallic"].default_value, 2))
    sal = dict(_ayuda="Generado con tools/render_blender.py web. Posiciones en mm: x este, y norte, z arriba.",
               materiales=mats, vistas=puntos_de_vista(),
               mallas=[dict(nivel=n, material=m, v=v, t=t) for (n, m), (v, t) in WEB.items()])
    f = RAIZ / "data/modelo3d.json"
    f.write_text(json.dumps(sal, ensure_ascii=False, separators=(",", ":")))
    print("listo:", f, f.stat().st_size // 1024, "KB,", sum(len(t) for _, t in WEB.values()) // 3, "triángulos")


def main():
    global CORTE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("vista", choices=[*VISTAS, "web"])
    ap.add_argument("--salida", default="renders", type=Path)
    ap.add_argument("--ancho", type=int, default=1920)
    ap.add_argument("--muestras", type=int, default=32)
    ap.add_argument("--hilos", type=int, default=0)
    ap.add_argument("--blend", action="store_true", help="guardar también el .blend")
    a = ap.parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    crear_materiales()
    if a.vista == "web": return exportar_web()
    global PROYECTO, SIN_VITRINA
    SIN_VITRINA = "sin_vitrina" in VISTAS[a.vista]
    PROYECTO = VISTAS[a.vista].get("proyecto")
    exterior(a.vista)
    solo_pb = {"corte-pb": 1.55, "cocina-planta": 2.2}
    solo_pa = {"corte-pa": 1.5, "dormitorio-planta": 1.9}
    CORTE = solo_pb.get(a.vista)
    pisos("pb"); muros_pb(); aberturas("pb"); equipamiento("pb"); escaleras()
    if PROYECTO == "cocina-muebles": cocina()
    if a.vista not in solo_pb:
        pisos("ent"); muros_ent(); losa_pa(); techos_bajos()
        if a.vista in solo_pa: CORTE = PISO_PA + solo_pa[a.vista]
        pisos("pa"); muros_pa(); aberturas("pa"); equipamiento("pa")
        CORTE = None
        if PROYECTO == "pasillo-pa": pasillo()
        if PROYECTO == "dormitorio-tarima": dormitorio()
        if a.vista not in solo_pa: techo_alto()
    alto = round(a.ancho * VISTAS[a.vista].get("aspecto", .625))
    escena(VISTAS[a.vista], a.ancho, alto, a.muestras, a.hilos)
    a.salida.mkdir(parents=True, exist_ok=True)
    base = (a.salida / a.vista).resolve()
    if a.blend: bpy.ops.wm.save_as_mainfile(filepath=str(base) + ".blend")
    im = bpy.context.scene.render.image_settings
    im.file_format = "JPEG"; im.quality = 92
    bpy.context.scene.render.filepath = str(base) + ".jpg"
    bpy.ops.render.render(write_still=True)
    print("listo:", str(base) + ".jpg")


if __name__ == "__main__":
    main()
