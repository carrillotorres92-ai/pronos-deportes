# Metodología

## Fuentes de datos (gratuitas, sin registro)
| Liga | Fuente | Contenido |
|---|---|---|
| NFL | nflverse `games.csv` (GitHub) | Resultados desde 1999, calendario futuro, spread/total/moneyline de cierre, descanso |
| NBA | sportsdataverse/hoopR (GitHub, parquet; requiere `pyarrow`) | Resultados y calendario por temporada; respaldo: API pública de ESPN (un request por día) |
| MLB | Retrosheet game logs (GitHub) + MLB Stats API | Temporadas cerradas con abridores; temporada en curso, postemporada y lanzadores probables |

Formato común en `deportes_data/<LIGA>.csv`: date, season, stype, home, away, hp, ap,
neutral, spread (línea del local), total_line, ml_home, ml_away, home_sp, away_sp.
Los nombres de lanzadores se normalizan (minúsculas, sin acentos) para unir las fuentes.

## Modelo 1: Elo
- Actualización: Δ = K · multiplicador(margen) · (resultado − esperado).
- Multiplicador de margen con corrección de autocorrelación (FiveThirtyEight):
  NBA ((m+3)^0.8)/(7.5+0.006·Δelo), NFL ln(m+1)·2.2/(0.001·Δelo+2.2), MLB suavizado.
- Parámetros: NBA K=20, localía 70; NFL K=20, localía 40; MLB K=4, localía 24.
- Entre temporadas cada rating regresa hacia la media (NBA 25%, NFL y MLB 33%).
- La diferencia de Elo se convierte en probabilidad con una logística ajustada a la liga.

## Modelo 2: ratings de ataque/defensa (mínimos cuadrados ponderados + ridge)
Para cada juego, dos ecuaciones:

    puntos_local     = μ + localía + ataque_local + defensa_visita + contexto + abridor_visita
    puntos_visitante = μ          + ataque_visita + defensa_local + contexto + abridor_local

- Peso de cada juego = exp(−ξ·días). ξ: NBA 0.012 (vida media ≈ 2 meses), NFL 0.005
  (≈ 4.5 meses), MLB 0.003 (≈ 7.5 meses).
- Ridge (penalización hacia el promedio) en ataque/defensa: NBA 3, NFL 3, MLB 55; abridores
  MLB 25. Evita que pocos juegos produzcan ratings extremos.
- Contexto estimado de los datos: NBA back-to-back (propio y rival), NFL bye y descanso
  corto (≤5 días). Los coeficientes se imprimen al correr predict.py.
- Distribuciones: NBA/NFL margen y total ~ Normal con σ de los residuos (discretizada a
  enteros, lo que da probabilidades de push en líneas enteras). MLB: carreras de cada equipo
  ~ Binomial Negativa con dispersión estimada.
- Corrección de localía en probabilidad de victoria (logit calibrado a la tasa histórica);
  necesaria sobre todo en MLB, donde el local no batea la 9.ª si va ganando.

## Ensamble
p = w·ratings + (1−w)·Elo. w: NBA 0.6, NFL 0.35 (Elo fue más estable con pocos juegos),
MLB 0.6. `backtest.py` reporta el w óptimo; cambiar con `--w` solo si es estable.

## Ajuste de parámetros
ξ, ridge y w se eligieron con backtest walk-forward en 2024 / 2024-25 y se verificaron en
2025 / 2025-26 sin volver a tocarlos. Repetir el ejercicio cada temporada:
`python scripts/backtest.py --sport nba --from 2024-10-22` y editar `SPORTS` en
`scripts/common.py`.

## Métricas
- Log loss y Brier (menor es mejor). Línea base: siempre la tasa histórica del local.
- Acierto: % de favoritos que ganan. Típico: NBA 65–69%, NFL 60–66%, MLB 55–58%.
- ATS: % de aciertos contra el spread de cierre (52.4% es el umbral de rentabilidad a -110).
  Por debajo de eso es lo normal: el mercado de cierre es muy eficiente.

## Ideas para extender
- Simular series de playoffs o el resto de la temporada (Monte Carlo con p por juego).
- NFL: ajuste por QB titular (nflverse trae `home_qb_name`), clima (temp, viento).
- MLB: bullpen, parque (factor de estadio), lineup vs mano del abridor.
- NBA: minutos de estrellas ausentes (requiere datos de jugadores).

## Ideas evaluadas y descartadas

- **Portero titular en NHL** (14-dic-2026, a pedido del usuario). Calidad de cada portero = goles evitados por juego
  frente a la atajada promedio de la liga (365 días), con decaimiento (vida media 300 o 1,000 días) y encogimiento
  (500 a 3,000 tiros); ajuste = titular menos el portero habitual del equipo (últimas 40 titularidades, vida media 20),
  porque la fuerza del equipo ya lo incluye. Bitácoras de porteros de la API de la NHL desde 2023-24. Efecto (beta en
  logit por gol evitado, 0.8 a 1.8) ajustado en 2024-25 y probado en 2025-26 (1,394 juegos) y 2026-27 (527):
  - Sobre lo publicado (modelo + mercado de cierre): −0.04% y +0.02% de log loss (IC −0.34% a +0.26% y −0.48% a +0.53%).
    El mercado ya incluye al portero.
  - Sobre el modelo solo (walk-forward sin momios): entre −0.01% y −0.44% según los parámetros, nunca con IC que
    excluya el cero; con suplentes claros (|ajuste| > 0.1 goles) −0.1% a −0.33%. La calidad absoluta (sin restar la del
    habitual) empeora (+0.2% a +0.6% en 2025-26).
  No se incluye. Además, el titular se confirma el mismo día que ESPN publica la línea, así que no hay juegos en que
  se pueda usar el portero sin que el mercado ya lo tenga. Datos de porteros: `_datos/POR_NHL.csv` (desde oct-2025).
