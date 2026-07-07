# ecology.py
import random
import math
import torch
from brain import DEVICE

WORLD_SIZE = 1200
FOOD_MAX   = 300
DAY_LENGTH = 500


class FoodPellet:
    __slots__ = ("x", "y", "energy")
    def __init__(self, x, y):
        self.x      = x
        self.y      = y
        self.energy = 15.0


class EcologySystem:
    EAT_RADIUS = 18.0

    def __init__(self):
        self.food: list[FoodPellet] = []
        self.tick_count = 0
        self.growth_zones = [
            (random.uniform(50, WORLD_SIZE - 50), random.uniform(50, WORLD_SIZE - 50))
            for _ in range(12)
        ]
        self._spawn_initial_food()

    def _spawn_initial_food(self):
        while len(self.food) < FOOD_MAX:
            self._spawn_food_pellet()

    def _spawn_food_pellet(self):
        cx, cy = random.choice(self.growth_zones)
        x = (cx + random.gauss(0, 120)) % WORLD_SIZE
        y = (cy + random.gauss(0, 120)) % WORLD_SIZE
        self.food.append(FoodPellet(x, y))

    @property
    def time_of_day(self) -> float:
        return (self.tick_count % DAY_LENGTH) / DAY_LENGTH

    def tick(self, creatures):
        self.tick_count += 1
        self._regrow_food()
        self._feed_creatures_batched(creatures)

    def _regrow_food(self):
        day_bonus  = 0.5 + 0.5 * math.sin(self.time_of_day * math.pi)
        regen_rate = 1.5 * day_bonus
        spawns = int(regen_rate) + (1 if random.random() < (regen_rate % 1) else 0)
        for _ in range(spawns):
            if len(self.food) < FOOD_MAX:
                self._spawn_food_pellet()

    def _feed_creatures_batched(self, creatures: list):
        """
        Векторизованное кормление через torch.
        Вместо O(N*F) Python-цикла — одна матрица расстояний (N, F).
        """
        alive = [c for c in creatures if c.alive]
        if not alive or not self.food:
            return

        half = WORLD_SIZE / 2.0
        R2   = self.EAT_RADIUS ** 2

        # Позиции существ и еды — тензоры (N,2) и (F,2)
        cre_xy = torch.tensor([[c.x, c.y] for c in alive],
                               dtype=torch.float32)           # CPU — маленькие данные
        food_xy = torch.tensor([[p.x, p.y] for p in self.food],
                                dtype=torch.float32)

        # Торическое расстояние (N, F)
        diff = (cre_xy.unsqueeze(1) - food_xy.unsqueeze(0) + half) % WORLD_SIZE - half
        dist2 = (diff ** 2).sum(dim=2)  # (N, F)

        # Жадное назначение: каждая еда достаётся первому существу в радиусе
        # dist2 < R2  →  маска (N, F)
        in_range = dist2 < R2  # (N, F)

        eaten_food_indices: set[int] = set()
        for ci, c in enumerate(alive):
            # Индексы еды в радиусе этого существа, ещё не съеденной
            food_hits = in_range[ci].nonzero(as_tuple=False).squeeze(1).tolist()
            for fi in food_hits:
                if fi not in eaten_food_indices:
                    eaten_food_indices.add(fi)
                    efficiency = 1.0 - c.genome.diet * 0.5
                    c.energy   = min(c.max_energy,
                                     c.energy + self.food[fi].energy * efficiency)
                    c.just_ate = True
                    break   # одно существо — одна еда за тик

        if eaten_food_indices:
            self.food = [p for i, p in enumerate(self.food)
                         if i not in eaten_food_indices]