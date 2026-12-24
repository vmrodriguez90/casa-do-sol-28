"""Arma cocina-cortes.html con lo que calcula cortes_cocina.py. No tiene medidas propias de los muebles."""
import html
import math

PRECIOS_AL = "24/12/2026"
TIENDA = "https://gabarainmateriales.com/tienda/"
GABARAIN = {               # precio de lista en pesos, tomado de la tienda el PRECIOS_AL
    "f18": ("Fenólico pino industrial 18 mm C4, placa 2,20 × 1,60 m", 60593.45, "maderas/fenolico-pino-industrial-18mm-c4/", "17470"),
    "f8": ("Fenólico pino industrial 8 mm, placa 2,20 × 1,60 m", 37950.58, "maderas/fenolico-pino-industrial-8mm/", "17470.1"),
    "asf": ("Pintura asfáltica, 1 L", 9378.73, "pinturas/pintura-asfaltica-1-lt/", ""),
    "lad": ("Ladrillo común 5 × 12 × 25", 305.79, "ladrillos/ladrillo-comun/", ""),
}
NOMBRE_EJE = {0: "desde la izquierda", 1: "desde atrás", 2: "desde abajo"}
TIPOS = {
    "t4": ("Ø4 pasante, avellanado", "#c2410c", 11),
    "t3": ("Ø3 pasante, avellanado", "#b45309", 9),
    "s5": ("Ø5 × 12 mm de hondo (soporte de estante)", "#0f766e", 10),
    "g2": ("Ø2,5 × 10 mm de hondo (guía de bisagra)", "#6d28d9", 7),
    "c35": ("Ø35 × 12,5 mm de hondo (cazoleta de bisagra)", "#6d28d9", 17.5),
    "d35": ("Ø35 pasante (tirador)", "#1d4ed8", 17.5),
    "a20": ("Ø20 pasante (paso para atornillar a la pared)", "#be185d", 10),
}
COLOR = {"P": "#7fb3d5", "Q": "#8fc9a8", "A": "#f0c36d", "H": "#d79bb0", "I": "#b9a5dd"}

esc = html.escape


def mm(v):
    """Milímetro entero, salvo los medios milímetros exactos (22,5 de la cazoleta)."""
    return f"{v:.1f}".replace(".", ",") if abs(v % 1 - .5) < .01 else str(round(v))


def pesos(v):
    return "$ " + f"{round(v):,}".replace(",", ".")


# ------------------------------------------------------------------ dibujos
def svg_plano(pl, n, G):
    W, H = G["PLACA"]
    R = G["REFILE"]
    o = [f'<svg viewBox="-70 -70 {W + 100} {H + 100}" role="img" aria-label="Plano de corte de la placa {n}">',
         f'<rect x="0" y="0" width="{W}" height="{H}" class="sobra"/>']
    for q in pl["puestas"]:
        x, y, w, h = q["x"] + R, q["y"] + R, q["w"], q["h"]
        o.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" fill="{COLOR[q["codigo"][0]]}" stroke="#222" stroke-width="3"/>')
        flaco = h < 110 or w < 110
        t1, t2 = q["codigo"], f"{mm(w)} × {mm(h)}"
        vertical = w < 150 or (h > w * 1.6 and w < 330)
        cx, cy = x + w / 2, y + h / 2
        rot = f' transform="rotate(-90 {cx:.0f} {cy:.0f})"' if vertical else ""
        largo = h if vertical else w
        if flaco:
            s = 34 if largo > 330 else 26
            txt = f"{t1} · {t2}" if largo > 230 else t1
            o.append(f'<text x="{cx:.0f}" y="{cy + s * .35:.0f}" font-size="{s}"{rot} class="pz">{txt}</text>')
        else:
            o.append(f'<g{rot}><text x="{cx:.0f}" y="{cy - 6:.0f}" font-size="52" class="pz b">{t1}</text>'
                     f'<text x="{cx:.0f}" y="{cy + 38:.0f}" font-size="34" class="pz">{t2}</text></g>')
    for k, (eje, c, a, b, _, chica) in enumerate(pl["cortes"], 1):
        c, a, b = c + R + G["KERF"] / 2, a + R, b + R
        # el número va al borde del corte, sobre la línea
        if eje == "h":
            o.append(f'<line x1="{a:.0f}" x2="{b:.0f}" y1="{c:.0f}" y2="{c:.0f}" class="corte{' cal' if chica else ''}"/>')
            px, py = (a - 34 if a < 20 else a + 20), c
        else:
            o.append(f'<line y1="{a:.0f}" y2="{b:.0f}" x1="{c:.0f}" x2="{c:.0f}" class="corte{' cal' if chica else ''}"/>')
            px, py = c, (a - 34 if a < 20 else a + 20)
        o.append(f'<circle cx="{px:.0f}" cy="{py:.0f}" r="21" class="nc"/><text x="{px:.0f}" y="{py + 9:.0f}" font-size="26" class="nt">{k}</text>')
    o.append("</svg>")
    return "".join(o)


def cortes_lista(pl):
    li = []
    for eje, c, a, b, d, chica in pl["cortes"]:
        sentido = "a lo largo" if eje == "h" else "a lo ancho"
        li.append(f"<li>{sentido}, a <b>{mm(d)}</b>{' · caladora' if chica else ''}</li>")
    return f'<ol class="cortes">{"".join(li)}</ol>'


def svg_pieza(g):
    p = g["pieza"]
    U, V = p.dim(p.planos[0]), p.dim(p.planos[1])
    esp = p.bisagra == "der"
    pts = [((U - u) if esp else u, v, t) for u, v, t, _ in p.agujeros]
    m = max(U, V)
    k = m / 700
    pad = 46 * k
    o = [f'<svg viewBox="{-pad:.0f} {-pad * .5:.0f} {U + pad * 1.5:.0f} {V + pad * 1.6:.0f}" style="max-width:{max(150, min(460, 460 * U / m + 60)):.0f}px" role="img" aria-label="Perforaciones de {g["codigo"]}">',
         f'<rect x="0" y="0" width="{U:.1f}" height="{V:.1f}" class="pl" stroke-width="{2.5 * k:.1f}"/>']
    for u0, v0, u1, v1 in p.calados:
        o.append(f'<rect x="{u0:.1f}" y="{V - v1:.1f}" width="{u1 - u0:.1f}" height="{v1 - v0:.1f}" class="cal-v" stroke-width="{2.5 * k:.1f}"/>')
    for u, v, t in pts:
        r = TIPOS[t][2] if t in ("c35", "d35", "a20") else TIPOS[t][2] * k * .62
        relleno = "none" if t in ("c35", "d35", "a20") else TIPOS[t][1]
        o.append(f'<circle cx="{u:.1f}" cy="{V - v:.1f}" r="{r:.1f}" fill="{relleno}" stroke="{TIPOS[t][1]}" stroke-width="{2.5 * k:.1f}"/>')
    f = 22 * k
    o.append(f'<circle cx="0" cy="{V:.1f}" r="{7 * k:.1f}" class="org"/>')
    o.append(f'<text x="0" y="{V + 32 * k:.1f}" font-size="{f:.1f}" class="cota">x → {mm(U)}</text>')
    if V > 160 * k:
        o.append(f'<text x="{-14 * k:.1f}" y="{V:.1f}" font-size="{f:.1f}" class="cota" transform="rotate(-90 {-14 * k:.1f} {V:.1f})">y → {mm(V)}</text>')
    else:
        o.append(f'<text x="{-10 * k:.1f}" y="{V / 2 + 7 * k:.1f}" font-size="{f:.1f}" class="cota" text-anchor="end">y ↑</text>')
    o.append("</svg>")
    return "".join(o)


def coordenadas(g):
    """Agrupa los agujeros en filas que comparten una coordenada, para marcarlos con regla."""
    p = g["pieza"]
    U = p.dim(p.planos[0])
    porT = {}
    for u, v, t, c in p.agujeros:
        porT.setdefault((t, c), []).append((U - u if p.bisagra == "der" else u, v))
    filas = []
    orden = list(TIPOS)
    for (t, cara), pts in sorted(porT.items(), key=lambda kv: (orden.index(kv[0][0]), kv[0][1])):
        resto = sorted(set((round(a, 1), round(b, 1)) for a, b in pts))
        trozos = []
        while resto:
            porx, pory = {}, {}
            for a, b in resto:
                porx.setdefault(a, []).append(b)
                pory.setdefault(b, []).append(a)
            bx = max(porx, key=lambda q: len(porx[q]))
            by = max(pory, key=lambda q: len(pory[q]))
            if len(porx[bx]) >= len(pory[by]):
                trozos.append(f"<b>x {mm(bx)}</b> → y " + " · ".join(mm(b) for b in sorted(porx[bx])))
                resto = [q for q in resto if q[0] != bx]
            else:
                trozos.append(f"<b>y {mm(by)}</b> → x " + " · ".join(mm(a) for a in sorted(pory[by])))
                resto = [q for q in resto if q[1] != by]
        donde = {"pasante": ""}.get(cara, f", cara {cara}")
        filas.append(f'<li><span class="pt" style="background:{TIPOS[t][1]}"></span>{len(pts)} × {TIPOS[t][0]}{donde}<br>{"<br>".join(trozos)}</li>')
    for u0, v0, u1, v1 in p.calados:
        filas.append(f'<li><span class="pt" style="background:#111"></span>Ventana de {mm(u1 - u0)} × {mm(v1 - v0)}, con caladora<br><b>x {mm(u0)}</b> a <b>{mm(u1)}</b><br><b>y {mm(v0)}</b> a <b>{mm(v1)}</b></li>')
    return f'<ul class="ag">{"".join(filas)}</ul>'


def svg_despiezado(m):
    """Vista explotada, de frente y desde arriba, calculada con las mismas cajas del despiece."""
    cod = {id(p): g["codigo"] for g in m.lista for p in g["piezas"]}
    lo = [min(p.lo[i] for p in m.piezas) for i in range(3)]
    hi = [max(p.hi[i] for p in m.piezas) for i in range(3)]
    c = [(a + b) / 2 for a, b in zip(lo, hi)]
    cajas = []
    for p in m.piezas:
        d = [((p.lo[i] + p.hi[i]) / 2 - c[i]) * f for i, f in enumerate((.28, .55, .22))]
        if p.clase == "frente":
            d[1] += 330
        cajas.append((p, [p.lo[i] + d[i] for i in range(3)], [p.hi[i] + d[i] for i in range(3)]))
    ca, sa = math.cos(math.radians(24)), math.sin(math.radians(24))
    s2 = .42

    def pr(x, y, z):       # mirando desde adelante, un poco a la derecha y arriba
        return x * ca - y * sa * .9, -z + (y * ca + x * sa) * s2

    def caja2(b):
        q = [pr(x, y, z) for x in (b[1][0], b[2][0]) for y in (b[1][1], b[2][1]) for z in (b[1][2], b[2][2])]
        return min(a for a, _ in q), min(a for _, a in q), max(a for a, _ in q), max(a for _, a in q)

    n = len(cajas)
    bb = [caja2(b) for b in cajas]
    antes = [set() for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j or bb[i][2] <= bb[j][0] or bb[j][2] <= bb[i][0] or bb[i][3] <= bb[j][1] or bb[j][3] <= bb[i][1]:
                continue
            A, B = cajas[i], cajas[j]
            if any(A[2][k] <= B[1][k] + .01 for k in range(3)) and not any(B[2][k] <= A[1][k] + .01 for k in range(3)):
                antes[j].add(i)
            elif A[2][1] <= B[1][1] + .01:
                antes[j].add(i)
    orden, listo = [], set()
    while len(orden) < n:
        libres = [i for i in range(n) if i not in listo and antes[i] <= listo] or [min((i for i in range(n) if i not in listo), key=lambda i: sum(cajas[i][1]))]
        i = min(libres, key=lambda i: cajas[i][1][1])
        orden.append(i)
        listo.add(i)
    x0, y0 = min(b[0] for b in bb) - 30, min(b[1] for b in bb) - 30
    x1, y1 = max(b[2] for b in bb) + 30, max(b[3] for b in bb) + 30
    k = (x1 - x0) / 900
    o = [f'<svg viewBox="{x0:.0f} {y0:.0f} {x1 - x0:.0f} {y1 - y0:.0f}" class="iso" role="img" aria-label="Vista despiezada: {esc(m.nombre)}">']
    et = []
    for i in orden:
        p, a, b = cajas[i]
        op = ' fill-opacity=".55"' if p.clase == "frente" else ""
        for cara, cls in (([(a[0], b[1], a[2]), (b[0], b[1], a[2]), (b[0], b[1], b[2]), (a[0], b[1], b[2])], "f1"),
                          ([(b[0], a[1], a[2]), (b[0], b[1], a[2]), (b[0], b[1], b[2]), (b[0], a[1], b[2])], "f2"),
                          ([(a[0], a[1], b[2]), (b[0], a[1], b[2]), (b[0], b[1], b[2]), (a[0], b[1], b[2])], "f3")):
            pts = " ".join(f"{u:.1f},{v:.1f}" for u, v in (pr(*q) for q in cara))
            o.append(f'<polygon points="{pts}" class="{cls}"{op} stroke-width="{1.6 * k:.1f}"/>')
        for u0, v0, u1, v1 in p.calados:       # solo hay ventanas en placas acostadas o de frente
            if p.eje == 2:
                q4 = [(a[0] + u, a[1] + v, b[2]) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
            else:
                q4 = [(a[0] + u, b[1], a[2] + v) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
            pts = " ".join(f"{u:.1f},{v:.1f}" for u, v in (pr(*q) for q in q4))
            o.append(f'<polygon points="{pts}" class="cal-v" stroke-width="{1.6 * k:.1f}"/>')
        medio = {0: (b[0], (a[1] + b[1]) / 2, (a[2] + b[2]) / 2), 1: ((a[0] + b[0]) / 2, b[1], (a[2] + b[2]) / 2),
                 2: ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, b[2])}[p.eje]
        et.append((pr(*medio), cod[id(p)]))
    usados = []
    for (u, v), t in et:
        while any(abs(u - a) < 44 * k and abs(v - b) < 26 * k for a, b in usados):
            v += 27 * k
        usados.append((u, v))
        o.append(f'<rect x="{u - 21 * k:.1f}" y="{v - 13 * k:.1f}" width="{42 * k:.1f}" height="{25 * k:.1f}" rx="{5 * k:.1f}" class="ec"/>'
                 f'<text x="{u:.1f}" y="{v + 6 * k:.1f}" font-size="{18 * k:.1f}" class="et">{t}</text>')
    o.append("</svg>")
    return "".join(o)


def svg_planta(G):
    """Planta de la L: origen en la punta izquierda del granito de la pileta, contra la pared del fondo."""
    F, E = G["FONDO"], G["E"]
    xm = 1640
    at = 5 + G["EF"]
    frente = at + F + 2 + E
    P, Q, A, HW = G["ANCHO_PILETA"], G["ANCHO_ESQUINERO"], G["ANCHO_ANAFE"], G["HORNO_ANCHO"]
    o = ['<svg viewBox="-860 -110 2680 3180" role="img" aria-label="Planta de la L con los módulos nuevos">',
         f'<path d="M-840 0H{xm}V3000" class="muro"/>']

    def r(x, y, w, h, c, t, s="", ty=None):
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{c}" stroke="#222" stroke-width="5"/>')
        cy = ty or y + h / 2
        cx = 415 if t[0] == "P" else x + w / 2
        o.append(f'<text x="{cx}" y="{cy - 8}" class="pz b" font-size="62">{t}</text><text x="{cx}" y="{cy + 58}" class="pz" font-size="48">{s}</text>')
    r(-720, 20, 700, 700, "#d9d9d9", "Heladera")
    r(xm - frente, 5, F + 2 + E, Q, COLOR["Q"], "Q · esquinero", mm(Q), 770)
    r(5, at, P, F + 2 + E, COLOR["P"], "P · bajo pileta", f"{mm(P)} de ancho")
    u = 5 + Q
    r(xm - frente, u, F + 2 + E, A, COLOR["A"], "A · bajo anafe", mm(A), 1900)
    r(xm - at - G["HORNO_FONDO"] - 2 - E, u + A + 5, G["HORNO_FONDO"] + 2 + E, HW, COLOR["H"], "H · horno", mm(HW))
    o.append(f'<rect x="0" y="0" width="1640" height="590" class="gr"/><rect x="{xm - 590}" y="590" width="590" height="1670" class="gr"/>')
    o.append('<rect x="65" y="145" width="700" height="350" rx="50" class="art"/><rect x="1115" y="1045" width="460" height="530" rx="10" class="art"/>')
    o.append('<text x="415" y="215" class="pz" font-size="44">bacha</text><text x="1345" y="1325" class="pz" font-size="44">anafe</text>')
    o.append(f'<text x="-840" y="-40" class="cota" font-size="46">pared del fondo</text><text x="{xm + 60}" y="1500" class="cota" font-size="46" transform="rotate(90 {xm + 60} 1500)">medianera</text>')
    o.append('<text x="-700" y="1500" class="cota" font-size="50"><tspan x="-840">línea cortada: granitos que se reusan</tspan><tspan x="-840" dy="66">(1640 × 590 y 1670 × 590)</tspan></text>')
    o.append("</svg>")
    return "".join(o)


# ------------------------------------------------------------------ textos por mueble
ARMADO = {
    "P": ["Zócalo: cola y tornillos en las tres uniones. La tira de adelante es más larga: sobresale 130 mm a la derecha y tapa el zócalo hasta el del esquinero.",
          "Parado sobre el canto de atrás, atornillá el piso a los dos laterales desde abajo.",
          "Travesaños: uno adelante y dos atrás, entre laterales. Este mueble no lleva fondo, para llegar a los caños.",
          "Parante en el medio del frente, con su refuerzo por atrás. Es el que evita que la tira fina de granito delante de la bacha quede sin apoyo.",
          "Piso sobre el zócalo, atornillado desde adentro.",
          "Listón del tapajuntas por fuera del lateral derecho. El tapajuntas se atornilla recién en obra."],
    "Q": ["Zócalo, piso, laterales y travesaños, igual que el bajo pileta.",
          "Viga de la junta: las dos tiras pegadas y atornilladas entre sí, y después entre los travesaños. Queda justo debajo de la unión de los dos granitos.",
          "Poné el estante sobre sus soportes ANTES de cerrar: después no entra por la puerta.",
          "Fondo de 8 mm. Antes de atornillarlo, las dos diagonales del mueble tienen que dar igual.",
          "Frente ciego del lado de la pared del fondo, y la puerta del lado del anafe."],
    "A": ["Zócalo con cuatro travesaños: uno cae justo debajo de la división.",
          "Piso, laterales y división. Después los travesaños largos (izquierda) y los cortos (derecha), atornillados a través de la división.",
          "Parante a un tercio del ancho, donde se juntan las puertas 1 y 2.",
          "Poné los dos estantes ANTES de cerrar: el largo (A18) no entra después, porque el parante queda en el medio.",
          "Fondo de 8 mm con las diagonales controladas. Si el gas o la luz salen de esa pared, calá el paso antes.",
          "Tres puertas. La 2 cuelga de la división, así que lleva bisagras de media cubierta (codo 9)."],
    "H": ["Antes de armar, calá con la caladora las ventanas del zócalo de adelante y las ranuras del piso y de la tapa. Por ahí entra y sale el aire del horno. Hacé también los dos agujeros de 20 del fondo del conducto (H21).",
          "Zócalo, con las dos rejillas atornilladas sobre sus ventanas. Aparte, piso, laterales y tapa, con el mueble acostado.",
          "Los dos apoyos y el travesaño van primero; el estante del horno se asienta encima. El peso baja por madera, no por los tornillos.",
          "Techo del horno. El estante y el techo del horno quedan 50 mm separados de la pared de atrás para que suba el aire.",
          "Tope abajo y fondo del conducto arriba, entre laterales. Separan lo que guardás del aire caliente, así que no los saltees. Los dos agujeros de H21 van arriba. Sobre la ranura de la tapa va el tejido metálico.",
          "Rellenos: dejan el nicho en 564 mm, y ahí se atornilla el horno. El tapacanto cubre lo que se ve a cada lado del frente.",
          "Entre dos, paralo sobre su zócalo y atornillalo desde adentro del piso, con punta larga. Los tornillos caen en la madera que queda a los lados y en el medio de las dos ventanas. Los de atrás ponelos desde atrás.",
          "Fondos solo abajo y arriba. Detrás del horno no va nada.",
          "Fijalo a la medianera, por los travesaños de atrás y con las dos escuadras de arriba, antes de meter el horno."],
    "I": ["El armado paso a paso es el del diseño 3D que ya tenés. Lo que cambia es el plano de corte, porque la placa de Gabarain es de otra medida.",
          "Ruedas primero, con los frenos puestos. Después los 32 ladrillos del lastre, 16 por lado, y recién al final el granito, entre dos personas.",
          "Los ladrillos no son opcionales: están pensados para que a la isla le cueste volcar con el freno puesto. No pongas el granito sin ellos.",
          "El granito va pegado sobre cordones de silicona neutra, no solo apoyado. Dejala curar un día antes de mover la isla."],
}


def escribir(salida, muebles, planos, G):
    E, EF = G["E"], G["EF"]
    n18 = sum(len(planos[k]) for k in "LIH")
    n8 = len(planos["F"])
    compra = [("f18", n18, f"{len(planos['L'])} para la L, {len(planos['I'])} para la isla y {len(planos['H'])} para la columna del horno"),
              ("f8", n8, "Los fondos del esquinero, del bajo anafe y de la columna"),
              ("asf", 1, "Sellar los cantos del zócalo que apoyan en el piso"),
              ("lad", 32, "Lastre de la isla (solo si hacés la isla)")]
    total = sum(GABARAIN[k][1] * n for k, n, _ in compra)

    def torn(largo, cods="PQAHI"):
        return sum(1 for m in muebles if m.codigo in cods for t in m.tornillos if t[4] == largo)
    puertas = {m.codigo: sum(1 for p in m.piezas if p.bisagra) for m in muebles}
    bis = 2 * sum(puertas.values())
    area = sum(g["cant"] * g["l"] * g["a"] for m in muebles for g in m.lista) * 2e-6
    frentes = sum(g["cant"] * g["l"] * g["a"] for m in muebles for g in m.lista if g["clase"] == "frente") * 2e-6
    litros = (area * 2 + frentes) / 11
    ferreteria = [
        ("Tornillos para madera 4 × 40, fresados", f"{torn(40)} → comprá {math.ceil(torn(40) * 1.12 / 100) * 100}", "Uniones contra canto"),
        ("Tornillos para madera 4 × 30, fresados", f"{torn(30) + 4} → comprá {math.ceil(torn(30) * 1.12 / 50) * 50}", "Placa contra placa, y para unir Q con A"),
        ("Tornillos 3,5 × 25, fresados", f"{torn(25)} → comprá {math.ceil(torn(25) * 1.12 / 50) * 50}", "Fondos de 8 mm"),
        ("Bisagras cazoleta 35 mm codo 0, cierre suave, con base", f"{bis - 2}", "Todas las puertas menos una. Cubren 16 mm del lateral"),
        ("Bisagras cazoleta 35 mm codo 9 (media cubierta)", "2", "Puerta 2 del bajo anafe, la que cuelga de la división"),
        ("Tornillos 3,5 × 16", f"{bis * 4 + 20} → comprá 200", "4 por bisagra. El resto, para las rejillas, el tejido y las escuadras de la columna"),
        ("Soportes de estante Ø5 mm", "20", "4 por estante"),
        ("Tornillos 5 × 80 con tarugo de 8 mm y arandela de 15 a 18 mm", "14", "Módulos y columna a la pared, por los travesaños de atrás. La arandela hace falta porque la madera queda agujereada a 8"),
        ("Escuadras de acero de 50 × 50 × 20 mm", "2", "Columna del horno a la medianera, arriba. Cada una con un tornillo de 16 mm de largo como máximo en la tapa, y un 5 × 50 con tarugo de 8 en la pared"),
        ("Rejillas de ventilación de aluminio, que tapen una ventana de 290 × 48", "2", "Zócalo de la columna: entrada de aire del horno. De unos 310 a 330 × 65 a 80 mm, con la mayor superficie abierta que consigas"),
        ("Tejido metálico de malla abierta, 530 × 80 mm", "1", "Sobre la ranura de la tapa de la columna, con grampas o tornillos cortos. No uses mosquitero: frena el aire"),
        ("Cinta de aluminio", "1", "Tapa los dos agujeros de 20 de H21 después de fijar la columna. No uses cinta de papel ni de plástico: por atrás pasa aire caliente"),
        ("Prensas de carpintero", "4", "Para sujetar la guía y la pieza en cada corte y cada agujero de 35"),
        ("Cola vinílica", "1 kg", "En todas las uniones entre fenólicos de 18"),
        ("Barniz poliuretánico al agua", f"{litros:.0f} L", f"{area:.0f} m² contando las dos caras: 2 manos en todo y una tercera en los frentes"),
        ("Masilla para madera, lijas 80, 120 y 220", "–", "El fenólico industrial trae nudos y parches"),
        ("Silicona neutra", "2", "Granitos y bacha. La acética mancha la piedra"),
        ("Isla: ruedas de 100 mm con freno total, 100 kg o más", "4", "Con 16 tirafondos de 1/4 × 1 1/4 y arandela"),
        ("Mecha Forstner de 35 mm", "1", "Cazoletas y tiradores"),
        ("Mechas de 2,5 · 3 · 4 · 5 mm, avellanador y mecha paleta de 20", "1 c/u", "Si no las tenés. La de 20 es para las ventanas de la columna y los pasos de H21"),
        ("Mecha de 8 para pared de 250 mm, y punta Phillips de 150 mm", "1 c/u", "Tienen que ser largas: en la columna pasan por H21 y el travesaño queda 6 cm más atrás"),
    ]

    def tabla_despiece(m):
        f = "".join(f'<tr><td class="name"><b>{g["codigo"]}</b></td><td>{esc(g["nombre"])}'
                    + (f'<br><span class="mut">{esc(g["nota"])}</span>' if g["nota"] else "")
                    + f'</td><td class="n">{g["cant"]}</td><td class="n">{mm(g["l"])} × {mm(g["a"])}</td><td class="n">{g["esp"]}</td></tr>' for g in m.lista)
        return f'<table><thead><tr><th>Cód.</th><th>Pieza</th><th class="n">Cant.</th><th class="n">Medida (mm)</th><th class="n">Esp.</th></tr></thead><tbody>{f}</tbody></table>'

    def ficha(g):
        p = g["pieza"]
        izq = sum(1 for q in g["piezas"] if q.bisagra == "izq")
        der = sum(1 for q in g["piezas"] if q.bisagra == "der")
        extra = ""
        if izq and der:
            extra = f"{izq} con bisagras a la izquierda y {der} a la derecha (espejada)"
        elif izq or der:
            extra = "Bisagras a la " + ("izquierda" if izq else "derecha")
        elif g["nombre"].startswith("Lateral") and g["cant"] == 2:
            extra = "Izquierdo y derecho iguales, uno espejo del otro"
        if not p.agujeros:
            return ""
        if g["nombre"] == "Taco de rueda":
            extra = "Los 4 agujeros van sobre los lados de adentro; la esquina de afuera queda libre para la platina"
        return (f'<article class="fi"><h4>{g["codigo"]} · {esc(g["nombre"])} <span class="mut">× {g["cant"]}</span></h4>'
                f'<p class="mut">{mm(g["l"])} × {mm(g["a"])} × {g["esp"]}{". " + extra if extra else ""}</p>{svg_pieza(g)}<p class="mut">x {"desde el canto de las bisagras" if p.bisagra else NOMBRE_EJE[p.planos[0]]}, y {NOMBRE_EJE[p.planos[1]]}</p>{coordenadas(g)}</article>')

    sec_m = []
    for m in muebles:
        sin = [g["codigo"] for g in m.lista if not g["pieza"].agujeros]
        sec_m.append(f'''<section id="mueble-{m.codigo}"><h2><span class="cod" style="background:{COLOR[m.codigo]}">{m.codigo}</span> {esc(m.nombre)}</h2>
<p class="mut">{esc(m.donde)}. Unos {m.kilos:.0f} kg armado, {len(m.tornillos)} tornillos.</p>
<div class="dos"><div>{svg_despiezado(m)}</div><div>{tabla_despiece(m)}</div></div>
<h3>Armado</h3><ol>{"".join(f"<li>{esc(t)}</li>" for t in ARMADO[m.codigo])}</ol>
<h3>Perforaciones</h3><p class="mut">Se mide desde el punto negro de cada dibujo. {("No se agujerean: " + ", ".join(sin) + ". ") if sin else ""}</p>
<div class="fichas">{"".join(ficha(g) for g in m.lista)}</div></section>''')

    sec_p = []
    n = 0
    for k, tit in (("L", "Etapa 1 · Bajo mesadas de la L"), ("I", "Etapa 2 · Isla"), ("H", "Etapa 3 · Columna del horno"), ("F", "Fondos, en fenólico de 8 mm")):
        sec_p.append(f"<h3>{tit}</h3>")
        if k == "I":
            sec_p.append(f'<p class="mut">La isla arranca en el sobrante de la última placa de la etapa 1, así se ahorra una placa entera. Si no vas a hacer la isla, dejá sin cortar las piezas I de la placa 4.</p>')
        for pl in planos[k]:
            n += 1
            sec_p.append(f'<figure><figcaption><b>Placa {n}</b> · {8 if k == "F" else 18} mm · se aprovecha el {pl["uso"] * 100:.0f} %</figcaption>'
                         f'<div class="scroll">{svg_plano(pl, n, G)}</div><details><summary>Orden de los {len(pl["cortes"])} cortes</summary>{cortes_lista(pl)}</details></figure>')

    filas_g = "".join(f'<tr><td class="name"><a href="{TIENDA}{GABARAIN[k][2]}">{esc(GABARAIN[k][0])}</a><br><span class="mut">{esc(d)}</span></td><td class="n">{c}</td><td class="n">{pesos(GABARAIN[k][1])}</td><td class="n">{pesos(GABARAIN[k][1] * c)}</td></tr>' for k, c, d in compra)
    filas_f = "".join(f'<tr><td class="name">{esc(a)}<br><span class="mut">{esc(c)}</span></td><td class="n">{esc(b)}</td></tr>' for a, b, c in ferreteria)
    ley = "".join(f'<li><span class="pt" style="background:{c}"></span>{t}</li>' for t, c, _ in TIPOS.values())
    doc = PLANTILLA
    for a, b in {
        "@N18@": str(n18), "@N8@": str(n8), "@TOTAL@": pesos(total), "@TOTAL15@": pesos(total * .85), "@FECHA@": PRECIOS_AL,
        "@NL@": str(len(planos["L"])), "@TOTALL@": pesos(len(planos["L"]) * GABARAIN["f18"][1] + n8 * GABARAIN["f8"][1] + GABARAIN["asf"][1]),
        "@PLANTA@": svg_planta(G), "@FILASG@": filas_g, "@FILASF@": filas_f, "@PLANOS@": "".join(sec_p),
        "@MUEBLES@": "".join(sec_m), "@LEYENDA@": ley, "@KERF@": str(G["KERF"]),
    }.items():
        doc = doc.replace(a, b)
    salida.write_text(doc, encoding="utf-8")
    print(f"18 mm: {n18} · 8 mm: {n8} · Gabarain {pesos(total)} (−15 %: {pesos(total * .85)}) · tornillos 40/30/25: {torn(40)}/{torn(30)}/{torn(25)} · bisagras {bis} · {area:.0f} m² · {litros:.1f} L")


PLANTILLA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cocina: cortes y perforaciones</title>
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#171614);--sf:light-dark(#f5f3ee,#211f1c);--ink:light-dark(#1f1d1a,#ece8e1);--mut:light-dark(#5c5852,#b0a99f);--ln:light-dark(#d9d4ca,#3a3732);--ac:light-dark(#8a4a0f,#f3b77d);--wood:light-dark(#f3dfbd,#d8bf94)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}html{scroll-padding-top:12px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 ui-sans-serif,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;overflow-x:clip}
main{max-width:1180px;margin:0 auto;padding:24px 16px 60px}
h1{font-size:clamp(30px,5vw,44px);line-height:1.08;margin:0 0 10px}h2{font-size:27px;line-height:1.15;margin:52px 0 6px}h3{font-size:19px;margin:28px 0 6px}h4{font-size:16px;margin:0}
p{margin:0 0 10px;max-width:72ch}li{margin-bottom:5px;max-width:74ch}a{color:var(--ac)}
.mut{color:var(--mut);font-size:14px}
nav{display:flex;flex-wrap:wrap;gap:6px 16px;padding:10px 0;border-block:1px solid var(--ln);margin:18px 0}
.top{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:28px;align-items:start}
.cif{display:flex;flex-wrap:wrap;gap:12px 32px;margin:18px 0;padding:0;list-style:none}.cif b{display:block;font-size:30px;line-height:1.1}
.ojo{background:var(--sf);border:1px solid var(--ln);border-radius:8px;padding:14px 18px;margin:16px 0}.ojo h3{margin-top:0}
svg{width:100%;height:auto;display:block}.scroll{overflow-x:auto}.scroll svg{min-width:720px}
table{border-collapse:collapse;width:100%;font-size:15px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--ln);vertical-align:top}.n{text-align:right;white-space:nowrap}
.dos{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:24px;align-items:start}
figure{margin:16px 0 26px}figcaption{margin-bottom:6px}
.sobra{fill:light-dark(#fff,#2b2925);stroke:var(--ink);stroke-width:5}.pz{text-anchor:middle;fill:#1b1a18}.b{font-weight:700}
.corte{stroke:#c81e1e;stroke-width:5}.cal{stroke-dasharray:16 9}.cal-v{fill:#3b2f1d;stroke:#1b1a18}.nc{fill:#c81e1e}.nt{fill:#fff;text-anchor:middle;font-weight:700}
.muro{fill:none;stroke:var(--ink);stroke-width:26}.gr{fill:none;stroke:var(--ink);stroke-width:6;stroke-dasharray:26 18}.art{fill:none;stroke:#1d4ed8;stroke-width:6}.cota{fill:var(--mut)}
.f1{fill:#efd6ab;stroke:#4a3a20}.f2{fill:#cfae78;stroke:#4a3a20}.f3{fill:#fbecd0;stroke:#4a3a20}.ec{fill:#1f1d1a}.et{fill:#fff;text-anchor:middle;font-weight:700}
.cod{display:inline-block;color:#1b1a18;border-radius:6px;padding:0 10px}
.fichas{columns:3 310px;column-gap:16px}
.fi{margin:0 0 16px;border:1px solid var(--ln);border-radius:8px;padding:12px;break-inside:avoid}.fi svg{margin:8px auto}
.pl{fill:var(--wood);stroke:var(--ink)}.org{fill:var(--ink)}
.ag{list-style:none;padding:0;margin:8px 0 0;font-size:14px}.pt{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
.cortes{columns:3 190px;font-size:14px}.ley{list-style:none;padding:0;display:flex;flex-wrap:wrap;gap:2px 20px;font-size:14px}
summary{cursor:pointer;padding:8px 0}
@media(max-width:820px){.top,.dos{grid-template-columns:minmax(0,1fr)}}
@media print{:root{color-scheme:light}nav{display:none}body{font-size:11pt}section{break-before:page}figure{break-inside:avoid}.scroll svg{min-width:0}details::details-content{content-visibility:visible;height:auto}}
</style></head><body><main>
<div class="top"><div>
<h1>Muebles de cocina en fenólico</h1>
<p>Despiece, plano de corte y perforaciones para reemplazar los bajo mesadas de la L, la isla y la columna del horno. Va todo con puertas y estantes, sin cajones, y con los dos granitos que ya tenés.</p>
<ul class="cif"><li><b>@N18@ placas</b>fenólico 18 mm</li><li><b>@N8@ placa</b>fenólico 8 mm</li><li><b>@TOTAL@</b>en Gabarain, precio de lista</li><li><b>@TOTAL15@</b>con débito o transferencia (15 % menos)</li></ul>
<p class="mut">Precios de la tienda al @FECHA@. No incluyen herrajes, tornillos ni barniz: Gabarain no los vende.</p>
<div class="ojo"><h3>La placa no es la común</h3><p>En la ficha del producto figura <b>18 × 220 × 160</b>, o sea 2,20 × 1,60 m, y no 2,44 × 1,22. Los planos están hechos para esa medida. Confirmala por teléfono antes de comprar, junto con el espesor real.</p><p>Se puede comprar por etapas: solo la L son @NL@ placas de 18, la de 8 y la pintura, <b>@TOTALL@</b> de lista.</p></div>
</div><div>@PLANTA@</div></div>
<nav><a href="#medir">Medir antes</a><a href="#compra">Compra</a><a href="#cortes">Cortes</a><a href="#como">Cómo cortar y perforar</a><a href="#mueble-P">P</a><a href="#mueble-Q">Q</a><a href="#mueble-A">A</a><a href="#mueble-H">H</a><a href="#mueble-I">I</a><a href="#montaje">Montaje</a><a href="#cajones">Cajones</a></nav>

<section id="medir"><h2>Medí esto antes de cortar</h2>
<ol>
<li><b>Espesor real del fenólico.</b> Todo supone 18 mm. Si da 17 o menos, los largos entre laterales cambian: pasame la medida y recalculo.</li>
<li><b>Bacha.</b> La cubeta entra entre los laterales si su centro queda entre 38 y 63 cm de la punta del granito (lado heladera). En el plano está a 41,5 cm, con poco margen.</li>
<li><b>Anafe.</b> El borde más cercano a la pared del fondo tiene que estar entre 99 y 125 cm. En el plano está a 102.</li>
<li><b>Borde de adelante de los dos huecos del granito.</b> Tiene que quedar a menos de 53 cm de la pared, porque a 53,5 empieza el travesaño.</li>
<li><b>Caños.</b> Entre la pared y el mueble quedan 13 mm. Si algún caño o tomacorriente sobresale más, hay que calar el fondo o el travesaño. La llave de gas tiene que quedar a mano, nunca escondida detrás del fondo.</li>
<li><b>Largo de la pared.</b> Del fondo al mueble del horno: 226 cm. Del comienzo del granito de la pileta a la medianera: 164 cm.</li>
<li><b>Horno.</b> El nicho es de 564 × 600 y arranca a 85 cm del piso. Son medidas de un horno de 60 estándar, <b>no las del tuyo</b>: buscá en el manual el nicho, el espacio libre de atrás y las aberturas de ventilación antes de cortar la columna. Si pide más que lo dibujado, pasame las medidas y recalculo. Si el horno es a gas, el gasista matriculado tiene que aprobar la columna antes de cortarla.</li>
<li><b>Distancias del anafe.</b> Buscá en su manual cuánto tiene que quedar libre abajo y a los costados, y si pide una placa aislante entre el anafe y el estante. En el plano hay unos 15 mm hasta el travesaño de adelante y 30 hasta el lateral, y el anafe está dibujado con medidas aproximadas.</li>
<li><b>Alto.</b> Los módulos quedan a 88 cm; con 2 cm de granito, la mesada queda a 90.</li>
</ol></section>

<section id="compra"><h2>Lista de compra</h2>
<h3>En Gabarain</h3>
<table><thead><tr><th>Producto</th><th class="n">Cant.</th><th class="n">Unitario</th><th class="n">Total</th></tr></thead><tbody>@FILASG@<tr><td class="name"><b>Total de lista</b></td><td></td><td></td><td class="n"><b>@TOTAL@</b></td></tr></tbody></table>
<p class="mut">La tienda anuncia envío gratis desde $ 100.000. El de 18 mm C4 está más barato que el de 15. Es fenólico industrial, no de mueblería: pedí ver las placas y separá las caras más limpias para las puertas.</p>
<h3>En ferretería y pinturería</h3>
<table><thead><tr><th>Producto</th><th class="n">Cantidad</th></tr></thead><tbody>@FILASF@</tbody></table>
<p class="mut">Las cantidades son para los cinco muebles. No hacen falta tiradores: cada puerta lleva un agujero de 35 mm hecho con la misma mecha que las bisagras.</p></section>

<section id="cortes"><h2>Plano de corte</h2>
<p>Cada corte va de lado a lado del pedazo que tenés prensado en la mesa, siempre con guía. Los números marcan el orden: primero se saca el sobrante, para sostener siempre el pedazo más grande. Las líneas llenas van con la sierra circular. <b>Las cortadas van con la caladora</b>, porque ahí el pedazo ya es demasiado angosto para apoyar la circular. Lo blanco es sobrante.</p>
@PLANOS@</section>

<section id="como"><h2>Cómo cortar y perforar</h2>
<ol>
<li><b>Refilá</b> 5 mm en los dos bordes desde donde vas a medir: los de fábrica suelen venir golpeados.</li>
<li><b>Guía.</b> Prensá una regla recta a la distancia que hay entre el disco y el borde de la base de tu sierra. Medí esa distancia con un corte de prueba. El disco va del lado del sobrante; el plano le reserva @KERF@ mm.</li>
<li><b>Disco</b> de 40 dientes o más, y la cara buena hacia abajo, para que no astille. Apoyá la placa sobre tirantes de los dos lados del corte: el pedazo que se cae aprieta el disco y la sierra patea.</li>
<li><b>Anotá el código</b> en cada pieza apenas la cortás.</li>
<li><b>Prensá siempre la pieza</b> y también la guía, y tené las dos manos lejos de la línea de corte. Nunca sostengas la pieza con la mano.</li>
<li><b>Pedazos de menos de 15 cm de ancho: con la caladora</b>, prensados a la mesa. Son los cortes de línea cortada en los planos: tiras del zócalo, travesaños, parantes, rellenos y tacos. La base de la circular no apoya bien ahí, y la sierra puede patear. Cortá un milímetro por fuera de la marca y emparejá con la lijadora.</li>
<li><b>Ventanas de la columna.</b> Marcalas, hacé un agujero de 20 en cada esquina, por dentro de la línea, y uní con la caladora. Lijá los bordes.</li>
<li>La caladora también hace los pasos de caños y tomacorrientes.</li>
<li><b>Agujeros de unión.</b> Ø4 pasante a 9 mm del borde y avellanado. Con la pieza presentada, guía de Ø2,5 en el canto de la otra. Sin guía, el canto del fenólico se abre.</li>
<li><b>Cazoletas.</b> Mecha Forstner de 35, 12,5 mm de hondo con tope: quedan 5,5 mm de madera. Prensá la puerta a la mesa: si la mecha se traba, hace girar la pieza. No uses la sierra copa, que atraviesa la puerta. Probá primero en un recorte con una bisagra real, porque la separación de los tornillos cambia según la marca.</li>
<li><b>Tiradores.</b> Forstner de 35 pasante, con la puerta prensada y una madera apoyada atrás para que no astille.</li>
<li><b>Lijá</b> con 80, 120 y 220, y matá las aristas. Barnizá las piezas antes de armar, tapando con cinta las franjas donde va cola. Los cantos necesitan una mano más: por ahí entra el agua.</li>
<li><b>Protección.</b> Anteojos, protección auditiva y barbijo para polvo. Desenchufá la sierra para cambiar el disco.</li>
</ol>
<ul class="ley">@LEYENDA@</ul></section>

@MUEBLES@

<section id="montaje"><h2>Montaje en la cocina</h2>
<ol>
<li><b>Cortá la luz de la cocina en el tablero</b> antes de sacar un mueble o agujerear, y comprobá con un buscapolo que no haya tensión en los tomas, en el horno ni en el chispero del anafe. El electricista matriculado desconecta el horno y el anafe.</li>
<li>El gasista cierra y desconecta el gas, el plomero la pileta, y cada uno marca en la pared por dónde pasan sus caños y cables. El marmolero levanta los granitos.</li>
<li><b>Con la pared libre, pasá un detector de caños y cables</b> por donde van los tornillos: a 83 cm del piso para los bajo mesada; a 73, a 198 y a 208 cm para la columna. Con los muebles puestos ya no llega. Marcá lo que encuentres. Si algo coincide con un tornillo, corré el tornillo; en la columna, corré igual los agujeros de H21.</li>
<li>Pasá dos manos de pintura asfáltica en el canto del zócalo que toca el piso y dejá secar. Hacelo afuera o con las ventanas abiertas, sin ninguna llama, piloto ni chispa cerca: los vapores suelen ser inflamables.</li>
<li>Presentá primero el esquinero (Q), después el bajo anafe (A) y al final el bajo pileta (P). Nivelá con cuñas de fenólico debajo de los zócalos, hasta que los tres queden a 88 cm.</li>
<li>Uní Q con A con 4 tornillos 4 × 30, de lateral a lateral.</li>
<li>Fijá a la pared por el travesaño de atrás: 3 tornillos 5 × 80 en P, 3 en Q y 4 en A. Mecha de 8 a través de la madera, tarugo, y tornillo con arandela. Poné un taquito entre la pared y el mueble para no doblar el travesaño: 13 mm en P, 5 en Q y A. No agujerees donde marcaste caños o cables, ni en la línea de un toma o de una llave de gas.</li>
<li>Ajustá el tapajuntas entre P y Q con la lijadora y atornillalo.</li>
<li>Columna del horno: 4 tornillos 5 × 80 a la medianera, dos en cada travesaño de atrás, <b>antes</b> de poner el horno, a 14 y a 54 cm del costado izquierdo. Los de abajo (H8) se ponen desde el compartimento de las puertas. Los de arriba (H7), por los dos agujeros de 20 de H21, con mecha y punta largas; después tapalos por adelante con cinta de aluminio. No los aprietes hasta doblar el travesaño: atrás hay 5 mm de aire. Sumá las dos escuadras de arriba, a 4 cm del costado izquierdo y a 6 del derecho, con tornillos de 16 mm como máximo en la tapa. Todo eso está para que no se venga hacia adelante si alguien se apoya en la puerta abierta del horno, así que verificá que los tarugos agarren firme.</li>
<li>Granitos sobre cordones de silicona neutra; primero el de la pileta. La junta entre los dos cae sobre la viga de Q.</li>
<li>Bacha y anafe en su lugar. Los conectan el plomero y el gasista matriculados.</li>
<li>Horno: lo entra y lo conecta el electricista matriculado, con toma a tierra, disyuntor diferencial y un circuito que aguante su consumo. El enchufe o la llave tiene que quedar a mano, en el bajo mesada de al lado o en la alacena, nunca atrapado detrás del horno. Si es a gas, también interviene el gasista.</li>
<li><b>Atornillá el horno a la columna antes de usarlo o de abrirle la puerta.</b> Va por los agujeros de su marco a los dos rellenos (H10), con los tornillos del fabricante y guía de Ø2,5 marcada con el horno en su lugar. Que no entren más de 16 mm en la madera, así no asoman por atrás. Suelto, se puede venir hacia adelante con peso en la puerta.</li>
<li>Puertas y regulación de bisagras. Los matriculados reconectan gas, agua y electricidad, y prueban antes de que uses nada.</li>
</ol>
<div class="ojo"><h3>Gas y calor</h3><p>El fenólico es combustible. Respetá las distancias y la ventilación que piden los manuales del anafe y del horno, y no tapes ninguna rejilla de ventilación: ni las dos del zócalo de la columna, ni la ranura de arriba. No apoyes nada encima de esa ranura. No guardes aerosoles, trapos ni productos inflamables debajo del anafe. Que el gasista vea el bajo anafe armado antes de conectar.</p></div></section>

<section id="cajones"><h2>Cuando quieras los cajones</h2>
<p>El compartimento de la derecha del bajo anafe, junto al horno, ya está preparado. Tiene 398 mm libres por dentro y 540 de fondo. Ese día sacás la puerta 3 y el estante corto, y ponés tres cajones con correderas telescópicas de 450 o 500 mm. La caja del cajón va de 372 mm de ancho, porque las correderas ocupan 13 por lado. No hay que tocar el resto del mueble ni el granito.</p></section>
</main></body></html>
"""
