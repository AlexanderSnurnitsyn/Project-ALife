# ws_bridge.py
import asyncio
import struct
import json
import websockets
from aiohttp import web
import pathlib

FRONTEND_DIR = pathlib.Path(__file__).parent / "frontend"

class WSBridge:
    def __init__(self, host="localhost", port=8765, http_port=8080):
        self.host = host
        self.port = port
        self.http_port = http_port
        self.clients = set()
        self._server = None
        self._paused = False
        self.world = None

        # ── Старт симуляции ───────────────────────────────────
        # Устанавливается когда клиент отправляет {"cmd": "start", "config": {...}}
        self._start_event: asyncio.Event = asyncio.Event()
        self._start_config: dict | None = None

    # ─────────────────────────────────────────────────────────
    # Публичный метод: ждать старта от клиента
    # ─────────────────────────────────────────────────────────
    async def wait_for_start(self) -> dict:
        """
        Блокирует до тех пор, пока клиент не отправит команду start.
        Возвращает конфиг, переданный клиентом (может быть пустым словарём).
        """
        await self._start_event.wait()
        return self._start_config or {}

    # ─────────────────────────────────────────────────────────
    # WebSocket handler
    # ─────────────────────────────────────────────────────────
    async def _handler(self, websocket):
        self.clients.add(websocket)

        # Сообщаем новому клиенту текущий статус симуляции
        if self._start_event.is_set():
            await websocket.send(json.dumps({"type": "sim_running"}))
        else:
            await websocket.send(json.dumps({"type": "awaiting_start"}))

        try:
            async for message in websocket:
                try:
                    cmd = json.loads(message)
                    action = cmd.get("cmd")

                    if action == "start":
                        # Клиент запускает симуляцию с конфигом
                        config = cmd.get("config", {})
                        self._start_config = config
                        self._start_event.set()
                        print(f"[WS] Старт симуляции. Конфиг: {config}")
                        # Подтверждение всем клиентам
                        websockets.broadcast(
                            self.clients,
                            json.dumps({"type": "sim_started", "config": config}),
                        )

                    elif action == "set_speed":
                        self._pending_speed = cmd.get("value", 1)

                    elif action == "inspect":
                        await self._send_brain(
                            websocket,
                            uid=cmd.get("uid", -1),
                            index=cmd.get("index", -1),
                        )

                    elif action == "pause":
                        self._paused = not self._paused
                        print(f"[WS] {'пауза' if self._paused else 'продолжение'}")

                except Exception:
                    pass

        except websockets.exceptions.ConnectionClosedError:
            pass
        except Exception as e:
            print(f"[WS] handler error: {e}")
        finally:
            self.clients.discard(websocket)

    # ─────────────────────────────────────────────────────────
    # Отправка данных о мозге
    # ─────────────────────────────────────────────────────────
    async def _send_brain(self, websocket, uid: int = -1, index: int = -1):
        if not self.world:
            await websocket.send(json.dumps({"type": "brain_not_found"}))
            return

        c = None
        if uid > 0:
            for creature in self.world.creatures:
                if creature.uid == uid:
                    c = creature
                    break
        elif 0 <= index < len(self.world.creatures):
            c = self.world.creatures[index]

        if c is None or not c.alive:
            await websocket.send(json.dumps({"type": "brain_not_found"}))
            return

        data = {
            "type": "brain",
            "creature_id": c.uid,
            "generation": c.generation,
            "species_id": c.species_id % 10000,
            "hidden_nodes": len([n for n in c.brain._all_nodes()
                                  if n.startswith("h_")]),
            "genome": {
                "speed":      round(c.genome.speed, 2),
                "size":       round(c.genome.size, 2),
                "metabolism": round(c.genome.metabolism, 2),
                "fertility":  round(c.genome.fertility, 2),
                "aggression": round(c.genome.aggression, 2),
                "plasticity": round(c.genome.plasticity, 2),
                "diet":       round(c.genome.diet, 2),
                "color_hue":  round(c.genome.color_hue, 2),
            },
            "energy": round(c.energy, 1),
            "age":    c.age,
            # ── Этап 1: новые поля инспектора ─────────────────
            "age_normalized":         round(min(c.age / 1000.0, 1.0), 3),
            "genome_dist_nearest":    round(getattr(c, "genome_dist_nearest", 0.0), 3),
            "last_interaction_result": round(getattr(c, "last_interaction_result", 0.0), 3),
            # ──────────────────────────────────────────────────
            "connections": [
                {"src": conn.src, "dst": conn.dst, "weight": round(conn.weight, 3)}
                for conn in c.brain.connections
            ],
            "activations": {k: round(v, 3) for k, v in c.brain.activations.items()},
        }
        await websocket.send(json.dumps(data))

    # ─────────────────────────────────────────────────────────
    # Запуск серверов
    # ─────────────────────────────────────────────────────────
    async def start(self):
        self._server = await websockets.serve(self._handler, self.host, self.port)
        app = web.Application()
        app.router.add_static("/", FRONTEND_DIR, show_index=True)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.http_port)
        await site.start()
        print(f"[HTTP] Фронтенд на http://{self.host}:{self.http_port}/index.html")

    # ─────────────────────────────────────────────────────────
    # Отправка состояния мира
    # ─────────────────────────────────────────────────────────
    async def send_state(self, world):
        if not self.clients:
            return
        for event in world.events:
            websockets.broadcast(self.clients, json.dumps(event))
        world.events.clear()
        websockets.broadcast(self.clients, self._pack(world))

    # ─────────────────────────────────────────────────────────
    # Чтение команды из буфера
    # ─────────────────────────────────────────────────────────
    async def read_command(self):
        if hasattr(self, "_pending_speed"):
            val = self._pending_speed
            del self._pending_speed
            return {"cmd": "set_speed", "value": val}
        return None

    # ─────────────────────────────────────────────────────────
    # Сериализация состояния мира
    # ─────────────────────────────────────────────────────────
    def _pack(self, world) -> bytes:
        creatures = world.creatures
        food      = world.ecology.food
        corpses   = world.corpses

        buf = bytearray()

        buf += struct.pack(
            "<IHHHf",
            world.tick_count,
            len(creatures),
            len(food),
            len(corpses),
            world.ecology.time_of_day,
        )

        for c in creatures:
            age_norm = min(c.age / 1000.0, 1.0)
            buf += struct.pack(
                "<fffffffIHHIBxxxf",
                c.x,
                c.y,
                c.angle,
                min(1.0, c.energy / c.max_energy),
                c.genome.diet,
                c.genome.color_hue,
                c.genome.size,
                c.uid,
                c.generation,
                len([n for n in c.brain._all_nodes() if n.startswith("h_")]),
                c.species_id % 100000,
                (1 if c.uid in world._attacking_this_tick else 0) |
                (2 if getattr(c, "just_ate", False) else 0),
                age_norm,
            )

        for f in food:
            buf += struct.pack("<ff", f.x, f.y)

        for corp in corpses:
            buf += struct.pack("<fffH", corp.x, corp.y, corp.size, min(corp.age, 65535))

        return bytes(buf)
