"""
ai_detection/main.py
Capa de inteligencia. Dos videos = dos vías.
  1. YOLO11 (red neuronal convolucional) detecta los vehículos de cada video.
  2. ByteTrack los sigue con un ID para no contarlos dos veces.
  3. La lógica difusa decide qué vía necesita más verde.
  4. Los conteos se registran en datos/conteos.csv.
Por la Terminal
(y al ESP32) sale solo una línea:   S1,30   o   S2,24   etc.

Uso:
    python ai_detection/main.py --via1 videos/1.mp4 --via2 videos/2.mp4
    python ai_detection/main.py --via1 videos/1.mp4 --via2 videos/2.mp4 --port /dev/cu.usbserial-0001
    python ai_detection/main.py --via1 videos/1.mp4 --via2 videos/2.mp4 --wifi 192.168.1.50 --debug
Monitor web: abrir http://localhost:8000 en el navegador mientras corre.
Cámara en vez de video: --via1 0 (webcam) o --via1 http://IP:8080/video (celular)
"""

import argparse
import csv
import os
import sys
import time
from collections import deque

import cv2
import numpy as np
from ultralytics import YOLO

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from traffic_controller.controller import (  # noqa: E402
    CICLO_VERDE, DecisorProporcional, EnlaceESP32, carga_ponderada)
from traffic_controller.difuso import DecisorDifuso  # noqa: E402
from datetime import datetime  # noqa: E402
from ai_detection.panel_difuso import dibujar_panel  # noqa: E402
from ai_detection.web import EstadoWeb, iniciar_servidor  # noqa: E402

# Clases COCO: 2=car, 3=motorcycle, 5=bus, 7=truck
CLASES_VEHICULO = {2: "auto", 3: "moto", 5: "bus", 7: "camion"}
COLORES = {1: (0, 200, 255), 2: (255, 120, 0)}


def elegir_dispositivo():
    import torch
    if torch.backends.mps.is_available():
        return "mps"          # Mac Apple Silicon
    if torch.cuda.is_available():
        return 0
    return "cpu"


class Via:
    """Un video = una vía, con su propio modelo (sigue sus IDs por separado)."""

    def __init__(self, numero, fuente, ruta_modelo, repetir):
        self.numero = numero
        fuente = int(fuente) if str(fuente).isdigit() else fuente
        self.cap = cv2.VideoCapture(fuente)
        if not self.cap.isOpened():
            sys.exit(f"No se pudo abrir el video de la vía {numero}: {fuente}")
        self.es_archivo = isinstance(fuente, str) and "://" not in fuente
        self.repetir = repetir
        self.modelo = YOLO(ruta_modelo)
        self.historial = deque(maxlen=15)     # carga de los últimos cuadros
        self.ids_vistos = set()
        self.ahora = 0                        # vehículos en el cuadro actual

    def leer(self):
        ok, frame = self.cap.read()
        if not ok and self.repetir and self.es_archivo:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)   # el video vuelve a empezar
            ok, frame = self.cap.read()
        return frame if ok else None

    def procesar(self, frame, conf, dispositivo):
        res = self.modelo.track(frame, persist=True, classes=list(CLASES_VEHICULO),
                                conf=conf, device=dispositivo, verbose=False,
                                tracker="bytetrack.yaml")[0]
        tipos = []
        color = COLORES[self.numero]
        if res.boxes is not None and len(res.boxes):
            cajas = res.boxes.xyxy.cpu().numpy().astype(int)
            clases = res.boxes.cls.cpu().numpy().astype(int)
            ids = (res.boxes.id.cpu().numpy().astype(int)
                   if res.boxes.id is not None else [None] * len(cajas))
            for (x1, y1, x2, y2), c, tid in zip(cajas, clases, ids):
                tipo = CLASES_VEHICULO[c]
                tipos.append(tipo)
                if tid is not None:
                    self.ids_vistos.add(int(tid))
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, tipo + (f" #{tid}" if tid is not None else ""),
                            (x1, y1 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        self.ahora = len(tipos)
        self.historial.append(carga_ponderada(tipos))

    def carga(self):
        """Carga estable = mediana de los últimos cuadros."""
        return float(np.median(self.historial)) if self.historial else 0.0

    def dibujar(self, frame, verde, prioridad):
        texto1 = f"S{self.numero}: {self.ahora} vehiculos | {len(self.ids_vistos)} total"
        texto2 = f"Verde: {verde} s" + ("  <- PRIORIDAD" if prioridad else "")
        for i, t in enumerate((texto1, texto2)):
            y = 35 + 35 * i
            cv2.putText(frame, t, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 5)
            cv2.putText(frame, t, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, COLORES[self.numero], 2)

    def cerrar(self):
        self.cap.release()


def lado_a_lado(frames, alto=480):
    return np.hstack([cv2.resize(f, (int(f.shape[1] * alto / f.shape[0]), alto)) for f in frames])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--via1", default=os.path.join(RAIZ, "videos", "1.mp4"))
    ap.add_argument("--via2", default=os.path.join(RAIZ, "videos", "2.mp4"))
    ap.add_argument("--model", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "yolo11n.pt"))
    ap.add_argument("--port", default=None, help="ESP32 por cable (ej. /dev/cu.usbserial-0001 o COM3)")
    ap.add_argument("--wifi", default=None, help="ESP32 por WiFi: su IP (ej. 192.168.1.50)")
    ap.add_argument("--intervalo", type=float, default=2.0, help="Segundos entre decisiones")
    ap.add_argument("--conf", type=float, default=0.35, help="Confianza mínima de YOLO")
    ap.add_argument("--no-repetir", action="store_true", help="No reiniciar los videos al terminar")
    ap.add_argument("--no-show", action="store_true", help="No abrir ventana")
    ap.add_argument("--debug", action="store_true", help="Mostrar respuestas del ESP32")
    ap.add_argument("--decisor", choices=["difuso", "proporcional"], default="difuso",
                    help="difuso = lógica difusa (IA); proporcional = regla simple")
    ap.add_argument("--no-panel", action="store_true", help="Ocultar el panel de lógica difusa")
    ap.add_argument("--web", type=int, default=8000, help="Puerto del monitor web (0 = desactivado)")
    ap.add_argument("--web-red", action="store_true", help="Permitir ver el monitor desde otros equipos de la red")
    ap.add_argument("--log", default=os.path.join(RAIZ, "datos", "conteos.csv"),
                    help="Archivo CSV donde se registran los conteos")
    args = ap.parse_args()

    vias = [Via(1, args.via1, args.model, not args.no_repetir),
            Via(2, args.via2, args.model, not args.no_repetir)]
    dispositivo = elegir_dispositivo()
    enlace = EnlaceESP32(args.port, debug=args.debug, wifi_ip=args.wifi)
    decisor = DecisorDifuso() if args.decisor == "difuso" else DecisorProporcional()

    # Registro de conteos (fecha, hora, vía, vehículos, carga, verde)
    os.makedirs(os.path.dirname(args.log), exist_ok=True)
    nuevo = not os.path.exists(args.log)
    archivo_log = open(args.log, "a", newline="")
    log = csv.writer(archivo_log)
    if nuevo:
        log.writerow(["fecha", "hora", "via", "vehiculos", "total_unicos",
                      "carga_equivalente", "verde_s", "prioridad", "decisor"])

    lider, seg = 1, CICLO_VERDE - CICLO_VERDE // 2
    ultimo_envio = 0.0

    # Monitor web (solo lectura)
    web = None
    if args.web:
        web = EstadoWeb()
        web.actualizar(modo=enlace.modo, decisor=args.decisor)
        iniciar_servidor(web, args.web, args.web_red)
        print(f"Monitor web: http://localhost:{args.web}", flush=True)
    ultimo_jpeg = 0.0

    try:
        while True:
            frames = [via.leer() for via in vias]
            if any(f is None for f in frames):
                break

            for via, frame in zip(vias, frames):
                via.procesar(frame, args.conf, dispositivo)

            ahora = time.time()
            if ahora - ultimo_envio >= args.intervalo:
                lider, seg = decisor.actualizar({1: vias[0].carga(), 2: vias[1].carga()})
                enlace.enviar(lider, seg)
                ultimo_envio = ahora
                t = datetime.now()
                for via in vias:
                    verde = seg if via.numero == lider else CICLO_VERDE - seg
                    log.writerow([t.strftime("%Y-%m-%d"), t.strftime("%H:%M:%S"),
                                  f"S{via.numero}", via.ahora, len(via.ids_vistos),
                                  round(via.carga(), 2), verde, int(via.numero == lider),
                                  args.decisor])
                archivo_log.flush()
                if web:
                    web.agregar_decision(f"S{lider},{seg}")
            enlace.leer_respuestas()

            if web:
                web.actualizar(
                    mensaje=f"S{lider},{seg}", lider=lider,
                    verde1=seg if lider == 1 else CICLO_VERDE - seg,
                    verde2=seg if lider == 2 else CICLO_VERDE - seg,
                    vias=[{"ahora": v.ahora, "carga": round(v.carga(), 2),
                           "unicos": len(v.ids_vistos)} for v in vias],
                    esp32=enlace.estado_esp32,
                    esp32_edad=(time.time() - enlace.t_respuesta) if enlace.t_respuesta else None)

            if not args.no_show or web:
                for via, frame in zip(vias, frames):
                    verde = seg if via.numero == lider else CICLO_VERDE - seg
                    via.dibujar(frame, verde, via.numero == lider)
                vista = lado_a_lado(frames)
                if args.decisor == "difuso" and not args.no_panel:
                    panel = dibujar_panel(vista.shape[1], decisor.carga, decisor.detalle,
                                          decisor.ultimo_verde_s1)
                    vista = np.vstack([vista, panel])
                if web and time.time() - ultimo_jpeg > 0.1:      # ~10 imágenes por segundo
                    videos = lado_a_lado(frames, alto=360)
                    ok_jpg, jpg = cv2.imencode(".jpg", videos, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ok_jpg:
                        web.poner_jpeg(jpg.tobytes())
                    ultimo_jpeg = time.time()
                if not args.no_show:
                    cv2.imshow("AdaptiveTrafficSystem - YOLO11 + logica difusa (q para salir)", vista)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
    except KeyboardInterrupt:
        pass
    finally:
        for via in vias:
            via.cerrar()
        cv2.destroyAllWindows()
        enlace.cerrar()
        archivo_log.close()


if __name__ == "__main__":
    main()