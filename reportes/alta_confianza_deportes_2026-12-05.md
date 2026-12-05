# «Alta confianza» y calibración por mercado — otros deportes (5-dic-2026)

## Datos
Walk-forward de todas las opciones publicadas por juego (`deportes_wf.py`): el modelo se reentrena solo con
juegos anteriores y se guarda la probabilidad publicada, la frecuencia de la liga (base) y si se cumplió.

| Liga | Juegos |
|---|---|
| NBA | 2,745 |
| NHL | 3,072 |
| NFL | 685 |
| MLB | 4,620 |
| LMP | 816 |
| NCAA masculino | 11,601 |
| NCAA femenino | 11,116 |

## Calibración (`calibracion_mercados.py`)
Corrección q = sigmoide(a·logit(p) + lado·b), aprendida con una mitad y juzgada con la otra (en ambos sentidos).
Solo se aplica donde mejoró el log loss en las dos direcciones:

| Liga · mercado | a | b |
|---|---|---|
| NHL · marcador exacto | 1.0629 | −0.0202 |
| MLB · total de carreras | 0.9577 | 0.1009 |
| LMP · total de carreras | 0.9592 | 0.1822 |

Ganador, hándicap y totales de NBA/NFL/NHL ya estaban calibrados. El ganador de la NCAA mejoraba en log loss,
pero inflaba a los favoritos de 80–90 % (prometían 85 % y se cumplía 82–83 %), así que no se corrige.
La tabla por liga × mercado × tramo se publica en la sección Calibración del tablero (`calibracion_mercados.json`).

## Regla «Alta confianza» (`confianza.py`)
Una selección por juego:
- probabilidad publicada entre 80 y 90 %;
- solo si supera la frecuencia de la liga (prob ≥ base);
- de las que quedan, la que más se aparta de la liga (prob − base).

Quedan fuera las opciones por jugador, la prórroga, el marcador exacto, ganador y total, y par/impar.
Ligas excluidas: LMP (en la 1ª mitad prometía 84 % y se cumplió 57 %, con solo 7 casos) y LMB (sin prueba).

Prueba fuera de muestra (regla vista en la 1ª mitad, juzgada en la 2ª):

| Liga | Prometido | Real | Juegos con selección |
|---|---|---|---|
| NBA | 84.4 % | 85.4 % | 17 % |
| NFL | 84.5 % | 90.2 % | 12 % |
| NHL | 83.5 % | 86.2 % | 32 % |
| NCAA masculino | 84.6 % | 87.7 % | 19 % |
| NCAA femenino | 84.9 % | 90.2 % | 25 % |

MLB casi nunca llega a 80 %.

Periodo completo (en `fiabilidad.json`):

| Liga | Prometido | Real | Selecciones |
|---|---|---|---|
| NBA | 84.4 % | 86.6 % | 464 |
| NFL | 84.2 % | 91.2 % | 68 |
| NHL | 84.5 % | 85.7 % | 1,344 |
| MLB | 81.0 % | 92.9 % | 28 |
| NCAA masculino | 84.5 % | 89.1 % | 2,040 |
| NCAA femenino | 84.7 % | 91.3 % | 2,523 |

La selección de cada juego se califica a diario en el resumen del día y de la semana (`ac_acierto`).
Cada lunes se repite el walk-forward y se recalibra (`nube/corrida.sh`).
