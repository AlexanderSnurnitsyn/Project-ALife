// ui.js

// ── Параметры настроек ────────────────────────────────────────────────────────
const SETUP_PARAMS = [
  // group: population
  { key: 'initial_population',    label: 'Травоядных на старте',    min: 10,  max: 300,  step: 1,    default: 120,  group: 'population', fmt: v => Math.round(v) },
  { key: 'initial_predators',     label: 'Хищников на старте',      min: 0,   max: 80,   step: 1,    default: 8,    group: 'population', fmt: v => Math.round(v) },
  { key: 'population_limit',      label: 'Лимит популяции',         min: 50,  max: 1000, step: 10,   default: 500,  group: 'population', fmt: v => Math.round(v) },
  { key: 'min_reproduce_age',     label: 'Возраст размножения',      min: 1,   max: 200,  step: 1,    default: 5,    group: 'population', fmt: v => `${Math.round(v)} тк` },
  // group: food
  { key: 'food_max',              label: 'Максимум еды',             min: 50,  max: 1000, step: 10,   default: 300,  group: 'food',       fmt: v => Math.round(v) },
  { key: 'day_length',            label: 'Длина дня',                min: 100, max: 5000, step: 100,  default: 1000, group: 'food',       fmt: v => `${Math.round(v)} тк` },
  // group: world
  { key: 'reproduce_radius',      label: 'Радиус размножения',       min: 10,  max: 200,  step: 5,    default: 80,   group: 'world',      fmt: v => Math.round(v) },
  { key: 'attack_radius',         label: 'Радиус атаки',             min: 5,   max: 60,   step: 1,    default: 15,   group: 'world',      fmt: v => Math.round(v) },
  { key: 'attack_cooldown',       label: 'Кулдаун атаки',            min: 1,   max: 100,  step: 1,    default: 10,   group: 'world',      fmt: v => `${Math.round(v)} тк` },
  { key: 'scavenge_radius',       label: 'Радиус поедания трупов',   min: 5,   max: 60,   step: 1,    default: 12,   group: 'world',      fmt: v => Math.round(v) },
  // group: mutations
  { key: 'mutation_chance',       label: 'Шанс мутации',             min: 0,   max: 1,    step: 0.01, default: 0.60, group: 'mutations',  fmt: v => `${Math.round(v * 100)}%` },
  { key: 'mutation_sigma',        label: 'Сила мутации',             min: 0,   max: 0.3,  step: 0.01, default: 0.05, group: 'mutations',  fmt: v => v.toFixed(2) },
  { key: 'brain_noise_scale',     label: 'Шум весов мозга',          min: 0,   max: 0.5,  step: 0.01, default: 0.10, group: 'mutations',  fmt: v => v.toFixed(2) },
  { key: 'brain_add_neuron_prob', label: 'Вероятность +нейрон',      min: 0,   max: 0.5,  step: 0.01, default: 0.15, group: 'mutations',  fmt: v => `${Math.round(v * 100)}%` },
];

const GROUPS = [
  { id: 'population', label: '👥 Популяция' },
  { id: 'food',       label: '🌿 Еда' },
  { id: 'world',      label: '⚔️ Физика мира' },
  { id: 'mutations',  label: '🧬 Мутации' },
];

const PRESETS_KEY = 'alife_presets_v1';

// ── Пресеты ───────────────────────────────────────────────────────────────────
function loadPresets() {
  try { return JSON.parse(localStorage.getItem(PRESETS_KEY)) || {}; }
  catch { return {}; }
}

function savePresets(presets) {
  localStorage.setItem(PRESETS_KEY, JSON.stringify(presets));
}

// ── Сбор конфига из формы ─────────────────────────────────────────────────────
export function collectConfig() {
  const config = {};
  for (const p of SETUP_PARAMS) {
    const el = document.getElementById(`sp-${p.key}`);
    if (el) config[p.key] = parseFloat(el.value);
  }
  return config;
}

// ── Применить значения к форме ────────────────────────────────────────────────
function applyValues(values) {
  for (const p of SETUP_PARAMS) {
    const slider = document.getElementById(`sp-${p.key}`);
    const label  = document.getElementById(`sv-${p.key}`);
    if (!slider) continue;
    const v = values[p.key] ?? p.default;
    slider.value  = v;
    if (label) label.textContent = p.fmt(v);
  }
}

// ── Рендер списка пресетов ────────────────────────────────────────────────────
function renderPresetChips(container, onLoad, onDelete) {
  container.innerHTML = '';
  const presets = loadPresets();
  const names   = Object.keys(presets);

  if (names.length === 0) {
    container.innerHTML = '<span class="preset-empty">Нет сохранённых пресетов</span>';
    return;
  }

  for (const name of names) {
    const chip = document.createElement('span');
    chip.className = 'preset-chip';

    const label = document.createElement('span');
    label.className = 'preset-chip-name';
    label.textContent = name;
    label.addEventListener('click', () => onLoad(presets[name]));

    const del = document.createElement('button');
    del.className   = 'preset-chip-del';
    del.textContent = '×';
    del.title       = 'Удалить пресет';
    del.addEventListener('click', (e) => {
      e.stopPropagation();
      onDelete(name);
    });

    chip.append(label, del);
    container.append(chip);
  }
}

// ── Инициализация меню настроек ───────────────────────────────────────────────
export function initSetupMenu(onStart) {
  const overlay     = document.getElementById('setup-overlay');
  const form        = document.getElementById('setup-form');
  const presetChips = document.getElementById('preset-chips');
  const presetInput = document.getElementById('preset-name-input');
  const btnSave     = document.getElementById('btn-save-preset');
  const btnStart    = document.getElementById('btn-start-sim');

  // Строим форму по группам
  for (const group of GROUPS) {
    const params = SETUP_PARAMS.filter(p => p.group === group.id);
    const section = document.createElement('div');
    section.className = 'setup-group';

    const h = document.createElement('h3');
    h.textContent = group.label;
    section.append(h);

    for (const p of params) {
      const row = document.createElement('div');
      row.className = 'setup-row';

      const topRow = document.createElement('div');
      topRow.className = 'setup-row-top';

      const lbl = document.createElement('label');
      lbl.htmlFor   = `sp-${p.key}`;
      lbl.textContent = p.label;

      const val = document.createElement('span');
      val.id        = `sv-${p.key}`;
      val.className = 'setup-val';
      val.textContent = p.fmt(p.default);

      topRow.append(lbl, val);

      const slider = document.createElement('input');
      slider.type  = 'range';
      slider.id    = `sp-${p.key}`;
      slider.min   = p.min;
      slider.max   = p.max;
      slider.step  = p.step;
      slider.value = p.default;
      slider.addEventListener('input', () => {
        val.textContent = p.fmt(parseFloat(slider.value));
      });

      row.append(topRow, slider);
      section.append(row);
    }

    form.append(section);
  }

  // Рендер пресетов
  const refresh = () => renderPresetChips(
    presetChips,
    (values) => applyValues(values),
    (name) => {
      const presets = loadPresets();
      delete presets[name];
      savePresets(presets);
      refresh();
    }
  );
  refresh();

  // Сохранить пресет
  btnSave.addEventListener('click', () => {
    const name = presetInput.value.trim();
    if (!name) { presetInput.focus(); return; }
    const presets = loadPresets();
    presets[name] = collectConfig();
    savePresets(presets);
    presetInput.value = '';
    refresh();
  });

  presetInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') btnSave.click();
  });

  // Запуск
  btnStart.addEventListener('click', () => {
    const config = collectConfig();
    onStart(config);
  });
}

export function showSetupMenu() {
  const overlay = document.getElementById('setup-overlay');
  if (overlay) overlay.classList.remove('hidden');
}

export function hideSetupMenu() {
  const overlay = document.getElementById('setup-overlay');
  if (overlay) {
    overlay.classList.add('fading');
    setTimeout(() => overlay.classList.add('hidden'), 350);
  }
}

// ── Статистика (существующий код) ─────────────────────────────────────────────
let avgGenAccum = 0;
let avgGenCount = 0;

export function updateStats(frame) {
  if (!frame) return;
  document.getElementById('s-tick').textContent    = frame.tick.toLocaleString();
  document.getElementById('s-pop').textContent     = frame.nCreatures;
  document.getElementById('s-food').textContent    = frame.nFood;
  document.getElementById('s-corpses').textContent = frame.nCorpses;
  document.getElementById('s-herb').textContent    = frame.nHerb;
  document.getElementById('s-carn').textContent    = frame.nCarn;
  document.getElementById('s-omni').textContent    = frame.nOmni;
  updateTimeOfDay(frame.timeOfDay);
}

export function updateGeneration(gen) {
  avgGenAccum += gen;
  avgGenCount++;
  if (avgGenCount > 20) {
    avgGenAccum -= avgGenAccum / avgGenCount;
    avgGenCount  = 20;
  }
  document.getElementById('s-gen').textContent =
    (avgGenAccum / avgGenCount).toFixed(1);
}

function updateTimeOfDay(t) {
  const cursor = document.getElementById('s-time-cursor');
  const icon   = document.getElementById('s-time-icon');
  if (!cursor) return;
  cursor.style.left = `${t * 100}%`;
  if (t < 0.15 || t > 0.85)   icon.textContent = '🌑';
  else if (t < 0.25)           icon.textContent = '🌅';
  else if (t < 0.75)           icon.textContent = '☀️';
  else                         icon.textContent = '🌇';
}