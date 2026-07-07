# boids.py
"""
Батчевый расчёт бойд-сигналов для всей популяции.
DEVICE читается динамически из brain-модуля — следует за адаптивным планировщиком.
"""

import math
import numpy as np
import torch
import brain as _brain_module

SENSOR_RADIUS = 100.0
SEP_RADIUS    = 20.0
WORLD_SIZE    = 1200.0
DIET_THRESH   = 0.2
HUE_THRESH    = 0.2


def batch_boids(creatures: list) -> list[dict]:
    N = len(creatures)
    if N == 0:
        return []

    dev  = _brain_module.DEVICE   # динамически — следует за планировщиком
    half = WORLD_SIZE / 2.0

    # ── Сборка тензоров через numpy (быстрее list comprehension) ──
    pos_np    = np.empty((N, 2), dtype=np.float32)
    ang_np    = np.empty(N,      dtype=np.float32)
    diet_np   = np.empty(N,      dtype=np.float32)
    hue_np    = np.empty(N,      dtype=np.float32)
    for i, c in enumerate(creatures):
        pos_np[i, 0] = c.x
        pos_np[i, 1] = c.y
        ang_np[i]    = c.angle
        diet_np[i]   = c.genome.diet
        hue_np[i]    = c.genome.color_hue

    pos    = torch.from_numpy(pos_np).to(dev)
    angles = torch.from_numpy(ang_np).to(dev)
    diet   = torch.from_numpy(diet_np).to(dev)
    hue    = torch.from_numpy(hue_np).to(dev)

    # ── Попарные дельты с тороидальной коррекцией ─────────────────
    dx = pos[:, 0].unsqueeze(0) - pos[:, 0].unsqueeze(1)  # (N, N)
    dy = pos[:, 1].unsqueeze(0) - pos[:, 1].unsqueeze(1)

    dx = (dx + half) % WORLD_SIZE - half
    dy = (dy + half) % WORLD_SIZE - half

    dist = torch.sqrt(dx*dx + dy*dy + 1e-8)

    # ── Маски ─────────────────────────────────────────────────────
    in_radius  = (dist < SENSOR_RADIUS) & (dist > 0)
    diet_close = (diet.unsqueeze(0) - diet.unsqueeze(1)).abs() < DIET_THRESH
    hue_close  = (hue.unsqueeze(0)  - hue.unsqueeze(1)).abs()  < HUE_THRESH
    neighbor_mask = in_radius & diet_close & hue_close

    # ── Flock size ─────────────────────────────────────────────────
    flock_count = neighbor_mask.float().sum(dim=1)
    flock_size  = (flock_count / 10.0).clamp(0.0, 1.0)
    safe_count  = flock_count.clamp(min=1.0)
    mask_f      = neighbor_mask.float()
    has_flock   = (flock_count > 0).float()

    # ── Separation ────────────────────────────────────────────────
    sep_mask = neighbor_mask & (dist < SEP_RADIUS)
    inv_dist = 1.0 / dist.clamp(min=1e-3)
    sep_x    = ((-dx) * inv_dist * sep_mask.float()).sum(dim=1)
    sep_y    = ((-dy) * inv_dist * sep_mask.float()).sum(dim=1)
    separation = _to_relative(torch.atan2(sep_y, sep_x), angles) * has_flock

    # ── Alignment ─────────────────────────────────────────────────
    align_avg = (angles.unsqueeze(0).expand(N, N) * mask_f).sum(dim=1) / safe_count
    alignment = _to_relative(align_avg, angles) * has_flock

    # ── Cohesion ──────────────────────────────────────────────────
    coh_x    = (dx * mask_f).sum(dim=1) / safe_count
    coh_y    = (dy * mask_f).sum(dim=1) / safe_count
    cohesion = _to_relative(torch.atan2(coh_y, coh_x), angles) * has_flock

    # ── На CPU → Python dicts ──────────────────────────────────────
    sep_l  = separation.cpu().tolist()
    ali_l  = alignment.cpu().tolist()
    coh_l  = cohesion.cpu().tolist()
    fls_l  = flock_size.cpu().tolist()

    return [
        {"separation": sep_l[i], "alignment": ali_l[i],
         "cohesion":   coh_l[i], "flock_size": fls_l[i]}
        for i in range(N)
    ]


def _to_relative(abs_angle: torch.Tensor, self_angle: torch.Tensor) -> torch.Tensor:
    rel = (abs_angle - self_angle + math.pi) % (2 * math.pi) - math.pi
    return rel / math.pi