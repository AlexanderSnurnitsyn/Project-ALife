# main.py
import asyncio
from world import World
from ws_bridge import WSBridge

TICKS_PER_SECOND = 10


async def sim_loop(world: World, bridge: WSBridge):
    print(f"{'Тик':>6} | {'Поп.':>5} | {'Еда':>4} | {'Трупы':>5} | {'Мозг':>5}")
    print("-" * 40)

    ticks_per_second = TICKS_PER_SECOND

    while True:
        cmd = await bridge.read_command()
        if cmd and cmd.get("cmd") == "set_speed":
            ticks_per_second = max(1, cmd["value"] * 10)
            print(f"[SIM] Скорость: {ticks_per_second} тиков/сек")

        if not getattr(bridge, "_paused", False):
            world.tick()

            if world.tick_count % 100 == 0:
                s = world.stats
                print(f"{s['tick']:>6} | {s['population']:>5} | {s['food']:>4} | "
                      f"{s['corpses']:>5} | {s['avg_brain']:>5}")
                if s["population"] == 0:
                    print("Вымирание!")
                    break

            await bridge.send_state(world)

        await asyncio.sleep(1 / ticks_per_second)


async def main():
    bridge = WSBridge()
    await bridge.start()

    print("[SIM] Ожидание настроек от клиента...")
    config = await bridge.wait_for_start()

    print(f"[SIM] Создаём мир с конфигом: {config}")
    world        = World(config)
    bridge.world = world

    await sim_loop(world, bridge)


if __name__ == "__main__":
    asyncio.run(main())