"""Loterías del mundo: Powerball y Mega Millions (Estados Unidos).

Fuente: datos abiertos del estado de Nueva York (data.ny.gov), que publica todos los sorteos oficiales.
Se analiza solo el periodo con la matriz vigente de cada juego, con la misma pregunta que el resto de ATLAS:
¿hay algo que le gane al azar? Las jugadas «calientes», «frías» y «recientes» se califican sorteo a sorteo
(cada una usa solo los sorteos anteriores) frente a una jugada al azar.
"""
from __future__ import annotations

import datetime as dt
import math
import os

import numpy as np
import pandas as pd

from .config import DATA

CARPETA = os.path.join(DATA, "mundo")
API = "https://data.ny.gov/resource/{id}.json?$limit=50000&$order=draw_date"

JUEGOS = {
    "powerball": dict(
        nombre="Powerball", pais="Estados Unidos", recurso="d6yy-54nr", blancas=69, k=5, bonus=26,
        bonus_nombre="Powerball", desde="2015-10-07", bonus_desde="2015-10-07", dias=(0, 2, 5),
        dias_txt="lunes, miércoles y sábado",
        nota="Matriz vigente desde el 7-oct-2015: 5 números del 1 al 69 y la bola Powerball del 1 al 26."),
    "megamillions": dict(
        nombre="Mega Millions", pais="Estados Unidos", recurso="5xaw-6ayf", blancas=70, k=5, bonus=24,
        bonus_nombre="Mega Ball", desde="2017-10-31", bonus_desde="2025-04-08", dias=(1, 4),
        dias_txt="martes y viernes",
        nota="5 números del 1 al 70 desde el 31-oct-2017; la Mega Ball va del 1 al 24 desde el 8-abr-2025."),
}
VENTANA_RECIENTE = 50
CALENTAMIENTO = 100        # sorteos que se usan solo para arrancar la evaluación


def _archivo(jid):
    return os.path.join(CARPETA, f"{jid}.csv")


def parsear(jid: str, filas: list[dict]) -> pd.DataFrame:
    """Convierte la respuesta de data.ny.gov en (fecha, b1..b5, bonus)."""
    out = []
    for r in filas:
        f = str(r.get("draw_date", ""))[:10]
        nums = [int(x) for x in str(r.get("winning_numbers", "")).split()]
        if jid == "powerball":
            if len(nums) != 6:
                continue
            blancas, bonus = nums[:5], nums[5]
        else:
            if len(nums) != 5 or not str(r.get("mega_ball", "")).strip():
                continue
            blancas, bonus = nums, int(r["mega_ball"])
        out.append(dict(fecha=f, **{f"b{i + 1}": n for i, n in enumerate(sorted(blancas))}, bonus=bonus))
    df = pd.DataFrame(out, columns=["fecha", "b1", "b2", "b3", "b4", "b5", "bonus"])
    return df.drop_duplicates("fecha").sort_values("fecha").reset_index(drop=True)


def descargar(obtener=None) -> dict:
    """Descarga los sorteos de cada juego; si falla, se queda con lo que ya tenía guardado."""
    os.makedirs(CARPETA, exist_ok=True)
    info = {}
    if obtener is None:
        import requests

        def obtener(url):
            r = requests.get(url, timeout=40, headers={"User-Agent": "ATLAS/1.0 (estudio estadístico)"})
            r.raise_for_status()
            return r.json()
    for jid, J in JUEGOS.items():
        try:
            df = parsear(jid, obtener(API.format(id=J["recurso"])))
            if len(df) < 50:
                raise ValueError(f"respuesta con solo {len(df)} sorteos")
            df.to_csv(_archivo(jid), index=False)
            info[jid] = dict(estado="ok", sorteos=len(df))
        except Exception as e:  # noqa: BLE001
            info[jid] = dict(estado="fallo", error=f"{type(e).__name__}: {e}"[:200])
    return info


def cargar(jid: str) -> pd.DataFrame:
    try:
        return pd.read_csv(_archivo(jid), dtype={"fecha": str})
    except Exception:  # noqa: BLE001
        return pd.DataFrame(columns=["fecha", "b1", "b2", "b3", "b4", "b5", "bonus"])


# ----------------------------------------------------------------------------- estadística
def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def p_chi2(x: float, gl: int) -> float:
    """P(chi² con gl grados ≥ x), aproximación de Wilson-Hilferty (precisa para gl ≥ 10)."""
    if gl <= 0:
        return 1.0
    z = ((x / gl) ** (1 / 3) - (1 - 2 / (9 * gl))) / math.sqrt(2 / (9 * gl))
    return float(1 - _phi(z))


def uniformidad(conteos: np.ndarray, n_sorteos: int, k: int) -> dict:
    """¿Salen todas las bolas por igual? Prueba chi² ajustada a extracciones sin reposición dentro del sorteo."""
    N = len(conteos); p = k / N; e = n_sorteos * p
    if n_sorteos == 0:
        return dict(p=1.0, chi2=0.0, gl=N - 1)
    T = float(((conteos - e) ** 2).sum() / (n_sorteos * p * (1 - p)))
    x = T * (N - 1) / N
    return dict(chi2=round(x, 2), gl=N - 1, p=round(p_chi2(x, N - 1), 4))


def _top(conteos, k, mayor=True, rng=None):
    """Los k más (o menos) frecuentes; los empates se rompen con un sorteo reproducible."""
    desempate = rng.random(len(conteos)) * 1e-6 if rng is not None else np.zeros(len(conteos))
    v = conteos + desempate if mayor else -(conteos + desempate)
    return np.sort(np.argsort(-v, kind="stable")[:k])


def backtest(B: np.ndarray, N: int, k: int, semilla: int) -> dict:
    """Califica cada estrategia sorteo a sorteo, usando solo los sorteos anteriores."""
    rng = np.random.default_rng(semilla)
    n = len(B)
    est = {"calientes": [], "frios": [], "recientes": [], "azar": []}
    cont = np.zeros(N)
    for t in range(n):
        if t >= CALENTAMIENTO:
            rec = np.zeros(N)
            for fila in B[max(0, t - VENTANA_RECIENTE):t]:
                rec[fila] += 1
            jug = dict(calientes=_top(cont, k, True, rng), frios=_top(cont, k, False, rng),
                       recientes=_top(rec, k, True, rng), azar=np.sort(rng.choice(N, k, replace=False)))
            real = set(B[t].tolist())
            for nombre, j in jug.items():
                est[nombre].append(len(real.intersection(j.tolist())))
        cont[B[t]] += 1
    esperado_por = k * k / N
    var_por = k * (k / N) * (1 - k / N) * (N - k) / (N - 1)
    out = {}
    for nombre, L in est.items():
        m = len(L); s = int(np.sum(L))
        z = (s - m * esperado_por) / math.sqrt(m * var_por) if m else 0.0
        out[nombre] = dict(sorteos=m, aciertos=s, esperado=round(m * esperado_por, 1),
                           promedio=round(s / m, 3) if m else 0.0, p=round(float(1 - _phi(z)), 4) if m else 1.0,
                           tres_o_mas=int(sum(1 for x in L if x >= 3)))
    return out


def proximo_sorteo(dias, hoy: dt.date) -> str:
    for j in range(0, 8):
        d = hoy + dt.timedelta(days=j)
        if d.weekday() in dias:
            return d.isoformat()
    return ""


def analizar(jid: str, df: pd.DataFrame, hoy: dt.date) -> dict:
    J = JUEGOS[jid]
    N, k, Bn = J["blancas"], J["k"], J["bonus"]
    base = dict(id=jid, nombre=J["nombre"], pais=J["pais"], nota=J["nota"], dias=J["dias_txt"],
                bonus_nombre=J["bonus_nombre"], blancas=N, bonus=Bn,
                probabilidad_premio_mayor=math.comb(N, k) * Bn, fuente="data.ny.gov (Estado de Nueva York)")
    d = df[df.fecha >= J["desde"]].reset_index(drop=True)
    if len(d) < CALENTAMIENTO + 10:
        return dict(base, estado="sin datos", sorteos=len(d))
    B = d[["b1", "b2", "b3", "b4", "b5"]].to_numpy(int) - 1
    cont = np.bincount(B.ravel(), minlength=N).astype(float)
    db = d[d.fecha >= J["bonus_desde"]]
    bon = db.bonus.to_numpy(int) - 1
    bon = bon[(bon >= 0) & (bon < Bn)]
    cont_b = np.bincount(bon, minlength=Bn).astype(float)
    uni = uniformidad(cont, len(d), k)
    if len(bon):
        e_b = len(bon) / Bn
        xb = float(((cont_b - e_b) ** 2 / e_b).sum())
        uni_b = dict(chi2=round(xb, 2), gl=Bn - 1, p=round(p_chi2(xb, Bn - 1), 4))
    else:
        uni_b = dict(chi2=0.0, gl=Bn - 1, p=1.0)
    rec = np.bincount(B[-VENTANA_RECIENTE:].ravel(), minlength=N)
    semilla = int(dt.date.fromisoformat(d.fecha.iloc[-1]).toordinal())
    rng = np.random.default_rng(semilla)
    fmt = lambda arr: [int(x) + 1 for x in arr]  # noqa: E731
    jug_cal = fmt(_top(cont, k, True, rng)); jug_fri = fmt(_top(cont, k, False, rng))
    jug_rec = fmt(_top(rec.astype(float), k, True, rng))
    jug_azar = fmt(np.sort(rng.choice(N, k, replace=False)))
    bon_cal = int(np.argmax(cont_b + rng.random(Bn) * 1e-6)) + 1 if len(bon) else 1
    bon_azar = int(rng.integers(Bn)) + 1
    orden = np.argsort(-cont, kind="stable")
    e_bola = len(d) * k / N
    bt = backtest(B, N, k, semilla=7 + len(jid))
    ultimos = [dict(fecha=r.fecha, blancas=[int(r.b1), int(r.b2), int(r.b3), int(r.b4), int(r.b5)], bonus=int(r.bonus))
               for r in d.tail(5).iloc[::-1].itertuples()]
    alguna = min(uni["p"], uni_b["p"], *(bt[s]["p"] for s in ("calientes", "frios", "recientes")))
    if alguna < 0.001:
        veredicto = ("observacion", "Algo se sale de lo normal. Antes de creerlo hay que verlo repetirse en sorteos nuevos.")
    else:
        veredicto = ("azar", "Compatible con el azar: las bolas salen por igual y ninguna estrategia le gana a escoger a ciegas.")
    return dict(base, estado="ok", sorteos=len(d), desde=d.fecha.iloc[0], hasta=d.fecha.iloc[-1],
                sorteos_bonus=int(len(bon)), proximo=proximo_sorteo(J["dias"], hoy),
                uniformidad=uni, uniformidad_bonus=uni_b, esperado_por_bola=round(e_bola, 1),
                mas_salidas=[dict(bola=int(i) + 1, veces=int(cont[i])) for i in orden[:5]],
                menos_salidas=[dict(bola=int(i) + 1, veces=int(cont[i])) for i in orden[::-1][:5]],
                jugadas=dict(calientes=dict(blancas=jug_cal, bonus=bon_cal),
                             recientes=dict(blancas=jug_rec, bonus=bon_cal),
                             frios=dict(blancas=jug_fri, bonus=bon_cal),
                             azar=dict(blancas=jug_azar, bonus=bon_azar)),
                backtest=bt, ultimos=ultimos, veredicto=dict(nivel=veredicto[0], texto=veredicto[1]))


def actualizar(descargar_ahora: bool, hoy: dt.date) -> dict:
    info = descargar() if descargar_ahora else {j: dict(estado="omitida") for j in JUEGOS}
    juegos = []
    for jid in JUEGOS:
        try:
            juegos.append(analizar(jid, cargar(jid), hoy))
        except Exception as e:  # noqa: BLE001
            juegos.append(dict(id=jid, nombre=JUEGOS[jid]["nombre"], estado="error", error=f"{type(e).__name__}: {e}"[:200]))
    return dict(descarga=info, juegos=juegos)
