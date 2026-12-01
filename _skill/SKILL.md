---
name: deportes-predictor
description: Pronostica y analiza juegos de NBA, NFL, NHL, MLB, Liga Mexicana del Pacífico (LMP), Liga Mexicana de Beisbol (LMB) y basquetbol universitario NCAA (masculino y femenino) con modelos estadísticos (Elo + ratings de ataque/defensa con descanso y lanzadores abridores). Úsala cuando el usuario pida pronósticos, probabilidades, quién gana, spread, más/menos (over/under), run line, puck line, momios justos, ranking de poder, tendencias, récord contra el spread o análisis de equipos de basquetbol NBA o NCAA, futbol americano NFL, hockey NHL o beisbol MLB, de la Liga Mexicana del Pacífico (Tomateros, Naranjeros, Charros, Águilas, Venados, Yaquis, Cañeros, Algodoneros, Jaguares, Mayos) o de la Liga Mexicana de Beisbol (Diablos Rojos, Sultanes, Leones, Toros, Acereros, Olmecas, Pericos, Saraperos y demás).
---

# Deportes Predictor (NBA · NFL · NHL · MLB · LMP · LMB · NCAA)

Pronósticos probabilísticos con datos gratuitos y modelos validados con datos reales.
Scripts en `scripts/` (relativos a esta carpeta). Requiere Python 3.10+ con
`pandas numpy scipy pyarrow tabulate` (`pip install pandas numpy scipy pyarrow tabulate`;
si `pip` falla, `python -m pip install ...`). Los datos se guardan en `./deportes_data/`
(o en `DEPORTES_DATA_DIR`).

## Flujo de trabajo

1. **Actualizar datos** antes de cada análisis (los resultados cambian a diario):
   ```bash
   python scripts/fetch_data.py --sport nba --seasons 3
   python scripts/fetch_data.py --sport nfl --seasons 4
   python scripts/fetch_data.py --sport mlb --seasons 3
   python scripts/fetch_data.py --sport nhl --seasons 3
   python scripts/fetch_data.py --sport lmp --seasons 3
   python scripts/fetch_data.py --sport lmb --seasons 3
   python scripts/fetch_data.py --sport ncaam ncaaw --seasons 3
   ```
   Descarga resultados **y calendario futuro**. NFL trae líneas de cierre (spread, total,
   moneyline) y MLB los abridores (y los probables de juegos próximos). Si falla la red,
   pedir al usuario un archivo y usar `--file`.

2. **Tendencias** (`scripts/trends.py --sport nfl`): resumen por temporada (puntos, % local,
   % favorito, % cubre el local, % over), tabla con récord pitagórico y "suerte"
   (victorias reales − esperadas por diferencial: los equipos con mucha suerte suelen
   regresar), forma reciente, rachas, ATS y O/U (NFL), back-to-backs (NBA), juegos de una
   carrera (MLB, LMP y LMB). Ficha de equipo: `--team Chiefs --vs Bills`.

3. **Pronóstico** (`scripts/predict.py`):
   ```bash
   python scripts/predict.py --sport nba --home Lakers --away Celtics
   python scripts/predict.py --sport nfl --upcoming --days 7          # jornada completa con líneas
   python scripts/predict.py --sport nfl --home Chiefs --away Bills --spread -2.5 --total 47.5 --ml -135 +115
   python scripts/predict.py --sport mlb --home Yankees --away "Red Sox" --home-sp "Gerrit Cole" --away-sp "Garrett Crochet"
   python scripts/predict.py --sport mlb --ratings                    # ranking + mejores abridores
   ```
   Si el juego está en el calendario, toma fecha, descanso, abridores y líneas automáticamente.
   Devuelve probabilidad de victoria (Elo, ratings y final), marcador esperado, línea y total
   justos, momios justos americanos, y probabilidades contra las líneas dadas.
   Convención: `--spread` es la línea del **local** (negativa = favorito); `--ml` en momios
   americanos (local visita). Acepta nombres en inglés o español ("Vaqueros", "Yanquis").

4. **Validar** (`scripts/backtest.py --sport nba`): walk-forward sin fuga de información.
   Correrlo la primera vez y cuando pregunten qué tan confiable es. En NFL compara contra el
   mercado de cierre, ATS y over/under.

5. **Ajustar con contexto** (juicio, no automático). Antes del pronóstico final buscar en la
   web: lesiones y descansos de estrellas (NBA: load management; NFL: el QB vale ~3–7 pts;
   MLB: confirmar el abridor, bullpen cansado), clima en NFL/MLB (viento, lluvia), juegos sin
   importancia al final de temporada. MLB: si no hay abridor confirmado, decirlo. Ajustes
   moderados, explicados, y mostrando aparte la cifra del modelo puro.

## Cómo presentar

- Empezar con la conclusión: favorito, probabilidad, marcador esperado, línea y total
  justos. Luego tabla y 2–4 datos de tendencia que la apoyen o contradigan.
- Probabilidades, nunca certezas: un 65% pierde 1 de cada 3 veces. En MLB casi ningún
  juego pasa de 65–70%: es el deporte más aleatorio de los tres.
- Si el modelo difiere del mercado, la explicación más probable es información que el
  modelo no ve (lesiones, alineaciones). Las líneas de cierre son más precisas que el modelo
  (ver backtest). No recomendar apuestas ni montos; si el usuario apuesta, mencionar que
  con momio -110 se necesita 52.4% de acierto y recordar el juego responsable.
- Temporada baja (sin juegos programados): decirlo y ofrecer análisis de la temporada pasada.

## Rendimiento validado (datos reales, temporada fuera de la muestra de ajuste)

| Liga | Juegos | Log loss base → ensamble | Acierto ensamble | Referencia |
|---|---|---|---|---|
| NBA 2025-26 | 1,445 | 0.688 → 0.604 | 67.7% | modelos públicos buenos ≈ 0.60–0.62 |
| NFL 2025-26 | 405 | 0.693 → 0.637 | 62.7% | mercado de cierre 0.618 / 65.9% |
| MLB 2025 | 2,430 | 0.690 → 0.678 | 56.7% | mercado ≈ 0.675 / 57–58% |
| LMP 2025-26 y 2026-27 | 544 | 0.692 → 0.678 | ~58% | liga invernal muy pareja |
| LMB 2025 y 2026 | 2,003 | ≈0.69 → 0.677 | ~57% | liga de verano, 20 equipos |

Detalles de modelos, parámetros y fuentes: `references/metodologia.md`.

## Mercado (dashboard)

En el dashboard, `deportes/deportes_momios.py` guarda los momios de ESPN de NBA, NHL y MLB
(`deportes_data/MOMIOS_<LIGA>.csv`) y `deportes/nucleo.py` los mezcla con el modelo con los pesos
de `deportes/mercado_pesos.json` (ajustados con `nucleo.py --ajustar --ligas nba nhl mlb`).
Prueba 2025-26 / 2026: log loss NBA 0.603 → 0.576, NHL 0.684 → 0.676, MLB 0.682 → 0.679.
Para un pronóstico suelto con `predict.py`, pasar las líneas del día con `--spread --total --ml`.

## Limitaciones

- No conoce lesiones, alineaciones, traspasos recientes ni clima; el paso 5 lo cubre.
- Inicio de temporada: los ratings se apoyan en la anterior (con regresión a la media);
  más incertidumbre en las primeras 2–3 semanas.
- LMP y LMB: la fuente no trae abridores ni momios; las plantillas cambian mucho (refuerzos e
  importados), así que las probabilidades casi nunca pasan de 60%.
- MLB: abridores sin historial (novatos) se tratan como promedio. El run line no modela
  que el local no batea la 9.ª ganando.
- Playoffs: mismo modelo que temporada regular; series completas no se simulan (se puede
  hacer combinando probabilidades por juego).
