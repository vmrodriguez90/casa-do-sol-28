#!/usr/bin/env python3
"""
Genera vista/index.html: la misma página con la capa Electricidad prendida,
para publicarla como artifact de Claude. Ahí se puede editar el relevamiento
(luces, enchufes, teclas, qué prende cada una, circuitos) y se guarda en la
base de datos del artifact, que Claude también lee y escribe desde el chat.
Sin esa base (fuera de Claude), la vista queda en solo lectura.

    python3 tools/vista_artifact.py

La vista usa los mismos app.js, styles.css, data/ y planos/ del repo; solo
cambia index.html. vista/ está en .gitignore.

Para traer lo cargado en el artifact a data/electrica.json, pedíselo a Claude:
lo lee de la base (puntos/, circuitos/ y meta/general) y arma el archivo.
"""
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TITULO = "Casa do Sol · Relevamiento eléctrico"
BUSQUEDA = ("Plano interactivo de una casa de dos plantas con la instalación eléctrica dibujada sobre cada ambiente: "
            "luces, enchufes, teclas y circuitos del tablero. Se toca un punto para ver qué es, dónde está y qué tecla lo prende. "
            "Parecido a un plano eléctrico de obra.")
INICIO = {
    "nube": True,
    "capas": {"electrica": True, "desagues": False, "agua": False, "proyectos": False, "cotas": False,
              "muebles": True, "etiquetas": True, "exterior": True, "pdf": False},
}


def main():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    html = html.replace("<!doctype html>", "<!DOCTYPE html>", 1)
    html = html.replace("<title>Casa do Sol</title>",
                        f'<title>{TITULO}</title>\n  <meta name="claude:search" content="{BUSQUEDA}">', 1)
    html = html.replace('<script src="app.js"></script>',
                        f"<script>window.CDS_INICIO = {json.dumps(INICIO)};</script>\n  <script src=\"app.js\"></script>", 1)
    assert "CDS_INICIO" in html and "claude:search" in html, "index.html cambió: revisar los reemplazos"
    destino = RAIZ / "vista" / "index.html"
    destino.parent.mkdir(exist_ok=True)
    destino.write_text(html, encoding="utf-8")
    print(destino.relative_to(RAIZ))


if __name__ == "__main__":
    main()
