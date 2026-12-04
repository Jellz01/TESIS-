"""
traffic_controller/controller.py
Decide cuánto verde recibe cada vía y lo manda al ESP32.

Mensaje (una línea):   S1,30\n
  -> "S1" = vía con prioridad (la que tiene más tráfico)
  -> "30" = segundos de verde para esa vía
  -> la otra vía recibe CICLO_VERDE - 30 = 8 s (el ESP32 lo calcula)

Decisor principal: lógica difusa (ver difuso.py).
DecisorProporcional (abajo) queda como línea base para comparar.

Cómo decide el proporcional:
 1. Peso por tipo: un bus o camión ocupa más que un auto, una moto menos
    ("vehículos equivalentes").
 2. Suavizado (promedio móvil exponencial): no reacciona a un cuadro suelto
    donde YOLO perdió o duplicó un auto.
 3. Reparto proporcional: el verde total del ciclo (38 s) se reparte según
    la proporción de tráfico de cada vía, entre 8 y 30 s.
       mucho más tráfico en S1 -> S1,30 (S2 = 8)
       tráfico parecido        -> S1,19 (S2 = 19)
 4. Histéresis: si están casi iguales, no cambia de vía prioritaria a cada
    rato.
"""

import hashlib
import hmac
import os
import socket
import time

# --- Deben coincidir con semaforo.ino ---
T_MIN = 8           # verde mínimo de una vía (s)
T_MAX = 30          # verde máximo de una vía (s)
CICLO_VERDE = T_MIN + T_MAX   # suma de los dos verdes (s) = 38

# Peso de cada tipo de vehículo (vehículos equivalentes)
PESOS = {"auto": 1.0, "moto": 0.5, "bus": 2.5, "camion": 2.0}

ALFA = 0.3          # suavizado: 0 = no cambia nunca, 1 = sin suavizar
HISTERESIS = 0.55   # para cambiar de vía prioritaria, la otra debe tener > 55 %


class DecisorProporcional:
    """Regla simple (línea base para comparar con la lógica difusa)."""

    def __init__(self):
        self.carga = {1: 0.0, 2: 0.0}   # tráfico suavizado de cada vía
        self.lider = 1                  # vía con prioridad actual

    def actualizar(self, carga_actual: dict) -> tuple[int, int]:
        """carga_actual = {1: vehículos equivalentes, 2: ...}. Devuelve (via, segundos)."""
        for v in (1, 2):
            self.carga[v] = ALFA * carga_actual[v] + (1 - ALFA) * self.carga[v]

        total = self.carga[1] + self.carga[2]
        if total < 0.5:                 # casi no hay autos en ninguna vía
            return self.lider, CICLO_VERDE - CICLO_VERDE // 2   # mitad y mitad

        p = {v: self.carga[v] / total for v in (1, 2)}
        otro = 2 if self.lider == 1 else 1
        if p[otro] > HISTERESIS:        # la otra vía ya tiene claramente más tráfico
            self.lider = otro

        segundos = round(CICLO_VERDE * p[self.lider])
        segundos = max(CICLO_VERDE - CICLO_VERDE // 2, min(T_MAX, segundos))  # mitad..T_MAX
        return self.lider, segundos


def carga_ponderada(tipos: list[str]) -> float:
    return sum(PESOS.get(t, 1.0) for t in tipos)


def mensaje(via: int, segundos: int) -> str:
    return f"S{via},{segundos}\n"


def cargar_clave() -> bytes:
    """Clave compartida con el ESP32 (traffic_controller/clave_secreta.txt)."""
    ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clave_secreta.txt")
    if not os.path.exists(ruta):
        raise SystemExit(f"Falta {ruta}: crea el archivo con la misma CLAVE_HMAC del .ino")
    return open(ruta).read().strip().encode()


_ultimo_contador = 0


def firmar(via: int, segundos: int, clave: bytes) -> str:
    """Mensaje firmado:  S1,20,<contador>,<HMAC-SHA256 en hex>
    El contador es la hora en milisegundos: siempre aumenta, así el ESP32
    puede rechazar un mensaje viejo que alguien capture y reenvíe."""
    global _ultimo_contador
    _ultimo_contador = max(time.time_ns() // 1_000_000, _ultimo_contador + 1)  # nunca se repite
    datos = f"S{via},{segundos},{_ultimo_contador}"
    firma = hmac.new(clave, datos.encode(), hashlib.sha256).hexdigest()
    return f"{datos},{firma}"


class EnlaceESP32:
    """Envía la decisión al ESP32.
      - wifi_ip: por WiFi (UDP, mensaje firmado)
      - puerto:  por cable USB-serial (mensaje simple "S1,20")
      - ninguno: solo imprime (modo prueba)"""

    def __init__(self, puerto: str | None = None, baudios: int = 115200, debug: bool = False,
                 wifi_ip: str | None = None, wifi_puerto: int = 5005):
        self.ser = None
        self.sock = None
        self.debug = debug
        self.modo = "wifi" if wifi_ip else ("cable" if puerto else "prueba")
        self.estado_esp32 = {}        # último estado que reportó el ESP32
        self.t_respuesta = 0.0        # cuándo llegó (time.time())
        self.ultima_respuesta = ""
        if wifi_ip:
            self.destino = (wifi_ip, wifi_puerto)
            self.clave = cargar_clave()
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setblocking(False)
        elif puerto:
            import serial  # pyserial
            self.ser = serial.Serial(puerto, baudios, timeout=0)
            time.sleep(2)  # abrir el puerto reinicia el ESP32: esperar a que arranque

    def enviar(self, via: int, segundos: int) -> str:
        linea = mensaje(via, segundos)
        if self.sock:
            self.sock.sendto(firmar(via, segundos, self.clave).encode("ascii"), self.destino)
        elif self.ser:
            self.ser.write(linea.encode("ascii"))
        print(linea.strip(), flush=True)     # lo único que sale en la Terminal
        return linea

    def leer_respuestas(self):
        """Lo que responde el ESP32; solo se muestra con --debug."""
        datos = ""
        if self.sock:
            try:
                while True:
                    datos += self.sock.recv(256).decode(errors="ignore") + "\n"
            except (BlockingIOError, ConnectionRefusedError, OSError):
                pass
        elif self.ser and self.ser.in_waiting:
            datos = self.ser.read(self.ser.in_waiting).decode(errors="ignore")
        for l in datos.splitlines():
            l = l.strip()
            if not l:
                continue
            if self.debug:
                print(f"   [ESP32] {l}")
            if self.sock:
                self._guardar_estado(l)

    def _guardar_estado(self, linea: str):
        """Respuesta del ESP32: 'OK S1,27;fase=V1;resta=12;ciclo=IA;v1=27;v2=11;ok=5;rech=0'"""
        partes = linea.split(";")
        est = {"respuesta": partes[0]}
        for p in partes[1:]:
            if "=" in p:
                k, v = p.split("=", 1)
                est[k] = int(v) if v.lstrip("-").isdigit() else v
        self.estado_esp32 = est
        self.t_respuesta = time.time()
        self.ultima_respuesta = partes[0]

    def cerrar(self):
        if self.ser:
            self.ser.close()
        if self.sock:
            self.sock.close()