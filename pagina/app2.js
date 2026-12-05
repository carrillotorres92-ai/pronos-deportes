// «Recomendaciones», «Resultados», «Posiciones» y «Calibración»
const resumenResultados = (rows) => {
  const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
  return ['Todas', ...new Set(rows.map((r) => r.liga))].map((liga) => {
    const g = liga === 'Todas' ? rows : rows.filter((r) => r.liga === liga);
    const rec = g.filter((x) => x.rec_acierto !== null && x.rec_acierto !== undefined && x.rec_acierto !== '');
    const ats = g.filter((x) => x.ats_acierto !== null && x.ats_acierto !== undefined && x.ats_acierto !== '');
    return {
      liga, juegos: g.length,
      ganador_acertado: mean(g.map((x) => Number(x.acierto_ganador))),
      error_total: mean(g.map((x) => Math.abs(Number(x.total_previsto) - Number(x.total_real)))),
      error_margen: mean(g.map((x) => Math.abs(Number(x.margen_previsto) - Number(x.margen_real)))),
      rec_jugadas: rec.length, rec_acertadas: rec.reduce((a, x) => a + Number(x.rec_acierto), 0),
      ats_acierto: ats.length ? mean(ats.map((x) => Number(x.ats_acierto))) : null,
    };
  });
};
dash.calc('dia_resumen', { inputs: ['dia'], title: 'Resumen del día anterior',
  description: 'Por liga y en total: juegos, ganador acertado, error medio en puntos totales y margen, recomendaciones acertadas y acierto contra el spread.',
  fn: resumenResultados });
dash.calc('semana_resumen', { inputs: ['semana'], title: 'Resumen de la semana anterior',
  description: 'Lo mismo que el resumen del día anterior, con los juegos de lunes a domingo de la semana previa.',
  fn: resumenResultados });

(() => {
  const { F, el, mark, enc } = LX;
  const REC_MIN = 0.55, REC_MAX = 0.85;   // rango de probabilidad de la recomendación (constante del método)
  dash.draw('k-rmin', (n) => { n.textContent = F.pct(REC_MIN); });
  dash.draw('k-rmax', (n) => { n.textContent = F.pct(REC_MAX); });
  const GRUPOS = ['Ganador', 'Resultado en tiempo regular', 'Doble oportunidad (tiempo regular)', 'Hándicap', 'Total de puntos',
    'Total de goles', 'Puntos por equipo', 'Goles por equipo (con prórroga)', 'Margen', 'Ganador y total', 'Ambos anotan',
    '¿Habrá prórroga?', 'Total de goles par o impar', 'Marcador exacto (con prórroga)', 'Total de carreras'];
  const esRec = (r) => r.recomendada === true || r.recomendada === 'true';
  const miLista = () => { const v = LX.P().mi_lista; return Array.isArray(v) ? v.map(String) : []; };
  const toggle = (sel) => { const l = miLista(); dash.setParams({ mi_lista: l.includes(sel) ? l.filter((s) => s !== sel) : [...l, sel] }); };
  const cuotaTxt = (c) => (c == null || c === '' || !(Number(c) > 1) ? '—' : F.dec2(Number(c)));
  const hoy = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const inicioDe = () => { const js = LX.rows('juegos') || []; return new Map(js.map((g) => [g.id, g])); };
  const fill = (sel, opts, value, on) => {
    if (sel === document.activeElement) return;
    sel.replaceChildren(...opts.map(([v, t]) => new Option(t, v)));
    sel.value = value;
    sel.onchange = () => on(sel.value);
  };
  const partidoCell = (r, gm) => {
    const td = el('td');
    const fila = el('div', 'lx-pc');
    const crs = el('span', 'crs');
    const g = gm.get(r.id);
    if (g) crs.append(LX.crest(r.liga, g.visitante, 26), LX.crest(r.liga, g.local, 26));
    fila.append(crs, el('span', null, r.partido));
    td.append(fila);
    const dia = g ? F.diaLocal(g) : String(r.fecha);
    const s = el('small', null, r.liga + ' · ' + F.fecha(dia) + (g && g.inicio ? ' · ' + F.hora(g.inicio) : ''));
    if (dia === hoy()) s.append(el('span', 'lx-badge hoy', 'Hoy'));
    td.append(s);
    return td;
  };
  const btn = (sel, on, a, b) => {
    const x = el('button', 'lx-btn', on ? a : b);
    x.type = 'button';
    x.setAttribute('aria-pressed', String(on));
    x.addEventListener('click', () => toggle(sel));
    return x;
  };

  // recomendación por partido
  const recs = () => { const m = LX.rows('mercados'); return m ? m.filter(esRec) : null; };
  const fechaRec = (rs, gm) => {
    const fs = [...new Set(rs.map((r) => (gm.get(r.id) ? F.diaLocal(gm.get(r.id)) : String(r.fecha))))].sort();
    const p = LX.P().rfecha;
    if (p === '' || fs.includes(p)) return [fs, p];
    return [fs, fs.includes(hoy()) ? hoy() : ''];
  };
  dash.draw('sel-rliga', (s) => {
    const rs = recs();
    if (!rs) { s.replaceChildren(); return; }
    const ls = [...new Set(rs.map((r) => r.liga))];
    fill(s, [['', 'Todas las ligas'], ...ls.map((l) => [l, l])], ls.includes(LX.P().rliga) ? LX.P().rliga : '', (v) => dash.setParams({ rliga: v || null }));
  });
  dash.draw('sel-rfecha', (s) => {
    const rs = recs();
    if (!rs) { s.replaceChildren(); return; }
    const [fs, cur] = fechaRec(rs, inicioDe());
    fill(s, [['', 'Todas las fechas'], ...fs.map((f) => [f, F.fecha(f) + (f === hoy() ? ' (hoy)' : '')])], cur, (v) => dash.setParams({ rfecha: v }));
  });
  dash.draw('rec', (tb) => {
    const rs = recs();
    tb.replaceChildren();
    if (!rs) return;
    const gm = inicioDe();
    const [, f] = fechaRec(rs, gm);
    const lg = LX.P().rliga || '';
    const lista = miLista();
    const dia = (r) => (gm.get(r.id) ? F.diaLocal(gm.get(r.id)) : String(r.fecha));
    rs.filter((r) => (!lg || r.liga === lg) && (!f || dia(r) === f))
      .sort((a, b) => String((gm.get(a.id) || {}).inicio || a.fecha).localeCompare(String((gm.get(b.id) || {}).inicio || b.fecha)))
      .forEach((r) => {
        const tr = el('tr');
        tr.dataset.key = r.sel;
        const act = el('td');
        act.append(btn(r.sel, lista.includes(r.sel), 'En mi lista ✓', '+ Añadir'));
        tr.append(partidoCell(r, gm), el('td', null, r.mercado), el('td', 'num', F.pct(Number(r.prob))), el('td', 'num', F.pct(Number(r.base))),
          el('td', 'num', F.dec2(Number(r.cuota_justa))), el('td', 'num', cuotaTxt(r.cuota)), act);
        tb.append(tr);
      });
  });

  // arma tu lista
  const cJuegos = () => {
    const js = LX.rows('juegos');
    if (!js) return null;
    const ls = [...new Set(js.map((g) => g.liga))];
    const L = ls.includes(LX.P().cliga) ? LX.P().cliga : ls[0];
    const gs = js.filter((g) => g.liga === L).sort((a, b) => String(a.inicio || a.fecha).localeCompare(String(b.inicio || b.fecha)));
    const g = gs.find((x) => x.id === LX.P().cjuego) || gs[0] || null;
    return { ls, L, gs, g };
  };
  dash.draw('sel-cliga', (s) => {
    const c = cJuegos();
    if (!c) { s.replaceChildren(); return; }
    fill(s, c.ls.map((l) => [l, l]), c.L, (v) => dash.setParams({ cliga: v, cjuego: null }));
  });
  dash.draw('sel-cjuego', (s) => {
    const c = cJuegos();
    if (!c) { s.replaceChildren(); return; }
    fill(s, c.gs.map((g) => [g.id, g.visitante + ' @ ' + g.local + ' · ' + F.fecha(F.diaLocal(g)) + (g.inicio ? ' ' + F.hora(g.inicio) : '')]), c.g ? c.g.id : '',
      (v) => dash.setParams({ cjuego: v }));
  });
  dash.draw('opts', (n) => {
    const c = cJuegos();
    const m = LX.rows('mercados');
    n.replaceChildren();
    if (!c || !m || !c.g) { n.textContent = '—'; return; }
    const g = c.g;
    const W = 'id=' + enc(g.id);
    const vs = el('div', 'lx-vs');
    const lado = (name, f) => { const d = el('div', 'eq'); d.append(LX.crest(g.liga, name, 44), mark(el('b', null, name), 'juegos', f, W)); return d; };
    const mid = el('div', 'mid');
    mid.append(el('span', 'x', '@'), mark(el('small', null, F.fecha(g.fecha)), 'juegos', 'fecha', W));
    if (g.inicio) mid.append(mark(el('small', null, F.hora(g.inicio)), 'juegos', 'inicio', W));
    vs.append(lado(g.visitante, 'visitante'), mid, lado(g.local, 'local'));
    n.append(vs);
    const lista = miLista();
    const ops = m.filter((r) => r.id === g.id);
    const grupos = [...GRUPOS.filter((x) => ops.some((r) => r.grupo === x)), ...new Set(ops.map((r) => r.grupo).filter((x) => !GRUPOS.includes(x)))];
    const jug = grupos.filter((x) => x.startsWith('Jugador'));
    if (jug.length) n.append(el('p', 'lx-note', 'Por jugador: proyección del modelo con sus últimos juegos, los minutos que suele jugar y lo que se espera que anote su equipo. Fuera quedan los que el reporte de ESPN da como baja o duda seria. Toca un grupo para abrirlo.'));
    grupos.forEach((gr) => {
      const esJ = gr.startsWith('Jugador');
      const box = el(esJ ? 'details' : 'div', esJ ? 'lx-grupo lx-fold' : 'lx-grupo');
      if (esJ) { const sm = el('summary'); sm.append(el('h4', null, gr.replace('Jugador · ', 'Por jugador · '))); box.append(sm); }
      else box.append(el('h4', null, gr));
      const grid = el('div', 'lx-opts');
      ops.filter((r) => r.grupo === gr).forEach((r) => {
        const w = 'sel=' + enc(r.sel);
        const b = el('button', 'lx-opt');
        b.type = 'button';
        b.setAttribute('aria-pressed', String(lista.includes(r.sel)));
        const t = el('span', 't');
        t.append(mark(el('span', null, r.mercado), 'mercados', 'mercado', w));
        if (esRec(r)) t.append(el('span', 'lx-badge hoy', 'Recomendada'));
        if (g.ac_sel && r.sel === g.ac_sel) t.append(el('span', 'lx-badge hoy', 'Alta confianza'));
        const v = el('span', 'v');
        const cj = el('small');
        cj.append(el('span', null, 'cuota justa '), mark(el('span', null, F.dec2(Number(r.cuota_justa))), 'mercados', 'cuota_justa', w));
        if (Number(r.cuota) > 1) cj.append(el('span', null, ' · mercado '), mark(el('span', null, F.dec2(Number(r.cuota))), 'mercados', 'cuota', w));
        v.append(mark(el('b', null, F.pct(Number(r.prob))), 'mercados', 'prob', w), cj);
        b.append(t, v);
        b.addEventListener('click', () => toggle(r.sel));
        grid.append(b);
      });
      box.append(grid);
      n.append(box);
    });
  });

  // mi lista
  const sels = () => {
    const m = LX.rows('mercados');
    if (!m) return null;
    const by = new Map(m.map((r) => [r.sel, r]));
    return miLista().map((s) => by.get(s)).filter(Boolean);
  };
  dash.draw('milista', (tb) => {
    const ss = sels();
    tb.replaceChildren();
    if (!ss) return;
    const gm = inicioDe();
    ss.forEach((r) => {
      const tr = el('tr');
      tr.dataset.key = r.sel;
      const act = el('td');
      act.append(btn(r.sel, true, 'Quitar', 'Quitar'));
      tr.append(partidoCell(r, gm), el('td', null, r.mercado), el('td', 'num', F.pct(Number(r.prob))), el('td', 'num', F.dec2(Number(r.cuota_justa))),
        el('td', 'num', cuotaTxt(r.cuota)), act);
      tb.append(tr);
    });
  });
  dash.draw('lista-kpis', (n) => {
    const ss = sels();
    n.replaceChildren();
    if (!ss) { n.textContent = '—'; return; }
    const k = (v, lab) => { const d = el('div', 'lx-kpi'); d.append(el('b', null, v), el('span', null, lab)); return d; };
    if (!ss.length) { n.append(k('0', 'selecciones')); return; }
    const prob = ss.reduce((a, r) => a * Number(r.prob), 1);
    const cuota = ss.every((r) => Number(r.cuota) > 1) ? ss.reduce((a, r) => a * Number(r.cuota), 1) : null;
    n.append(...[k(F.int(ss.length), ss.length === 1 ? 'selección' : 'selecciones'), k(F.pct1(prob), 'probabilidad de acertar todas'), k(F.dec2(1 / prob), 'cuota justa'),
      cuota == null ? null : k(F.dec2(cuota), 'cuota del mercado'), cuota == null ? null : k(d3.format('+.0%')(prob * cuota - 1), 'valor esperado por unidad')].filter(Boolean));
  });
  dash.draw('lista-nota', (n) => {
    const ss = sels();
    if (!ss) { n.textContent = ''; return; }
    const ids = ss.map((r) => r.id);
    n.textContent = !ss.length ? 'Tu lista está vacía: añade selecciones desde la recomendación por partido o desde «Arma tu lista».'
      : ids.length !== new Set(ids).size ? 'Hay dos o más selecciones del mismo juego: no son independientes, así que el producto no es la probabilidad real de acertarlas todas.' : '';
  });
  document.querySelectorAll('#lx-vaciar').forEach((b) => b.addEventListener('click', () => dash.setParams({ mi_lista: [] })));
})();

// ---------------- Resultados ----------------
(() => {
  const { F, el, mark, enc } = LX;
  const src = () => LX.res();
  const datos = () => LX.rows(src());
  dash.draw('res-titulo', (n) => {
    const rs = datos();
    if (!rs || !rs.length) { n.textContent = ''; return; }
    const s = String(rs[0].semana).split(' a ');
    n.dataset.source = src();
    n.dataset.field = 'semana';
    n.dataset.row = '0';
    n.textContent = s.length === 2 ? 'del ' + F.fecha(s[0]) + ' al ' + F.fecha(s[1]) : F.fecha(s[0]);
  });
  dash.draw('sel-resliga', (s) => {
    const rs = datos();
    if (!rs) { s.replaceChildren(); return; }
    const ls = [...new Set(rs.map((r) => r.liga))];
    if (s === document.activeElement) return;
    s.replaceChildren(new Option('Todas las ligas', ''), ...ls.map((l) => new Option(l, l)));
    s.value = ls.includes(LX.P().resliga) ? LX.P().resliga : '';
    s.onchange = () => dash.setParams({ resliga: s.value || null });
  });
  dash.draw('res-kpis', (n) => {
    const id = src() + '_resumen';
    const R = LX.rows(id);
    n.replaceChildren();
    if (!R) { n.textContent = '—'; return; }
    const r = R.find((x) => x.liga === (LX.P().resliga || 'Todas'));
    if (!r) { n.append(el('p', 'lx-note', 'No hubo juegos en ese periodo.')); return; }
    const w = 'liga=' + enc(r.liga);
    const k = (v, f, lab, ic) => { const d = el('div', 'lx-kpi'); d.append(el('span', 'ic', ic), mark(el('b', null, v), id, f, w), el('span', null, lab)); return d; };
    n.append(...[k(F.int(r.juegos), 'juegos', 'juegos', '#'), r.ganador_acertado == null ? null : k(F.pct(r.ganador_acertado), 'ganador_acertado', 'ganador acertado', '✓'),
      k(F.int(r.rec_acertadas), 'rec_acertadas', 'recomendaciones acertadas', '★'), k(F.int(r.rec_jugadas), 'rec_jugadas', 'recomendaciones evaluadas', '='),
      r.error_total == null ? null : k(F.dec(r.error_total), 'error_total', 'error medio en el total', '↕'),
      r.error_margen == null ? null : k(F.dec(r.error_margen), 'error_margen', 'error medio en el margen', '±'),
      r.ats_acierto == null ? null : k(F.pct(r.ats_acierto), 'ats_acierto', 'acierto contra el spread', '$')].filter(Boolean));
  });
  dash.draw('res-cards', (box) => {
    const rs = datos();
    box.replaceChildren();
    if (!rs) { box.textContent = '—'; return; }
    const s = src();
    const lg = LX.P().resliga || '';
    const list = rs.filter((r) => !lg || r.liga === lg).sort((a, b) => String(a.fecha).localeCompare(String(b.fecha)) || String(a.liga).localeCompare(String(b.liga)));
    if (!list.length) { box.append(el('p', 'lx-note', 'No hubo juegos en ese periodo.')); return; }
    list.forEach((r) => {
      const W = 'id=' + enc(r.id);
      const c = el('article', 'lx-card lx-sem-card');
      const h = el('div', 'lx-sem-head');
      const t = el('div');
      const nm = el('div', 'lx-sem-teams');
      nm.append(LX.crest(r.liga, r.visitante, 24), LX.crest(r.liga, r.local, 24), mark(el('b', null, r.partido), s, 'partido', W));
      t.append(nm, el('small', null, r.liga + ' · ' + F.fecha(r.fecha)));
      h.append(t, mark(el('span', 'lx-sem-score', r.marcador), s, 'marcador', W));
      c.append(h);
      const tb = el('div', 'lx-sem-rows');
      const hdr = el('div', 'lx-sem-row lx-sem-hdr');
      hdr.append(el('span'), el('span', null, 'Pronóstico'), el('span', null, 'Real'));
      tb.append(hdr);
      const fila = (lab, a, b, ok) => {
        const f = el('div', 'lx-sem-row');
        const l = el('span', null, lab);
        if (ok === 1) l.append(el('span', 'lx-sem-ok', ' ✓'));
        if (ok === 0) l.append(el('span', 'lx-sem-no', ' ✗'));
        f.append(l, a, b);
        tb.append(f);
      };
      const gp = el('span');
      gp.append(mark(el('span', null, r.ganador_previsto), s, 'ganador_previsto', W), el('span', null, ' ('), mark(el('span', null, F.pct(Number(r.prob_ganador_previsto))), s, 'prob_ganador_previsto', W), el('span', null, ')'));
      fila('Ganador', gp, mark(el('span', null, r.ganador_real), s, 'ganador_real', W), Number(r.acierto_ganador));
      fila('Total', mark(el('span', null, F.dec(Number(r.total_previsto))), s, 'total_previsto', W), mark(el('span', null, F.int(Number(r.total_real))), s, 'total_real', W));
      fila('Margen local', mark(el('span', null, F.sig1(Number(r.margen_previsto))), s, 'margen_previsto', W), mark(el('span', null, d3.format('+d')(Number(r.margen_real))), s, 'margen_real', W));
      if (r.rec_mercado) {
        const a = el('span', 'lx-sem-txt');
        a.append(mark(el('span', null, r.rec_mercado), s, 'rec_mercado', W), el('span', null, ' ('), mark(el('span', null, F.pct(Number(r.rec_prob))), s, 'rec_prob', W), el('span', null, ')'));
        const ok = r.rec_acierto == null ? null : Number(r.rec_acierto);
        fila('Recomendación', a, el('span', null, ok == null ? 'Empate en la línea' : ok ? 'Se cumplió' : 'No se cumplió'), ok);
      }
      if (r.ats_pick) {
        const ok = r.ats_acierto == null ? null : Number(r.ats_acierto);
        fila('Contra el spread', mark(el('span', 'lx-sem-txt', r.ats_pick), s, 'ats_pick', W), el('span', null, ok == null ? 'Empate' : ok ? 'Cubrió' : 'No cubrió'), ok);
      }
      c.append(tb);
      if (r.reconstruido === true || r.reconstruido === 'true') c.append(el('p', 'lx-note', 'Reconstruido con el modelo y solo datos anteriores al juego.'));
      box.append(c);
    });
  });
})();

// ---------------- Posiciones ----------------
(() => {
  const { F, el, enc } = LX;
  const tabla = () => { const r = LX.rows('posiciones'); return r ? r.filter((x) => x.liga === LX.liga()) : null; };
  dash.draw('pos', (tb) => {
    const rs = tabla();
    tb.replaceChildren();
    if (!rs) return;
    const grupos = [...new Set(rs.map((r) => r.grupo))].sort();
    grupos.forEach((gname) => {
      const gr = el('tr', 'grp');
      const td = el('td', null, gname);
      td.colSpan = 11;
      gr.append(td);
      tb.append(gr);
      rs.filter((r) => r.grupo === gname).sort((a, b) => Number(a.pos) - Number(b.pos)).forEach((r) => {
        const tr = el('tr');
        tr.dataset.key = r.clave;
        if (/^#[0-9a-fA-F]{6}$/.test(String(r.zona_color))) tr.style.setProperty('--zc', r.zona_color);
        if (r.zona) tr.title = r.zona;
        const eq = el('td');
        const d = el('div', 'lx-pos-eq');
        d.append(LX.crest(r.liga, r.equipo, 26), el('span', null, r.equipo));
        eq.append(d);
        const fm = el('td', 'opt');
        String(r.forma || '').split('').forEach((ch) => fm.append(el('span', 'lx-f lx-f-' + ch, ch)));
        tr.append(el('td', null, String(r.pos)), eq, el('td', 'num', String(r.pj)), el('td', 'num', String(r.g)), el('td', 'num', String(r.p)),
          el('td', 'num pts', d3.format('.3f')(Number(r.pct)).replace(/^0/, '')),
          r.conf_rec != null ? el('td', 'num', String(r.conf_rec)) : r.pts != null ? el('td', 'num pts', String(r.pts)) : el('td', 'num', Number(r.jd) === 0 ? '—' : d3.format('~f')(Number(r.jd))),
          el('td', 'num opt', F.int(Number(r.pf))), el('td', 'num opt', F.int(Number(r.pc))), el('td', 'num', d3.format('+d')(Number(r.dif))), fm);
        tb.append(tr);
      });
    });
  });
  dash.draw('pos-ley', (n) => {
    const rs = tabla();
    n.replaceChildren();
    if (!rs) { n.textContent = '—'; return; }
    const zs = [];
    rs.forEach((r) => { if (r.zona && !zs.some((z) => z[0] === r.zona)) zs.push([r.zona, r.zona_color]); });
    zs.forEach(([z, c]) => {
      const i = el('span');
      const dot = el('span', 'lx-dot');
      if (/^#[0-9a-fA-F]{6}$/.test(String(c))) dot.style.background = c;
      i.append(dot, el('span', null, z));
      n.append(i);
    });
  });
})();

// ---------------- Calibración ----------------
(() => {
  const { F, el, mark, enc } = LX;
  const COL = { NBA: 'var(--lx-c-local)', NFL: 'var(--lx-c-visita)', MLB: 'var(--lx-red)', NCAAM: 'var(--lx-mute)', NCAAW: '#7b5ea7', NHL: '#2f6f9f', LMP: '#b8732e', LMB: '#2e7d5b' };
  dash.draw('cal-ley', (n) => {
    const rs = LX.rows('calibracion');
    n.replaceChildren();
    if (!rs) { n.textContent = '—'; return; }
    [...new Set(rs.map((r) => r.liga))].forEach((l) => {
      const s = el('span');
      const d = el('span', 'lx-dot'); d.style.background = COL[l] || 'var(--lx-mute)';
      s.append(d, el('span', null, ' ' + l));
      n.append(s);
    });
  });
  dash.draw('cal', (n) => {
    const rs = LX.rows('calibracion');
    n.replaceChildren();
    if (!rs) return;
    const W = 320, m = { l: 40, r: 12, t: 12, b: 36 };
    const x = d3.scaleLinear([0, 1], [m.l, W - m.r]);
    const y = d3.scaleLinear([0, 1], [W - m.b, m.t]);
    const svg = d3.create('svg').attr('viewBox', `0 0 ${W} ${W}`).attr('width', '100%').attr('role', 'img').attr('aria-label', 'Curva de calibración por liga');
    const t = [0, 0.2, 0.4, 0.6, 0.8, 1];
    svg.append('g').selectAll('line').data(t).join('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y).attr('y2', y).style('stroke', 'var(--cds-chart-grid)');
    svg.append('g').selectAll('line').data(t).join('line').attr('y1', m.t).attr('y2', W - m.b).attr('x1', x).attr('x2', x).style('stroke', 'var(--cds-chart-grid)');
    svg.append('g').selectAll('text').data(t).join('text').attr('x', m.l - 6).attr('y', (d) => y(d) + 4).attr('text-anchor', 'end').attr('class', 'lx-ax').text((d) => F.pct(d));
    svg.append('g').selectAll('text').data(t).join('text').attr('x', x).attr('y', W - m.b + 16).attr('text-anchor', 'middle').attr('class', 'lx-ax').text((d) => F.pct(d));
    svg.append('text').attr('x', (m.l + W - m.r) / 2).attr('y', W - 4).attr('text-anchor', 'middle').attr('class', 'lx-ax').text('Probabilidad pronosticada');
    svg.append('text').attr('transform', `translate(11 ${(m.t + W - m.b) / 2}) rotate(-90)`).attr('text-anchor', 'middle').attr('class', 'lx-ax').text('Frecuencia real');
    svg.append('line').attr('x1', x(0)).attr('y1', y(0)).attr('x2', x(1)).attr('y2', y(1)).style('stroke', 'var(--lx-mute)').style('stroke-dasharray', '4 4');
    const maxN = d3.max(rs, (d) => Number(d.juegos)) || 1;
    const r = d3.scaleSqrt([0, maxN], [2.5, 10]);
    const tip = el('div', 'lx-tip');
    tip.style.opacity = 0;
    [...new Set(rs.map((d) => d.liga))].forEach((l) => {
      const pts = rs.filter((d) => d.liga === l).sort((a, b) => Number(a.prob_media) - Number(b.prob_media));
      svg.append('path').datum(pts).attr('d', d3.line((d) => x(Number(d.prob_media)), (d) => y(Number(d.frecuencia_real))))
        .style('fill', 'none').style('stroke', COL[l]).style('stroke-width', 2).style('stroke-linejoin', 'round');
      svg.append('g').selectAll('circle').data(pts).join('circle').attr('cx', (d) => x(Number(d.prob_media))).attr('cy', (d) => y(Number(d.frecuencia_real)))
        .attr('r', (d) => r(Number(d.juegos))).style('fill', COL[l]).style('stroke', '#fff').attr('tabindex', 0)
        .on('mouseenter focus', (e, d) => {
          tip.replaceChildren(el('span', null, d.liga + ' · tramo ' + d.tramo),
            el('div', null, 'pronosticado ' + F.pct1(Number(d.prob_media)) + ', ocurrió ' + F.pct1(Number(d.frecuencia_real)) + ' (' + F.int(Number(d.juegos)) + ' juegos)'));
          const b = n.getBoundingClientRect(), c = e.target.getBoundingClientRect();
          tip.style.opacity = 1;
          tip.style.left = Math.min(Math.max(c.left - b.left - 80, 0), Math.max(b.width - tip.offsetWidth, 0)) + 'px';
          tip.style.top = Math.max(c.top - b.top - 48, 0) + 'px';
        })
        .on('mouseleave blur', () => { tip.style.opacity = 0; });
    });
    n.append(svg.node(), tip);
  });
  dash.draw('cal-tabla', (tb) => {
    const rs = LX.rows('fiabilidad');
    tb.replaceChildren();
    if (!rs) return;
    const f = (v, fm) => (v == null || v === '' ? '—' : fm(Number(v)));
    rs.forEach((r) => {
      const tr = el('tr');
      tr.dataset.key = enc(r.liga);
      [r.liga, f(r.juegos, F.int), f(r.acierto_modelo, F.pct1), f(r.ll_modelo, F.dec3), f(r.ll_base, F.dec3), f(r.ll_mercado, F.dec3), f(r.brier_modelo, F.dec3),
        f(r.err_margen, F.dec), f(r.err_total, F.dec), f(r.acierto_ats, F.pct1), f(r.acierto_ou, F.pct1), f(r.rec_acierto, F.pct1), f(r.rec_prob_media, F.pct1), f(r.ac_acierto, F.pct1), f(r.ac_prob_media, F.pct1)].forEach((v, i) => tr.append(el('td', i ? 'num' : null, v)));
      tb.append(tr);
    });
  });
})();

// ---------------- Análisis (juego a juego, con contexto) ----------------
(() => {
  const { F, el, mark, enc } = LX;
  const filas = () => { const r = LX.rows('analisis'); return r ? r.filter((x) => x.tipo === 'partido' && x.liga === LX.liga()) : null; };
  const dia = (r) => F.diaLocal(r);
  const dias = () => { const fs = filas(); return fs ? [...new Set(fs.map(dia))].sort() : []; };
  const diaSel = () => { const ds = dias(); const d = LX.P().adia; return d === 'todos' ? 'todos' : ds.includes(d) ? d : (ds[0] || ''); };
  const fill = (sel, opts, value, on) => {
    if (sel === document.activeElement) return;
    sel.replaceChildren(...opts.map(([v, t]) => new Option(t, v)));
    sel.value = value;
    sel.onchange = () => on(sel.value);
  };
  const enDia = () => { const fs = filas() || []; const d = diaSel(); return d === 'todos' ? fs : fs.filter((r) => dia(r) === d); };
  dash.draw('sel-adia', (s) => {
    const ds = dias();
    if (!ds.length) { s.replaceChildren(); return; }
    const n = (d) => (filas() || []).filter((r) => dia(r) === d).length;
    fill(s, [...ds.map((d) => [d, F.fecha(d) + ' (' + n(d) + ')']), ['todos', 'Todos los días (' + (filas() || []).length + ')']], diaSel(),
      (v) => dash.setParams({ adia: v, ajuego: null }));
  });
  dash.draw('sel-ajuego', (s) => {
    const fs = enDia();
    if (!fs.length) { s.replaceChildren(); return; }
    const cur = fs.some((r) => r.id === LX.P().ajuego) ? LX.P().ajuego : '';
    fill(s, [['', 'Todos los juegos (' + fs.length + ')'], ...fs.map((r) => [r.id, (r.inicio ? F.hora(r.inicio) + ' · ' : '') + r.visitante + ' en ' + r.local])], cur,
      (v) => dash.setParams({ ajuego: v || null }));
  });
  const NIV = { alto: 'alta', medio: 'media', bajo: 'baja' };
  const ficha = (r) => {
    const W = 'id=' + enc(r.id);
    const c = el('article', 'lx-card lx-ana-card');
    const hd = el('div');
    hd.append(el('div', 'when', F.fecha(dia(r)) + (r.inicio ? ' · ' + F.hora(r.inicio) : '')));
    const h = el('h3');
    const eq = (n) => { const e = el('span', 'e'); e.append(LX.crest(r.liga, n, 26), el('span', null, n)); return e; };
    h.append(eq(r.visitante), el('span', 'vs', 'en'), eq(r.local));
    hd.append(h, mark(el('p', 'lx-ana-tag', r.titular), 'analisis', 'titular', W));
    const ch = el('div', 'lx-ana-chips');
    ch.append(el('span', NIV[r.cansancio] || null, 'Cansancio ' + r.cansancio));
    if (r.parejo === true) ch.append(el('span', 'media', 'Sin favorito claro'));
    if (r.divisional === true) ch.append(el('span', null, String(r.liga).startsWith('NCAA') ? 'Juego de conferencia' : 'Duelo divisional'));
    if (r.mercado === true) ch.append(el('span', null, 'Con línea del mercado'));
    const nb = Number(r.bajas_local) + Number(r.bajas_visita);
    if (nb > 0) ch.append(el('span', 'media', nb + (nb === 1 ? ' baja o duda seria' : ' bajas o dudas serias')));
    hd.append(ch);
    const b = el('div', 'lx-ana-bar');
    [['p_visita', LX.C.visita], ['p_local', LX.C.local]].forEach(([f, col]) => {
      const v = Number(r[f]);
      const sg = mark(el('span', null, F.pct(v)), 'analisis', f, W);
      sg.style.flexBasis = (v * 100).toFixed(1) + '%';
      sg.style.background = col;
      b.append(sg);
    });
    const lab = el('div', 'lx-ana-barlab');
    lab.append(el('span', null, r.visitante + ' (visita)'), el('span', null, r.local + ' (local)'));
    c.append(hd, b, lab);
    const st = el('div', 'lx-ana-stats');
    const u = String(r.unidad || 'puntos');
    const dec = (v) => (u === 'puntos' ? F.dec(Number(v)) : F.dec2(Number(v)));
    [[u.charAt(0).toUpperCase() + u.slice(1) + ' esperados', dec(r.pts_local) + ' – ' + dec(r.pts_visita), 'pts_local'],
      ['Total esperado', dec(r.total), 'total'],
      ['Línea justa del local', F.g(Number(r.linea_justa)), 'linea_justa'],
      [r.favorito + ' gana por ' + (Number(r.holgado) + 1) + '+', F.pct(Number(r.p_holgado)), 'p_holgado'],
      ['Marcador típico', r.marcador, 'marcador']]
      .forEach(([k, v, f]) => { const d = el('div'); d.append(el('small', null, k), mark(el('b', null, v), 'analisis', f, W)); st.append(d); });
    c.append(st);
    const dl = el('dl', 'lx-ana-txt');
    [['Contexto', 'contexto', ''], ['Bajas y dudas', 'bajas', ''], ['Lectura', 'lectura', 'lect'], ['Riesgo', 'riesgo', 'risk']].forEach(([k, f, cls]) => {
      const d = el('div', cls || null);
      d.append(el('dt', null, k), mark(el('dd', null, r[f] || ''), 'analisis', f, W));
      dl.append(d);
    });
    c.append(dl);
    return c;
  };
  dash.draw('ana', (n) => {
    const all = LX.rows('analisis');
    n.replaceChildren();
    if (!all) { n.textContent = '—'; return; }
    const fs = enDia();
    if (!fs.length) { n.append(el('p', 'lx-note', 'No hay juegos de esta liga en los próximos días.')); return; }
    const uno = fs.filter((r) => r.id === LX.P().ajuego);
    if (!uno.length) {
      const cl = all.filter((r) => r.tipo === 'clave' && (!r.liga || r.liga === LX.liga()))
        .sort((a, b) => (a.liga ? 1 : 0) - (b.liga ? 1 : 0) || Number(a.orden) - Number(b.orden));
      if (cl.length) {
        const k = el('section', 'lx-card lx-ana-claves');
        k.append(el('h3', null, 'Claves de la semana'));
        const ul = el('ul');
        cl.forEach((r) => {
          const li = el('li');
          li.append(el('b', null, r.titulo + '. '), mark(el('span', null, r.texto), 'analisis', 'texto', 'tipo=clave&titulo=' + enc(r.titulo) + (r.liga ? '&liga=' + enc(r.liga) : '')));
          ul.append(li);
        });
        k.append(ul);
        n.append(k);
      }
    }
    (uno.length ? uno : fs).forEach((r) => n.append(ficha(r)));
  });
})();
