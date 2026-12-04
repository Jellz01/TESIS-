"""
Genera las figuras del sistema difuso para el documento:
  docs/difuso_pertenencia.png  -> funciones de pertenencia (entrada y salida)
  docs/difuso_superficie.png   -> superficie de control (verde S1 según tráfico S1 y S2)
Uso:  python traffic_controller/graficar_difuso.py
"""
import os
import sys

import matplotlib.pyplot as plt
import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from traffic_controller.difuso import ENTRADA, MAX, SALIDA, T_MAX, T_MIN, U, inferir  # noqa: E402

SALIDA_DIR = os.path.join(RAIZ, "docs")
os.makedirs(SALIDA_DIR, exist_ok=True)
COL = {"BAJO": "#2a9d8f", "MEDIO": "#e9c46a", "ALTO": "#e76f51",
       "MUY_CORTO": "#264653", "CORTO": "#2a9d8f", "IGUAL": "#e9c46a",
       "LARGO": "#f4a261", "MUY_LARGO": "#e76f51"}

# --- Funciones de pertenencia
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
x = np.linspace(0, 1.2 * MAX, 400)
for nombre, f in ENTRADA.items():
    a1.plot(x, f(x), lw=2.2, label=nombre, color=COL[nombre])
a1.set(title="Entrada: tráfico de cada vía", xlabel="Vehículos equivalentes", ylabel="Grado de pertenencia")
a1.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3)
mask = (U >= T_MIN) & (U <= T_MAX)
for nombre, y in SALIDA.items():
    a2.plot(U[mask], y[mask], lw=2.2, label=nombre.replace("_", " "), color=COL[nombre])
a2.set(title="Salida: tiempo de verde de S1", xlabel="Segundos", ylabel="Grado de pertenencia")
a2.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=5)
for a in (a1, a2):
    a.spines[["top", "right"]].set_visible(False)
    a.set_ylim(0, 1.05)
fig.tight_layout()
fig.savefig(os.path.join(SALIDA_DIR, "difuso_pertenencia.png"), dpi=160)

# --- Superficie de control
n = 41
t = np.linspace(0, 1.2 * MAX, n)
T1, T2 = np.meshgrid(t, t)
Z = np.vectorize(inferir)(T1, T2)
fig = plt.figure(figsize=(7, 5.5))
ax = fig.add_subplot(projection="3d")
ax.plot_surface(T1, T2, Z, cmap="viridis", edgecolor="none", alpha=0.95)
ax.set(xlabel="Tráfico S1", ylabel="Tráfico S2", zlabel="Verde S1 (s)",
       title="Superficie de control difusa")
ax.view_init(elev=25, azim=-130)
fig.tight_layout()
fig.savefig(os.path.join(SALIDA_DIR, "difuso_superficie.png"), dpi=160)
print("Figuras guardadas en", SALIDA_DIR)
