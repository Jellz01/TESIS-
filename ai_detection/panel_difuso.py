"""
ai_detection/panel_difuso.py
Panel en tiempo real de la lógica difusa, dibujado con OpenCV debajo de los
videos. Muestra en cada decisión:
  1. Fusificación: funciones de pertenencia de entrada y dónde cae el
     tráfico actual de S1 y S2 (con sus grados).
  2. Reglas: las 9 reglas y cuánto se activa cada una (0 a 1).
  3. Desfusificación: la salida agregada y el centroide = verde de S1.
"""

import cv2
import numpy as np

from traffic_controller.difuso import ENTRADA, MAX, SALIDA, U, T_MAX, T_MIN
from traffic_controller.controller import CICLO_VERDE

FONDO = (30, 30, 30)
TEXTO = (235, 235, 235)
TENUE = (110, 110, 110)
EJE = (90, 90, 90)
COL_VIA = {1: (0, 200, 255), 2: (255, 120, 0)}                 # mismos colores que los videos
COL_CONJ = {"BAJO": (143, 157, 42), "MEDIO": (106, 196, 233), "ALTO": (81, 111, 231)}
NIVELES = ["BAJO", "MEDIO", "ALTO"]
F = cv2.FONT_HERSHEY_SIMPLEX


def _txt(img, t, x, y, esc=0.45, col=TEXTO, grosor=1):
    cv2.putText(img, t, (int(x), int(y)), F, esc, col, grosor, cv2.LINE_AA)


def _txt_caja(img, t, x, y, esc=0.45, col=TEXTO, grosor=1):
    """Texto con fondo oscuro para que se lea encima de las curvas."""
    (tw, th), base = cv2.getTextSize(t, F, esc, grosor)
    cv2.rectangle(img, (int(x) - 3, int(y) - th - 4), (int(x) + tw + 3, int(y) + base + 1), (18, 18, 18), -1)
    _txt(img, t, x, y, esc, col, grosor)


def _a_px(xs, ys, caja, xmin, xmax):
    x0, y0, w, h = caja
    px = x0 + (np.asarray(xs) - xmin) / (xmax - xmin) * w
    py = y0 + h - np.asarray(ys) * h
    return np.stack([px, py], axis=1).astype(np.int32)


def _ejes(img, caja, xmin, xmax, marcas, titulo, etiqueta_x):
    x0, y0, w, h = caja
    cv2.line(img, (x0, y0 + h), (x0 + w, y0 + h), EJE, 1)
    cv2.line(img, (x0, y0), (x0, y0 + h), EJE, 1)
    for m in marcas:
        px = int(x0 + (m - xmin) / (xmax - xmin) * w)
        cv2.line(img, (px, y0 + h), (px, y0 + h + 4), EJE, 1)
        _txt(img, f"{m:g}", px - 8, y0 + h + 17, 0.38, TENUE)
    _txt(img, titulo, x0, y0 - 12, 0.52, TEXTO, 1)
    _txt(img, etiqueta_x, x0 + w - 150, y0 + h + 34, 0.38, TENUE)


def _entrada(img, caja, carga, grados):
    xmax = 1.2 * MAX
    _ejes(img, caja, 0, xmax, range(0, int(xmax) + 1, 2),
          "1. Fusificacion: trafico de cada via", "vehiculos equivalentes")
    xs = np.linspace(0, xmax, 300)
    for nombre, f in ENTRADA.items():
        cv2.polylines(img, [_a_px(xs, f(xs), caja, 0, xmax)], False, COL_CONJ[nombre], 2, cv2.LINE_AA)
    x0, y0, w, h = caja
    for i, n in enumerate(NIVELES):                       # leyenda
        _txt_caja(img, n, x0 + w - 52, y0 + 14 + 16 * i, 0.38, COL_CONJ[n])
    for v in (1, 2):                                      # tráfico actual de cada vía
        c = min(carga[v], xmax)
        px = int(x0 + c / xmax * w)
        cv2.line(img, (px, y0), (px, y0 + h), COL_VIA[v], 2)
        g = grados[f"S{v}"]
        partes = [f"{n[0]}{g[n]:.2f}" for n in NIVELES if g[n] > 0.005]
        _txt_caja(img, f"S{v}={carga[v]:.1f}: " + " ".join(partes), x0 + 8, y0 + 14 + 18 * (v - 1),
                  0.42, COL_VIA[v], 1)


def _reglas(img, caja, activaciones):
    x0, y0, w, h = caja
    _txt(img, "2. Reglas (SI S1 es.. Y S2 es.. ENTONCES verde S1)", x0, y0 - 12, 0.52)
    cab = 46
    cw, ch = (w - cab) // 3, (h - 20) // 3
    for j, n in enumerate(NIVELES):
        _txt(img, f"S2 {n}", x0 + cab + j * cw + 6, y0 + 13, 0.38, COL_VIA[2])
    fuerza = {(a, b): (s, f) for a, b, s, f in activaciones}
    for i, a in enumerate(NIVELES):
        yy = y0 + 20 + i * ch
        _txt(img, "S1", x0, yy + ch // 2 - 2, 0.38, COL_VIA[1])
        _txt(img, a, x0, yy + ch // 2 + 12, 0.38, COL_VIA[1])
        for j, b in enumerate(NIVELES):
            salida, f = fuerza[(a, b)]
            xx = x0 + cab + j * cw
            relleno = tuple(int(40 + (c - 40) * f) for c in (60, 180, 90))   # más verde = más activa
            cv2.rectangle(img, (xx + 2, yy + 2), (xx + cw - 2, yy + ch - 2), relleno, -1)
            cv2.rectangle(img, (xx + 2, yy + 2), (xx + cw - 2, yy + ch - 2), EJE, 1)
            col = TEXTO if f > 0.005 else TENUE
            _txt(img, salida.replace("_", " "), xx + 7, yy + ch // 2 - 1, 0.38, col)
            _txt(img, f"{f:.2f}", xx + 7, yy + ch // 2 + 15, 0.42, col, 1 if f < 0.5 else 2)


def _salida(img, caja, agregada, verde_s1):
    _ejes(img, caja, T_MIN, T_MAX, range(T_MIN, T_MAX + 1, 2),
          "3. Desfusificacion (centroide)", "verde de S1 (s)")
    mask = (U >= T_MIN) & (U <= T_MAX)
    for y in SALIDA.values():
        cv2.polylines(img, [_a_px(U[mask], y[mask], caja, T_MIN, T_MAX)], False, TENUE, 1, cv2.LINE_AA)
    x0, y0, w, h = caja
    pts = _a_px(U[mask], agregada[mask], caja, T_MIN, T_MAX)
    poly = np.vstack([[pts[0][0], y0 + h], pts, [pts[-1][0], y0 + h]])
    capa = img.copy()
    cv2.fillPoly(capa, [poly], (90, 180, 90))
    cv2.addWeighted(capa, 0.55, img, 0.45, 0, img)
    cv2.polylines(img, [pts], False, (120, 230, 120), 2, cv2.LINE_AA)
    px = int(x0 + (verde_s1 - T_MIN) / (T_MAX - T_MIN) * w)
    cv2.line(img, (px, y0 - 2), (px, y0 + h), (255, 255, 255), 2)
    lider = 1 if verde_s1 >= CICLO_VERDE / 2 else 2
    seg = int(verde_s1 + 0.5) if lider == 1 else int(CICLO_VERDE - verde_s1 + 0.5)
    tx = x0 + w - 170 if verde_s1 < (T_MIN + T_MAX) / 2 else x0 + 8   # lado libre de la curva
    _txt_caja(img, f"S1 {verde_s1:.1f} s | S2 {CICLO_VERDE - verde_s1:.1f} s", tx, y0 + 14, 0.45, TEXTO, 1)
    _txt_caja(img, f"Envio: S{lider},{seg}", tx, y0 + 36, 0.55, COL_VIA[lider], 2)


def dibujar_panel(ancho, carga, detalle, verde_s1, alto=250):
    """Devuelve una imagen (alto x ancho) con el estado actual de la lógica difusa."""
    img = np.full((alto, ancho, 3), FONDO, np.uint8)
    if detalle is None:
        _txt(img, "Esperando la primera decision...", 20, alto // 2, 0.6)
        return img
    margen, sep = 30, 40
    w = (ancho - 2 * margen - 2 * sep) // 3
    y0, h = 40, alto - 85
    _entrada(img, (margen, y0, w, h), carga, detalle)
    _reglas(img, (margen + w + sep, y0, w, h + 30), detalle["reglas"])
    _salida(img, (margen + 2 * (w + sep), y0, w, h), detalle["agregada"], verde_s1)
    return img
