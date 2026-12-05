// Ayudas compartidas, navegación, «Partidos» y «Temporada»
// juegos y mercados se suben en partes de menos de 900 KB (deportes/partes.py)
dash.calc('juegos', { inputs: ['juegos_1', 'juegos_2'], title: 'Pronósticos por juego',
  description: 'Un renglón por juego pronosticado (NBA, NFL, NHL, LMP y LMB de la próxima semana; NCAA masculino y femenino de los próximos tres días); une las 2 partes en que se sube el archivo.',
  fn: (...partes) => partes.flat() });
dash.calc('analisis', { inputs: ['analisis_1', 'analisis_2'], title: 'Análisis juego a juego',
  description: 'Una ficha por juego pronosticado (titular, contexto, bajas del reporte de ESPN, lectura del modelo y riesgo) y las claves de la semana por liga; lo genera deportes/deportes_analisis.py y se sube en 2 partes.',
  fn: (...partes) => partes.flat() });
dash.calc('mercados', { inputs: ['mercados_1', 'mercados_2', 'mercados_3', 'mercados_4', 'mercados_5', 'mercados_6', 'mercados_7', 'mercados_8',
  'mercados_9', 'mercados_10', 'mercados_11', 'mercados_12'],
  title: 'Opciones por juego',
  description: 'Todas las opciones de cada juego pronosticado (de equipo y, en NBA, NFL y NHL, por jugador) con su probabilidad, frecuencia típica, cuotas y la recomendada; une las 12 partes en que se sube el archivo.',
  fn: (...partes) => partes.flat() });
window.LX = (() => {
  const F = {
    pct: d3.format('.0%'), pct1: d3.format('.1%'), dec: d3.format('.1f'), dec2: d3.format('.2f'), dec3: d3.format('.3f'),
    sig1: d3.format('+.1f'), sig2: d3.format('+.2f'), int: d3.format(','), g: (v) => (v > 0 ? '+' : '') + d3.format('~g')(v),
    sigp: (v) => d3.format('+.1f')(v * 100) + ' pts',
  };
  F.fecha = (s) => new Intl.DateTimeFormat('es', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
    .format(new Date(String(s).slice(0, 10) + 'T12:00:00Z'));
  F.hora = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : new Intl.DateTimeFormat('es', { hour: '2-digit', minute: '2-digit' }).format(d); };
  F.diaLocal = (g) => {
    if (!g.inicio) return String(g.fecha).slice(0, 10);
    const d = new Date(g.inicio);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  };
  const P = () => dash.params();
  const sec = () => P().sec || 'partidos';
  const liga = () => P().liga || 'NBA';
  const res = () => P().res || 'dia';
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const mark = (n, source, field, where) => {
    n.dataset.source = source;
    if (field) n.dataset.field = field;
    if (where) n.dataset.where = where;
    return n;
  };
  const enc = encodeURIComponent;
  const rows = (id) => { const d = dash.data(id); return d.status === 'ok' && Array.isArray(d.data) ? d.data : null; };
  const dash0 = (n) => { n.replaceChildren(); n.textContent = '—'; };
  const ligaRow = (id) => { const r = rows(id); return r ? r.find((x) => x.liga === liga()) || null : null; };
  const juegos = () => {
    const r = rows('juegos');
    return r ? r.filter((g) => g.liga === liga()).sort((a, b) => String(a.inicio || a.fecha).localeCompare(String(b.inicio || b.fecha)) || String(a.id).localeCompare(String(b.id))) : null;
  };
  const visibles = () => { const js = juegos(); if (!js) return null; const f = P().dfecha; return f ? js.filter((g) => F.diaLocal(g) === f) : js; };
  const juego = () => { const js = visibles(); if (!js) return null; return js.find((g) => g.id === P().juego) || js[0] || null; };
  const equipos = () => { const r = rows('ranking'); return r ? r.filter((t) => t.liga === liga()) : null; };
  const equipo = () => {
    const ts = equipos();
    if (!ts || !ts.length) return null;
    return ts.find((t) => t.equipo === P().equipo) || [...ts].sort((a, b) => Number(b.victorias_proy) - Number(a.victorias_proy))[0];
  };
  // escudos: imagen incrustada de ESPN; sin imagen, iniciales
  let LOGO = { n: -1, map: new Map() };
  const logo = (lg, name) => {
    const r = rows('logos');
    if (r && r.length !== LOGO.n) LOGO = { n: r.length, map: new Map(r.map((x) => [x.liga + '|' + x.equipo, x])) };
    return LOGO.map.get(lg + '|' + name) || null;
  };
  const crest = (lg, name, size) => {
    const r = logo(lg, name);
    let n;
    if (r && /^data:image\/(png|webp|jpeg);base64,/.test(String(r.logo))) {
      n = mark(el('img', 'lx-crest'), 'logos', 'logo', 'liga=' + enc(lg) + '&equipo=' + enc(name));
      n.src = r.logo; n.alt = ''; n.decoding = 'async';
    } else {
      n = el('span', 'lx-crest', String(name || '?').split(/\s+/).slice(-1)[0].slice(0, 3).toUpperCase());
      n.setAttribute('aria-hidden', 'true');
    }
    n.style.setProperty('--sz', size + 'px');
    return n;
  };
  const colorDe = (lg, name) => { const c = (logo(lg, name) || {}).color; return /^#[0-9a-fA-F]{6}$/.test(String(c)) ? c : null; };
  const quieto = window.matchMedia('(prefers-reduced-motion: reduce)');
  const grow = (node, w) => {
    if (quieto.matches) { node.style.width = w; return node; }
    node.style.width = '0%';
    requestAnimationFrame(() => requestAnimationFrame(() => { node.style.width = w; }));
    return node;
  };
  const C = { local: 'var(--lx-c-local)', visita: 'var(--lx-c-visita)', muted: 'var(--lx-c-empate)' };
  const stack = (g, field, big) => {
    const s = el('div', 'lx-stack' + (big ? ' big' : ''));
    const p = Number(g[field]);
    const v = el('span'); grow(v, (1 - p) * 100 + '%'); v.style.background = C.visita;
    const l = el('span'); grow(l, p * 100 + '%'); l.style.background = C.local;
    s.append(v, l);
    return s;
  };
  const bar = (label, value, max, color, src, field, where, fmt, labelNode) => {
    const r = el('div', 'lx-bar');
    const t = el('div', 'lx-track');
    const f = el('div', 'lx-fill');
    grow(f, (max > 0 ? Math.abs(Number(value)) / max * 100 : 0) + '%');
    f.style.background = color;
    t.append(f);
    r.append(labelNode || el('span', null, label), t, mark(el('span', 'lx-bar-v', (fmt || F.pct)(Number(value))), src, field, where));
    return r;
  };
  return { F, P, sec, liga, res, el, mark, enc, rows, dash0, ligaRow, juegos, visibles, juego, equipos, equipo, crest, colorDe, grow, C, stack, bar };
})();

// ---------------- navegación ----------------
(() => {
  const SECS = ['partidos', 'recomendaciones', 'jugadores', 'analisis', 'resultados', 'posiciones', 'temporada', 'calibracion'];
  const h = location.hash.slice(1);
  if (SECS.includes(h)) dash.setParams({ sec: h });
  else if (['nba', 'nfl', 'nhl', 'mlb', 'lmp', 'lmb', 'ncaam', 'ncaaw'].includes(h)) dash.setParams({ sec: 'partidos', liga: h.toUpperCase() });
  else if (h === 'dia' || h === 'semana') dash.setParams({ sec: 'resultados', res: h });
  else if (/^j-(nba|nfl|nhl|lmp|lmb|ncaam|ncaaw)-/.test(h)) dash.setParams({ sec: 'partidos', liga: h.split('-')[1].toUpperCase(), juego: h.slice(2) });
  const show = () => {
    const s = LX.sec(), L = LX.liga(), r = LX.res();
    const lr = LX.ligaRow('ligas'), t = lr && lr.temporada_baja === true ? 'baja' : 'activa';
    document.querySelectorAll('[data-sec-only], [data-liga-only], [data-res-only], [data-temp]').forEach((n) => {
      const ok = (attr, v) => !n.dataset[attr] || n.dataset[attr].split(' ').includes(v);
      n.hidden = !(ok('secOnly', s) && ok('ligaOnly', L) && ok('resOnly', r) && ok('temp', t));
    });
    document.querySelectorAll('[data-sec]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.sec === s)));
    document.querySelectorAll('[data-liga]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.liga === L)));
    document.querySelectorAll('[data-res]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.res === r)));
  };
  document.querySelectorAll('[data-sec]').forEach((b) => b.addEventListener('click', () => { dash.setParams({ sec: b.dataset.sec }); dash.setLink(b.dataset.sec); show(); }));
  document.querySelectorAll('[data-liga]').forEach((b) => b.addEventListener('click', () => {
    dash.setParams({ liga: b.dataset.liga, juego: null, equipo: null, dfecha: null }); dash.setLink(b.id); show();
  }));
  document.querySelectorAll('[data-res]').forEach((b) => b.addEventListener('click', () => { dash.setParams({ res: b.dataset.res }); dash.setLink(b.id); show(); }));
  document.querySelectorAll('.lx-list').forEach((list) => list.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-id]');
    if (!b) return;
    dash.setParams({ juego: b.dataset.id });
    dash.setLink('j-' + b.dataset.id);
    if (window.matchMedia('(max-width: 959px)').matches) document.querySelectorAll('#detalle').forEach((d) => d.scrollIntoView({ block: 'start' }));
  }));
  document.querySelectorAll('.lx-list-tools').forEach((t) => t.addEventListener('click', (e) => {
    const c = e.target.closest('button[data-f]');
    if (c) dash.setParams({ dfecha: c.dataset.f || null, juego: null });
  }));
  document.querySelectorAll('#tabla-nba, #tabla-nfl').forEach((t) => t.addEventListener('click', (e) => {
    const r = e.target.closest('tr[data-key]');
    if (r) dash.setParams({ equipo: decodeURIComponent(r.dataset.key.split(',')[1]) });
  }));
  dash.onData(show);
})();

// ---------------- Partidos ----------------
(() => {
  const { F, el, mark, enc, ligaRow, dash0, C, stack, crest } = LX;
  const ligaVal = (name, src, field, fmt) => dash.draw(name, (n) => {
    const r = ligaRow(src);
    if (!r || r[field] == null) { dash0(n); return; }
    n.dataset.where = 'liga=' + enc(r.liga);
    n.textContent = fmt(r[field]);
  });
  ligaVal('t-temp', 'ligas', 'temporada', String);
  ligaVal('t-n', 'ligas', 'juegos_proximos', (v) => F.int(Number(v)));
  ligaVal('t-desde', 'ligas', 'desde', F.fecha);
  ligaVal('t-hasta', 'ligas', 'hasta', F.fecha);
  ligaVal('t-ult', 'ligas', 'ultimo_jugado', F.fecha);
  ligaVal('t-camp', 'ligas', 'campeon', String);
  ligaVal('t-serie', 'ligas', 'serie_final', String);
  ligaVal('t-sims', 'ligas', 'sims', (v) => F.int(Number(v)));
  ligaVal('t-rest', 'ligas', 'juegos_restantes', (v) => F.int(Number(v)));
  ligaVal('t-unidad', 'ligas', 'unidad', String);
  const fmtF = { acierto_modelo: F.pct1, ll_modelo: F.dec3, ll_base: F.dec3, ll_mercado: F.dec3, acierto_ats: F.pct1, err_margen: F.dec, juegos: F.int, rec_acierto: F.pct1, rec_prob_media: F.pct1, ac_acierto: F.pct1, ac_prob_media: F.pct1 };
  dash.draw('f', (n) => {
    const r = ligaRow('fiabilidad');
    const k = n.dataset.k;
    if (!r || r[k] == null) { dash0(n); return; }
    n.dataset.field = k;
    n.dataset.where = 'liga=' + enc(r.liga);
    n.textContent = fmtF[k](Number(r[k]));
  });

  dash.draw('chips', (n) => {
    const js = LX.juegos();
    n.replaceChildren();
    if (!js) { n.textContent = '—'; return; }
    const dias = [...new Set(js.map(F.diaLocal))].sort();
    const cur = LX.P().dfecha || '';
    const chip = (txt, f) => {
      const b = el('button', 'lx-chip', txt);
      b.type = 'button';
      b.dataset.f = f;
      b.setAttribute('aria-pressed', String(cur === f));
      n.append(b);
    };
    chip('Todos', '');
    dias.forEach((d) => chip(F.fecha(d), d));
  });

  dash.draw('lista', (n) => {
    const js = LX.visibles();
    n.replaceChildren();
    if (!js) { n.textContent = '—'; return; }
    const sel = LX.juego();
    let dia = null;
    js.forEach((g) => {
      const W = 'id=' + enc(g.id);
      const d = F.diaLocal(g);
      if (d !== dia) { dia = d; n.append(el('div', 'lx-day', F.fecha(d))); }
      const b = el('button', 'lx-row');
      b.type = 'button';
      b.id = 'j-' + g.id;
      b.dataset.id = g.id;
      b.setAttribute('aria-pressed', String(sel && sel.id === g.id));
      const top = el('div', 'lx-row-top');
      const t1 = el('span');
      if (g.inicio) t1.append(mark(el('span', 'lx-time', F.hora(g.inicio)), 'juegos', 'inicio', W));
      else t1.append(mark(el('span', null, F.fecha(g.fecha)), 'juegos', 'fecha', W));
      const t2 = el('span');
      if (g.rec_mercado) t2.append(el('span', 'lx-pill', 'Recomendación'));
      top.append(t1, t2);
      const fav = Number(g.p_local) >= 0.5 ? 'L' : 'V';
      const linea = (name, fName, fP, side) => {
        const t = el('div', 'lx-row-team' + (fav === side ? ' fav' : ''));
        t.append(crest(g.liga, name, 30), mark(el('span', 'nm', name), 'juegos', fName, W), mark(el('span', 'pc', F.pct(Number(g[fP]))), 'juegos', fP, W));
        return t;
      };
      b.append(top, linea(g.visitante, 'visitante', 'p_visita', 'V'), linea(g.local, 'local', 'p_local', 'L'), stack(g, 'p_local'));
      n.append(b);
    });
  });

  dash.draw('hero', (n) => {
    const g = LX.juego();
    n.replaceChildren();
    if (!g) { n.textContent = '—'; return; }
    const W = 'id=' + enc(g.id);
    const cl = LX.colorDe(g.liga, g.local), cv = LX.colorDe(g.liga, g.visitante);
    n.style.setProperty('--c-local', cl || 'transparent');
    n.style.setProperty('--c-visita', cv || 'transparent');
    const meta = el('p', 'lx-hero-meta');
    meta.append(mark(el('span', null, g.liga), 'juegos', 'liga', W), el('span', null, '·'), mark(el('span', null, F.fecha(g.fecha)), 'juegos', 'fecha', W));
    if (g.inicio) meta.append(el('span', null, '·'), mark(el('span', null, F.hora(g.inicio)), 'juegos', 'inicio', W), el('span', null, '(tu hora local)'));
    const lado = (name, fName, fP, cap) => {
      const s = el('div', 'lx-side');
      s.append(crest(g.liga, name, 72), mark(el('span', 'nm', name), 'juegos', fName, W), mark(el('b', null, F.pct(Number(g[fP]))), 'juegos', fP, W), el('small', null, cap));
      return s;
    };
    const mid = el('div', 'lx-mid');
    const esp = el('b');
    esp.append(mark(el('span', null, F.int(Math.round(Number(g.pts_visita)))), 'juegos', 'pts_visita', W), el('span', null, '-'),
      mark(el('span', null, F.int(Math.round(Number(g.pts_local)))), 'juegos', 'pts_local', W));
    mid.append(el('span', 'vs', '@'), esp, el('small', null, 'marcador esperado'));
    const board = el('div', 'lx-board');
    board.append(lado(g.visitante, 'visitante', 'p_visita', 'gana de visita'), mid, lado(g.local, 'local', 'p_local', 'gana en casa'));
    const st = stack(g, 'p_local', true);
    const badges = el('div', 'lx-badges');
    if (g.rec_mercado) {
      const b = el('span', 'lx-badge rec');
      b.append(el('span', null, 'Recomendación: '), mark(el('span', null, g.rec_mercado), 'juegos', 'rec_mercado', W), el('span', null, ' · '),
        mark(el('span', null, F.pct(Number(g.rec_prob))), 'juegos', 'rec_prob', W));
      badges.append(b);
    }
    if (g.contexto) badges.append(mark(el('span', 'lx-badge', g.contexto), 'juegos', 'contexto', W));
    const b2 = el('span', 'lx-badge');
    b2.append(el('span', null, 'Elo '), mark(el('span', null, F.int(Number(g.elo_visita))), 'juegos', 'elo_visita', W), el('span', null, ' vs '),
      mark(el('span', null, F.int(Number(g.elo_local))), 'juegos', 'elo_local', W));
    badges.append(b2);
    n.append(meta, board, st, badges);
  });

  dash.draw('dona', (n) => {
    const g = LX.juego();
    n.replaceChildren();
    if (!g) { n.textContent = '—'; return; }
    const W = 'id=' + enc(g.id);
    const OUT = [['p_visita', 'Gana ' + g.visitante, C.visita], ['p_local', 'Gana ' + g.local, C.local]];
    const vals = OUT.map(([f]) => Math.max(Number(g[f]) || 0, 0));
    const fav = vals[1] >= vals[0] ? 1 : 0;
    const dn = el('div', 'lx-donut');
    const svg = d3.create('svg').attr('viewBox', '-80 -80 160 160').attr('width', '100%').attr('role', 'img')
      .attr('aria-label', OUT.map(([, lab], i) => lab + ' ' + F.pct(vals[i])).join(', '));
    const arc = d3.arc().innerRadius(52).outerRadius(76).cornerRadius(3).padAngle(0.025);
    const paths = svg.selectAll('path').data(d3.pie().sort(null)(vals)).join('path').attr('d', arc).style('fill', (d, i) => OUT[i][2]).attr('tabindex', 0);
    const c1 = svg.append('text').attr('class', 'c1').attr('text-anchor', 'middle').attr('dy', '0.15em');
    const c2 = svg.append('text').attr('class', 'c2').attr('text-anchor', 'middle').attr('dy', '2.4em');
    const outs = el('div', 'lx-outcomes');
    const rowsO = OUT.map(([f, lab, c]) => {
      const o = el('div', 'lx-outcome');
      const dot = el('span', 'lx-dot'); dot.style.background = c;
      o.append(dot, el('span', null, lab), mark(el('b', null, F.pct(Number(g[f]))), 'juegos', f, W));
      outs.append(o);
      return o;
    });
    const centro = (i, on) => {
      c1.text(F.pct(vals[i]));
      const lab = OUT[i][1];
      c2.text(lab.length > 24 ? lab.slice(0, 23) + '…' : lab);
      paths.classed('dim', (d, j) => on && j !== i);
      rowsO.forEach((o, j) => o.classList.toggle('on', on && j === i));
    };
    paths.on('mouseenter focus', (e, d) => centro(d.index, true)).on('mouseleave blur', () => centro(fav, false));
    rowsO.forEach((o, i) => { o.addEventListener('mouseenter', () => centro(i, true)); o.addEventListener('mouseleave', () => centro(fav, false)); });
    centro(fav, false);
    dn.append(svg.node());
    n.append(dn, outs);
  });

  dash.draw('d-st', (n) => {
    const g = LX.juego();
    const f = n.dataset.k;
    n.replaceChildren();
    if (!g || g[f] == null) { n.textContent = '—'; return; }
    const box = el('div', 'lx-srcv');
    box.append(el('span'), stack(g, f, true), mark(el('span', 'r', F.pct(Number(g[f]))), 'juegos', f, 'id=' + enc(g.id)));
    n.append(box);
  });
  const fmtK = {
    momio_justo_local: String, momio_justo_visita: String, p_cerrado: F.pct, p_holgado: F.pct, linea_justa: F.g, margen: F.sig1,
    total_justo: (v) => d3.format('~g')(v), spread: F.g, total_mercado: (v) => d3.format('~g')(v), p_cubre_local: F.pct1,
    p_cubre_visita: F.pct1, p_mas_mercado: F.pct1, p_mercado_local: F.pct1, dif_mercado: F.sigp,
  };
  dash.draw('d-v', (n) => {
    const g = LX.juego();
    const f = n.dataset.k;
    if (!g || g[f] == null) { dash0(n); return; }
    n.dataset.field = f;
    n.dataset.where = 'id=' + enc(g.id);
    n.textContent = (fmtK[f] || String)(typeof g[f] === 'string' ? g[f] : Number(g[f]));
  });
  dash.draw('d-esc', (n) => {
    const g = LX.juego();
    n.replaceChildren();
    if (!g) { n.textContent = '—'; return; }
    const W = 'id=' + enc(g.id);
    [1, 2, 3].forEach((k) => {
      const row = el('div', 'lx-scen-row' + (k === 3 ? ' top' : ''));
      const lab = el('div', 'lx-scen-label');
      const sm = el('small');
      sm.append(el('span', null, 'margen típico '), mark(el('span', null, F.dec(Number(g['esc' + k + '_margen']))), 'juegos', 'esc' + k + '_margen', W));
      lab.append(mark(el('span', null, g['esc' + k + '_resultado']), 'juegos', 'esc' + k + '_resultado', W), sm);
      row.append(mark(el('span', 'lx-scen-score', g['esc' + k + '_marcador']), 'juegos', 'esc' + k + '_marcador', W), lab,
        mark(el('span', 'lx-scen-p', F.pct(Number(g['esc' + k + '_prob']))), 'juegos', 'esc' + k + '_prob', W));
      n.append(row);
    });
  });
  dash.draw('d-marcador', (n) => {
    const g = LX.juego();
    n.replaceChildren();
    if (!g) { n.textContent = '—'; return; }
    const W = 'id=' + enc(g.id);
    const lo = Math.min(Number(g.pts_local_p10), Number(g.pts_visita_p10));
    const hi = Math.max(Number(g.pts_local_p90), Number(g.pts_visita_p90));
    const x = (v) => ((v - lo) / (hi - lo || 1)) * 92 + 4 + '%';
    [['visita', g.visitante, C.visita], ['local', g.local, C.local]].forEach(([s, name, c]) => {
      const row = el('div', 'lx-team');
      const r = el('div', 'lx-range');
      const a = Number(g['pts_' + s + '_p10']), b = Number(g['pts_' + s + '_p90']), m = Number(g['pts_' + s]);
      const bar = el('i'); bar.style.left = x(a); bar.style.width = `calc(${x(b)} - ${x(a)})`; bar.style.background = c;
      const dot = el('em'); dot.style.left = x(m); dot.style.background = c;
      const t1 = mark(el('small', null, F.int(a)), 'juegos', 'pts_' + s + '_p10', W); t1.style.left = x(a);
      const t2 = mark(el('small', null, F.int(b)), 'juegos', 'pts_' + s + '_p90', W); t2.style.left = x(b);
      r.append(bar, dot, t1, t2);
      const nm = el('span', 'lx-pc');
      nm.append(crest(g.liga, name, 26), el('span', null, name));
      row.append(nm, mark(el('b', null, F.dec(m)), 'juegos', 'pts_' + s, W), r);
      n.append(row);
    });
  });
  dash.draw('d-margen', (n) => {
    const g = LX.juego();
    const ms = LX.rows('margenes');
    n.replaceChildren();
    if (!g || !ms) { n.textContent = '—'; return; }
    const rs = ms.filter((r) => r.id === g.id).sort((a, b) => Number(a.orden) - Number(b.orden));
    const max = d3.max(rs, (r) => Number(r.prob)) || 1;
    rs.forEach((r) => {
      const w = 'id=' + enc(r.id) + '&orden=' + r.orden;
      n.append(LX.bar(null, r.prob, max, r.lado === 'local' ? C.local : C.visita, 'margenes', 'prob', w, F.pct, mark(el('span', null, r.rango), 'margenes', 'rango', w)));
    });
  });
  dash.draw('d-totales', (n) => {
    const g = LX.juego();
    const ts = LX.rows('totales');
    n.replaceChildren();
    if (!g || !ts) return;
    ts.filter((r) => r.id === g.id).sort((a, b) => Number(a.linea) - Number(b.linea)).forEach((r) => {
      const tr = el('tr', r.mercado === true || r.mercado === 'true' ? 'mk' : null);
      tr.dataset.key = enc(r.id) + ',' + enc(r.linea);
      tr.append(el('td', null, d3.format('~g')(Number(r.linea))), el('td', 'num', F.pct1(Number(r.p_mas))), el('td', 'num', F.pct1(Number(r.p_menos))));
      n.append(tr);
    });
  });
})();

// ---------------- Temporada ----------------
(() => {
  const { F, el, mark, enc } = LX;
  const P = (v) => (v == null ? '—' : Number(v) >= 0.995 ? '>99%' : Number(v) > 0 && Number(v) < 0.005 ? '<1%' : F.pct(Number(v)));
  dash.draw('campeon', (n) => {
    const ts = LX.equipos();
    n.replaceChildren();
    if (!ts) { n.textContent = '—'; return; }
    const top = [...ts].sort((a, b) => Number(b.p_campeon) - Number(a.p_campeon)).slice(0, 12);
    const max = d3.max(top, (t) => Number(t.p_campeon)) || 1;
    top.forEach((t, i) => {
      const w = 'liga=' + enc(t.liga) + '&equipo=' + enc(t.equipo);
      const lab = el('span', 'lx-pc');
      lab.append(LX.crest(t.liga, t.nombre, 22), mark(el('span', null, t.nombre), 'ranking', 'nombre', w));
      n.append(LX.bar(null, t.p_campeon, max, i === 0 ? 'var(--lx-c-local)' : 'var(--lx-c-empate)', 'ranking', 'p_campeon', w, F.pct1, lab));
    });
  });
  dash.draw('proy', (n) => {
    const ts = LX.equipos();
    n.replaceChildren();
    if (!ts) return;
    const sel = LX.equipo();
    const cols = LX.liga() === 'NBA'
      ? ['nombre', 'conferencia', 'record', 'victorias_proy', 'victorias_p10', 'victorias_p90', 'p_playoffs', 'p_playin', 'p_final_conf', 'p_final', 'p_campeon']
      : ['nombre', 'division', 'record', 'victorias_proy', 'victorias_p10', 'victorias_p90', 'p_division', 'p_playoffs', 'p_bye', 'p_final_conf', 'p_final', 'p_campeon'];
    [...ts].sort((a, b) => Number(b.victorias_proy) - Number(a.victorias_proy)).forEach((t) => {
      const tr = el('tr');
      tr.dataset.key = enc(t.liga) + ',' + enc(t.equipo);
      tr.tabIndex = 0;
      tr.setAttribute('aria-selected', String(sel && sel.equipo === t.equipo));
      cols.forEach((c) => {
        const v = t[c];
        const txt = c.startsWith('p_') ? P(v) : c === 'victorias_proy' ? F.dec(Number(v)) : c.startsWith('victorias') ? F.int(Number(v)) : String(v ?? '—');
        tr.append(el('td', ['nombre', 'conferencia', 'division'].includes(c) ? null : 'num', txt));
      });
      n.append(tr);
    });
  });
  dash.draw('dist-team', (n) => {
    const t = LX.equipo();
    if (!t) { LX.dash0(n); return; }
    n.dataset.where = 'liga=' + enc(t.liga) + '&equipo=' + enc(t.equipo);
    n.textContent = t.nombre;
  });
  dash.draw('dist-v', (n) => {
    const t = LX.equipo();
    const f = n.dataset.k;
    if (!t || t[f] == null) { LX.dash0(n); return; }
    n.dataset.field = f;
    n.dataset.where = 'liga=' + enc(t.liga) + '&equipo=' + enc(t.equipo);
    n.textContent = f === 'juegos_jugados' ? F.int(Number(t[f])) : d3.format('~f')(Math.round(Number(t[f]) * 10) / 10);
  });
  dash.draw('dist', (n) => {
    const t = LX.equipo();
    const vs = LX.rows('victorias');
    n.replaceChildren();
    if (!t || !vs) return;
    const rs = vs.filter((r) => r.liga === t.liga && r.equipo === t.equipo).map((r) => ({ v: Number(r.victorias), p: Number(r.prob) })).sort((a, b) => a.v - b.v);
    if (!rs.length) return;
    const Wd = Math.max(n.clientWidth, 280), H = 200, m = { t: 10, r: 8, b: 26, l: 8 };
    const x = d3.scaleBand(rs.map((r) => r.v), [m.l, Wd - m.r]).padding(0.15);
    const y = d3.scaleLinear([0, d3.max(rs, (r) => r.p)], [H - m.b, m.t]);
    const svg = d3.select(n).append('svg').attr('width', '100%').attr('viewBox', `0 0 ${Wd} ${H}`);
    const lo = Number(t.victorias_p10), hi = Number(t.victorias_p90);
    svg.append('g').selectAll('rect').data(rs).join('rect').attr('x', (r) => x(r.v)).attr('width', x.bandwidth()).attr('y', (r) => y(r.p))
      .attr('height', (r) => y(0) - y(r.p)).attr('rx', 3).style('fill', (r) => (r.v >= lo && r.v <= hi ? 'var(--lx-c-local)' : 'var(--lx-c-empate)'));
    const every = Math.max(1, Math.ceil(rs.length / Math.floor(Wd / 34)));
    const ax = svg.append('g').attr('transform', `translate(0,${H - m.b})`)
      .call(d3.axisBottom(x).tickValues(rs.map((r) => r.v).filter((v, i) => i % every === 0)).tickFormat(d3.format('~f')).tickSizeOuter(0));
    ax.attr('font-size', null).attr('font-family', null);
    ax.selectAll('.domain, .tick line').attr('stroke', 'var(--lx-line)');
    ax.selectAll('text').attr('class', 'lx-ax');
    const tip = d3.select(n).append('div').attr('class', 'lx-tip').style('opacity', 0);
    svg.append('g').selectAll('rect').data(rs).join('rect').attr('x', (r) => x(r.v) - x.step() * x.paddingInner() / 2).attr('width', x.step())
      .attr('y', m.t).attr('height', H - m.b - m.t).attr('fill', 'transparent')
      .on('pointerenter pointermove', (e, r) => {
        tip.selectAll('*').remove();
        tip.append('span').text(d3.format('~f')(r.v) + ' victorias');
        tip.append('div').text(F.pct1(r.p) + ' de las simulaciones');
        const [px] = d3.pointer(e, n);
        const tw = tip.node().offsetWidth;
        tip.style('left', Math.min(Math.max(px - tw / 2, 0), n.clientWidth - tw) + 'px').style('top', '0px').style('opacity', 1);
      })
      .on('pointerleave', () => tip.style('opacity', 0));
  });
  dash.draw('rank', (n) => {
    const ts = LX.equipos();
    n.replaceChildren();
    if (!ts) return;
    [...ts].sort((a, b) => Number(a.rank_poder) - Number(b.rank_poder)).forEach((t) => {
      const tr = el('tr');
      tr.dataset.key = enc(t.liga) + ',' + enc(t.equipo);
      const nm = el('td');
      const d = el('div', 'lx-pc');
      d.append(LX.crest(t.liga, t.nombre, 24), el('span', null, t.nombre));
      nm.append(d);
      const su = Number(t.suerte);
      const tdS = el('td', 'num' + (t.suerte != null && Math.abs(su) >= 0.05 ? (su > 0 ? ' bad' : ' good') : ''), t.suerte == null ? '—' : d3.format('+.3f')(su));
      tr.append(el('td', 'num', String(t.rank_poder)), nm, el('td', 'num', String(t.record ?? '—')), el('td', 'num', F.sig2(Number(t.ataque))),
        el('td', 'num', F.sig2(Number(t.defensa))), el('td', 'num', F.sig2(Number(t.neto))), el('td', 'num', F.int(Number(t.elo))),
        el('td', 'num', t.pct == null ? '—' : F.pct1(Number(t.pct))), el('td', 'num', t.pct_pitag == null ? '—' : F.pct1(Number(t.pct_pitag))), tdS,
        el('td', 'num', String(t.racha ?? '—')));
      n.append(tr);
    });
  });
  dash.draw('abr', (n) => {
    const all = LX.rows('abridores');
    n.replaceChildren();
    if (!all) { n.textContent = '—'; return; }
    const g = n.dataset.g;
    const max = d3.max(all, (r) => Math.abs(Number(r.efecto))) || 1;
    all.filter((r) => r.grupo === g).sort((a, b) => Number(a.orden) - Number(b.orden)).forEach((r) => {
      const w = 'grupo=' + enc(r.grupo) + '&orden=' + r.orden;
      const nm = el('span');
      nm.append(mark(el('span', null, r.abridor), 'abridores', 'abridor', w), el('span', null, ' · '), mark(el('span', null, F.int(Number(r.aperturas))), 'abridores', 'aperturas', w));
      n.append(LX.bar(null, r.efecto, max, g === 'mejores' ? 'var(--lx-c-local)' : 'var(--lx-c-visita)', 'abridores', 'efecto', w, F.sig2, nm));
    });
  });
  dash.draw('tend', (n) => {
    const all = LX.rows('temporadas');
    n.replaceChildren();
    if (!all) return;
    const L = LX.liga();
    const cols = ['temporada', 'juegos', 'pts_equipo', 'total_juego', 'local_gana', 'margen_local']
      .concat(L === 'NFL' ? ['un_tanto', 'favorito_gana', 'mas_over'] : (L === 'MLB' || L === 'LMP' || L === 'LMB' || L === 'NHL') ? ['un_tanto'] : []);
    all.filter((r) => r.liga === L).forEach((r) => {
      const tr = el('tr');
      tr.dataset.key = enc(r.liga) + ',' + enc(r.temporada);
      cols.forEach((c) => {
        const v = r[c];
        let txt = v == null ? '—' : String(v);
        if (v != null && c !== 'temporada') {
          txt = c === 'juegos' ? F.int(Number(v)) : ['pts_equipo', 'total_juego'].includes(c) ? ((L === 'MLB' || L === 'LMP' || L === 'LMB' || L === 'NHL') ? F.dec2(Number(v)) : F.dec(Number(v)))
            : c === 'margen_local' ? F.sig2(Number(v)) : F.pct1(Number(v));
        }
        tr.append(el('td', c === 'temporada' ? null : 'num', txt));
      });
      n.append(tr);
    });
  });
})();
