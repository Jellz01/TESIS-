"""
Envía un mensaje de prueba al ESP32 por WiFi y muestra su respuesta.
(Equivale a escribir en el Monitor Serial, pero por la red y con firma.)

Uso:
    python traffic_controller/enviar.py 192.168.1.50 S1,20
    python traffic_controller/enviar.py 192.168.1.50 S2,8
    python traffic_controller/enviar.py 192.168.1.50 S1,50          # debe ser RECHAZADO (fuera de rango)
    python traffic_controller/enviar.py 192.168.1.50 S1,20 --sin-firma   # simula un atacante: RECHAZADO
"""
import argparse
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from traffic_controller.controller import cargar_clave, firmar  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("ip", help="IP del ESP32 (la muestra el Monitor Serial al arrancar)")
ap.add_argument("mensaje", help="ej. S1,20")
ap.add_argument("--puerto", type=int, default=5005)
ap.add_argument("--sin-firma", action="store_true", help="Enviar con una firma falsa (prueba de seguridad)")
args = ap.parse_args()

via, seg = args.mensaje.upper().lstrip("S").split(",")
if args.sin_firma:
    paquete = f"S{via},{seg},999999999999999,{'0' * 64}"
else:
    paquete = firmar(int(via), int(seg), cargar_clave())

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.settimeout(2)
sock.sendto(paquete.encode(), (args.ip, args.puerto))
print(f"Enviado a {args.ip}:{args.puerto} -> {paquete}")
try:
    print("Respuesta del ESP32:", sock.recv(256).decode())
except socket.timeout:
    print("Sin respuesta en 2 s. Revisa la IP, que la compu y el ESP32 estén en la misma red "
          "y que el ESP32 diga 'Conectado' en el Monitor Serial.")