#!/usr/bin/env python3
"""Despiece, perforaciones y planos de corte de los muebles de cocina en fenólico.

Cada mueble se define como un conjunto de cajas en 3D (mm). Las perforaciones no se
escriben a mano: salen de las uniones («esta pieza atornilla contra el canto de aquella»),
y el script controla que ninguna pieza se superponga y que ningún tornillo choque con otro.

    python3 tools/cortes_cocina.py        → escribe cocina-cortes.html

Para cambiar una medida (ancho de un módulo, alto, espesor real de la placa) se edita la
sección MEDIDAS y se vuelve a correr.

Ejes de cada mueble: X de izquierda a derecha mirándolo de frente, Y de la pared hacia
adelante, Z hacia arriba desde la cara de abajo del piso del mueble.
"""
import math
import random
from collections import OrderedDict
from pathlib import Path

from cortes_cocina_pagina import escribir

# ---------------------------------------------------------------- MEDIDAS
E = 18                    # espesor del fenólico de los muebles (medir la placa real)
EF = 8                    # espesor del fenólico de los fondos
PLACA = (2200, 1600)      # medida publicada por Gabarain: 18x220x160
KERF = 4                  # lo que se come el disco, con margen
REFILE = 5                # lo que se descarta en cada borde de la placa
ALTO = 780                # alto del cuerpo del bajo mesada
FONDO = 540               # fondo del cuerpo (sin puerta ni placa trasera)
ZOCALO = 95               # tiras del zócalo; + 5 de cuñas = 100
RETIRO = 50               # retiro del zócalo para la punta del pie
LUZ = 3                   # luz entre puertas
ANCHO_PILETA, ANCHO_ESQUINERO, ANCHO_ANAFE = 1000, 975, 1275
CIEGO = 615               # parte ciega del esquinero, tapada por el mueble de la pileta
HORNO_ANCHO, HORNO_FONDO, HORNO_ALTO = 680, 575, 1950
NICHO_Z, NICHO_ALTO, NICHO_ANCHO = 750, 600, 564
# Aire del horno: entra por el zócalo, sube por atrás y sale por la tapa
RANURA_X, RANURA_Y = (90, 590), (25, 75)      # ranura del piso y de la tapa, desde la izquierda y desde atrás
REJILLA_X, REJILLA_Z = ((30, 320), (360, 650)), (-78, -30)   # dos ventanas en la tira de adelante del zócalo
PERNOS_H = (140, 450)     # soportes de los estantes de la columna, desde atrás
PARED_X = (140, 540)      # tornillos de la columna a la pared, desde la izquierda, en los dos travesaños de atrás
CONDUCTO = 77             # desde acá hacia adelante empieza la placa que separa el conducto de la alacena
CHICA = 150               # por debajo de este ancho, el pedazo no se corta con la circular de mano

TOL = 1.6                 # juego máximo para considerar que dos piezas se tocan


class Pieza:
    def __init__(self, nombre, x, y, z, clase="cuerpo", nota="", bisagra=None):
        self.nombre, self.clase, self.nota, self.bisagra = nombre, clase, nota, bisagra
        self.lo = (x[0], y[0], z[0])
        self.hi = (x[1], y[1], z[1])
        dims = [self.hi[i] - self.lo[i] for i in range(3)]
        self.eje = dims.index(min(dims))
        self.esp = dims[self.eje]
        self.planos = [i for i in range(3) if i != self.eje]
        self.agujeros = []          # (u, v, tipo)
        self.calados = []           # (u0, v0, u1, v1): ventanas hechas con caladora

    def dim(self, i):
        return self.hi[i] - self.lo[i]

    @property
    def medida(self):
        a, b = (self.dim(i) for i in self.planos)
        return max(a, b), min(a, b)

    def calar(self, *rangos):
        """Ventana pasante; un rango por eje del mueble (None en el del espesor)."""
        (a, b), (c, d) = (rangos[i] for i in self.planos)
        i, j = self.planos
        self.calados.append((a - self.lo[i], c - self.lo[j], b - self.lo[i], d - self.lo[j]))

    def agujero(self, punto, tipo, cara="adentro"):
        self.agujeros.append(tuple(round(punto[i] - self.lo[i], 1) for i in self.planos) + (tipo, cara))


class Mueble:
    def __init__(self, codigo, nombre, donde):
        self.codigo, self.nombre, self.donde = codigo, nombre, donde
        self.piezas, self.tornillos, self.uniones = [], [], []
        self.pasos, self.avisos = [], []

    def __call__(self, nombre, x, y, z, **k):
        p = Pieza(nombre, x, y, z, **k)
        self.piezas.append(p)
        return p

    def unir(self, a, b, largo=40, corrido=0, n=None, borde=50, paso=180, filas=1, tipo="t4"):
        """Atornilla la pieza a (agujero pasante) contra la pieza b (agujero guía)."""
        e = a.eje
        if abs(a.hi[e] - b.lo[e]) <= TOL:
            sentido, cabeza, cara = 1, a.lo[e], a.hi[e]
        elif abs(b.hi[e] - a.lo[e]) <= TOL:
            sentido, cabeza, cara = -1, a.hi[e], a.lo[e]
        else:
            raise SystemExit(f"{self.codigo}: «{a.nombre}» no toca a «{b.nombre}»")
        rect = {i: (max(a.lo[i], b.lo[i]), min(a.hi[i], b.hi[i])) for i in a.planos}
        for i, (p, q) in rect.items():
            if q - p < 8:
                raise SystemExit(f"{self.codigo}: «{a.nombre}» y «{b.nombre}» casi no se tocan")
        largo_i, corto_i = sorted(a.planos, key=lambda i: rect[i][0] - rect[i][1])
        p, q = rect[largo_i]
        tramo = q - p
        bd = min(borde, tramo * 0.25)
        if n is None:
            n = max(2, math.ceil((tramo - 2 * bd) / paso) + 1)
        us = [p + bd + corrido + k * (tramo - 2 * bd) / (n - 1) for k in range(n)] if n > 1 else [(p + q) / 2 + corrido]
        p2, q2 = rect[corto_i]
        vs = [(p2 + q2) / 2] if filas == 1 else [p2 + (q2 - p2) * (k + 0.5) / filas for k in range(filas)]
        for u in us:
            for v in vs:
                pt = [0, 0, 0]
                pt[largo_i], pt[corto_i], pt[e] = u, v, cabeza
                fin = list(pt)
                fin[e] = cabeza + sentido * largo
                if (b.hi[e] - fin[e]) * sentido < -0.01 and sentido > 0 or sentido < 0 and fin[e] < b.lo[e] - 0.01:
                    raise SystemExit(f"{self.codigo}: el tornillo de «{a.nombre}» atraviesa «{b.nombre}»")
                a.agujero(pt, tipo, self.cara(a, sentido))
                self.tornillos.append((tuple(pt), tuple(fin), a.nombre, b.nombre, largo))
        self.uniones.append((a, b, len(us) * len(vs), largo))

    def cara(self, a, sentido):
        """De qué lado de la pieza entra la cabeza del tornillo (y se avellana)."""
        if a.eje == 2:
            return "de abajo" if sentido > 0 else "de arriba"
        if a.eje == 1:
            return "de atrás" if sentido > 0 else "de adelante"
        if a.nombre.startswith("Lateral"):
            return "de afuera"
        if a.nombre.startswith(("Apoyo", "Listón")):
            return "de adentro" if a.nombre.startswith("Apoyo") else "de afuera"
        return "izquierda" if sentido > 0 else "derecha"

    def pernos(self, piezas, ys, zs):
        """Agujeros de 5 mm para los soportes de estante. En una división van pasantes."""
        for p in piezas:
            for y in ys:
                for z in zs:
                    p.agujero((0, y, z), "s5", "pasante" if p.nombre == "División" else "de adentro")

    def bisagras(self, puerta, lateral, lado, zs):
        """Cazoletas de 35 en la puerta y agujeros de la base en el lateral."""
        for z in zs:
            x = puerta.lo[0] + 22.5 if lado == "izq" else puerta.hi[0] - 22.5
            s = 1 if lado == "izq" else -1
            puerta.agujero((x, 0, z), "c35", "de adentro")
            for dz in (-22.5, 22.5):
                puerta.agujero((x + s * 9.5, 0, z + dz), "g2", "de adentro")
            for dz in (-16, 16):
                lateral.agujero((0, lateral.hi[1] - 37, z + dz), "g2", "izquierda" if lateral.nombre == "División" else "de adentro")

    def tirador(self, puerta, libre, z):
        x = puerta.lo[0] + 65 if libre == "izq" else puerta.hi[0] - 65
        puerta.agujero((x, 0, z), "d35", "pasante")

    # ------------------------------------------------------------ controles
    def controlar(self):
        errores = []
        for i, a in enumerate(self.piezas):
            for b in self.piezas[i + 1:]:
                if all(min(a.hi[k], b.hi[k]) - max(a.lo[k], b.lo[k]) > 0.05 for k in range(3)):
                    errores.append(f"se superponen «{a.nombre}» y «{b.nombre}»")
            for u, v, t, _ in a.agujeros:
                L = [a.dim(k) for k in a.planos]
                r = {"c35": 17.5, "d35": 17.5, "a20": 10}.get(t, 2.5)
                if min(u, v, L[0] - u, L[1] - v) < r + 4:
                    errores.append(f"agujero {t} muy al borde en «{a.nombre}» ({u}, {v})")
            for m, h in enumerate(a.agujeros):
                for g in a.agujeros[m + 1:]:
                    d = math.dist(h[:2], g[:2])
                    if d < (24 if "c35" in (h[2], g[2]) else 9):
                        errores.append(f"agujeros a {d:.0f} mm en «{a.nombre}»: {h} {g}")
            L = [a.dim(k) for k in a.planos]
            for u0, v0, u1, v1 in a.calados:
                if min(u0, v0, L[0] - u1, L[1] - v1) < 12:
                    errores.append(f"calado muy al borde en «{a.nombre}»")
                for u, v, t, _ in a.agujeros:
                    if u0 - 8 < u < u1 + 8 and v0 - 8 < v < v1 + 8:
                        errores.append(f"agujero {t} encima de un calado en «{a.nombre}» ({u}, {v})")
                for p, q, *_ in self.tornillos:      # tampoco puede asomar un tornillo de canto
                    for k in range(21):
                        x = [p[n] + (q[n] - p[n]) * k / 20 - a.lo[n] for n in range(3)]
                        i, j = a.planos
                        if -0.1 <= x[a.eje] <= a.esp + 0.1 and u0 - 5 < x[i] < u1 + 5 and v0 - 5 < x[j] < v1 + 5:
                            errores.append(f"tornillo asoma en el calado de «{a.nombre}»: {p}")
                            break
        for i, s in enumerate(self.tornillos):
            for t in self.tornillos[i + 1:]:
                if dist_segmentos(s[0], s[1], t[0], t[1]) < 5.5:
                    errores.append(f"chocan tornillos {s[2]}→{s[3]} y {t[2]}→{t[3]} en {s[0]}")
        # un tornillo no puede asomar dentro de una pieza ajena ni quedar en el aire
        for a, b, *_ in self.tornillos:
            medio = [(a[k] * 0.1 + b[k] * 0.9) for k in range(3)]
            if not any(all(p.lo[k] - 0.1 <= medio[k] <= p.hi[k] + 0.1 for k in range(3)) for p in self.piezas):
                errores.append(f"tornillo al aire en {a}")
        return errores


def dist_segmentos(p1, q1, p2, q2):
    mejor = 1e9
    for i in range(21):
        a = [p1[k] + (q1[k] - p1[k]) * i / 20 for k in range(3)]
        d = [q2[k] - p2[k] for k in range(3)]
        t = max(0, min(1, sum((a[k] - p2[k]) * d[k] for k in range(3)) / sum(x * x for x in d)))
        mejor = min(mejor, math.dist(a, [p2[k] + d[k] * t for k in range(3)]))
    return mejor


# ---------------------------------------------------------------- MUEBLES
PZ = (2, 772)             # alto de las puertas del bajo mesada (770)
Z_BIS = (102, 642)        # bisagras: 100 desde abajo y 130 desde arriba
Z_TIR = 645               # tirador: justo debajo del travesaño
Z_EST = (306, 370, 434)   # tres alturas para el estante


def zocalo(m, W, D, cruces, frente_hasta=None):
    y1 = D - RETIRO
    f = m("Zócalo, tira de adelante", (0, frente_hasta or W), (y1 - E, y1), (-ZOCALO, 0), clase="zócalo")
    r = m("Zócalo, tira de atrás", (0, W), (0, E), (-ZOCALO, 0), clase="zócalo")
    cs = [m("Zócalo, travesaño", (x, x + E), (E, y1 - E), (-ZOCALO, 0), clase="zócalo") for x in cruces]
    for c in cs:
        m.unir(f, c, borde=22)
        m.unir(r, c, borde=22)
    return f, r


def cuerpo(m, W, D=FONDO, H=ALTO):
    piso = m("Piso", (0, W), (0, D), (0, E))
    izq = m("Lateral izquierdo", (0, E), (0, D), (E, H))
    der = m("Lateral derecho", (W - E, W), (0, D), (E, H))
    m.unir(piso, izq)
    m.unir(piso, der)
    return piso, izq, der


def travesanio(m, nombre, x, atras, a, b, D=FONDO, z=(ALTO - 100, ALTO), corrido=0):
    y = (0, E) if atras else (D - E, D)
    t = m(nombre, x, y, z)
    m.unir(a, t, borde=25, corrido=corrido)
    m.unir(b, t, borde=25, corrido=corrido)
    return t


def parante(m, x, piso, frente):
    """Parante detrás del encuentro de dos puertas: parte la luz del travesaño que sostiene el granito."""
    p = m("Parante", (x - 30, x + 30), (FONDO - E, FONDO), (E, ALTO - 100))
    t = m("Refuerzo del parante", (x - 30, x + 30), (FONDO - 2 * E, FONDO - E), (600, 720))
    m.unir(piso, p, borde=15)
    m.unir(t, p, largo=30, n=2, borde=20, filas=1)
    m.unir(t, frente, largo=30, n=2, borde=20, filas=1)


def pileta():
    W = ANCHO_PILETA
    m = Mueble("P", "Bajo pileta", "Pared del fondo, entre la heladera y el rincón")
    piso, izq, der = cuerpo(m, W)
    x = (E, W - E)
    fr = travesanio(m, "Travesaño de adelante", x, False, izq, der)
    travesanio(m, "Travesaño de atrás, arriba", x, True, izq, der)
    travesanio(m, "Travesaño de atrás, abajo", x, True, izq, der, z=(E, E + 100))
    parante(m, W / 2, piso, fr)
    f, r = zocalo(m, W, FONDO, (0, W / 2 - 9, W - E), frente_hasta=1130)
    m.unir(piso, f, borde=120, paso=300)
    m.unir(piso, r, borde=120, paso=300)
    a = (W - 2 * LUZ) / 2
    y = (FONDO + 2, FONDO + 2 + E)
    p1 = m("Puerta izquierda", (1.5, 1.5 + a), y, PZ, clase="frente", bisagra="izq")
    p2 = m("Puerta derecha", (W - 1.5 - a, W - 1.5), y, PZ, clase="frente", bisagra="der")
    m.bisagras(p1, izq, "izq", Z_BIS)
    m.bisagras(p2, der, "der", Z_BIS)
    m.tirador(p1, "der", Z_TIR)
    m.tirador(p2, "izq", Z_TIR)
    l = m("Listón del tapajuntas", (W, W + E), (FONDO - 40, FONDO), (40, 740))
    m.unir(der, l, largo=30, n=4, corrido=0)
    t = m("Tapajuntas del rincón", (W + 1, W + 63), (FONDO, FONDO + E), PZ, clase="frente",
          nota="Se ajusta en obra: tapa el hueco entre este mueble y el esquinero")
    m.unir(t, l, n=4, corrido=30)
    return m


def esquinero():
    W = ANCHO_ESQUINERO
    m = Mueble("Q", "Esquinero", "Rincón, contra la medianera")
    piso, izq, der = cuerpo(m, W)
    x = (E, W - E)
    fr = travesanio(m, "Travesaño de adelante", x, False, izq, der)
    at = travesanio(m, "Travesaño de atrás", x, True, izq, der)
    j1 = m("Viga de la junta", (567, 585), (E, FONDO - E), (ALTO - 100, ALTO))
    j2 = m("Viga de la junta", (585, 603), (E, FONDO - E), (ALTO - 100, ALTO))
    m.unir(j1, j2, largo=30, n=4)
    for j, c in ((j1, -8), (j2, 8)):
        m.unir(fr, j, borde=25, corrido=c)
        m.unir(at, j, borde=25, corrido=c)
    f, r = zocalo(m, W, FONDO, (0, W / 2 - 9, W - E))
    m.unir(piso, f, borde=120, paso=300)
    m.unir(piso, r, borde=120, paso=300)
    fondo = m("Fondo", (0, W), (-EF, 0), (0, ALTO), clase="fondo")
    for b in (piso, izq, der):
        m.unir(fondo, b, largo=25, tipo="t3", corrido=14)
    m.unir(fondo, at, largo=25, tipo="t3", n=5, borde=90)
    ciego = m("Frente ciego", (0, CIEGO), (FONDO, FONDO + E), PZ, clase="frente")
    m.unir(ciego, piso, n=4, corrido=20)
    m.unir(ciego, izq, n=5, corrido=10)
    m.unir(ciego, fr, largo=30, n=3, borde=110)
    p = m("Puerta", (CIEGO + 2, W - 1.5), (FONDO + 2, FONDO + 2 + E), PZ, clase="frente", bisagra="der")
    m.bisagras(p, der, "der", Z_BIS)
    m.tirador(p, "izq", Z_TIR)
    m.pernos((izq, der), (60, 420), Z_EST)
    m("Estante", (E + 1, W - E - 1), (0, 480), (Z_EST[1] + 3, Z_EST[1] + 3 + E), clase="estante",
      nota="Se pone antes que el fondo: por la puerta no entra")
    return m


def anafe():
    W = ANCHO_ANAFE
    m = Mueble("A", "Bajo anafe", "Medianera, entre el esquinero y el horno")
    piso, izq, der = cuerpo(m, W)
    dx = W * 2 / 3 - 9
    div = m("División", (dx, dx + E), (0, FONDO), (E, ALTO))
    m.unir(piso, div)
    x1, x2 = (E, dx), (dx + E, W - E)
    f1 = travesanio(m, "Travesaño de adelante, largo", x1, False, izq, div, corrido=-7)
    travesanio(m, "Travesaño de adelante, corto", x2, False, div, der, corrido=7)
    t1 = travesanio(m, "Travesaño de atrás, largo", x1, True, izq, div, corrido=-7)
    t2 = travesanio(m, "Travesaño de atrás, corto", x2, True, div, der, corrido=7)
    parante(m, W / 3, piso, f1)
    f, r = zocalo(m, W, FONDO, (0, W / 3 - 9, dx, W - E))
    m.unir(piso, f, borde=120, paso=300)
    m.unir(piso, r, borde=120, paso=300)
    fondo = m("Fondo", (0, W), (-EF, 0), (0, ALTO), clase="fondo")
    for b in (piso, izq, div, der):
        m.unir(fondo, b, largo=25, tipo="t3", corrido=14 if b is piso else 0)
    m.unir(fondo, t1, largo=25, tipo="t3", n=4, borde=90)
    m.unir(fondo, t2, largo=25, tipo="t3", n=2, borde=90)
    a = W / 3 - LUZ
    y = (FONDO + 2, FONDO + 2 + E)
    ps = [m(n, (k * W / 3 + 1.5, k * W / 3 + 1.5 + a), y, PZ, clase="frente", bisagra=b)
          for k, (n, b) in enumerate((("Puerta 1", "izq"), ("Puerta 2", "der"), ("Puerta 3", "der")))]
    m.bisagras(ps[0], izq, "izq", Z_BIS)
    m.bisagras(ps[1], div, "der", Z_BIS)
    m.bisagras(ps[2], der, "der", Z_BIS)
    m.tirador(ps[0], "der", Z_TIR)
    m.tirador(ps[1], "izq", Z_TIR)
    m.tirador(ps[2], "izq", Z_TIR)
    m.pernos((izq, div, der), (60, 420), Z_EST)
    ze = (Z_EST[1] + 3, Z_EST[1] + 3 + E)
    m("Estante largo", (x1[0] + 1, x1[1] - 1), (0, 480), ze, clase="estante")
    m("Estante corto", (x2[0] + 1, x2[1] - 1), (0, 480), ze, clase="estante",
      nota="Se saca el día que quieras poner los cajones")
    return m


def columna():
    W, D, H = HORNO_ANCHO, HORNO_FONDO, HORNO_ALTO
    m = Mueble("H", "Columna del horno", "Medianera, junto a la pared del lavadero")
    n0, n1 = NICHO_Z, NICHO_Z + NICHO_ALTO
    piso, izq, der = cuerpo(m, W, D, H - E)
    tapa = m("Tapa", (0, W), (0, D), (H - E, H))
    m.unir(tapa, izq)
    m.unir(tapa, der)
    x = (E, W - E)
    eh = m("Estante del horno", x, (50, D), (n0 - E, n0),
           nota="Con el fondo a 50 mm de la pared de atrás: por ahí sube el aire")
    es = m("Techo del horno", x, (50, D), (n1, n1 + E))
    for s in (izq, der):
        m.unir(s, eh)
        m.unir(s, es)
    for s, xs in ((izq, (E, 2 * E)), (der, (W - 2 * E, W - E))):
        a = m("Apoyo del estante", xs, (60, D - 20), (n0 - E - 60, n0 - E))
        m.unir(a, s, largo=30, n=4, corrido=10)
    travesanio(m, "Travesaño de atrás, arriba", x, True, izq, der, D, (H - E - 100, H - E))
    travesanio(m, "Travesaño de atrás, medio", x, True, izq, der, D, (n0 - E - 150, n0 - E - 50))   # más bajo, para no angostar el paso del aire
    tf = travesanio(m, "Travesaño bajo el horno", x, False, izq, der, D, (n0 - E - 80, n0 - E), corrido=0)
    m.unir(eh, tf, borde=60)
    lado = (W - 2 * E - NICHO_ANCHO) / 2
    for s, xs, xt in ((izq, (E, E + lado), (0, 41)), (der, (W - E - lado, W - E), (W - 41, W))):
        r = m("Relleno del nicho", xs, (D - E, D), (n0, n1))
        m.unir(s, r, n=4)
        c = m("Tapacanto del nicho", xt, (D, D + E), (n0, n1), clase="frente")
        m.unir(c, r, largo=30, n=4, borde=70)
    f, r = zocalo(m, W, D, (0, W / 2 - 9, W - E))
    m.unir(piso, r, borde=120, n=4)
    m.unir(piso, f, n=1, corrido=-W / 2 + 25)      # los tornillos caen en la madera que queda a los lados de las rejillas
    m.unir(piso, f, n=1, corrido=W / 2 - 25)
    m.unir(piso, f, n=1, largo=30)
    for x01 in REJILLA_X:
        f.calar(x01, None, REJILLA_Z)
    f.nota = "Dos ventanas con rejilla: es la entrada de aire del horno"
    piso.calar(RANURA_X, RANURA_Y, None)
    tapa.calar(RANURA_X, RANURA_Y, None)
    piso.nota = "La ranura de atrás deja subir el aire"
    tapa.nota = "La ranura de atrás es la salida del aire caliente; arriba va tejido metálico"
    fa = m("Fondo de abajo", (0, W), (-EF, 0), (0, n0), clase="fondo")
    fb = m("Fondo de arriba", (0, W), (-EF, 0), (n1, H), clase="fondo")
    for b in (piso, izq, der):
        m.unir(fa, b, largo=25, tipo="t3", corrido=14)
    for b in (tapa, izq, der):
        m.unir(fb, b, largo=25, tipo="t3", corrido=14)
    a = W / 2 - LUZ
    y = (D + 2, D + 2 + E)
    for (z0, z1), que in (((2, n0 - 8), "de abajo"), ((n1 + 6, H - 4), "de arriba")):
        bis = (z0 + 100, z1 - 140)
        tz = z1 - 150 if que == "de abajo" else z0 + 90
        for n, lat, xd, b, l in (("izquierda", izq, 1.5, "izq", "der"), ("derecha", der, W / 2 + 1.5, "der", "izq")):
            p = m(f"Puerta {que}, {n}", (xd, xd + a), y, (z0, z1), clase="frente", bisagra=b)
            m.bisagras(p, lat, b, bis)
            m.tirador(p, l, tz)
    m.pernos((izq, der), PERNOS_H, (266, 330, 394, 1536, 1600, 1664))
    for z in (333, 1603):
        m("Estante", (E + 1, W - E - 1), (CONDUCTO + E + 2, 500), (z, z + E), clase="estante")
    fc = m("Fondo del conducto", x, (CONDUCTO, CONDUCTO + E), (n1 + E, H - E),
           nota="Separa lo que guardás del aire caliente que sube por atrás. Por los dos agujeros pasan la mecha y la punta largas que fijan H7 a la pared")
    for px in PARED_X:       # a la altura del medio del travesaño de atrás, que queda tapado por esta placa
        fc.agujero((px, 0, H - E - 50), "a20", "pasante")
    tp = m("Tope del conducto", x, (CONDUCTO, CONDUCTO + E), (E, E + 100),
           nota="No deja que lo guardado tape la ranura del piso")
    for s in (izq, der):
        m.unir(s, fc, n=4)
        m.unir(s, tp, n=2, borde=25)
    return m


def isla():
    """Diseño ya aprobado («Isla de cocina con ruedas y tapa de granito»), con el corte rehecho para 2200 × 1600."""
    m = Mueble("I", "Isla con ruedas", "Se arma aparte; tapa de granito de la barra")
    W, D = 1300, 600
    piso = m("Piso", (0, W), (0, D), (0, E))
    tapa = m("Tapa", (0, W), (0, D), (716, 734))
    izq = m("Lateral izquierdo", (0, E), (0, D), (E, 716))
    der = m("Lateral derecho", (W - E, W), (0, D), (E, 716))
    fondo = m("Fondo", (E, W - E), (0, E), (E, 716))
    div = m("División", (641, 659), (E, D), (E, 716))
    for h in (piso, tapa):
        for b, c in ((izq, 0), (der, 0), (div, 0)):
            m.unir(h, b, corrido=c)
        m.unir(h, fondo, borde=80, paso=160)
    for s in (izq, der):
        m.unir(s, fondo, corrido=22, paso=150)
    m.unir(fondo, div, corrido=-20, paso=150)
    for x0, lat, c in ((E, izq, -9), (659, der, 9)):
        lado = "izquierdo" if x0 == E else "derecho"
        at = m("Listón del lastre", (x0 + 1, x0 + 622), (E, 2 * E), (E, 148))
        ad = m("Listón del lastre", (x0 + 1, x0 + 622), (D - E, D), (E, 148))
        m.unir(piso, at, n=3, borde=110)
        m.unir(piso, ad, n=3, borde=110)
        for t in (at, ad):
            m.unir(lat, t, n=1, corrido=25)
            m.unir(div, t, n=1, corrido=c - 15)
        pi = m("Piso interior", (x0 + 1, x0 + 622), (E, D), (148, 166), nota="Sin cola: se tiene que poder sacar")
        m.unir(pi, at, n=3, borde=70)
        m.unir(pi, ad, n=3, borde=70)
        es = m("Estante", (x0, x0 + 623), (E, 518), (432, 450), clase="estante")
        m.unir(lat, es, n=4, corrido=0)
        m.unir(div, es, n=4, corrido=c)
        m.unir(fondo, es, n=4)
    for x in (0, W - 120):
        for y in (0, D - 120):
            t = m("Taco de rueda", (x, x + 120), (y, y + 120), (-E, 0))
            sx = 1 if x == 0 else -1
            sy = 1 if y == 0 else -1
            cx, cy = x + 60, y + 60
            for px, py in ((cx + sx * 42, cy - 36), (cx + sx * 42, cy + 8 * sy), (cx - 8 * sx, cy + sy * 42), (cx + 8 * sx + sx * 12, cy + sy * 42)):
                pt = (px, py, -E)
                t.agujero(pt, "t4", "de abajo")
                m.tornillos.append((pt, (px, py, -E + 30), t.nombre, piso.nombre, 30))
            m.uniones.append((t, piso, 4, 30))
    return m


# ---------------------------------------------------------------- PLANO DE CORTE
def acomodar(piezas, intentos=6000, semilla=7, base=None):
    """Corte guillotina: cada corte va de lado a lado del pedazo, como con sierra circular y guía."""
    W, H = PLACA[0] - 2 * REFILE, PLACA[1] - 2 * REFILE
    rnd = random.Random(semilla)
    mejor = None
    area = sum(p["l"] * p["a"] for p in piezas)
    minimo = 1 if base else math.ceil(area / (W * H))
    for it in range(intentos):
        orden = list(piezas)
        if it % 3 == 0:
            orden.sort(key=lambda p: -(p["l"] * p["a"]) * rnd.uniform(0.7, 1.3))
        elif it % 3 == 1:
            orden.sort(key=lambda p: (-p["a"] * rnd.uniform(0.85, 1.15), -p["l"]))
        else:
            orden.sort(key=lambda p: (-p["l"] * rnd.uniform(0.85, 1.15), -p["a"]))
        regla = rnd.choice(("corto", "largo", "area"))
        placas = [{"libres": list(base["libres"]), "puestas": list(base["puestas"])}] if base else []
        for p in orden:
            cand = None
            for k, pl in enumerate(placas):
                for n, (x, y, w, h) in enumerate(pl["libres"]):
                    for l, a, g in ((p["l"], p["a"], False), (p["a"], p["l"], True)):
                        if g and p["veta"]:
                            continue
                        if l <= w and a <= h:
                            pts = (min(w - l, h - a), max(w - l, h - a)) if regla == "corto" else \
                                  (h - a, w - l) if regla == "largo" else (w * h - l * a, 0)
                            if cand is None or (k, pts) < cand[0]:
                                cand = ((k, pts), pl, n, l, a, g)
            if cand is None:
                pl = {"libres": [(0, 0, W, H)], "puestas": []}
                placas.append(pl)
                l, a, g = p["l"], p["a"], False
                if a <= W and l <= H and not p["veta"] and rnd.random() < 0.25:
                    l, a, g = a, l, True
                cand = (None, pl, 0, l, a, g)
            _, pl, n, l, a, g = cand
            x, y, w, h = pl["libres"].pop(n)
            pl["puestas"].append(dict(p, x=x, y=y, w=l, h=a, girada=g))
            der, arr = w - l - KERF, h - a - KERF
            horizontal = (h - a) < (w - l) if rnd.random() < 0.8 else (h - a) >= (w - l)
            if horizontal:      # el corte largo es vertical
                if der > 0:
                    pl["libres"].append((x + l + KERF, y, der, h))
                if arr > 0:
                    pl["libres"].append((x, y + a + KERF, l, arr))
            else:
                if arr > 0:
                    pl["libres"].append((x, y + a + KERF, w, arr))
                if der > 0:
                    pl["libres"].append((x + l + KERF, y, der, a))
        # menos placas; después, que la última quede lo más vacía posible y con el sobrante en un solo pedazo
        ult = sum(q["w"] * q["h"] for q in placas[-1]["puestas"])
        nota = (len(placas), ult - max([w * h for _, _, w, h in placas[-1]["libres"]] + [0]))
        if mejor is None or nota < mejor[0]:
            mejor = (nota, placas)
        if len(placas) == minimo and it > 3000:
            break
    placas = mejor[1]
    for pl in placas:
        pl["cortes"] = secuencia(pl["puestas"], (0, 0, W, H))
        pl["uso"] = sum(q["w"] * q["h"] for q in pl["puestas"]) / (PLACA[0] * PLACA[1])
    return placas


def secuencia(puestas, zona):
    """Reconstruye los cortes de lado a lado, en el orden en que hay que hacerlos."""
    cortes = []

    def partir(ps, z):
        x, y, w, h = z
        if not ps:
            return
        # las piezas se arriman al borde desde donde se mide
        dx, dy = x - min(p["x"] for p in ps), y - min(p["y"] for p in ps)
        for p in ps:
            p["x"] += dx
            p["y"] += dy
        # primero se saca lo que sobra: así el pedazo que se sostiene es siempre el más grande posible
        usado_x, usado_y = max(p["x"] + p["w"] for p in ps) - x, max(p["y"] + p["h"] for p in ps) - y
        if h - usado_y > 0.5:
            cortes.append(("h", y + usado_y, x, x + w, usado_y, min(w, h) < CHICA))
            h = usado_y
        if w - usado_x > 0.5:
            cortes.append(("v", x + usado_x, y, y + h, usado_x, min(w, h) < CHICA))
            w = usado_x
        if len(ps) == 1:
            return
        op = []
        for eje, o, t, d in (("v", "x", "w", w), ("h", "y", "h", h)):
            ini = x if eje == "v" else y
            for c in sorted({p[o] + p[t] for p in ps}):
                a = [p for p in ps if p[o] + p[t] <= c + 0.01]
                b = [p for p in ps if p[o] >= c + KERF - 0.01]
                if b and len(a) + len(b) == len(ps):
                    op.append((h if eje == "v" else w, eje, c, a, b))
        if not op:
            raise SystemExit("plano de corte sin corte de lado a lado")
        _, eje, c, a, b = min(op, key=lambda o: (o[1] != "h", o[2])) if any(o[1] == "h" for o in op) else min(op, key=lambda o: o[2])
        if eje == "v":
            cortes.append(("v", c, y, y + h, c - x, min(w, h) < CHICA))
            partir(a, (x, y, c - x, h))
            partir(b, (c + KERF, y, x + w - c - KERF, h))
        else:
            cortes.append(("h", c, x, x + w, c - y, min(w, h) < CHICA))
            partir(a, (x, y, w, c - y))
            partir(b, (x, c + KERF, w, y + h - c - KERF))

    partir(puestas, zona)
    return cortes


def controlar_placa(pl, n):
    """Ninguna pieza se pisa, todas entran, y ningún corte pasa por encima de una pieza."""
    W, H = PLACA[0] - 2 * REFILE, PLACA[1] - 2 * REFILE
    ps = pl["puestas"]
    for i, p in enumerate(ps):
        if p["x"] < -.01 or p["y"] < -.01 or p["x"] + p["w"] > W + .01 or p["y"] + p["h"] > H + .01:
            raise SystemExit(f"placa {n}: {p['codigo']} se sale")
        if sorted((p["w"], p["h"])) != sorted((p["l"], p["a"])):
            raise SystemExit(f"placa {n}: {p['codigo']} cambió de medida")
        for q in ps[i + 1:]:
            if min(p["x"] + p["w"], q["x"] + q["w"]) - max(p["x"], q["x"]) > .01 - KERF and \
               min(p["y"] + p["h"], q["y"] + q["h"]) - max(p["y"], q["y"]) > .01 - KERF:
                raise SystemExit(f"placa {n}: {p['codigo']} y {q['codigo']} sin lugar para el disco")
        for eje, c, a, b, *_ in pl["cortes"]:
            o, t, o2, t2 = ("y", "h", "x", "w") if eje == "h" else ("x", "w", "y", "h")
            if min(c + KERF, p[o] + p[t]) - max(c, p[o]) > .01 and min(b, p[o2] + p[t2]) - max(a, p[o2]) > .01:
                raise SystemExit(f"placa {n}: el corte a {c} pasa por encima de {p['codigo']}")


# ---------------------------------------------------------------- DESPIECE
def despiece(m):
    """Agrupa las piezas iguales (misma medida y mismos agujeros) y les pone código."""
    grupos = OrderedDict()
    for p in m.piezas:
        dims = tuple(round(p.dim(i), 1) for i in p.planos)
        base = p.nombre.replace(" izquierdo", "").replace(" derecho", "").replace(", izquierda", "").replace(", derecha", "").replace(" izquierda", "").replace(" derecha", "")
        pts = tuple(sorted(p.agujeros)) + tuple(p.calados)
        if p.nombre == "Taco de rueda":
            pts = "taco"
        if p.bisagra:                      # izquierda y derecha son la misma pieza espejada
            pts = tuple(sorted((round(dims[0] - u if p.bisagra == "der" else u, 1), v, t, c) for u, v, t, c in p.agujeros))
        grupos.setdefault((base, dims, p.esp, pts, p.clase), []).append(p)
    out = []
    for n, ((base, dims, esp, _, clase), ps) in enumerate(grupos.items(), 1):
        l, a = ps[0].medida
        nombre = ps[0].nombre if len(ps) == 1 else base
        out.append(dict(codigo=f"{m.codigo}{n}", nombre=nombre, cant=len(ps), l=l, a=a, esp=round(esp), clase=clase,
                        nota=ps[0].nota, pieza=ps[0], piezas=ps))
    return out


def main():
    muebles = [pileta(), esquinero(), anafe(), columna(), isla()]
    for m in muebles:
        errores = m.controlar()
        if errores:
            raise SystemExit(f"{m.nombre}:\n  " + "\n  ".join(errores[:40]))
        m.lista = despiece(m)
        m.kilos = sum(g["cant"] * g["l"] * g["a"] * g["esp"] for g in m.lista) * 550e-9
        print(f"{m.nombre}: {len(m.piezas)} piezas, {len(m.tornillos)} tornillos, {m.kilos:.0f} kg, sin choques")
    def lista(ms, esp, etapa):
        return [dict(codigo=g["codigo"], nombre=g["nombre"], l=g["l"], a=g["a"], etapa=etapa,
                     veta=g["clase"] == "frente")
                for m in ms for g in m.lista if g["esp"] == esp for _ in range(g["cant"])]

    # Las etapas se compran en orden: la isla arranca en el sobrante de la última placa de la L
    L = acomodar(lista(muebles[:3], E, "L"))
    I = acomodar(lista(muebles[4:], E, "I"), base=L[-1])
    H = acomodar(lista(muebles[3:4], E, "H"))
    F = acomodar(lista(muebles, EF, "F"))
    planos = OrderedDict(L=L[:-1] + I[:1], I=I[1:], H=H, F=F)
    todas = [pl for pls in planos.values() for pl in pls]
    for n, pl in enumerate(todas, 1):
        controlar_placa(pl, n)
    if sum(len(pl["puestas"]) for pl in todas) != sum(len(m.piezas) for m in muebles):
        raise SystemExit("faltan o sobran piezas en los planos de corte")
    for k, pls in planos.items():
        print(k, len(pls), "placas", [f"{p['uso']:.0%}" for p in pls])
    salida = Path(__file__).resolve().parent.parent / "cocina-cortes.html"
    escribir(salida, muebles, planos, globals())
    print("→", salida)


if __name__ == "__main__":
    main()
