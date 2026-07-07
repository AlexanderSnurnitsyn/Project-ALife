# creature.py
import random
import math
from dataclasses import dataclass, field
from brain import Brain


@dataclass
class Genome:
    speed:      float = 0.6
    size:       float = 0.3
    metabolism: float = 0.4
    fertility:  float = 0.7
    aggression: float = 0.2
    plasticity: float = 0.5
    diet:       float = 0.1
    color_hue:  float = 0.55

    @staticmethod
    def random() -> "Genome":
        return Genome(
            speed=random.uniform(0.2, 0.9),
            size=random.uniform(0.1, 0.7),
            metabolism=random.uniform(0.2, 0.8),
            fertility=random.uniform(0.5, 0.9),
            aggression=random.uniform(0.0, 0.5),
            plasticity=random.uniform(0.0, 1.0),
            diet=random.uniform(0.0, 0.3),
            color_hue=random.uniform(0.0, 1.0),
        )

    def values(self) -> list:
        return [self.speed, self.size, self.metabolism,
                self.fertility, self.aggression,
                self.plasticity, self.diet, self.color_hue]


class Creature:
    MAX_ENERGY   = 100.0
    WORLD_SIZE   = 1200
    _uid_counter = 0

    def __init__(self, genome, x=None, y=None, brain=None,
                 generation=0, species_id=None):
        Creature._uid_counter += 1
        self.uid        = Creature._uid_counter
        self.genome     = genome
        self.x          = x if x is not None else random.uniform(0, self.WORLD_SIZE)
        self.y          = y if y is not None else random.uniform(0, self.WORLD_SIZE)
        self.angle      = random.uniform(0, 2 * math.pi)
        self.speed      = 0.0
        self.energy     = 50.0
        self.age        = 0
        self.max_age    = random.randint(800, 1200)
        self.alive      = True
        self.just_ate         = False
        self.just_took_damage = False
        self.last_interaction_result: float = 0.0
        self.brain      = brain if brain is not None else Brain()
        self.generation = generation
        self.species_id = species_id if species_id is not None else self.uid
        self._birth_tick = 0

        # Кэш стоимости мозга — пересчитывается только при мутации/скрещивании,
        # не каждый тик. Избегает O(N_IN*N_OUT) итерации в metabolize().
        self._brain_cost_cache: float = self._calc_brain_cost()

    def _calc_brain_cost(self) -> float:
        """
        Фиксированная стоимость мозга на тик.
        Вызывается один раз при создании и после каждой мутации.
        """
        n_conn   = self.brain.n_hidden * (12 + self.brain.n_hidden + 5) + 12 * 5
        n_hidden = self.brain.n_hidden
        return n_conn * 0.00001 + n_hidden * 0.0001

    def invalidate_brain_cost(self):
        """Вызывать после мутации мозга в world._crossover_brain()."""
        self._brain_cost_cache = self._calc_brain_cost()

    @property
    def max_energy(self):
        return self.MAX_ENERGY * (0.5 + self.genome.size)

    def move(self, outputs: dict):
        turn = outputs.get("turn_left", 0) - outputs.get("turn_right", 0)
        self.angle += turn * 0.2
        accel = outputs.get("accelerate", 0)
        self.speed = max(0.0, min(self.genome.speed * 3.0, self.speed + accel * 0.5))
        self.speed *= 0.85
        self.x = (self.x + math.cos(self.angle) * self.speed) % self.WORLD_SIZE
        self.y = (self.y + math.sin(self.angle) * self.speed) % self.WORLD_SIZE

    def metabolize(self):
        # Базовый метаболизм: metabolism * size * константа
        # Константа 0.08 подобрана так чтобы при среднем геноме (met=0.4, size=0.3)
        # стоимость = 0.4 * 0.3 * 0.08 = ~0.01 энергии/тик
        # При max_energy ~80 и food.energy=15 — съев одну еду живёт ~1500 тиков
        cost = self.genome.metabolism * self.genome.size * 0.08 + self._brain_cost_cache
        self.energy -= cost
        if self.energy <= 0 or self.age >= self.max_age:
            self.alive = False