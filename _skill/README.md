# deportes-predictor — Habilidad para Claude Code (NBA · NFL · MLB)

## Instalación
1. Descomprime el zip dentro de la misma carpeta que la habilidad de fútbol:
   - Windows: `%USERPROFILE%\.claude\skills\`
   - Mac: `~/.claude/skills/`
   Debe quedar `.claude/skills/deportes-predictor/SKILL.md`.
2. Instala la dependencia nueva (las demás ya las tienes):
   - Windows: `python -m pip install pyarrow`
   - Mac: `python3 -m pip install pyarrow`
3. Cierra y vuelve a abrir Claude Code.

## Ejemplos de peticiones
- "¿Quién gana el Chiefs vs Bills este domingo? Dame spread y total justos"
- "Pronostica todos los juegos de la NFL de esta semana y compáralos con las líneas"
- "Tendencias de la NBA: qué equipos tienen récord inflado por suerte"
- "Dodgers vs Padres con Yamamoto vs Darvish, ¿quién es favorito?"
- "¿Qué tan confiable es el modelo de la MLB?"

## Uso directo
```bash
python scripts/fetch_data.py --sport nfl nba mlb --seasons 3
python scripts/trends.py --sport nfl
python scripts/predict.py --sport nfl --upcoming --days 7
python scripts/backtest.py --sport nba
```
Las predicciones son probabilísticas y no garantizan resultados.
