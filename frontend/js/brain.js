// brain.js


let cy = null;
let currentTopology = null;
let currentBrainData = null; // для скачивания
let dimmed = false;          // режим выделения нейрона


// ── Этап 1: обновлённые множества узлов ──────────────────────────────────────
// +3 новых инпута: age_normalized, genome_dist_nearest, last_interaction_result
// +5 рекуррентных: prev_out_0..4 (конкатенируются к сенсорному вектору в brain.py)
const INPUTS = new Set([
  'food_detected','food_distance','food_angle',
  'corpse_distance','corpse_angle',
  'nearest_distance','nearest_size_ratio','nearest_diet',
  'creature_count','same_species_ratio',
  'separation','alignment','cohesion','flock_size',
  'own_energy','pain','time_of_day','smell_food','heard_call',
  'memory_0','memory_1','memory_2','memory_3',
  // ── Этап 1: новые сенсорные инпуты ──────────────────────────────────────
  'age_normalized',
  'genome_dist_nearest',
  'last_interaction_result',
]);

// Рекуррентные узлы (prev_out) — отдельная категория для стиля
const RECURRENT = new Set([
  'prev_out_0','prev_out_1','prev_out_2','prev_out_3','prev_out_4',
]);

const OUTPUTS = new Set([
  'turn_left','turn_right','accelerate','decelerate',
  'attack','call',
  'write_memory_0','write_memory_1','write_memory_2','write_memory_3',
]);


// ── Этап 1: nodeCategory учитывает рекуррентные узлы ─────────────────────────
function nodeCategory(id) {
  if (RECURRENT.has(id)) return 'recurrent';
  if (INPUTS.has(id))    return 'input';
  if (OUTPUTS.has(id))   return 'output';
  return 'hidden';
}


function nodeColor(act) {
  const t = Math.abs(act);
  const r = Math.round(13  + t * (0   - 13));
  const g = Math.round(27  + t * (200 - 27));
  const b = Math.round(46  + t * (255 - 46));
  return `rgb(${r},${g},${b})`;
}


// ── Этап 1: отдельный цвет рамки для рекуррентных узлов ──────────────────────
function nodeBorder(act, category) {
  if (category === 'recurrent') return '#7b61ff';
  const t = Math.abs(act);
  if (t < 0.05) return '#1e3050';
  if (t < 0.4)  return '#1a6090';
  return '#00c8ff';
}


// ── Ресайз ───────────────────────────────────────────────────
function initResize() {
  const panel  = document.getElementById('inspector');
  const handle = document.getElementById('insp-resize');
  if (!handle) return;

  let dragging = false;
  let startX, startY, startW, startH;

  handle.addEventListener('mousedown', e => {
    e.preventDefault();
    e.stopPropagation();
    dragging = true;
    startX   = e.clientX;
    startY   = e.clientY;
    startW   = panel.offsetWidth;
    startH   = panel.offsetHeight;
  });

  document.addEventListener('mousemove', e => {
    if (!dragging) return;
    const newW = Math.max(360, startW + (e.clientX - startX));
    const newH = Math.max(340, startH - (e.clientY - startY));
    panel.style.width  = newW + 'px';
    panel.style.height = newH + 'px';
  });

  document.addEventListener('mouseup', () => { dragging = false; });
}


// ── Cytoscape ────────────────────────────────────────────────
function initCytoscape() {
  cy = cytoscape({
    container: document.getElementById('brain-graph'),
    style: [
      {
        selector: 'node',
        style: {
          'width':             'data(size)',
          'height':            'data(size)',
          'background-color':  'data(color)',
          'border-width':      2,
          'border-color':      'data(borderColor)',
          'content':           'data(label)',
          'font-size':         8,
          'font-family':       'JetBrains Mono, monospace',
          'color':             '#7aafd4',
          'text-valign':       'top',
          'text-halign':       'center',
          'text-margin-y':     -4,
          'text-wrap':         'wrap',
          'text-max-width':    '80px',
        },
      },
      {
        selector: 'node[category="input"]',
        style: { shape: 'ellipse' },
      },
      {
        selector: 'node[category="output"]',
        style: { shape: 'round-rectangle' },
      },
      {
        selector: 'node[category="hidden"]',
        style: { shape: 'diamond' },
      },
      // ── Этап 1: стиль для рекуррентных prev_out узлов ────────────────────
      // Форма: пятиугольник — визуально отличается от обычных инпутов (эллипс)
      // Цвет рамки: фиолетовый #7b61ff — совпадает с цветом loop-рёбер
      {
        selector: 'node[category="recurrent"]',
        style: {
          shape:          'pentagon',
          'border-color': '#7b61ff',
          'border-width': 2,
          'color':        '#a99dff',
        },
      },
      {
        selector: 'edge',
        style: {
          'width':                   'data(width)',
          'line-color':              'data(color)',
          'target-arrow-color':      'data(color)',
          'target-arrow-shape':      'triangle',
          'curve-style':             'bezier',
          'opacity':                 0.65,
          'arrow-scale':             0.7,
          'label':                   'data(weightLabel)',
          'font-size':               7,
          'font-family':             'JetBrains Mono, monospace',
          'color':                   '#4a6a8a',
          'text-rotation':           'autorotate',
          'text-margin-y':           -5,
          'text-background-color':   '#080b10',
          'text-background-opacity': 0.7,
          'text-background-padding': '2px',
        },
      },
      {
        selector: 'edge[recurrent="1"]',
        style: {
          'curve-style':        'loop',
          'line-color':         '#7b61ff',
          'target-arrow-color': '#7b61ff',
        },
      },
      // ── Стили затемнения ──────────────────────────────────
      {
        selector: '.dimmed',
        style: {
          'opacity':      0.06,
          'text-opacity': 0.04,
        },
      },
      {
        selector: '.highlighted',
        style: {
          'border-width': 3,
          'border-color': '#00c8ff',
          'z-index':      10,
        },
      },
      {
        selector: 'edge.highlighted',
        style: {
          'opacity': 1,
          'width':   'data(widthHL)',
          'z-index': 10,
        },
      },
    ],
    layout:              { name: 'preset' },
    userZoomingEnabled:  true,
    userPanningEnabled:  true,
    boxSelectionEnabled: false,
    minZoom:             0.1,
    maxZoom:             5,
    wheelSensitivity:    0.12,
  });

  cy.on('dblclick', 'node', e => {
    const node = e.target;
    highlightNeighborhood(node);
  });

  cy.on('dblclick', e => {
    if (e.target === cy) clearHighlight();
  });

  new ResizeObserver(() => {
    if (!cy) return;
    cy.resize();
    cy.fit(cy.elements(), 28);
  }).observe(document.getElementById('brain-graph'));
}


// ── Выделение соседей ────────────────────────────────────────
function highlightNeighborhood(node) {
  dimmed = true;
  cy.batch(() => {
    cy.elements().removeClass('highlighted').addClass('dimmed');
    const neighborhood = node.closedNeighborhood();
    neighborhood.removeClass('dimmed').addClass('highlighted');
    neighborhood.edges().forEach(edge => {
      edge.data('widthHL', (edge.data('width') ?? 1) * 2);
    });
  });
}


function clearHighlight() {
  if (!dimmed) return;
  dimmed = false;
  cy.batch(() => {
    cy.elements().removeClass('dimmed').removeClass('highlighted');
  });
}


// ── Раскладка ────────────────────────────────────────────────
// Этап 1: рекуррентные prev_out узлы размещаются в отдельной колонке
// между инпутами и скрытыми нейронами, чтобы граф читался слева направо:
//   inputs → prev_out → hidden → outputs
function computePositions(nodeIds, W, H) {
  const PAD      = 32;
  const MIN_STEP = 42;

  const inputs    = [...nodeIds].filter(id => INPUTS.has(id));
  const recurrent = [...nodeIds].filter(id => RECURRENT.has(id));
  const outputs   = [...nodeIds].filter(id => OUTPUTS.has(id));
  const hidden    = [...nodeIds].filter(id =>
    !INPUTS.has(id) && !RECURRENT.has(id) && !OUTPUTS.has(id)
  );

  const posMap = {};

  function placeColumn(items, x) {
    const span = Math.max(H - PAD * 2, items.length * MIN_STEP);
    items.forEach((id, i) => {
      const frac = items.length === 1 ? 0.5 : i / (items.length - 1);
      posMap[id] = { x, y: PAD + frac * span };
    });
  }

  // Инпуты — левая колонка
  placeColumn(inputs, PAD + 20);

  // ── Этап 1: prev_out — вторая колонка (сразу после инпутов) ──────────────
  if (recurrent.length > 0) {
    const recX = PAD + 20 + Math.round((W - PAD * 2) * 0.22);
    placeColumn(recurrent, recX);
  }

  // Выходы — правая колонка
  placeColumn(outputs, W - PAD - 20);

  // Скрытые — центр (сдвигаемся вправо если есть prev_out)
  if (hidden.length > 0) {
    const xStart = recurrent.length > 0
      ? PAD + 20 + Math.round((W - PAD * 2) * 0.38)
      : PAD * 2;
    const xEnd   = W - PAD * 2 - 20;
    const cols   = Math.max(1, Math.ceil(Math.sqrt(hidden.length)));
    const rows   = Math.ceil(hidden.length / cols);
    const colSpan = (xEnd - xStart) / Math.max(cols, 1);
    const rowSpan = Math.max(H - PAD * 2, rows * MIN_STEP);
    hidden.forEach((id, i) => {
      const col  = i % cols;
      const row  = Math.floor(i / cols);
      const frac = rows === 1 ? 0.5 : row / (rows - 1);
      posMap[id] = {
        x: xStart + colSpan * (col + 0.5),
        y: PAD + frac * rowSpan,
      };
    });
  }

  return posMap;
}


function nodeLabel(id, act) {
  return `${id}\n${act !== undefined ? act.toFixed(2) : '—'}`;
}


// ── Построение графа ─────────────────────────────────────────
function buildGraph(data) {
  if (!cy) initCytoscape();
  clearHighlight();

  const el = document.getElementById('brain-graph');
  const W  = el.offsetWidth  || 520;
  const H  = el.offsetHeight || 320;

  const nodeIds = new Set([
    ...Object.keys(data.activations),
    ...data.connections.flatMap(c => [c.src, c.dst]),
  ]);

  const posMap = computePositions(nodeIds, W, H);

  const nodes = [...nodeIds].map(id => {
    const act = data.activations[id] ?? 0;
    const cat = nodeCategory(id);
    return {
      data: {
        id,
        category:    cat,
        label:       nodeLabel(id, act),
        color:       nodeColor(act),
        // ── Этап 1: передаём category в nodeBorder ─────────────────────────
        borderColor: nodeBorder(act, cat),
        size:        cat === 'hidden' ? 18 : cat === 'recurrent' ? 20 : 22,
      },
      position: posMap[id] ?? { x: W / 2, y: H / 2 },
    };
  });

  const edges = data.connections.map((c, i) => ({
    data: {
      id:          `e${i}`,
      source:      c.src,
      target:      c.dst,
      weight:      c.weight,
      weightLabel: c.weight.toFixed(2),
      width:       0.8 + Math.abs(c.weight) * 2.2,
      widthHL:     1.6 + Math.abs(c.weight) * 4.4,
      color:       c.weight > 0 ? '#2a7a5a' : '#7a2a3a',
      recurrent:   c.src === c.dst ? '1' : '0',
    },
  }));

  cy.batch(() => {
    cy.elements().remove();
    cy.add([...nodes, ...edges]);
    cy.layout({ name: 'preset' }).run();
    cy.fit(cy.elements(), 28);
  });

  currentTopology = topologyKey(data);
}


// ── Обновление активаций ─────────────────────────────────────
function updateActivations(data) {
  if (!cy) return;
  cy.batch(() => {
    cy.nodes().forEach(node => {
      const id  = node.id();
      const act = data.activations[id] ?? 0;
      const cat = nodeCategory(id);
      node.data('color',       nodeColor(act));
      // ── Этап 1: передаём category в nodeBorder ─────────────────────────
      node.data('borderColor', nodeBorder(act, cat));
      node.data('label',       nodeLabel(id, act));
    });
    cy.edges().forEach((edge, i) => {
      const conn = data.connections[i];
      if (!conn) return;
      edge.data('width',       0.8 + Math.abs(conn.weight) * 2.2);
      edge.data('widthHL',     1.6 + Math.abs(conn.weight) * 4.4);
      edge.data('color',       conn.weight > 0 ? '#2a7a5a' : '#7a2a3a');
      edge.data('weightLabel', conn.weight.toFixed(2));
    });
  });
}


function topologyKey(data) {
  return data.connections.map(c => `${c.src}>${c.dst}`).join('|');
}


// ── Скачивание слепка ────────────────────────────────────────
function downloadSnapshot(data) {
  const snapshot = {
    creature_id: data.creature_id,
    generation:  data.generation,
    species_id:  data.species_id,
    age:         data.age,
    energy:      data.energy,
    genome:      data.genome,
    // ── Этап 1: добавляем новые поля в слепок ──────────────────────────────
    age_normalized:          data.age_normalized          ?? null,
    genome_dist_nearest:     data.genome_dist_nearest     ?? null,
    last_interaction_result: data.last_interaction_result ?? null,
    brain: {
      nodes: [...new Set([
        ...Object.keys(data.activations),
        ...data.connections.flatMap(c => [c.src, c.dst]),
      ])].map(id => ({
        id,
        category:   nodeCategory(id),
        activation: data.activations[id] ?? 0,
      })),
      connections: data.connections.map(c => ({
        src:    c.src,
        dst:    c.dst,
        weight: c.weight,
      })),
    },
    exported_at: new Date().toISOString(),
  };

  const blob = new Blob(
    [JSON.stringify(snapshot, null, 2)],
    { type: 'application/json' }
  );
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href     = url;
  a.download = `creature_${data.creature_id}_gen${data.generation}.json`;
  a.click();
  URL.revokeObjectURL(url);
}


// ── Публичный API ────────────────────────────────────────────
export function showBrain(data) {
  currentBrainData = data;

  const panel     = document.getElementById('inspector');
  const wasHidden = panel.classList.contains('hidden');
  panel.classList.remove('hidden');

  document.getElementById('insp-title').textContent =
    `Существо #${data.creature_id}`;

  document.getElementById('insp-meta').innerHTML = `
    <span class="meta-chip">Gen ${data.generation}</span>
    <span class="meta-chip">Age ${data.age}</span>
    <span class="meta-chip">⚡ ${data.energy}</span>
    <span class="meta-chip">Species #${data.species_id}</span>
    <span class="meta-chip">Hidden ${data.hidden_nodes}</span>
  `;

  document.getElementById('genome-grid').innerHTML =
    Object.entries(data.genome).map(([k, v]) => `
      <div class="gene-row"><span>${k}</span><span>${v}</span></div>
      <div class="gene-bar-wrap">
        <div class="gene-bar" style="width:${v * 100}%"></div>
      </div>
    `).join('');

  // ── Этап 1: блок новых полей инспектора ──────────────────────────────────
  // Ищем или создаём контейнер #stage1-stats под genome-grid
  let stage1El = document.getElementById('stage1-stats');
  if (!stage1El) {
    stage1El = document.createElement('div');
    stage1El.id = 'stage1-stats';
    stage1El.className = 'stage1-stats';
    // Вставляем после genome-grid
    const genomeGrid = document.getElementById('genome-grid');
    genomeGrid?.insertAdjacentElement('afterend', stage1El);
  }

  const ageNorm = data.age_normalized          ?? null;
  const gdist   = data.genome_dist_nearest     ?? null;
  const lir     = data.last_interaction_result ?? null;

  // lir → цвет и текст
  let lirColor = '#7aafd4';
  let lirText  = lir !== null ? lir.toFixed(2) : '—';
  if (lir !== null) {
    if (lir <= -0.4)      { lirColor = '#ff4455'; lirText = `${lir.toFixed(2)} ⚔`; }
    else if (lir >= 0.8)  { lirColor = '#22ff66'; lirText = `${lir.toFixed(2)} ☠`; }
    else if (lir <= -0.1) { lirColor = '#ff8844'; lirText = `${lir.toFixed(2)} 🛡`; }
  }

  stage1El.innerHTML = `
    <div class="stage1-row">
      <span class="stage1-label">Возраст</span>
      <span class="stage1-val">${ageNorm !== null ? (ageNorm * 100).toFixed(1) + '%' : '—'}</span>
    </div>
    <div class="stage1-row">
      <span class="stage1-label">Ближ. геном</span>
      <span class="stage1-val">${gdist !== null ? gdist.toFixed(3) : '—'}</span>
    </div>
    <div class="stage1-row">
      <span class="stage1-label">Взаимодействие</span>
      <span class="stage1-val" style="color:${lirColor}">${lirText}</span>
    </div>
  `;

  const key = topologyKey(data);
  if (wasHidden || !cy || key !== currentTopology) {
    requestAnimationFrame(() => buildGraph(data));
  } else {
    updateActivations(data);
  }
}


export function notifyDead() {
  window.dispatchEvent(new CustomEvent('creature-dead'));
}


export function initInspector() {
  initResize();

  document.getElementById('insp-download')
    ?.addEventListener('click', () => {
      if (currentBrainData) downloadSnapshot(currentBrainData);
    });
}
