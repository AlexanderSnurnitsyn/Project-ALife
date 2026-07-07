# world.py
import math
import random
import time
import numpy as np
import torch
from creature import Creature, Genome
from ecology import EcologySystem
from mutations import mutate_genome, mutate_brain
from corpse import Corpse
from brain import (Brain, Connection, batch_forward, batch_hebbian,
                   migrate_brains, SCHEDULER,
                   INPUT_IDX, OUTPUT_IDX, N_IN, N_OUT,
                   INPUT_NODES, OUTPUT_NODES)
import brain as _brain_module
from boids import batch_boids


# ── Дефолтный конфиг ─────────────────────────────────────────
DEFAULT_CONFIG: dict = {
    "initial_population":    120,
    "initial_predators":     8,
    "population_limit":      500,
    "min_reproduce_age":     5,
    "reproduce_radius":      80.0,
    "attack_radius":         15.0,
    "attack_cooldown":       10,
    "scavenge_radius":       12.0,
    "food_max":              300,
    "day_length":            1000,
    "mutation_chance":       0.60,
    "mutation_sigma":        0.05,
    "brain_noise_scale":     0.1,
    "brain_add_neuron_prob": 0.15,
}

WORLD_SIZE = 1200
_HALF      = WORLD_SIZE / 2.0

_GENOME_GENES: list[str] = list(vars(Genome()))


# ══════════════════════════════════════════════════════════════
#  Spatial Hash Grid
# ══════════════════════════════════════════════════════════════
class SpatialGrid:
    def __init__(self, world_size: float, cell_size: float):
        self.world_size = world_size
        self.cell_size  = cell_size
        self.n_cells    = math.ceil(world_size / cell_size)
        self.grid: dict[tuple[int, int], list] = {}
        # _genome_dist_cache убран отсюда — он принадлежит World, не Grid

    def _key(self, x: float, y: float) -> tuple[int, int]:
        return (int(x // self.cell_size) % self.n_cells,
                int(y // self.cell_size) % self.n_cells)

    def rebuild(self, items):
        self.grid.clear()
        for item in items:
            key = self._key(item.x, item.y)
            self.grid.setdefault(key, []).append(item)

    def query(self, x: float, y: float, radius: float) -> list:
        r  = math.ceil(radius / self.cell_size)
        cx = int(x // self.cell_size)
        cy = int(y // self.cell_size)
        result = []
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                key = ((cx + dx) % self.n_cells,
                       (cy + dy) % self.n_cells)
                result.extend(self.grid.get(key, []))
        return result


# ══════════════════════════════════════════════════════════════
#  Батчевый sense
# ══════════════════════════════════════════════════════════════
def _batch_sense(alive: list, food: list, corpses: list,
                 boids_list: list[dict]) -> list[dict]:
    N = len(alive)
    if N == 0:
        return []

    half      = _HALF
    SENSOR_R  = 100.0
    SENSOR_R2 = SENSOR_R ** 2

    cre_np = np.empty((N, 2), dtype=np.float32)
    ang_np = np.empty(N,      dtype=np.float32)
    for i, c in enumerate(alive):
        cre_np[i, 0] = c.x
        cre_np[i, 1] = c.y
        ang_np[i]    = c.angle

    cre_xy     = torch.from_numpy(cre_np)
    cre_angles = torch.from_numpy(ang_np)

    # ── Еда ───────────────────────────────────────────────────
    if food:
        F = len(food)
        food_np = np.empty((F, 2), dtype=np.float32)
        for i, f in enumerate(food):
            food_np[i, 0] = f.x
            food_np[i, 1] = f.y
        food_xy  = torch.from_numpy(food_np)
        diff_f   = (cre_xy.unsqueeze(1) - food_xy.unsqueeze(0) + half) % WORLD_SIZE - half
        dist2_f  = (diff_f ** 2).sum(dim=2)
        min_fd2, min_fi = dist2_f.min(dim=1)
        food_detected    = (min_fd2 < SENSOR_R2).float()
        food_dist_norm   = (min_fd2.sqrt() / SENSOR_R).clamp(0.0, 1.0)
        best_diff        = diff_f[torch.arange(N), min_fi]
        food_abs_angle   = torch.atan2(best_diff[:, 1], best_diff[:, 0])
        food_rel_angle   = ((food_abs_angle - cre_angles + math.pi) % (2 * math.pi) - math.pi) / math.pi
        food_rel_angle   = food_rel_angle   * food_detected
        food_dist_signal = (1.0 - food_dist_norm) * food_detected
    else:
        food_detected    = torch.zeros(N)
        food_dist_signal = torch.zeros(N)
        food_rel_angle   = torch.zeros(N)

    # ── Ближайшее существо ────────────────────────────────────
    if N > 1:
        diff_cc  = (cre_xy.unsqueeze(1) - cre_xy.unsqueeze(0) + half) % WORLD_SIZE - half
        dist2_cc = (diff_cc ** 2).sum(dim=2)
        dist2_cc.fill_diagonal_(float("inf"))
        min_cd2, min_ci = dist2_cc.min(dim=1)
        cre_dist_signal = (
            (1.0 - (min_cd2.sqrt() / SENSOR_R).clamp(0.0, 1.0))
            * (min_cd2 < SENSOR_R2).float()
        )
    else:
        min_cd2         = torch.zeros(N)
        min_ci          = torch.zeros(N, dtype=torch.long)
        cre_dist_signal = torch.zeros(N)

    # ── Геномное расстояние до ближайшего существа ────────────
    if N > 1:
        genes = ["speed", "size", "metabolism", "fertility",
                 "aggression", "plasticity", "diet", "color_hue"]
        genome_np = np.array(
            [[getattr(c.genome, g) for g in genes] for c in alive],
            dtype=np.float32
        )
        genome_t  = torch.from_numpy(genome_np)
        gdiff     = genome_t.unsqueeze(1) - genome_t.unsqueeze(0)
        gdist_mat = (gdiff ** 2).sum(dim=2).sqrt() / len(genes)
        gdist_mat.fill_diagonal_(float("inf"))
        min_gdist, _ = gdist_mat.min(dim=1)
        genome_dist_sig = min_gdist.clamp(0.0, 1.0)
    else:
        genome_dist_sig = torch.zeros(N)

    # ── Трупы ─────────────────────────────────────────────────
    corpse_dist_signal  = torch.zeros(N)
    corpse_angle_signal = torch.zeros(N)
    if corpses:
        C = len(corpses)
        corp_np = np.empty((C, 2), dtype=np.float32)
        for i, c in enumerate(corpses):
            corp_np[i, 0] = c.x
            corp_np[i, 1] = c.y
        corp_xy    = torch.from_numpy(corp_np)
        diff_corp  = (cre_xy.unsqueeze(1) - corp_xy.unsqueeze(0) + half) % WORLD_SIZE - half
        dist2_corp = (diff_corp ** 2).sum(dim=2)
        min_corpd2, min_ci_corp = dist2_corp.min(dim=1)
        in_range_corp = min_corpd2 < SENSOR_R2
        diet_mask     = torch.tensor([c.genome.diet >= 0.2 for c in alive])
        active        = in_range_corp & diet_mask
        best_cdiff     = diff_corp[torch.arange(N), min_ci_corp]
        corp_abs_angle = torch.atan2(best_cdiff[:, 1], best_cdiff[:, 0])
        corp_rel_angle = ((corp_abs_angle - cre_angles + math.pi) % (2 * math.pi) - math.pi) / math.pi
        corpse_dist_signal  = (1.0 - min_corpd2.sqrt() / SENSOR_R).clamp(0.0, 1.0) * active.float()
        corpse_angle_signal = corp_rel_angle * active.float()

    # ── Энергия и боль ────────────────────────────────────────
    enrg_np = np.empty(N, dtype=np.float32)
    pain_np = np.empty(N, dtype=np.float32)
    for i, c in enumerate(alive):
        enrg_np[i] = max(0.0, min(1.0, c.energy / c.max_energy))
        pain_np[i] = 1.0 if c.just_took_damage else 0.0
    own_energy = torch.from_numpy(enrg_np)
    pain       = torch.from_numpy(pain_np)

    age_l   = [min(1.0, c.age / 1000.0) for c in alive]
    gdist_l = genome_dist_sig.tolist()
    inter_l = [c.last_interaction_result for c in alive]

    fd_l   = food_detected.tolist();      fdist_l = food_dist_signal.tolist()
    fang_l = food_rel_angle.tolist();     cdist_l = cre_dist_signal.tolist()
    cpdist = corpse_dist_signal.tolist(); cpang   = corpse_angle_signal.tolist()
    enrg_l = own_energy.tolist();         pain_l  = pain.tolist()

    return [
        {
            "food_detected":           fd_l[i],
            "food_distance":           fdist_l[i],
            "food_angle":              fang_l[i],
            "nearest_distance":        cdist_l[i],
            "own_energy":              enrg_l[i],
            "corpse_distance":         cpdist[i],
            "corpse_angle":            cpang[i],
            "separation":              boids_list[i].get("separation", 0.0),
            "alignment":               boids_list[i].get("alignment",  0.0),
            "cohesion":                boids_list[i].get("cohesion",   0.0),
            "flock_size":              boids_list[i].get("flock_size", 0.0),
            "pain":                    pain_l[i],
            "age_normalized":          age_l[i],
            "genome_dist_nearest":     gdist_l[i],
            "last_interaction_result": inter_l[i],
        }
        for i in range(N)
    ]


# ══════════════════════════════════════════════════════════════
#  World
# ══════════════════════════════════════════════════════════════
def _make_predator_brain() -> Brain:
    b = Brain(n_hidden=0)
    defaults = [
        ("food_distance",    "accelerate",  0.5),
        ("food_angle",       "turn_left",   0.4),
        ("food_angle",       "turn_right", -0.4),
        ("nearest_distance", "accelerate",  1.0),
        ("nearest_distance", "turn_left",   0.5),
        ("nearest_distance", "turn_right", -0.5),
        ("nearest_distance", "attack",      1.2),
        ("corpse_distance",  "accelerate",  0.8),
        ("corpse_angle",     "turn_left",   0.7),
        ("corpse_angle",     "turn_right", -0.7),
        ("pain",             "accelerate",  1.0),
    ]
    with torch.no_grad():
        for src, dst, w in defaults:
            if src in INPUT_IDX and dst in OUTPUT_IDX:
                b.W_out[INPUT_IDX[src], OUTPUT_IDX[dst]] = w
    return b


class World:
    def __init__(self, config: dict = None):
        cfg = {**DEFAULT_CONFIG, **(config or {})}
        self._cfg = cfg

        self._population_limit   = int(cfg["population_limit"])
        self._initial_population = int(cfg["initial_population"])
        self._initial_predators  = int(cfg["initial_predators"])
        self._reproduce_radius   = float(cfg["reproduce_radius"])
        self._attack_radius      = float(cfg["attack_radius"])
        self._attack_cooldown    = int(cfg["attack_cooldown"])
        self._scavenge_radius    = float(cfg["scavenge_radius"])
        self._min_reproduce_age  = int(cfg["min_reproduce_age"])

        self._mutation_chance       = float(cfg["mutation_chance"])
        self._mutation_sigma        = float(cfg["mutation_sigma"])
        self._brain_noise_scale     = float(cfg["brain_noise_scale"])
        self._brain_add_neuron_prob = float(cfg["brain_add_neuron_prob"])

        self.tick_count = 0
        self.ecology    = EcologySystem()
        self.events: list[dict] = []
        self._first_hidden_neuron = False
        self._max_generation      = 0
        # Кэш геномных расстояний для инспектора (uid → float)
        self._genome_dist_cache: dict[int, float] = {}

        if hasattr(self.ecology, "FOOD_MAX"):
            self.ecology.FOOD_MAX  = int(cfg["food_max"])
        if hasattr(self.ecology, "DAY_LENGTH"):
            self.ecology.DAY_LENGTH = int(cfg["day_length"])

        self._grid_cre  = SpatialGrid(WORLD_SIZE, cell_size=100.0)
        self._grid_corp = SpatialGrid(WORLD_SIZE, cell_size=100.0)
        self._boids_cache: list[dict] = []

        self.creatures: list[Creature] = [
            Creature(Genome.random()) for _ in range(self._initial_population)
        ]
        for _ in range(self._initial_predators):
            g = Genome(
                speed=random.uniform(0.5, 0.8),
                size=random.uniform(0.4, 0.7),
                metabolism=random.uniform(0.3, 0.6),
                fertility=random.uniform(0.6, 0.8),
                aggression=random.uniform(0.6, 0.9),
                plasticity=random.uniform(0.3, 0.7),
                diet=random.uniform(0.6, 1.0),
                color_hue=random.uniform(0.95, 1.0),
            )
            self.creatures.append(Creature(g, brain=_make_predator_brain()))

        self.corpses: list[Corpse] = []
        self._attack_cooldowns: dict[int, int] = {}
        self._attacking_this_tick: set = set()

    # ── Главный тик ──────────────────────────────────────────
    def tick(self):
        t0 = time.perf_counter()
        self.tick_count += 1
        self._attacking_this_tick.clear()

        for c in self.creatures:
            c.just_ate            = False
            c.just_took_damage    = False
            c.last_interaction_result *= 0.85   # плавное затухание каждый тик

        self.ecology.tick(self.creatures)
        self._tick_cooldowns()

        alive = [c for c in self.creatures if c.alive]

        if self.tick_count % 50 == 0:
            avg_e = sum(c.energy for c in alive) / max(len(alive), 1)
            repr_ready = sum(
                1 for c in alive
                if c.energy >= c.max_energy * c.genome.fertility * 0.5
            )
            print(f"[World] tick={self.tick_count} pop={len(alive)} "
                  f"avg_energy={avg_e:.1f} food={len(self.ecology.food)} "
                  f"corpses={len(self.corpses)} repr_ready={repr_ready} "
                  f"device={_brain_module.DEVICE}")

        self._grid_cre.rebuild(alive)
        self._grid_corp.rebuild(self.corpses)

        if len(self._boids_cache) != len(alive) or self.tick_count % 3 == 0:
            self._boids_cache = batch_boids(alive)

        inputs_list  = _batch_sense(alive, self.ecology.food, self.corpses,
                                    self._boids_cache)
        self._update_genome_dist_cache(alive, inputs_list)
        outputs_list = batch_forward(alive, inputs_list)

        for c, outputs in zip(alive, outputs_list):
            c.move(outputs)
            c.age += 1
            c.metabolize()

        self._batch_attack(alive, outputs_list)
        self._scavenge_grid()

        for corpse in self.corpses:
            corpse.tick()

        for c in self.creatures:
            if not c.alive:
                self.corpses.append(Corpse(c.x, c.y, c.genome.size))

        self._reproduce_grid()
        batch_hebbian(alive, self.tick_count)
        self._remove_dead()
        self.corpses = [corp for corp in self.corpses if not corp.decayed]
        self._check_milestones()

        tick_ms    = (time.perf_counter() - t0) * 1000
        old_device = SCHEDULER.device
        if SCHEDULER.record(tick_ms):
            new_device = SCHEDULER.device
            migrate_brains(self.creatures, new_device)
            _brain_module.DEVICE = new_device
            self.events.append({
                "type": "device",
                "text": f"Вычисления: {old_device.type.upper()} → {new_device.type.upper()} "
                        f"(тик {tick_ms:.1f}мс, тик {self.tick_count})",
            })

    # ── Атаки через грид ─────────────────────────────────────
    def _batch_attack(self, alive: list, outputs_list: list[dict]):
        attack_r2 = self._attack_radius ** 2
        for attacker, outputs in zip(alive, outputs_list):
            if outputs.get("attack", 0) <= 0.3:
                continue
            if self._attack_cooldowns.get(attacker.uid, 0) > 0:
                continue
            neighbors = self._grid_cre.query(attacker.x, attacker.y, self._attack_radius)
            for target in neighbors:
                if target is attacker or not target.alive:
                    continue
                if self._genetic_distance(attacker, target) < 0.05:
                    continue
                dx = (attacker.x - target.x + _HALF) % WORLD_SIZE - _HALF
                dy = (attacker.y - target.y + _HALF) % WORLD_SIZE - _HALF
                if dx*dx + dy*dy < attack_r2:
                    damage = attacker.genome.size * attacker.genome.aggression * 40
                    target.energy           -= damage
                    target.just_took_damage  = True
                    target.last_interaction_result = -1.0
                    attacker.energy         -= 5
                    if target.genome.aggression > 0.5:
                        attacker.energy                  -= target.genome.size * 5
                        attacker.just_took_damage         = True
                        attacker.last_interaction_result  = -0.5
                    if target.energy <= 0:
                        target.alive     = False
                        attacker.energy += 40 * target.genome.size
                        attacker.last_interaction_result = 1.0
                    self._attack_cooldowns[attacker.uid] = self._attack_cooldown
                    self._attacking_this_tick.add(attacker.uid)
                    break

    # ── Падальщики через грид ─────────────────────────────────
    def _scavenge_grid(self):
        eaten: set[int] = set()
        for c in self.creatures:
            if not c.alive or c.genome.diet < 0.2:
                continue
            neighbors = self._grid_corp.query(c.x, c.y, self._scavenge_radius)
            for corpse in neighbors:
                idx = id(corpse)
                if idx in eaten:
                    continue
                dx = (c.x - corpse.x + _HALF) % WORLD_SIZE - _HALF
                dy = (c.y - corpse.y + _HALF) % WORLD_SIZE - _HALF
                if dx*dx + dy*dy < self._scavenge_radius ** 2:
                    efficiency = (c.genome.diet - 0.2) / 0.8
                    c.energy   = min(c.max_energy,
                                     c.energy + corpse.energy * efficiency)
                    eaten.add(idx)
                    break
        if eaten:
            self.corpses = [corp for corp in self.corpses if id(corp) not in eaten]

    # ── Кэш геномных расстояний (для инспектора) ─────────────
    def _update_genome_dist_cache(self, alive: list, inputs_list: list[dict]):
        self._genome_dist_cache = {
            c.uid: inputs["genome_dist_nearest"]
            for c, inputs in zip(alive, inputs_list)
        }

    # ── Размножение через грид ────────────────────────────────
    def _reproduce_grid(self):
        if len(self.creatures) >= self._population_limit:
            return
        new_creatures: list[Creature] = []
        already_reproduced: set[int]  = set()

        for c in self.creatures:
            if not c.alive or c.uid in already_reproduced:
                continue
            if self.tick_count - c._birth_tick < self._min_reproduce_age:
                continue
            if c.energy < c.max_energy * c.genome.fertility * 0.5:
                continue

            reproduce_cost = c.max_energy * 0.4
            neighbors = self._grid_cre.query(c.x, c.y, self._reproduce_radius)

            for partner in neighbors:
                if partner is c or not partner.alive:
                    continue
                if partner.uid in already_reproduced:
                    continue
                if self.tick_count - partner._birth_tick < self._min_reproduce_age:
                    continue
                dx = (c.x - partner.x + _HALF) % WORLD_SIZE - _HALF
                dy = (c.y - partner.y + _HALF) % WORLD_SIZE - _HALF
                if (dx*dx + dy*dy) ** 0.5 >= self._reproduce_radius:
                    continue
                if partner.energy <= partner.max_energy * 0.15:
                    continue
                dist      = self._genetic_distance(c, partner)
                threshold = 0.5 if len(self.creatures) < 150 else 0.35
                if dist > threshold:
                    continue

                already_reproduced.add(c.uid)
                already_reproduced.add(partner.uid)

                child = Creature(
                    genome     = self._crossover_genome(c, partner),
                    x          = c.x,
                    y          = c.y,
                    brain      = self._crossover_brain(c, partner),
                    generation = max(c.generation, partner.generation) + 1,
                    species_id = c.species_id,
                )
                child.energy      = child.max_energy * 0.25
                child._birth_tick = self.tick_count
                child.invalidate_brain_cost()

                c.energy       -= reproduce_cost
                partner.energy -= partner.max_energy * 0.4 * 0.5
                new_creatures.append(child)
                break

        self.creatures.extend(new_creatures)

    # ── Утилиты ──────────────────────────────────────────────
    def _tick_cooldowns(self):
        for key in list(self._attack_cooldowns):
            self._attack_cooldowns[key] -= 1
            if self._attack_cooldowns[key] <= 0:
                del self._attack_cooldowns[key]

    def _genetic_distance(self, a, b) -> float:
        return (
            sum(abs(getattr(a.genome, g) - getattr(b.genome, g))
                for g in _GENOME_GENES)
            / len(_GENOME_GENES)
        )

    def _crossover_genome(self, a, b) -> Genome:
        child = Genome(**{
            gene: random.choice([getattr(a.genome, gene), getattr(b.genome, gene)])
            for gene in _GENOME_GENES
        })
        return mutate_genome(child,
                             chance=self._mutation_chance,
                             sigma=self._mutation_sigma)

    def _crossover_brain(self, a, b) -> Brain:
        def complexity(br: Brain):
            return (br.n_hidden, float(br.W_out.norm()))

        dom, rec = (a.brain, b.brain) if complexity(a.brain) >= complexity(b.brain) \
                                      else (b.brain, a.brain)

        new_W_out = dom.W_out.clone()
        new_W_in  = dom.W_in.clone()  if dom.n_hidden > 0 else None
        new_W_hid = dom.W_hid.clone() if dom.n_hidden > 0 else None

        if dom.n_hidden == rec.n_hidden:
            new_W_out = (dom.W_out + rec.W_out) * 0.5
            if dom.n_hidden > 0:
                new_W_in  = (dom.W_in  + rec.W_in)  * 0.5
                new_W_hid = (dom.W_hid + rec.W_hid) * 0.5

        child_brain = Brain(
            n_hidden=dom.n_hidden,
            W_out=new_W_out,
            W_in=new_W_in,
            W_hid=new_W_hid,
        )
        return child_brain.mutate(
            (a.genome.plasticity + b.genome.plasticity) * 0.5,
            noise_scale=self._brain_noise_scale,
            add_neuron_base_prob=self._brain_add_neuron_prob,
        )

    def _remove_dead(self):
        self.creatures = [c for c in self.creatures if c.alive]

    def _check_milestones(self):
        for c in self.creatures:
            if not self._first_hidden_neuron and c.brain.n_hidden > 0:
                self._first_hidden_neuron = True
                self.events.append({
                    "type": "milestone",
                    "text": f"Первый скрытый нейрон! Поколение {c.generation}, тик {self.tick_count}",
                })
            if c.generation > self._max_generation:
                self._max_generation = c.generation
                if c.generation % 10 == 0:
                    self.events.append({
                        "type": "milestone",
                        "text": f"Поколение {c.generation} достигнуто! Тик {self.tick_count}",
                    })

    @property
    def stats(self):
        cs = self.creatures
        if not cs:
            return {k: 0 for k in ("tick", "population", "food", "corpses",
                                    "avg_energy", "avg_brain", "avg_generation",
                                    "avg_aggression", "avg_diet")}
        energies = [c.energy for c in cs]
        return {
            "tick":           self.tick_count,
            "population":     len(cs),
            "food":           len(self.ecology.food),
            "corpses":        len(self.corpses),
            "avg_energy":     round(sum(energies) / len(energies), 1),
            "avg_brain":      round(sum(c.brain.n_hidden for c in cs) / len(cs), 1),
            "avg_generation": self._max_generation,
            "avg_aggression": round(sum(c.genome.aggression for c in cs) / len(cs), 2),
            "avg_diet":       round(sum(c.genome.diet for c in cs) / len(cs), 2),
        }
