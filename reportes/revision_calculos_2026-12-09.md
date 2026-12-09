# Revisión de cálculos de otros deportes (9-dic-2026)

Base: walk-forward de deportes_wf.py (nov-2024 a dic-2026, 7 ligas, probabilidad publicada sin ver el futuro).

## 1. Recomendación del día (cambio)
Antes: entre las opciones de 55-85 %, la que más se apartaba de la frecuencia de la liga (prob − base). Elegía donde el
modelo más discrepa y en NHL, MLB y LMP prometía 2 puntos más de lo que se cumplía.
Ahora: la más probable entre 55-85 % que supere la frecuencia de la liga.

| Liga | Antes: prometido → real | Ahora: prometido → real |
|---|---|---|
| NBA | 64.1 → 64.9 % | 68.9 → 69.5 % |
| NHL | 68.2 → 66.1 % | 77.4 → 75.2 % |
| MLB | 63.7 → 61.6 % | 69.6 → 69.0 % |
| NFL | 61.8 → 62.9 % | 68.1 → 69.3 % |
| NCAA varonil | 65.1 → 67.9 % | 69.7 → 71.8 % |
| NCAA femenil | 65.9 → 70.9 % | 69.6 → 73.7 % |
| LMP | 65.1 → 63.0 % | 70.5 → 71.2 % |

Mejora en cada temporada por separado. Ojo: más acierto con selecciones de momio más corto (en NHL, MLB y LMP casi
siempre el +1.5 del favorito); el rendimiento a momio justo no cambia.

## 2. Calibración (cambio)
Corrección q = sigmoide(a·logit(p) + lado·b) entrenada con temporadas anteriores y probada en la siguiente (log loss por juego):
NCAA femenil hándicap z −2.8 y margen z −2.8, NHL total de goles z −2.2, NCAA varonil hándicap z −2.1. En el hándicap el
«lado» ahora es quien da la línea (antes local/visitante; no se usaba en ningún hándicap). Siguen MLB y LMP total de
carreras y NHL marcador exacto. Sin mejora fuera de muestra (no se corrigen): ganador de NCAA (z −1.7 y −1.4; subestima
a los favoritos, pero la corrección no se sostiene por juego), hándicap de NHL, NBA y NFL, totales de NBA y NFL.

## 3. Revisado sin cambios
- Peso del mercado en el ganador: publicado frente a la cuota sola, log loss NBA 0.5818/0.5807, NFL 0.5930/0.5919,
  NHL 0.6671/0.6664, MLB 0.6788/0.6790; acierto igual. Subir el peso a 100 % no cambia nada apreciable.
- Par/impar de la NHL (70 % impar): es real (prórroga y gol a puerta vacía; 70.1 % en las dos últimas temporadas).
- «Alta confianza»: sigue cumpliendo (NBA 84.4 → 86.7 %, NHL 84.5 → 85.8 %, NCAA 84.5-84.7 → 89-91 %).
- Semana del 30-nov al 8-dic en vivo: NBA 21/42 (50 % con 65 % prometido) y NFL 7/14: muestras chicas; el walk-forward
  de NBA está calibrado.
