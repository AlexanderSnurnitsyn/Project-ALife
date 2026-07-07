// ws.js
import { initRenderer, parseAndDraw,
         setSelectedCreature, clearSelectedCreature } from './renderer.js';
import { updateStats, updateGeneration,
         initSetupMenu, showSetupMenu, hideSetupMenu } from './ui.js';
import { showBrain, notifyDead, initInspector } from './brain.js';


const WS_URL          = 'ws://127.0.0.1:8765';
const RECONNECT_DELAY = 2000;


const state = {
  paused:        false,
  speed:         1,
  selectedIndex: -1,
  selectedUid:   -1,
  inspectTimer:  0,
  lastFrameTime: 0,
  simRunning:    false,   // true после получения sim_started / sim_running
};


const INSPECT_INTERVAL = 500;
let ws = null;


// ── WebSocket ──────────────────────────────────────────────────────────────────
function connect() {
  ws = new WebSocket(WS_URL);
  ws.binaryType = 'arraybuffer';

  ws.onopen = () => {
    setStatus(true);
    console.log('[WS] подключено');
  };

  ws.onclose = () => {
    setStatus(false);
    console.log(`[WS] отключено, переподключение через ${RECONNECT_DELAY}ms`);
    setTimeout(connect, RECONNECT_DELAY);
  };

  ws.onerror = (e) => console.error('[WS] ошибка', e);

  ws.onmessage = (e) => {
    if (e.data instanceof ArrayBuffer) {
      const result = parseAndDraw(e.data);
      updateStats(result);
    } else {
      handleJson(JSON.parse(e.data));
    }
  };
}


// ── JSON-сообщения от сервера ─────────────────────────────────────────────────
function handleJson(msg) {
  switch (msg.type) {

    // Сервер ждёт команды start — показываем меню
    case 'awaiting_start':
      showSetupMenu();
      break;

    // Симуляция уже запущена (напр., второй клиент подключился в середине)
    case 'sim_running':
      state.simRunning = true;
      hideSetupMenu();
      break;

    // Наш старт принят сервером
    case 'sim_started':
      state.simRunning = true;
      hideSetupMenu();
      addEvent('Симуляция запущена');
      break;

    case 'brain':
      if (state.selectedUid > 0 && msg.creature_id !== state.selectedUid) {
        notifyDead();
        deselect();
      } else {
        state.selectedUid = msg.creature_id;

        // ── Этап 1: передаём новые поля в showBrain ──────────────────────────
        // ws_bridge.py добавил три поля в JSON-ответ типа 'brain'.
        // showBrain / brain.js ждёт их для отображения в инспекторе.
        // Используем ?? undefined чтобы не затирать значение если поле отсутствует
        // (старые версии сервера без Этапа 1 не сломаются).
        showBrain({
          ...msg,
          age_normalized:          msg.age_normalized          ?? undefined,
          genome_dist_nearest:     msg.genome_dist_nearest     ?? undefined,
          last_interaction_result: msg.last_interaction_result ?? undefined,
        });

        updateGeneration(msg.generation);
      }
      break;

    case 'brain_not_found':
      if (state.selectedUid > 0) {
        notifyDead();
        deselect();
      }
      break;

    case 'milestone':
      addEvent(msg.text);
      break;

    case 'device':
      addEvent(msg.text);
      break;
  }
}


// ── Команды к серверу ─────────────────────────────────────────────────────────
function sendStart(config) {
  send({ cmd: 'start', config });
}


export function sendPause() {
  send({ cmd: 'pause' });
  state.paused = !state.paused;
  const btn = document.getElementById('btn-pause');
  btn.classList.toggle('paused', state.paused);
  btn.textContent = state.paused ? '▶ Продолжить' : '⏸ Пауза';
}


export function sendSpeed(value) {
  send({ cmd: 'set_speed', value });
  state.speed = value;
  document.querySelectorAll('.speed-btn').forEach(b => {
    b.classList.toggle('active', Number(b.dataset.speed) === value);
  });
}


export function inspectByIndex(index) {
  state.selectedIndex = index;
  state.selectedUid   = -1;
  state.inspectTimer  = 0;
  setSelectedCreature(index);
  send({ cmd: 'inspect', index });
  document.getElementById('inspector').classList.remove('hidden');
}


export function deselect() {
  state.selectedIndex = -1;
  state.selectedUid   = -1;
  state.inspectTimer  = 0;
  clearSelectedCreature();
  document.getElementById('inspector').classList.add('hidden');
}


function tickInspect(now) {
  if (document.getElementById('inspector').classList.contains('hidden')) return;
  if (state.paused) return;
  if (now - state.inspectTimer < INSPECT_INTERVAL) return;
  state.inspectTimer = now;
  if (state.selectedUid > 0) {
    send({ cmd: 'inspect', uid: state.selectedUid });
  } else if (state.selectedIndex >= 0) {
    send({ cmd: 'inspect', index: state.selectedIndex });
  }
}


function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(obj));
  }
}


// ── UI-утилиты ────────────────────────────────────────────────────────────────
function setStatus(online) {
  const el = document.getElementById('connection-status');
  el.textContent = online ? '● online' : '● offline';
  el.className   = `badge ${online ? 'connected' : 'disconnected'}`;
}


export function addEvent(text) {
  const list = document.getElementById('event-list');
  const li   = document.createElement('li');
  li.textContent = text;
  list.prepend(li);
  while (list.children.length > 50) list.lastChild.remove();
}


export function showToast(text) {
  const el = document.createElement('div');
  el.className   = 'toast';
  el.textContent = text;
  document.getElementById('toasts').append(el);
  setTimeout(() => el.remove(), 3000);
}


// ── Инициализация ─────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  await initRenderer({ onCreatureClick: inspectByIndex });
  initInspector();

  // Меню настроек — показываем сразу, до подключения к WS
  initSetupMenu(sendStart);
  showSetupMenu();

  // Кнопки управления симуляцией
  document.getElementById('btn-pause').addEventListener('click', sendPause);
  document.querySelectorAll('.speed-btn').forEach(b => {
    b.addEventListener('click', () => sendSpeed(Number(b.dataset.speed)));
  });
  document.getElementById('insp-close').addEventListener('click', deselect);

  window.addEventListener('creature-dead', () => showToast('Существо погибло'));

  function loop(now) {
    tickInspect(now);
    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);

  connect();
});
