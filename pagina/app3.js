// «Jugadores», «Alta confianza» y calibración por mercado (5-dic-2026)
(() => {
  const { F, el, mark, enc } = LX;
  const miLista = () => { const v = LX.P().mi_lista; return Array.isArray(v) ? v.map(String) : []; };
  const toggle = (sel) => { const l = miLista(); dash.setParams({ mi_lista: l.includes(sel) ? l.filter((s) => s !== sel) : [...l, sel] }); };
  const hoy = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
  const gmap = () => new Map((LX.rows('juegos') || []).map((g) => [g.id, g]));
  const diaDe = (r, gm) => (gm.get(r.id) ? F.diaLocal(gm.get(r.id)) : String(r.fecha).slice(0, 10));
  const fill = (sel, opts, value, on) => {
    if (sel === document.activeElement) return;
    sel.replaceChildren(...opts.map(([v, t]) => new Option(t, v)));
    sel.value = value;
    sel.onchange = () => on(sel.value);
  };
  const btn = (sel, txt) => {
    const on = miLista().includes(sel);
    const x = el('button', 'lx-btn', on ? txt + ' ✓' : '+ ' + txt);
    x.type = 'button';
    x.setAttribute('aria-pressed', String(on));
    x.addEventListener('click', () => toggle(sel));
    return x;
  };
  const partido = (r, g) => {
    const td = el('td');
    const fila = el('div', 'lx-pc');
    const crs = el('span', 'crs');
    if (g) crs.append(LX.crest(g.liga, g.visitante, 22), LX.crest(g.liga, g.local, 22));
    fila.append(crs, el('span', null, g ? g.visitante + ' @ ' + g.local : r.partido));
    td.append(fila);
    const dia = g ? F.diaLocal(g) : String(r.fecha);
    const s = el('small', null, (g ? g.liga : r.liga) + ' · ' + F.fecha(dia) + (g && g.inicio ? ' · ' + F.hora(g.inicio) : ''));
    if (dia === hoy()) s.append(el('span', 'lx-badge hoy', 'Hoy'));
    td.append(s);
    return td;
  };

  // ---------------- Jugadores ----------------
  // una fila por jugador × estadística × línea, con el «más» y el «menos» juntos (code jp:liga:pid:stat:línea:O|U)
  let CACHE = { n: -1, rows: [] };
  const props = () => {
    const m = LX.rows('mercados');
    if (!m) return null;
    if (m.length === CACHE.n) return CACHE.rows;
    const by = new Map();
    m.forEach((r) => {
      if (!String(r.grupo).startsWith('Jugador')) return;
      const code = String(r.sel).split('|')[1] || '';
      const k = code.split(':');
      if (k[0] !== 'jp' || k.length < 6) return;
      const key = String(r.sel).slice(0, -2);
      let x = by.get(key);
      if (!x) {
        x = { key, id: r.id, liga: r.liga, fecha: r.fecha, partido: r.partido, stat: String(r.grupo).replace('Jugador · ', ''), linea: Number(k[4]) };
        by.set(key, x);
      }
      if (k[5] === 'O') {
        const mm = String(r.mercado).match(/^(.+) \(([^()]+)\)(?::| anota| no anota)/);
        x.jugador = mm ? mm[1] : r.mercado;
        x.equipo = mm ? mm[2] : '';
        const pr = String(r.mercado).match(/(?:proy|prom)\. ([\d.]+)/);
        x.proy = pr ? Number(pr[1]) : null;
        x.anota = / anota/.test(String(r.mercado));
        x.pO = Number(r.prob); x.bO = r.base == null ? null : Number(r.base); x.selO = r.sel;
      } else {
        x.pU = Number(r.prob); x.selU = r.sel;
      }
    });
    CACHE = { n: m.length, rows: [...by.values()].filter((x) => x.selO && x.selU) };
    return CACHE.rows;
  };
  const jFiltros = () => {
    const ps = props();
    if (!ps) return null;
    const P = LX.P();
    const ligas = [...new Set(ps.map((x) => x.liga))];
    const L = ligas.includes(P.jliga) ? P.jliga : (ligas[0] || '');
    const gm = gmap();
    const enL = ps.filter((x) => x.liga === L);
    const fechas = [...new Set(enL.map((x) => diaDe(x, gm)))].sort();
    const def = fechas.includes(hoy()) ? hoy() : (fechas[0] || '');
    const f = P.jfecha === '' ? '' : fechas.includes(P.jfecha) ? P.jfecha : def;
    const enF = enL.filter((x) => !f || diaDe(x, gm) === f);
    const stats = [...new Set(enL.map((x) => x.stat))];
    const st = stats.includes(P.jstat) ? P.jstat : '';
    const juegos = [...new Set(enF.map((x) => x.id))].map((id) => gm.get(id) || { id, visitante: '', local: id });
    const jg = juegos.some((g) => g.id === P.jjuego) ? P.jjuego : '';
    return { ps, ligas, L, fechas, f, stats, st, juegos, jg, gm, q: String(P.jq || '').trim().toLowerCase() };
  };
  dash.draw('sel-jliga', (s) => { const c = jFiltros(); if (!c) { s.replaceChildren(); return; } fill(s, c.ligas.map((l) => [l, l]), c.L, (v) => dash.setParams({ jliga: v, jjuego: null, jstat: null, jfecha: null })); });
  dash.draw('sel-jfecha', (s) => {
    const c = jFiltros(); if (!c) { s.replaceChildren(); return; }
    fill(s, [['', 'Todas las fechas'], ...c.fechas.map((f) => [f, F.fecha(f) + (f === hoy() ? ' (hoy)' : '')])], c.f, (v) => dash.setParams({ jfecha: v, jjuego: null }));
  });
  dash.draw('sel-jstat', (s) => { const c = jFiltros(); if (!c) { s.replaceChildren(); return; } fill(s, [['', 'Todas'], ...c.stats.map((x) => [x, x])], c.st, (v) => dash.setParams({ jstat: v || null })); });
  dash.draw('sel-jjuego', (s) => {
    const c = jFiltros(); if (!c) { s.replaceChildren(); return; }
    fill(s, [['', 'Todos los juegos'], ...c.juegos.map((g) => [g.id, g.visitante + ' @ ' + g.local + (g.inicio ? ' · ' + F.hora(g.inicio) : '')])], c.jg, (v) => dash.setParams({ jjuego: v || null }));
  });
  document.querySelectorAll('#lx-jq').forEach((inp) => {
    inp.value = String(LX.P().jq || '');
    let t = null;
    inp.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => dash.setParams({ jq: inp.value || null }), 250); });
  });
  document.querySelectorAll('[data-jorden]').forEach((b) => b.addEventListener('click', () => dash.setParams({ jorden: b.dataset.jorden })));
  const MAX_FILAS = 200;
  const jFilas = () => {
    const c = jFiltros();
    if (!c) return null;
    let xs = c.ps.filter((x) => x.liga === c.L && (!c.f || diaDe(x, c.gm) === c.f) && (!c.st || x.stat === c.st) && (!c.jg || x.id === c.jg)
      && (!c.q || String(x.jugador).toLowerCase().includes(c.q) || String(x.equipo).toLowerCase().includes(c.q)));
    const orden = LX.P().jorden || 'prob';
    const lado = (x) => Math.max(x.pO, x.pU);
    if (orden === 'jugador') xs = xs.sort((a, b) => String(a.jugador).localeCompare(String(b.jugador)) || String(a.stat).localeCompare(String(b.stat)));
    else if (orden === 'ventaja') xs = xs.sort((a, b) => Math.abs((b.bO ?? b.pO) - b.pO) - Math.abs((a.bO ?? a.pO) - a.pO));
    else xs = xs.sort((a, b) => lado(b) - lado(a));
    return { c, xs };
  };
  dash.draw('jug-nota', (n) => {
    const r = jFilas();
    if (!r) { n.textContent = ''; return; }
    const tot = r.xs.length;
    n.textContent = !tot ? 'No hay opciones por jugador con esos filtros.'
      : tot > MAX_FILAS ? `Se muestran ${F.int(MAX_FILAS)} de ${F.int(tot)} opciones; usa los filtros o busca un jugador para ver el resto.`
        : `${F.int(tot)} ${tot === 1 ? 'opción' : 'opciones'}.`;
  });
  dash.draw('jug-orden', (n) => {
    const o = LX.P().jorden || 'prob';
    n.querySelectorAll('[data-jorden]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.jorden === o)));
  });
  dash.draw('jug-tabla', (tb) => {
    const r = jFilas();
    tb.replaceChildren();
    if (!r) return;
    r.xs.slice(0, MAX_FILAS).forEach((x) => {
      const tr = el('tr');
      tr.dataset.key = x.selO;
      const wO = 'sel=' + enc(x.selO), wU = 'sel=' + enc(x.selU);
      const tdJ = el('td');
      tdJ.append(mark(el('b', null, x.jugador), 'mercados', 'mercado', wO), el('small', null, x.equipo));
      const g = r.c.gm.get(x.id);
      const tdP = partido(x, g);
      const fav = x.pO >= x.pU;
      const pO = mark(el(fav ? 'b' : 'span', null, F.pct(x.pO)), 'mercados', 'prob', wO);
      const pU = mark(el(fav ? 'span' : 'b', null, F.pct(x.pU)), 'mercados', 'prob', wU);
      const lin = x.anota ? 'anota' : F.g(x.linea).replace('+', '');
      const act = el('td', 'lx-jbtns');
      act.append(btn(x.selO, x.anota ? 'Anota' : 'Más'), btn(x.selU, x.anota ? 'No anota' : 'Menos'));
      tr.append(tdJ, tdP, el('td', null, x.stat), el('td', 'num', lin), el('td', 'num', x.proy == null ? '—' : String(x.proy)),
        (() => { const t = el('td', 'num'); t.append(pO); return t; })(), (() => { const t = el('td', 'num'); t.append(pU); return t; })(),
        el('td', 'num', x.bO == null ? '—' : F.pct(x.bO)), el('td', 'num', F.dec2(1 / Math.max(fav ? x.pO : x.pU, 1e-4))), act);
      tb.append(tr);
    });
  });

  // ---------------- Alta confianza ----------------
  const acJuegos = () => { const js = LX.rows('juegos'); return js ? js.filter((g) => g.ac_mercado) : null; };
  dash.draw('sel-acliga', (s) => {
    const js = acJuegos(); if (!js) { s.replaceChildren(); return; }
    const ls = [...new Set(js.map((g) => g.liga))];
    fill(s, [['', 'Todas las ligas'], ...ls.map((l) => [l, l])], ls.includes(LX.P().acliga) ? LX.P().acliga : '', (v) => dash.setParams({ acliga: v || null }));
  });
  dash.draw('sel-acfecha', (s) => {
    const js = acJuegos(); if (!js) { s.replaceChildren(); return; }
    const fs = [...new Set(js.map((g) => F.diaLocal(g)))].sort();
    const p = LX.P().acfecha;
    fill(s, [['', 'Todas las fechas'], ...fs.map((f) => [f, F.fecha(f) + (f === hoy() ? ' (hoy)' : '')])], p == null ? (fs.includes(hoy()) ? hoy() : '') : (fs.includes(p) ? p : ''),
      (v) => dash.setParams({ acfecha: v }));
  });
  dash.draw('ac', (tb) => {
    const js = acJuegos();
    tb.replaceChildren();
    if (!js) return;
    const lg = LX.P().acliga || '';
    const fs = [...new Set(js.map((g) => F.diaLocal(g)))];
    const p = LX.P().acfecha;
    const f = p == null ? (fs.includes(hoy()) ? hoy() : '') : p;
    const xs = js.filter((g) => (!lg || g.liga === lg) && (!f || F.diaLocal(g) === f))
      .sort((a, b) => String(a.inicio || a.fecha).localeCompare(String(b.inicio || b.fecha)));
    if (!xs.length) {
      const tr = el('tr'); const td = el('td', 'lx-note', 'No hay selecciones de alta confianza con esos filtros.'); td.colSpan = 6; tr.append(td); tb.append(tr); return;
    }
    xs.forEach((g) => {
      const tr = el('tr');
      tr.dataset.key = g.id;
      const w = 'id=' + enc(g.id);
      const tdS = el('td');
      tdS.append(mark(el('span', null, g.ac_mercado), 'juegos', 'ac_mercado', w), el('small', null, g.ac_grupo || ''));
      const tdP = el('td', 'num'); tdP.append(mark(el('b', null, F.pct(Number(g.ac_prob))), 'juegos', 'ac_prob', w));
      const tdB = el('td', 'num'); tdB.append(mark(el('span', null, g.ac_base == null ? '—' : F.pct(Number(g.ac_base))), 'juegos', 'ac_base', w));
      const act = el('td'); act.append(btn(g.ac_sel, 'Añadir'));
      tr.append(partido(g, g), tdS, tdP, tdB, el('td', 'num', F.dec2(1 / Number(g.ac_prob))), act);
      tb.append(tr);
    });
  });
  dash.draw('ac-prueba', (tb) => {
    const rs = LX.rows('fiabilidad');
    tb.replaceChildren();
    if (!rs) return;
    rs.filter((r) => r.ac_juegos).forEach((r) => {
      const tr = el('tr');
      tr.dataset.key = enc(r.liga);
      const w = 'liga=' + enc(r.liga);
      const c = (v, fm, f) => { const t = el('td', 'num'); t.append(mark(el('span', null, v == null ? '—' : fm(Number(v))), 'fiabilidad', f, w)); return t; };
      const d = Number(r.ac_acierto) - Number(r.ac_prob_media);
      const tdD = el('td', 'num ' + (d >= 0 ? 'good' : 'bad'), d3.format('+.1f')(d * 100) + ' pts');
      tr.append(el('td', null, r.liga), c(r.ac_juegos, F.int, 'ac_juegos'), c(r.ac_cobertura, F.pct, 'ac_cobertura'), c(r.ac_prob_media, F.pct1, 'ac_prob_media'),
        c(r.ac_acierto, F.pct1, 'ac_acierto'), tdD);
      tb.append(tr);
    });
  });
  // ficha del juego
  dash.draw('d-ac', (n) => {
    const g = LX.juego();
    n.replaceChildren();
    if (!g) { n.hidden = true; return; }
    n.hidden = false;
    n.append(el('h3', null, 'Alta confianza'));
    if (!g.ac_mercado) {
      n.append(el('p', 'lx-note', g.liga === 'LMP' || g.liga === 'LMB'
        ? 'En esta liga no hay nivel de alta confianza: en la prueba sus selecciones de 80% o más cumplieron de menos.'
        : 'Este juego no tiene una opción de 80% a 90% que supere lo típico de su liga.'));
      return;
    }
    const w = 'id=' + enc(g.id);
    const b = el('div', 'lx-ac');
    b.append(mark(el('b', null, F.pct(Number(g.ac_prob))), 'juegos', 'ac_prob', w));
    const t = el('div');
    t.append(mark(el('span', null, g.ac_mercado), 'juegos', 'ac_mercado', w),
      el('small', null, (g.ac_grupo || '') + ' · típico en la liga ' + (g.ac_base == null ? '—' : F.pct(Number(g.ac_base))) + ' · cuota justa ' + F.dec2(1 / Number(g.ac_prob))));
    b.append(t, btn(g.ac_sel, 'Mi lista'));
    n.append(b, el('p', 'lx-note', 'La opción de 80% a 90% de este juego que más supera lo típico de su liga. Acertar mucho paga poco: cuota justa = 1 ÷ probabilidad.'));
  });

  // ---------------- Calibración por mercado ----------------
  dash.draw('sel-cmliga', (s) => {
    const rs = LX.rows('calibracion_mercados'); if (!rs) { s.replaceChildren(); return; }
    const ls = [...new Set(rs.map((r) => r.liga))];
    fill(s, ls.map((l) => [l, l]), ls.includes(LX.P().cmliga) ? LX.P().cmliga : ls[0], (v) => dash.setParams({ cmliga: v }));
  });
  dash.draw('calm-tabla', (tb) => {
    const rs = LX.rows('calibracion_mercados');
    tb.replaceChildren();
    if (!rs) return;
    const ls = [...new Set(rs.map((r) => r.liga))];
    const L = ls.includes(LX.P().cmliga) ? LX.P().cmliga : ls[0];
    let ant = null;
    rs.filter((r) => r.liga === L).forEach((r) => {
      const tr = el('tr');
      tr.dataset.key = enc(r.liga) + '|' + enc(r.grupo) + '|' + enc(r.tramo);
      const w = 'liga=' + enc(r.liga) + '&grupo=' + enc(r.grupo) + '&tramo=' + enc(r.tramo);
      const d = Number(r.diferencia);
      const cls = Math.abs(d) >= 0.03 && Number(r.opciones) >= 100 ? (d > 0 ? ' good' : ' bad') : '';
      const c = (v, fm, f, k) => { const t = el('td', 'num' + (k || '')); t.append(mark(el('span', null, fm(Number(v))), 'calibracion_mercados', f, w)); return t; };
      tr.append(el('td', null, r.grupo === ant ? '' : String(r.grupo).replace('Jugador · ', 'Por jugador · ')), el('td', null, r.tramo), c(r.opciones, F.int, 'opciones'),
        c(r.prob_media, F.pct1, 'prob_media'), c(r.frecuencia_real, F.pct1, 'frecuencia_real'), c(r.diferencia, (v) => d3.format('+.1f')(v * 100) + ' pts', 'diferencia', cls));
      ant = r.grupo;
      tb.append(tr);
    });
  });
})();
