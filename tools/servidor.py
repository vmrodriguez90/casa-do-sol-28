#!/usr/bin/env python3
"""
Servidor local para ver el sitio, guardar marcas de revisión y el relevamiento eléctrico.

    python3 tools/servidor.py          # http://localhost:8765
    python3 tools/servidor.py --red    # también desde el celular, en la misma red wifi

Sirve la carpeta del repo igual que `python3 -m http.server`, y además expone
una API mínima:

    GET    /api/revision          → lista de marcas
    POST   /api/revision          → crea una marca (JSON en el cuerpo)
    PUT    /api/revision/<id>     → actualiza campos de una marca
    DELETE /api/revision/<id>     → borra una marca
    GET    /api/electrica         → data/electrica.json
    PUT    /api/electrica         → reemplaza data/electrica.json (lo manda la capa Electricidad)

Las marcas se guardan en revision/notas.json, que está en .gitignore: es solo
para iterar en local, no se publica. El relevamiento eléctrico sí va a git:
se escribe en data/electrica.json y se commitea como cualquier otro dato.

Por defecto solo escucha en 127.0.0.1. Con --red escucha en todas las
interfaces para poder relevar desde el celular: cualquiera en esa red puede
leer y escribir esos dos archivos, así que usalo solo en tu wifi de casa.
"""
import json
import socket
import sys
import threading
import uuid
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO = RAIZ / "revision" / "notas.json"
CANDADO = threading.Lock()
CAMPOS_EDITABLES = {"texto", "estado", "respuesta", "rect", "nivel"}
ELECTRICA = RAIZ / "data" / "electrica.json"


def leer():
    if not ARCHIVO.exists():
        return {"_ayuda": "Marcas de revisión dibujadas en el plano. Solo local (no se sube a git).", "notas": []}
    return json.loads(ARCHIVO.read_text(encoding="utf-8"))


def guardar(datos, archivo=ARCHIVO):
    archivo.parent.mkdir(exist_ok=True)
    tmp = archivo.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(archivo)


def electrica_valida(datos):
    """Chequeo mínimo para no pisar el archivo con cualquier cosa."""
    if not isinstance(datos, dict):
        return "se esperaba un objeto JSON"
    for k in ("puntos", "circuitos"):
        if not isinstance(datos.get(k), list):
            return f"falta la lista '{k}'"
    for p in datos["puntos"]:
        if not isinstance(p, dict) or not p.get("id") or not p.get("tipo") or not isinstance(p.get("pos"), list):
            return "hay un punto sin id, tipo o pos"
    return None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(RAIZ), **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _json(self, codigo, cuerpo):
        datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def _ruta(self):
        return self.path.split("?")[0].rstrip("/")

    def _cuerpo(self, limite=200_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limite:
            raise ValueError("cuerpo demasiado grande")
        return json.loads(self.rfile.read(n) or b"{}")

    def _id(self):
        partes = self.path.split("?")[0].rstrip("/").split("/")
        return partes[3] if len(partes) == 4 else None

    def do_GET(self):
        if self._ruta() == "/api/revision":
            with CANDADO:
                return self._json(200, leer())
        if self._ruta() == "/api/electrica":
            with CANDADO:
                return self._json(200, json.loads(ELECTRICA.read_text(encoding="utf-8")))
        return super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0].rstrip("/") != "/api/revision":
            return self._json(404, {"error": "no existe"})
        try:
            nueva = self._cuerpo()
        except ValueError as e:
            return self._json(400, {"error": str(e)})
        if not str(nueva.get("texto", "")).strip() or not isinstance(nueva.get("rect"), list):
            return self._json(400, {"error": "falta texto o rect"})
        ahora = datetime.now().isoformat(timespec="seconds")
        nota = {
            "id": uuid.uuid4().hex[:8],
            "creada": ahora,
            "actualizada": ahora,
            "estado": "abierta",
            "nivel": nueva.get("nivel"),
            "rect": nueva["rect"],
            "texto": nueva["texto"].strip(),
            "contexto": nueva.get("contexto", {}),
            "respuesta": None,
        }
        with CANDADO:
            datos = leer()
            nota["n"] = max([x.get("n", 0) for x in datos["notas"]] + [0]) + 1
            datos["notas"].append(nota)
            guardar(datos)
        return self._json(201, nota)

    def do_PUT(self):
        if self._ruta() == "/api/electrica":
            try:
                datos = self._cuerpo(limite=5_000_000)
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            error = electrica_valida(datos)
            if error:
                return self._json(400, {"error": error})
            with CANDADO:
                guardar(datos, ELECTRICA)
            return self._json(200, {"ok": True, "actualizado": datos.get("actualizado")})
        nid = self._id()
        try:
            cambios = self._cuerpo()
        except ValueError as e:
            return self._json(400, {"error": str(e)})
        with CANDADO:
            datos = leer()
            for nota in datos["notas"]:
                if nota["id"] == nid:
                    nota.update({k: v for k, v in cambios.items() if k in CAMPOS_EDITABLES})
                    nota["actualizada"] = datetime.now().isoformat(timespec="seconds")
                    guardar(datos)
                    return self._json(200, nota)
        return self._json(404, {"error": "no existe"})

    def do_DELETE(self):
        nid = self._id()
        with CANDADO:
            datos = leer()
            antes = len(datos["notas"])
            datos["notas"] = [x for x in datos["notas"] if x["id"] != nid]
            if len(datos["notas"]) == antes:
                return self._json(404, {"error": "no existe"})
            guardar(datos)
        return self._json(200, {"ok": True})


def ip_local():
    """IP de esta máquina en la red local (la que hay que abrir desde el celular)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.0.1", 9))  # no manda nada: solo elige la interfaz de salida
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    red = "--red" in sys.argv
    puerto = int(args[0]) if args else 8765
    srv = ThreadingHTTPServer(("0.0.0.0" if red else "127.0.0.1", puerto), Handler)
    print(f"Casa do Sol en http://localhost:{puerto}  ·  marcas en {ARCHIVO.relative_to(RAIZ)}")
    if red:
        ip = ip_local()
        print(f"Desde el celular (misma wifi): http://{ip or '<ip-de-esta-compu>'}:{puerto}/#plano/pb?capa=electrica")
        print("Ojo: con --red cualquiera en esta red puede escribir data/electrica.json y las marcas.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
