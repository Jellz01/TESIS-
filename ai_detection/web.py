"""
ai_detection/web.py
Monitor web en http://localhost:8000 (solo lectura: muestra, no controla).

  /         página del monitor
  /estado   datos en JSON (conteos, decisión de la IA, estado real del ESP32)
  /video    video con las detecciones (MJPEG)

Usa solo la librería estándar de Python (http.server), no hay que instalar nada.
Por defecto escucha solo en esta compu (127.0.0.1). Con --web-red se puede ver
desde el celular en la misma red.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class EstadoWeb:
    """Datos compartidos entre el programa principal y el servidor web."""

    def __init__(self):
        self.lock = threading.Lock()
        self.datos = {}
        self.jpeg = None
        self.historial = []           # últimas decisiones

    def actualizar(self, **kw):
        with self.lock:
            self.datos.update(kw)

    def agregar_decision(self, texto):
        with self.lock:
            self.historial.insert(0, {"hora": time.strftime("%H:%M:%S"), "msg": texto})
            del self.historial[12:]

    def poner_jpeg(self, b):
        with self.lock:
            self.jpeg = b

    def json(self):
        with self.lock:
            d = dict(self.datos)
            d["historial"] = list(self.historial)
        d["ahora"] = time.time()
        return json.dumps(d, default=float)


def iniciar_servidor(estado: EstadoWeb, puerto=8000, en_red=False):
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *a):        # sin mensajes en la Terminal
            pass

        def _enviar(self, cuerpo, tipo):
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._enviar(PAGINA.encode("utf-8"), "text/html; charset=utf-8")
            elif self.path == "/estado":
                self._enviar(estado.json().encode(), "application/json")
            elif self.path == "/video":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                try:
                    while True:
                        with estado.lock:
                            jpg = estado.jpeg
                        if jpg:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                        time.sleep(0.1)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            else:
                self.send_error(404)

    host = "0.0.0.0" if en_red else "127.0.0.1"
    srv = ThreadingHTTPServer((host, puerto), Manejador)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


PAGINA = r"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monitor - Semáforo inteligente</title>
<style>
  :root { --fondo:#0f1115; --panel:#181b22; --borde:#2a2f3a; --texto:#e8eaed; --tenue:#8b93a1;
          --s1:#ffc800; --s2:#0078ff; --ok:#3ecf6e; --mal:#ff5a5a; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
         background:var(--fondo); color:var(--texto); }
  header { padding:14px 22px; border-bottom:1px solid var(--borde); display:flex;
           align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }
  h1 { font-size:18px; margin:0; font-weight:600; }
  .chip { font-size:13px; padding:4px 10px; border-radius:999px; border:1px solid var(--borde); color:var(--tenue); }
  .chip.ok { color:var(--ok); border-color:#245c37; } .chip.mal { color:var(--mal); border-color:#6b2a2a; }
  main { display:grid; grid-template-columns: 1fr 380px; gap:16px; padding:16px 22px; align-items:start; }
  @media (max-width: 1000px) { main { grid-template-columns: 1fr; } }
  .panel { background:var(--panel); border:1px solid var(--borde); border-radius:12px; padding:14px 16px; }
  .panel h2 { font-size:13px; text-transform:uppercase; letter-spacing:.06em; color:var(--tenue); margin:0 0 10px; font-weight:600; }
  #video { width:100%; border-radius:8px; background:#000; min-height:200px; display:block; }
  .semaforos { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .via { text-align:center; }
  .via .nombre { font-weight:700; font-size:16px; margin-bottom:8px; }
  .caja { background:#0b0c0f; border-radius:16px; padding:10px; width:76px; margin:0 auto 8px;
          display:flex; flex-direction:column; gap:8px; border:2px solid #2a2f3a; }
  .luz { width:54px; height:54px; border-radius:50%; margin:0 auto; background:#23262d; transition:background .15s, box-shadow .15s; }
  .luz.r.on { background:#ff3b30; box-shadow:0 0 22px #ff3b30; }
  .luz.a.on { background:#ffcc00; box-shadow:0 0 22px #ffcc00; }
  .luz.v.on { background:#34c759; box-shadow:0 0 22px #34c759; }
  .cuenta { font-size:30px; font-weight:700; font-variant-numeric:tabular-nums; }
  .sub { color:var(--tenue); font-size:13px; }
  .fila { display:flex; justify-content:space-between; padding:6px 0; border-bottom:1px solid var(--borde); font-size:14px; }
  .fila:last-child { border-bottom:0; }
  .fila b { font-variant-numeric:tabular-nums; }
  .msg { font-size:34px; font-weight:800; text-align:center; margin:4px 0 2px; font-variant-numeric:tabular-nums; }
  .barra { height:10px; background:#23262d; border-radius:5px; overflow:hidden; display:flex; margin:8px 0 4px; }
  .barra div { height:100%; transition:width .4s; }
  ul { list-style:none; padding:0; margin:0; font-size:13px; font-family:ui-monospace,Menlo,monospace; }
  ul li { padding:3px 0; color:var(--tenue); } ul li b { color:var(--texto); }
  .aviso { color:var(--mal); font-size:13px; margin-top:6px; }
</style></head>
<body>
<header>
  <h1>Semáforo inteligente: monitor en tiempo real</h1>
  <div style="display:flex;gap:8px;flex-wrap:wrap">
    <span id="chipEsp" class="chip">ESP32: …</span>
    <span id="chipCiclo" class="chip">Ciclo: …</span>
    <span id="chipDecisor" class="chip">Decisor: …</span>
  </div>
</header>
<main>
  <section class="panel">
    <h2>Cámaras (YOLO11 + seguimiento)</h2>
    <img id="video" src="/video" alt="video">
  </section>
  <aside style="display:flex;flex-direction:column;gap:16px">
    <section class="panel">
      <h2>Estado real de los semáforos (reportado por el ESP32)</h2>
      <div class="semaforos">
        <div class="via"><div class="nombre" style="color:var(--s1)">S1</div>
          <div class="caja"><div class="luz r" id="r1"></div><div class="luz a" id="a1"></div><div class="luz v" id="v1"></div></div>
          <div class="cuenta" id="c1">--</div><div class="sub" id="t1">verde -- s</div></div>
        <div class="via"><div class="nombre" style="color:var(--s2)">S2</div>
          <div class="caja"><div class="luz r" id="r2"></div><div class="luz a" id="a2"></div><div class="luz v" id="v2"></div></div>
          <div class="cuenta" id="c2">--</div><div class="sub" id="t2">verde -- s</div></div>
      </div>
      <div class="aviso" id="aviso"></div>
    </section>
    <section class="panel">
      <h2>Decisión de la IA (lógica difusa)</h2>
      <div class="msg" id="msg">--</div>
      <div class="barra"><div id="b1" style="background:var(--s1);width:50%"></div><div id="b2" style="background:var(--s2);width:50%"></div></div>
      <div class="sub" id="reparto" style="text-align:center">S1 -- s · S2 -- s</div>
    </section>
    <section class="panel">
      <h2>Tráfico detectado</h2>
      <div class="fila"><span>Vehículos ahora</span><span><b id="n1" style="color:var(--s1)">-</b> · <b id="n2" style="color:var(--s2)">-</b></span></div>
      <div class="fila"><span>Carga equivalente</span><span><b id="k1" style="color:var(--s1)">-</b> · <b id="k2" style="color:var(--s2)">-</b></span></div>
      <div class="fila"><span>Total vehículos vistos</span><span><b id="u1" style="color:var(--s1)">-</b> · <b id="u2" style="color:var(--s2)">-</b></span></div>
    </section>
    <section class="panel">
      <h2>Comunicación y seguridad</h2>
      <div class="fila"><span>Enlace</span><b id="modo">-</b></div>
      <div class="fila"><span>Mensajes aceptados</span><b id="ok" style="color:var(--ok)">-</b></div>
      <div class="fila"><span>Mensajes rechazados</span><b id="rech" style="color:var(--mal)">-</b></div>
      <div class="fila"><span>Última respuesta</span><b id="resp">-</b></div>
      <h2 style="margin-top:14px">Últimas decisiones enviadas</h2>
      <ul id="hist"></ul>
    </section>
  </aside>
</main>
<script>
const $ = id => document.getElementById(id);
let d = null;
function luces(n, r, a, v) { $('r'+n).classList.toggle('on', r); $('a'+n).classList.toggle('on', a); $('v'+n).classList.toggle('on', v); }
function pintar() {
  if (!d) return;
  const e = d.esp32 || {};
  const edad = d.esp32_edad;                         // segundos desde la última respuesta
  const vivo = edad !== null && edad !== undefined && edad < 6;
  // --- semáforos: estado real del ESP32 ---
  if (vivo && e.fase) {
    const pasado = (Date.now()/1000 - d._llegada) + edad;   // no depende del reloj del servidor
    const resta = Math.max(0, Math.ceil(e.resta - pasado));
    const parp = Math.floor(Date.now()/300) % 2 === 0;
    const f = e.fase;
    luces(1, f !== 'V1' && f !== 'A1', f === 'A1' && parp, f === 'V1');
    luces(2, f !== 'V2' && f !== 'A2', f === 'A2' && parp, f === 'V2');
    $('c1').textContent = (f === 'V1' || f === 'A1') ? resta + ' s' : 'rojo';
    $('c2').textContent = (f === 'V2' || f === 'A2') ? resta + ' s' : 'rojo';
    $('t1').textContent = 'verde ' + e.v1 + ' s este ciclo';
    $('t2').textContent = 'verde ' + e.v2 + ' s este ciclo';
    $('chipCiclo').textContent = 'Ciclo: ' + (e.ciclo === 'IA' ? 'IA' : 'PLAN FIJO');
    $('chipCiclo').className = 'chip ' + (e.ciclo === 'IA' ? 'ok' : '');
    $('aviso').textContent = '';
  } else {
    luces(1, false, false, false); luces(2, false, false, false);
    $('c1').textContent = '--'; $('c2').textContent = '--';
    $('aviso').textContent = d.modo === 'wifi'
      ? 'Sin respuesta del ESP32. Revisa que esté encendido y en la misma red.'
      : 'El estado real de las luces solo se ve con --wifi.';
    $('chipCiclo').textContent = 'Ciclo: ?'; $('chipCiclo').className = 'chip';
  }
  $('chipEsp').textContent = vivo ? 'ESP32 conectado' : 'ESP32 sin respuesta';
  $('chipEsp').className = 'chip ' + (vivo ? 'ok' : 'mal');
  $('chipDecisor').textContent = 'Decisor: ' + (d.decisor || '-');
  // --- decisión de la IA ---
  if (d.mensaje) {
    $('msg').textContent = d.mensaje;
    $('msg').style.color = d.lider === 1 ? 'var(--s1)' : 'var(--s2)';
    const tot = d.verde1 + d.verde2;
    $('b1').style.width = (100*d.verde1/tot) + '%'; $('b2').style.width = (100*d.verde2/tot) + '%';
    $('reparto').textContent = 'S1 ' + d.verde1 + ' s · S2 ' + d.verde2 + ' s';
  }
  // --- tráfico ---
  if (d.vias) {
    $('n1').textContent = d.vias[0].ahora; $('n2').textContent = d.vias[1].ahora;
    $('k1').textContent = d.vias[0].carga.toFixed(1); $('k2').textContent = d.vias[1].carga.toFixed(1);
    $('u1').textContent = d.vias[0].unicos; $('u2').textContent = d.vias[1].unicos;
  }
  // --- comunicación ---
  $('modo').textContent = {wifi: 'WiFi (firmado HMAC-SHA256)', cable: 'Cable USB-serial', prueba: 'Sin ESP32 (prueba)'}[d.modo] || '-';
  $('ok').textContent = e.ok ?? '-'; $('rech').textContent = e.rech ?? '-';
  $('resp').textContent = e.respuesta || '-';
  $('hist').innerHTML = (d.historial || []).map(h => '<li>' + h.hora + '  <b>' + h.msg + '</b></li>').join('');
}
async function leer() {
  try { const n = await (await fetch('/estado')).json(); n._llegada = Date.now()/1000; d = n; } catch (err) {}
}
setInterval(leer, 500); setInterval(pintar, 100); leer();
</script>
</body></html>
"""