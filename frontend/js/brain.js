// brain.js

let cy = null;
let currentTopology = null;
let currentBrainData = null; // для скачивания
let dimmed = false;          // режим выделения нейрона

const INPUTS = new Set([
  'food_detected','food_distance','food_angle',
  'corpse_distance','corpse_angle',
  'nearest_distance','nearest_size_ratio','nearest_diet',
  'creature_count','same_species_ratio',
  'separation','alignment','cohesion','flock_size',
  'own_energy','pain','time_of_day','smell_food','heard_call',
  'memory_0','memory_1','memory_2','memory_3',
]);

const OUTPUTS = new Set([
  'turn_left','turn_right','accelerate','decelerate',
  'attack','call',
  'write_memory_0','write_memory_1','write_memory_2','write_memory_3',
]);

function nodeCategory(id) {
  if (INPUTS.has(id))  return 'input';
  if (OUTPUTS.has(id)) return 'output';
  return 'hidden';
}

function nodeColor(act) {
  const t = Math.abs(act);
  const r = Math.round(13  + t * (0   - 13));
  const g = Math.round(27  + t * (200 - 27));
  const b = Math.round(46  + t * (255 - 46));
  return `rgb(${r},${g},${b})`;
}

function nodeBorder(act) {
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
          'opacity':    0.06,
          'text-opacity': 0.04,
        },
      },
      {
        selector: '.highlighted',
        style: {
          'border-width':  3,
          'border-color':  '#00c8ff',
          'z-index':       10,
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

  // ── Двойной клик по нейрону ───────────────────────────────
  cy.on('dblclick', 'node', e => {
    const node = e.target;
    highlightNeighborhood(node);
  });

  // Клик по фону — сброс выделения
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
    // Всё затемняем
    cy.elements().removeClass('highlighted').addClass('dimmed');

    // Сам узел + прямые соседи + связанные рёбра
    const neighborhood = node.closedNeighborhood(); // node + edges + neighbours
    neighborhood.removeClass('dimmed').addClass('highlighted');

    // Рёбрам добавляем чуть большую ширину для выделения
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
function computePositions(nodeIds, W, H) {
  const PAD      = 32;
  const MIN_STEP = 42;

  const inputs  = [...nodeIds].filter(id => INPUTS.has(id));
  const outputs = [...nodeIds].filter(id => OUTPUTS.has(id));
  const hidden  = [...nodeIds].filter(id => !INPUTS.has(id) && !OUTPUTS.has(id));

  const posMap = {};

  function placeColumn(items, x) {
    const span = Math.max(H - PAD * 2, items.length * MIN_STEP);
    items.forEach((id, i) => {
      const frac = items.length === 1 ? 0.5 : i / (items.length - 1);
      posMap[id] = { x, y: PAD + frac * span };
    });
  }

  placeColumn(inputs,  PAD + 20);
  placeColumn(outputs, W - PAD - 20);

  if (hidden.length > 0) {
    const cols    = Math.max(1, Math.ceil(Math.sqrt(hidden.length)));
    const rows    = Math.ceil(hidden.length / cols);
    const colSpan = (W - PAD * 4) / (cols + 1);
    const rowSpan = Math.max(H - PAD * 2, rows * MIN_STEP);
    hidden.forEach((id, i) => {
      const col  = i % cols;
      const row  = Math.floor(i / cols);
      const frac = rows === 1 ? 0.5 : row / (rows - 1);
      posMap[id] = {
        x: PAD * 2 + colSpan * (col + 1),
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
        borderColor: nodeBorder(act),
        size:        cat === 'hidden' ? 18 : 22,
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
      node.data('color',       nodeColor(act));
      node.data('borderColor', nodeBorder(act));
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