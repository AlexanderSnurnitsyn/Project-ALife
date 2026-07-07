import time
import torch
import random as _random


# ── Устройство ───────────────────────────────────────────────
def _select_gpu() -> torch.device:
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


# ── Адаптивный планировщик устройства ────────────────────────
class DeviceScheduler:
    CPU = torch.device("cpu")
    GPU = _select_gpu()
    UPGRADE_MS   = 30.0
    DOWNGRADE_MS = 10.0
    WINDOW       = 20

    def __init__(self):
        self._times: list[float] = []
        self._current            = self.CPU
        self._gpu_available      = (self.GPU.type != "cpu")

    def record(self, tick_ms: float) -> bool:
        self._times.append(tick_ms)
        if len(self._times) > self.WINDOW:
            self._times.pop(0)
        if len(self._times) < self.WINDOW:
            return False
        avg = sum(self._times) / len(self._times)
        if self._current.type == "cpu" and avg > self.UPGRADE_MS and self._gpu_available:
            self._current = self.GPU
            print(f"[DeviceScheduler] CPU→GPU | avg tick {avg:.1f}ms")
            return True
        if self._current.type != "cpu" and avg < self.DOWNGRADE_MS:
            self._current = self.CPU
            print(f"[DeviceScheduler] GPU→CPU | avg tick {avg:.1f}ms")
            return True
        return False

    @property
    def device(self) -> torch.device:
        return self._current


SCHEDULER = DeviceScheduler()
DEVICE    = SCHEDULER.CPU


# ── Размерн��е бакеты ─────────────────────────────────────────
HIDDEN_BUCKETS = [0, 4, 8, 16, 32, 64, 128, 256]


def bucket_for(n: int) -> int:
    for b in HIDDEN_BUCKETS:
        if n <= b:
            return b
    return n


# ── Словари имён ─────────────────────────────────────────────
INPUT_NODES = [
    "food_detected", "food_distance", "food_angle",
    "corpse_distance", "corpse_angle",
    "nearest_distance",
    "separation", "alignment", "cohesion", "flock_size",
    "own_energy", "pain",
    "age_normalized",
    "genome_dist_nearest",
    "last_interaction_result",
]
OUTPUT_NODES = [
    "accelerate", "decelerate", "turn_left", "turn_right", "attack",
]
INPUT_IDX  = {n: i for i, n in enumerate(INPUT_NODES)}
OUTPUT_IDX = {n: i for i, n in enumerate(OUTPUT_NODES)}
N_IN  = len(INPUT_NODES)
N_OUT = len(OUTPUT_NODES)

# Полный размер входа с учётом рекуррентного вектора прошлых выходов
N_IN_REC = N_IN + N_OUT  # 15 + 5 = 20


class Connection:
    __slots__ = ("src", "dst", "weight")
    def __init__(self, src: str, dst: str, weight: float):
        self.src    = src
        self.dst    = dst
        self.weight = weight


class Brain:
    def __init__(self, n_hidden: int = 0,
                 W_in:  torch.Tensor = None,
                 W_hid: torch.Tensor = None,
                 W_out: torch.Tensor = None):
        self.n_hidden     = bucket_for(n_hidden)
        self.hidden_names = [f"h_{i}" for i in range(self.n_hidden)]
        dev = DEVICE

        if self.n_hidden > 0:
            self.W_in  = W_in.to(dev)  if W_in  is not None else torch.zeros(N_IN_REC, self.n_hidden, device=dev)
            self.W_hid = W_hid.to(dev) if W_hid is not None else torch.zeros(self.n_hidden, self.n_hidden, device=dev)
            self.W_out = W_out.to(dev) if W_out is not None else torch.zeros(N_IN_REC + self.n_hidden, N_OUT, device=dev)
            self._h    = torch.zeros(self.n_hidden, device=dev)
        else:
            self.W_in  = None
            self.W_hid = None
            self.W_out = W_out.to(dev) if W_out is not None else torch.zeros(N_IN_REC, N_OUT, device=dev)
            self._h    = None

        # Рекуррентный вектор: прошлые выходы, подаются на вход следующего тика
        self._prev_out = torch.zeros(N_OUT, device=dev)

        self.activations: dict[str, float] = {n: 0.0 for n in self._all_nodes()}
        if W_out is None:
            self._build_default()

    def _build_default(self):
        defaults = [
            ("food_distance",    "accelerate",  1.0),
            ("food_angle",       "turn_left",   0.8),
            ("food_angle",       "turn_right", -0.8),
            ("nearest_distance", "turn_left",   0.5),
            ("nearest_distance", "turn_right", -0.5),
            ("nearest_distance", "accelerate",  0.6),
            ("nearest_distance", "attack",      0.4),
            ("corpse_distance",  "accelerate",  0.6),
            ("corpse_angle",     "turn_left",   0.6),
            ("corpse_angle",     "turn_right", -0.6),
            ("separation",       "turn_left",   0.5),
            ("separation",       "turn_right", -0.5),
            ("alignment",        "turn_left",   0.3),
            ("alignment",        "turn_right", -0.3),
            ("cohesion",         "turn_left",   0.2),
            ("cohesion",         "turn_right", -0.2),
            ("pain",             "turn_left",   0.8),
            ("pain",             "turn_right",  0.8),
            ("pain",             "accelerate",  1.0),
        ]
        with torch.no_grad():
            for src, dst, w in defaults:
                if src in INPUT_IDX and dst in OUTPUT_IDX:
                    self.W_out[INPUT_IDX[src], OUTPUT_IDX[dst]] = w

    def _all_nodes(self) -> set:
        return set(INPUT_NODES) | set(self.hidden_names) | set(OUTPUT_NODES)

    @property
    def connections(self) -> list[Connection]:
        conns = []
        threshold = 1e-4
        if self.n_hidden > 0:
            Wi = self.W_in.cpu().numpy()
            # W_in имеет форму (N_IN_REC, n_hidden) — показываем только сенсорную часть
            for i, src in enumerate(INPUT_NODES):
                for j, dst in enumerate(self.hidden_names):
                    if abs(Wi[i, j]) > threshold:
                        conns.append(Connection(src, dst, float(Wi[i, j])))
            # Рекуррентная часть W_in (prev_out → hidden)
            for i, src in enumerate(OUTPUT_NODES):
                for j, dst in enumerate(self.hidden_names):
                    if abs(Wi[N_IN + i, j]) > threshold:
                        conns.append(Connection(f"prev_{src}", dst, float(Wi[N_IN + i, j])))
            Wh = self.W_hid.cpu().numpy()
            for i, src in enumerate(self.hidden_names):
                for j, dst in enumerate(self.hidden_names):
                    if abs(Wh[i, j]) > threshold:
                        conns.append(Connection(src, dst, float(Wh[i, j])))
            all_src = INPUT_NODES + self.hidden_names
        else:
            all_src = INPUT_NODES
        Wo = self.W_out.cpu().numpy()
        for i, src in enumerate(all_src):
            for j, dst in enumerate(OUTPUT_NODES):
                if abs(Wo[i, j]) > threshold:
                    conns.append(Connection(src, dst, float(Wo[i, j])))
        return conns

    def forward(self, inputs: dict) -> dict:
        dev = DEVICE
        # Сенсорные инпуты + прошлые выходы (рекуррентность)
        x_sens = torch.tensor(
            [inputs.get(n, 0.0) for n in INPUT_NODES],
            dtype=torch.float32, device=dev,
        )
        x = torch.cat([x_sens, self._prev_out])  # shape: (N_IN_REC,)

        with torch.no_grad():
            if self.n_hidden > 0:
                h = torch.tanh(x @ self.W_in + self._h @ self.W_hid)
                self._h = h
                combined = torch.cat([x, h])
                out = torch.tanh(combined @ self.W_out)
            else:
                out = torch.tanh(x @ self.W_out)

        # Сохраняем выходы для следующего тика
        self._prev_out = out.detach()

        for n, v in zip(INPUT_NODES, x_sens.cpu().tolist()):
            self.activations[n] = v
        if self.n_hidden > 0:
            for n, v in zip(self.hidden_names, h.cpu().tolist()):
                self.activations[n] = v
        for n, v in zip(OUTPUT_NODES, out.cpu().tolist()):
            self.activations[n] = v
        result = dict(zip(OUTPUT_NODES, out.cpu().tolist()))
        result["accelerate"] = max(result["accelerate"], 0.15)
        if abs(result.get("turn_left", 0) - result.get("turn_right", 0)) < 0.05:
            result["turn_left"]  = result.get("turn_left",  0) + _random.uniform(0, 0.1)
            result["turn_right"] = result.get("turn_right", 0) + _random.uniform(0, 0.1)
        return result

    def mutate(self, plasticity: float,
               noise_scale: float = None,
               add_neuron_base_prob: float = None) -> "Brain":
        """
        Мутирует мозг.

        plasticity           — коэффициент пластичности (0..1), управляет
                               силой шума по умолчанию.
        noise_scale          — явный масштаб шума весов; если не передан,
                               вычисляется из plasticity (старое поведение).
        add_neuron_base_prob — базовая вероятность добавить нейрон; если не
                               передан, используется дефолт из mutate_brain.
        """
        from mutations import mutate_brain

        if noise_scale is None:
            noise_scale = 0.05 + plasticity * 0.15

        def _mut(t: torch.Tensor) -> torch.Tensor:
            mask  = (torch.rand_like(t) < 0.15).float()
            delta = torch.randn_like(t) * noise_scale * mask
            new   = (torch.rand_like(t) < 0.02).float()
            delta += torch.randn_like(t) * 0.3 * new
            return torch.clamp(t + delta, -2.0, 2.0)

        pre = Brain(
            n_hidden=self.n_hidden,
            W_out=_mut(self.W_out.clone()),
            W_in=_mut(self.W_in.clone())   if self.n_hidden > 0 else None,
            W_hid=_mut(self.W_hid.clone()) if self.n_hidden > 0 else None,
        )

        kwargs = {"noise_scale": noise_scale}
        if add_neuron_base_prob is not None:
            kwargs["add_neuron_base_prob"] = add_neuron_base_prob

        return mutate_brain(pre, **kwargs)

    def state_dict(self) -> dict:
        d = {"n_hidden": self.n_hidden, "W_out": self.W_out.cpu().tolist()}
        if self.n_hidden > 0:
            d["W_in"]  = self.W_in.cpu().tolist()
            d["W_hid"] = self.W_hid.cpu().tolist()
        return d

    @staticmethod
    def from_state_dict(d: dict) -> "Brain":
        n = d["n_hidden"]
        return Brain(
            n_hidden=n,
            W_out=torch.tensor(d["W_out"]),
            W_in=torch.tensor(d["W_in"])   if n > 0 else None,
            W_hid=torch.tensor(d["W_hid"]) if n > 0 else None,
        )


# ══════════════════════════════════════════════════════════════
#  Миграция весов при смене устройства
# ══════════════════════════════════════════════════════════════
def migrate_brains(creatures: list, new_device: torch.device):
    for c in creatures:
        b = c.brain
        b.W_out    = b.W_out.to(new_device)
        b._prev_out = b._prev_out.to(new_device)
        if b.n_hidden > 0:
            b.W_in  = b.W_in.to(new_device)
            b.W_hid = b.W_hid.to(new_device)
            b._h    = b._h.to(new_device)


# ══════════════════════════════════════════════════════════════
#  Батчевый forward
# ══════════════════════════════════════════════════════════════
def batch_forward(creatures: list, inputs_list: list[dict]) -> list[dict]:
    n = len(creatures)
    results = [None] * n
    dev = DEVICE

    buckets: dict[int, list[int]] = {}
    for i, c in enumerate(creatures):
        buckets.setdefault(c.brain.n_hidden, []).append(i)

    for bucket_size, indices in buckets.items():
        # Сенсорные инпуты
        X_sens = torch.stack([
            torch.tensor(
                [inputs_list[i].get(n_name, 0.0) for n_name in INPUT_NODES],
                dtype=torch.float32,
            )
            for i in indices
        ]).to(dev)

        # Рекуррентный вектор: прошлые выходы каждого существа
        P = torch.stack([creatures[i].brain._prev_out for i in indices]).to(dev)

        # Полный вход = сенсоры + прошлые выходы
        X = torch.cat([X_sens, P], dim=1)  # shape: (batch, N_IN_REC)

        if bucket_size == 0:
            W = torch.stack([creatures[i].brain.W_out for i in indices])
            out = torch.tanh(torch.bmm(X.unsqueeze(1), W).squeeze(1))
        else:
            W_in  = torch.stack([creatures[i].brain.W_in  for i in indices])
            W_hid = torch.stack([creatures[i].brain.W_hid for i in indices])
            W_out = torch.stack([creatures[i].brain.W_out for i in indices])
            H     = torch.stack([creatures[i].brain._h    for i in indices])
            h_new = torch.tanh(
                torch.bmm(X.unsqueeze(1), W_in ).squeeze(1) +
                torch.bmm(H.unsqueeze(1), W_hid).squeeze(1)
            )
            combined = torch.cat([X, h_new], dim=1)
            out = torch.tanh(torch.bmm(combined.unsqueeze(1), W_out).squeeze(1))
            for local_j, global_i in enumerate(indices):
                creatures[global_i].brain._h = h_new[local_j].detach()

        # Сохраняем прошлые выходы для следующего тика
        for local_j, global_i in enumerate(indices):
            creatures[global_i].brain._prev_out = out[local_j].detach()

        out_cpu   = out.cpu()
        X_sens_cpu = X_sens.cpu()
        for local_j, global_i in enumerate(indices):
            brain = creatures[global_i].brain
            x_row = X_sens_cpu[local_j].tolist()
            o_row = out_cpu[local_j].tolist()
            for name, val in zip(INPUT_NODES, x_row):
                brain.activations[name] = val
            if bucket_size > 0:
                h_row = h_new[local_j].cpu().tolist()
                for name, val in zip(brain.hidden_names, h_row):
                    brain.activations[name] = val
            for name, val in zip(OUTPUT_NODES, o_row):
                brain.activations[name] = val
            res = dict(zip(OUTPUT_NODES, o_row))
            res["accelerate"] = max(res["accelerate"], 0.15)
            if abs(res.get("turn_left", 0) - res.get("turn_right", 0)) < 0.05:
                res["turn_left"]  = res.get("turn_left",  0) + _random.uniform(0, 0.1)
                res["turn_right"] = res.get("turn_right", 0) + _random.uniform(0, 0.1)
            results[global_i] = res

    return results


# ══════════════════════════════════════════════════════════════
#  Батчевый Hebbian
# ══════════════════════════════════════════════════════════════
def batch_hebbian(creatures: list, tick_count: int):
    cohort_slot = tick_count % 5
    cohort = [
        c for c in creatures
        if c.uid % 5 == cohort_slot
        and c.genome.plasticity > 0.3
        and (c.just_ate or c.just_took_damage)
    ]
    if not cohort:
        return

    dev = DEVICE
    buckets: dict[int, list[int]] = {}
    for i, c in enumerate(cohort):
        buckets.setdefault(c.brain.n_hidden, []).append(i)

    for bucket_size, local_indices in buckets.items():
        batch = [cohort[i] for i in local_indices]
        signs = torch.tensor(
            [1.0 if c.just_ate else -1.0 for c in batch],
            dtype=torch.float32, device=dev,
        ).unsqueeze(1)
        rates = torch.tensor(
            [c.genome.plasticity * 0.05 for c in batch],
            dtype=torch.float32, device=dev,
        ).unsqueeze(1)

        # Сенсорные инпуты + прошлые выходы — точно как в batch_forward
        X_sens = torch.stack([
            torch.tensor([c.brain.activations.get(n, 0.0) for n in INPUT_NODES],
                         dtype=torch.float32)
            for c in batch
        ]).to(dev)
        P = torch.stack([c.brain._prev_out for c in batch]).to(dev)
        X = torch.cat([X_sens, P], dim=1)  # (batch, N_IN_REC=20)

        O = torch.stack([
            torch.tensor([c.brain.activations.get(n, 0.0) for n in OUTPUT_NODES],
                         dtype=torch.float32)
            for c in batch
        ]).to(dev)

        if bucket_size == 0:
            scale = rates * signs
            dW = torch.einsum("bi,bj->bij", X * scale, O)
            for local_j, c in enumerate(batch):
                c.brain.W_out.add_(dW[local_j])
                torch.clamp_(c.brain.W_out, -2.0, 2.0)
        else:
            H = torch.stack([
                torch.tensor([c.brain.activations.get(n, 0.0) for n in c.brain.hidden_names],
                             dtype=torch.float32)
                for c in batch
            ]).to(dev)
            combined = torch.cat([X, H], dim=1)  # (batch, N_IN_REC + n_hidden)
            scale    = rates * signs
            dW_out   = torch.einsum("bi,bj->bij", combined * scale, O)
            dW_in = torch.einsum("bi,bj->bij", X * scale, H)  # W_in: (N_IN_REC, n_hidden)
            for local_j, c in enumerate(batch):
                c.brain.W_out.add_(dW_out[local_j])
                c.brain.W_in.add_(dW_in[local_j])
                torch.clamp_(c.brain.W_out, -2.0, 2.0)
                torch.clamp_(c.brain.W_in,  -2.0, 2.0)
