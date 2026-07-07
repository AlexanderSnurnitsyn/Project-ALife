// renderer.js  (PixiJS 7)

const WORLD_SIZE = 1200;

// ws_bridge.py формат: x(f)+y(f)+angle(f)+energy(f)+diet(f)+hue(f)+size(f)
//   +uid(I)+gen(H)+hidden(H)+species(I)+flags(B)+pad(3)+age_norm(f) = 48 байт
const CREATURE_BYTES = 48;

const C_X       = 0;
const C_Y       = 4;
const C_ANGLE   = 8;
const C_ENERGY  = 12;
const C_DIET    = 16;
const C_HUE     = 20;
const C_SIZE    = 24;
const C_UID     = 28;  // Uint32
const C_GEN     = 32;  // Uint16
const C_HIDDEN  = 34;  // Uint16
const C_SPECIES = 36;  // Uint32
const C_FLAGS   = 40;  // Uint8 (bit0=attacking, bit1=eating), pad 3 bytes
const C_AGE_N   = 44;  // float32 age_normalized


let app;
let worldContainer;
let bgGfx;
let foodGfx;
let corpseGfx;

const creaturePool  = [];
const activeSprites = new Map();

let lastFoodLen   = -1;
let lastCorpseKey = '';
let lastTimeOfDay = -1;
let selectedUid   = -1;
let selectedSprite = null;
let lastFrame      = null;
let onCreatureClick = null;

const camera = { x: 600, y: 600, zoom: 1.0 };
let isDragging = false;
let dragStart  = { x: 0, y: 0 };
let camStart   = { x: 0, y: 0 };


export async function initRenderer(opts = {}) {
  onCreatureClick = opts.onCreatureClick ?? null;

  app = new PIXI.Application({
    resizeTo: document.getElementById('world'),
    backgroundColor: 0x0a0e16,
    antialias: true,
    resolution: window.devicePixelRatio || 1,
    autoDensity: true,
  });
  document.getElementById('world').appendChild(app.view);

  worldContainer = new PIXI.Container();
  app.stage.addChild(worldContainer);

  bgGfx     = new PIXI.Graphics();
  foodGfx   = new PIXI.Graphics();
  corpseGfx = new PIXI.Graphics();
  worldContainer.addChild(bgGfx);
  worldContainer.addChild(foodGfx);
  worldContainer.addChild(corpseGfx);

  // Пересчёт камеры при resize canvas
  app.renderer.on('resize', () => applyCamera());

  // Пульс выбранного существа
  let pulseT = 0;
  app.ticker.add((delta) => {
    if (!selectedSprite) return;
    pulseT += delta;
    const pulse = 0.6 + 0.4 * Math.sin(pulseT * 0.1);
    const ring  = selectedSprite.selectionRing;
    const r     = selectedSprite._radius;
    ring.clear();
    ring.lineStyle(2.5, 0x00c8ff, pulse);
    ring.drawCircle(0, 0, r + 10);
    ring.lineStyle(1, 0x00c8ff, pulse * 0.4);
    ring.drawCircle(0, 0, r + 5);
  });

  drawBackground(0.5);
  setupInput();
  applyCamera();
}


function applyCamera() {
  const W = app.screen.width;
  const H = app.screen.height;
  worldContainer.x = W / 2 - camera.x * camera.zoom;
  worldContainer.y = H / 2 - camera.y * camera.zoom;
  worldContainer.scale.set(camera.zoom);
}


function setupInput() {
  const view = app.view;
  view.addEventListener('mousedown', e => {
    if (e.button !== 2) return;
    isDragging = true;
    dragStart = { x: e.clientX, y: e.clientY };
    camStart  = { x: camera.x,  y: camera.y  };
  });
  view.addEventListener('mousemove', e => {
    if (!isDragging) return;
    camera.x = camStart.x - (e.clientX - dragStart.x) / camera.zoom;
    camera.y = camStart.y - (e.clientY - dragStart.y) / camera.zoom;
    applyCamera();
  });
  view.addEventListener('mouseup',    () => { isDragging = false; });
  view.addEventListener('mouseleave', () => { isDragging = false; });
  view.addEventListener('wheel', e => {
    e.preventDefault();
    camera.zoom = Math.min(5, Math.max(0.15, camera.zoom * (e.deltaY < 0 ? 1.1 : 0.9)));
    drawBackground(lastTimeOfDay);
    applyCamera();
  }, { passive: false });
  view.addEventListener('click', e => {
    if (!lastFrame || !onCreatureClick) return;
    const wx  = (e.offsetX - app.screen.width  / 2) / camera.zoom + camera.x;
    const wy  = (e.offsetY - app.screen.height / 2) / camera.zoom + camera.y;
    const idx = pickCreature(lastFrame.creatures, wx, wy);
    if (idx >= 0) onCreatureClick(idx);
  });
  view.addEventListener('contextmenu', e => e.preventDefault());
}


function drawBackground(t) {
  lastTimeOfDay = t;
  const night = 1 - Math.sin(t * Math.PI);
  const r = Math.round(10 + night * 3);
  const g = Math.round(14 + night * 4);
  const b = Math.round(22 + night * 10);

  bgGfx.clear();
  bgGfx.beginFill((r << 16) | (g << 8) | b);
  bgGfx.drawRect(0, 0, WORLD_SIZE, WORLD_SIZE);
  bgGfx.endFill();

  bgGfx.lineStyle(0.5, 0xffffff, 0.025);
  for (let x = 100; x < WORLD_SIZE; x += 100) { bgGfx.moveTo(x, 0); bgGfx.lineTo(x, WORLD_SIZE); }
  for (let y = 100; y < WORLD_SIZE; y += 100) { bgGfx.moveTo(0, y); bgGfx.lineTo(WORLD_SIZE, y); }

  bgGfx.lineStyle(3, 0x6496e6, 0.9);
  bgGfx.drawRect(0, 0, WORLD_SIZE, WORLD_SIZE);
  bgGfx.lineStyle(1, 0x3c64b4, 0.4);
  bgGfx.drawRect(4, 4, WORLD_SIZE - 8, WORLD_SIZE - 8);
}


function updateFood(food) {
  foodGfx.clear();
  foodGfx.beginFill(0x32dc50, 0.85);
  for (const f of food) foodGfx.drawCircle(f.x, f.y, 3);
  foodGfx.endFill();
}


function updateCorpses(corpses) {
  let key = '';
  for (const { x, y, age } of corpses) key += `${x|0},${y|0},${age};`;
  if (key === lastCorpseKey) return;
  lastCorpseKey = key;

  corpseGfx.clear();
  for (const { x, y, s, age } of corpses) {
    const alpha = (1 - age / 300) * 0.65;
    const r     = s * 10 + 4;
    corpseGfx.lineStyle(1.5, 0xb4b4b4, alpha);
    corpseGfx.moveTo(x - r, y); corpseGfx.lineTo(x + r, y);
    corpseGfx.moveTo(x, y - r); corpseGfx.lineTo(x, y + r);
  }
}


function getFromPool() {
  const sprite = creaturePool.pop() ?? createCreatureSprite();
  worldContainer.addChild(sprite.container);
  return sprite;
}


function returnToPool(sprite) {
  if (sprite === selectedSprite) selectedSprite = null;
  sprite.container.visible = false;
  sprite.body.clear();
  sprite.dir.clear();
  sprite.selectionRing.clear();
  sprite.selectionRing.visible = false;
  worldContainer.removeChild(sprite.container);
  creaturePool.push(sprite);
}


function createCreatureSprite() {
  const container    = new PIXI.Container();
  const selectionRing = new PIXI.Graphics();
  const body         = new PIXI.Graphics();
  const dir          = new PIXI.Graphics();
  container.addChild(selectionRing);
  container.addChild(body);
  container.addChild(dir);
  selectionRing.visible = false;
  return { container, body, dir, selectionRing, _prevState: null, _radius: 0 };
}


function updateCreatures(creatures) {
  const seen = new Set();

  for (const c of creatures) {
    seen.add(c.uid);
    let sprite = activeSprites.get(c.uid);
    if (!sprite) {
      sprite = getFromPool();
      activeSprites.set(c.uid, sprite);
    }

    sprite.container.visible = true;

    const ageKey   = (c.age_normalized * 20 | 0);
    const curState = `${c.size.toFixed(2)}_${c.hue.toFixed(2)}_${c.diet.toFixed(2)}_${c.energy.toFixed(2)}_${c.isAttacking}_${c.isEating}_${ageKey}`;

    if (sprite._prevState !== curState) {
      drawCreatureBody(sprite.body, c);
      drawCreatureDir(sprite.dir, c);
      sprite._prevState = curState;
      sprite._radius    = c.size * 14 + 5;
    }

    sprite.container.x        = c.x;
    sprite.container.y        = c.y;
    sprite.container.rotation = c.angle;

    const isSelected = c.uid === selectedUid;
    sprite.selectionRing.visible = isSelected;
    if (isSelected && selectedSprite !== sprite) selectedSprite = sprite;
  }

  for (const [uid, sprite] of activeSprites) {
    if (!seen.has(uid)) {
      returnToPool(sprite);
      activeSprites.delete(uid);
    }
  }
}


function drawCreatureBody(gfx, c) {
  gfx.clear();
  const r         = c.size * 14 + 5;
  const ageFactor = 1.0 - (c.age_normalized ?? 0) * 0.2;
  const bright    = Math.max(0.15, (0.45 + Math.min(c.energy, 1.0) * 0.55) * ageFactor);
  const color     = hsvToHex(c.hue, 0.75, bright);

  if (c.isAttacking) {
    gfx.beginFill(0xff1e3c, 0.45);
    gfx.drawCircle(0, 0, r + 6);
    gfx.endFill();
  } else if (c.isEating) {
    gfx.beginFill(0x28ff78, 0.35);
    gfx.drawCircle(0, 0, r + 4);
    gfx.endFill();
  }

  gfx.lineStyle(0);
  gfx.beginFill(color, 1);
  if (c.diet > 0.5) {
    drawTriangle(gfx, r);
  } else if (c.diet < 0.2) {
    gfx.drawCircle(0, 0, r);
  } else {
    const h = r * 0.85;
    gfx.drawRect(-h, -h, h * 2, h * 2);
  }
  gfx.endFill();
}


function drawCreatureDir(gfx, c) {
  gfx.clear();
  if (c.diet > 0.5) return;
  const r = c.size * 14 + 5;
  gfx.lineStyle(1.5, 0xffffff, 0.55);
  gfx.moveTo(0, 0);
  gfx.lineTo(r + 5, 0);
}


function drawTriangle(gfx, r) {
  const pts = [];
  for (let i = 0; i < 3; i++) {
    const a = (i * 2 * Math.PI) / 3;
    pts.push(Math.cos(a) * r, Math.sin(a) * r);
  }
  gfx.drawPolygon(pts);
}


export function parseAndDraw(buffer) {
  const view = new DataView(buffer);
  const LE   = true;
  let offset = 0;

  const tick       = view.getUint32 (offset, LE); offset += 4;
  const nCreatures = view.getUint16 (offset, LE); offset += 2;
  const nFood      = view.getUint16 (offset, LE); offset += 2;
  const nCorpses   = view.getUint16 (offset, LE); offset += 2;
  const timeOfDay  = view.getFloat32(offset, LE); offset += 4;

  // Минимальный размер буфера
  const minBytes = 14 + nCreatures * CREATURE_BYTES + nFood * 8 + nCorpses * 14;
  if (buffer.byteLength < minBytes) return null;

  const creatures = [];
  let nHerb = 0, nCarn = 0, nOmni = 0;

  for (let i = 0; i < nCreatures; i++) {
    const base = offset + i * CREATURE_BYTES;

    const x              = view.getFloat32(base + C_X,      LE);
    const y              = view.getFloat32(base + C_Y,      LE);
    const angle          = view.getFloat32(base + C_ANGLE,  LE);
    const energy         = view.getFloat32(base + C_ENERGY, LE);
    const diet           = view.getFloat32(base + C_DIET,   LE);
    const hue            = view.getFloat32(base + C_HUE,    LE);
    const size           = view.getFloat32(base + C_SIZE,   LE);
    const uid            = view.getUint32 (base + C_UID,    LE);
    const flags          = view.getUint8  (base + C_FLAGS);
    const age_normalized = view.getFloat32(base + C_AGE_N,  LE);

    if (diet > 0.5) nCarn++;
    else if (diet < 0.2) nHerb++;
    else nOmni++;

    creatures.push({
      uid, x, y, angle, size, energy, hue, diet,
      isAttacking:    (flags & 1) !== 0,
      isEating:       (flags & 2) !== 0,
      age_normalized,
    });
  }
  offset += nCreatures * CREATURE_BYTES;

  const food = [];
  for (let i = 0; i < nFood; i++) {
    food.push({ x: view.getFloat32(offset, LE), y: view.getFloat32(offset + 4, LE) });
    offset += 8;
  }

  const corpses = [];
  for (let i = 0; i < nCorpses; i++) {
    corpses.push({
      x:   view.getFloat32(offset,      LE),
      y:   view.getFloat32(offset + 4,  LE),
      s:   view.getFloat32(offset + 8,  LE),
      age: view.getUint16 (offset + 12, LE),
    });
    offset += 14;
  }

  if (nFood !== lastFoodLen) { updateFood(food); lastFoodLen = nFood; }

  // Перерисовываем фон при первом кадре и при смене времени суток
  if (lastTimeOfDay === -1 || tick % 60 === 0) drawBackground(timeOfDay);

  updateCorpses(corpses);
  updateCreatures(creatures);

  // При первом кадре пересчитываем камеру — canvas мог инициализироваться с размером 0
  if (!lastFrame) applyCamera();

  lastFrame = { tick, nCreatures, nFood, nCorpses, timeOfDay, creatures, food, corpses, nHerb, nCarn, nOmni };
  return lastFrame;
}


export function setSelectedCreature(index) {
  if (lastFrame && index >= 0 && index < lastFrame.creatures.length) {
    const uid    = lastFrame.creatures[index].uid;
    selectedUid  = uid;
    const sprite = activeSprites.get(uid);
    if (sprite) {
      selectedSprite = sprite;
      sprite.selectionRing.visible = true;
    }
  }
}


export function clearSelectedCreature() {
  if (selectedSprite) {
    selectedSprite.selectionRing.visible = false;
    selectedSprite = null;
  }
  selectedUid = -1;
}


function pickCreature(creatures, wx, wy) {
  let bestDist = 30 / camera.zoom;
  let bestIdx  = -1;
  for (let i = 0; i < creatures.length; i++) {
    const c = creatures[i];
    const d = Math.hypot(wx - c.x, wy - c.y);
    if (d < c.size * 14 + 9 && d < bestDist) {
      bestDist = d;
      bestIdx  = i;
    }
  }
  return bestIdx;
}


function hsvToHex(h, s, v) {
  const i = Math.floor(h * 6);
  const f = h * 6 - i;
  const p = v * (1 - s);
  const q = v * (1 - f * s);
  const t = v * (1 - (1 - f) * s);
  let r, g, b;
  switch (i % 6) {
    case 0: r = v; g = t; b = p; break;
    case 1: r = q; g = v; b = p; break;
    case 2: r = p; g = v; b = t; break;
    case 3: r = p; g = q; b = v; break;
    case 4: r = t; g = p; b = v; break;
    case 5: r = v; g = p; b = q; break;
  }
  return ((Math.round(r * 255) << 16) | (Math.round(g * 255) << 8) | Math.round(b * 255)) & 0xFFFFFF;
}