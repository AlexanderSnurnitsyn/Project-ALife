# mutations.py
import random
from copy import deepcopy
from brain import Brain, DEVICE, N_IN, N_OUT, N_IN_REC, INPUT_NODES, OUTPUT_NODES, bucket_for
import torch


def gauss_clamp(val, sigma, lo=0.0, hi=1.0):
    return max(lo, min(hi, val + random.gauss(0, sigma)))


def mutate_genome(genome, chance: float = 0.60, sigma: float = 0.05):
    g = deepcopy(genome)
    if random.random() < chance:
        gene = random.choice([
            "speed", "size", "metabolism", "fertility",
            "aggression", "plasticity", "diet", "color_hue"
        ])
        setattr(g, gene, gauss_clamp(getattr(g, gene), sigma))
    return g


def mutate_brain(
    brain: Brain,
    noise_scale: float = 0.1,
    add_neuron_base_prob: float = 0.15,
) -> Brain:
    n_hidden = brain.n_hidden

    def _mut(t: torch.Tensor) -> torch.Tensor:
        mask  = (torch.rand_like(t) < 0.25).float()
        noise = torch.randn_like(t) * noise_scale
        return torch.clamp(t + mask * noise, -2.0, 2.0)

    new_W_out = _mut(brain.W_out.clone())
    new_W_in  = _mut(brain.W_in.clone())  if n_hidden > 0 else None
    new_W_hid = _mut(brain.W_hid.clone()) if n_hidden > 0 else None

    # ── 2. Добавление hidden-нейрона ─────────────────────────
    add_prob = max(0.0, add_neuron_base_prob - n_hidden * 0.005)
    if random.random() < add_prob:
        n_hidden, new_W_out, new_W_in, new_W_hid = _add_hidden(
            n_hidden, new_W_out, new_W_in, new_W_hid
        )

    # ── 3. Удаление мёртвого hidden-нейрона ──────────────────
    if n_hidden > 0 and random.random() < 0.05:
        n_hidden, new_W_out, new_W_in, new_W_hid = _try_remove_hidden(
            n_hidden, new_W_out, new_W_in, new_W_hid
        )

    return Brain(
        n_hidden=n_hidden,
        W_out=new_W_out,
        W_in=new_W_in,
        W_hid=new_W_hid,
    )


# ── Добавление одного hidden-нейрона ─────────────────────────
def _add_hidden(n_hidden, W_out, W_in, W_hid):
    new_n      = n_hidden + 1
    new_bucket = bucket_for(new_n)

    # W_in: (N_IN_REC, n_hidden) — используем N_IN_REC, а не N_IN
    if W_in is not None:
        old_cols  = W_in.shape[1]
        pad_cols  = new_bucket - old_cols
        new_W_in  = torch.cat([
            W_in,
            torch.randn(N_IN_REC, pad_cols, device=DEVICE) * 0.1,
        ], dim=1)
    else:
        new_W_in = torch.randn(N_IN_REC, new_bucket, device=DEVICE) * 0.1

    if W_hid is not None:
        old_size     = W_hid.shape[0]
        W_hid_padded = torch.zeros(new_bucket, new_bucket, device=DEVICE)
        W_hid_padded[:old_size, :old_size] = W_hid
        new_W_hid    = W_hid_padded
    else:
        new_W_hid = torch.zeros(new_bucket, new_bucket, device=DEVICE)

    # W_out: (N_IN_REC + n_hidden, N_OUT) — используем N_IN_REC, а не N_IN
    old_W_out_rows = W_out.shape[0]
    new_rows       = N_IN_REC + new_bucket
    new_W_out      = torch.zeros(new_rows, N_OUT, device=DEVICE)
    new_W_out[:N_IN_REC, :] = W_out[:N_IN_REC, :]
    if n_hidden > 0:
        old_h_rows = old_W_out_rows - N_IN_REC
        new_W_out[N_IN_REC:N_IN_REC + old_h_rows, :] = W_out[N_IN_REC:, :]

    return new_n, new_W_out, new_W_in, new_W_hid


# ── Удаление мёртвого hidden-нейрона ─────────────────────────
def _try_remove_hidden(n_hidden, W_out, W_in, W_hid):
    threshold    = 0.05
    in_strength  = W_in.abs().sum(dim=0)
    out_rows     = W_out[N_IN_REC:N_IN_REC + n_hidden]
    out_strength = out_rows.abs().sum(dim=1)
    total        = in_strength[:n_hidden] + out_strength
    weakest_idx  = int(total.argmin())
    if total[weakest_idx] < threshold:
        W_in[:, weakest_idx]       = 0.0
        W_hid[weakest_idx, :]      = 0.0
        W_hid[:, weakest_idx]      = 0.0
        W_out[N_IN_REC + weakest_idx, :] = 0.0
    return n_hidden, W_out, W_in, W_hid
