"""
traffic_controller/difuso.py
Capa de inteligencia - decisión de tiempos con LÓGICA DIFUSA (sistema de
inferencia tipo Mamdani), técnica de inteligencia artificial.

Entradas (lingüísticas):
    trafico_S1, trafico_S2  ->  BAJO | MEDIO | ALTO
    (en vehículos equivalentes, calculados a partir de lo que detecta YOLO)
Salida:
    verde_S1  ->  MUY_CORTO | CORTO | IGUAL | LARGO | MUY_LARGO   (T_MIN a T_MAX: 8 a 30 s)
    verde_S2 = CICLO_VERDE - verde_S1

Pasos de la inferencia:
    1. Fusificación: cada conteo se convierte en grados de pertenencia
       (ej. 6 vehículos = 0.67 MEDIO y 0.33 ALTO).
    2. Evaluación de las 9 reglas SI-ENTONCES (operador Y = mínimo).
    3. Agregación de las salidas (máximo).
    4. Desfusificación por centroide -> segundos de verde.

No depende de librerías externas (solo numpy), así cada paso se puede
explicar y graficar.
"""

import numpy as np

# Los límites se definen en un solo lugar: controller.py
from traffic_controller.controller import CICLO_VERDE, T_MAX, T_MIN

# ---------------------------------------------------------------- funciones
def trapecio(x, a, b, c, d):
    """Función de pertenencia trapezoidal (a <= b <= c <= d)."""
    x = np.asarray(x, dtype=float)
    subida = np.ones_like(x) if b == a else np.clip((x - a) / (b - a), 0, 1)
    bajada = np.ones_like(x) if d == c else np.clip((d - x) / (d - c), 0, 1)
    return np.minimum(subida, bajada)


def triangulo(x, a, b, c):
    return trapecio(x, a, b, b, c)


# ------------------------------------------- conjuntos difusos de entrada
# Tráfico de una vía en vehículos equivalentes. Ajustar MAX según la cámara:
# MAX = vehículos que caben en la imagen cuando la vía está "llena".
MAX = 10.0
ENTRADA = {
    "BAJO":  lambda x: trapecio(x, 0, 0, 0.15 * MAX, 0.45 * MAX),
    "MEDIO": lambda x: triangulo(x, 0.2 * MAX, 0.5 * MAX, 0.8 * MAX),
    "ALTO":  lambda x: trapecio(x, 0.55 * MAX, 0.85 * MAX, 1e9, 1e9),
}

# ------------------------------------------- conjuntos difusos de salida
# Salida: verde de S1. Cinco conjuntos repartidos de forma uniforme entre
# T_MIN y T_MAX (con 8-30 s: centros en 8, 13.5, 19, 24.5 y 30).
# El universo se extiende un "paso" a cada lado para que el centroide pueda
# llegar a T_MIN y T_MAX; el resultado final se recorta a [T_MIN, T_MAX].
PASO = (T_MAX - T_MIN) / 4
C = [T_MIN + i * PASO for i in range(5)]
U = np.linspace(T_MIN - PASO, T_MAX + PASO, 601)
SALIDA = {
    "MUY_CORTO": triangulo(U, C[0] - PASO, C[0], C[1]),
    "CORTO":     triangulo(U, C[0], C[1], C[2]),
    "IGUAL":     triangulo(U, C[1], C[2], C[3]),
    "LARGO":     triangulo(U, C[2], C[3], C[4]),
    "MUY_LARGO": triangulo(U, C[3], C[4], C[4] + PASO),
}

# ------------------------------------------------------- base de reglas
# SI trafico_S1 es <fila> Y trafico_S2 es <columna> ENTONCES verde_S1 es ...
REGLAS = [
    ("BAJO",  "BAJO",  "IGUAL"),
    ("BAJO",  "MEDIO", "CORTO"),
    ("BAJO",  "ALTO",  "MUY_CORTO"),
    ("MEDIO", "BAJO",  "LARGO"),
    ("MEDIO", "MEDIO", "IGUAL"),
    ("MEDIO", "ALTO",  "CORTO"),
    ("ALTO",  "BAJO",  "MUY_LARGO"),
    ("ALTO",  "MEDIO", "LARGO"),
    ("ALTO",  "ALTO",  "IGUAL"),
]


def fusificar(x: float) -> dict:
    return {nombre: float(f(x)) for nombre, f in ENTRADA.items()}


def inferir(trafico_s1: float, trafico_s2: float, detalle: bool = False):
    """Devuelve el verde de S1 en segundos (T_MIN-T_MAX). Con detalle=True, también
    los grados de pertenencia y la fuerza de cada regla (para explicar/graficar)."""
    g1, g2 = fusificar(trafico_s1), fusificar(trafico_s2)

    agregada = np.zeros_like(U)
    activaciones = []
    for a, b, salida in REGLAS:
        fuerza = min(g1[a], g2[b])                               # operador Y
        activaciones.append((a, b, salida, fuerza))
        agregada = np.maximum(agregada, np.minimum(fuerza, SALIDA[salida]))  # implicación + agregación

    if agregada.sum() == 0:
        verde_s1 = CICLO_VERDE / 2
    else:
        verde_s1 = float((U * agregada).sum() / agregada.sum())  # centroide
    verde_s1 = min(T_MAX, max(T_MIN, verde_s1))

    if detalle:
        return verde_s1, {"S1": g1, "S2": g2, "reglas": activaciones, "agregada": agregada}
    return verde_s1


class DecisorDifuso:
    """Misma interfaz que el decisor proporcional: actualizar() -> (via, segundos)."""

    ALFA = 0.3   # suavizado exponencial de la carga

    def __init__(self):
        self.carga = {1: 0.0, 2: 0.0}
        self.ultimo_verde_s1 = CICLO_VERDE / 2
        self.detalle = None          # grados y reglas de la última decisión (para el panel)

    def actualizar(self, carga_actual: dict) -> tuple[int, int]:
        for v in (1, 2):
            self.carga[v] = self.ALFA * carga_actual[v] + (1 - self.ALFA) * self.carga[v]
        verde_s1, self.detalle = inferir(self.carga[1], self.carga[2], detalle=True)
        self.ultimo_verde_s1 = verde_s1
        # La vía prioritaria recibe al menos la mitad del ciclo (19 de 38)
        if verde_s1 >= CICLO_VERDE / 2:
            return 1, int(verde_s1 + 0.5)
        return 2, int(CICLO_VERDE - verde_s1 + 0.5)
