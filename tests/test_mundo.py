"""Loterías del mundo: lectura de data.ny.gov, pruebas de uniformidad y evaluación sin mirar el futuro."""
import datetime as dt

import numpy as np
import pandas as pd

from atlas import mundo


def _sinteticos(jid, n, semilla=1):
    J = mundo.JUEGOS[jid]
    rng = np.random.default_rng(semilla)
    d0 = dt.date.fromisoformat(max(J["desde"], J["bonus_desde"]))
    filas = []
    for i in range(n):
        b = sorted(rng.choice(J["blancas"], 5, replace=False) + 1)
        filas.append(dict(fecha=(d0 + dt.timedelta(days=3 * i)).isoformat(), **{f"b{j + 1}": int(x) for j, x in enumerate(b)},
                          bonus=int(rng.integers(J["bonus"]) + 1)))
    return pd.DataFrame(filas)


def test_parsear_formatos_oficiales():
    pb = mundo.parsear("powerball", [{"draw_date": "2026-11-30T00:00:00.000", "winning_numbers": "01 04 32 51 68 23",
                                      "multiplier": "2"}])
    assert pb.iloc[0].tolist() == ["2026-11-30", 1, 4, 32, 51, 68, 23]
    mm = mundo.parsear("megamillions", [{"draw_date": "2026-11-27T00:00:00.000", "winning_numbers": "08 16 18 33 48",
                                         "mega_ball": "19"}, {"draw_date": "x", "winning_numbers": "1 2"}])
    assert len(mm) == 1 and mm.iloc[0].bonus == 19


def test_azar_no_da_senal():
    for jid in mundo.JUEGOS:
        r = mundo.analizar(jid, _sinteticos(jid, 900), dt.date(2030, 1, 1))
        assert r["estado"] == "ok"
        assert r["uniformidad"]["p"] > 0.001
        bt = r["backtest"]
        assert bt["azar"]["sorteos"] == 800
        for k in ("calientes", "frios", "recientes", "azar"):
            assert abs(bt[k]["aciertos"] - bt[k]["esperado"]) < 6 * bt[k]["esperado"] ** 0.5
        assert len(r["jugadas"]["calientes"]["blancas"]) == 5


def test_sesgo_se_detecta():
    df = _sinteticos("powerball", 900)
    df.loc[:, "b1"] = np.where(np.arange(len(df)) % 2 == 0, 7, df.b1)     # la bola 7 sale en la mitad de los sorteos
    r = mundo.analizar("powerball", df, dt.date(2030, 1, 1))
    assert r["uniformidad"]["p"] < 0.001 and r["mas_salidas"][0]["bola"] == 7


def test_pocos_datos():
    r = mundo.analizar("megamillions", _sinteticos("megamillions", 20), dt.date(2030, 1, 1))
    assert r["estado"] == "sin datos"
