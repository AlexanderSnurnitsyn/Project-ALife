# Project ALife

A **NEAT-style artificial life sandbox**. A population of creatures lives in a 2D world, each driven by its own recurrent neural network. There is no fitness function and no training loop — creatures simply eat, move, reproduce, and die. Over generations their genomes and brains mutate, and whatever survives is whatever the world selected for. You watch evolution happen in real time and can click any creature to inspect the neural network inside its head.

> ⚠️ **Work in progress.** This project is not finished. A few things to be aware of:
> - The interface is currently **Russian only** — an English translation hasn't been done yet.
> - The simulation **balance is largely untested**, so expect populations to boom, collapse, or stagnate depending on your settings.
> - **Memory and communication** between creatures are planned but not yet implemented.

---

## What it does

Each creature carries a **genome** (diet, color, size, and other traits) and a **brain** — a small recurrent neural network that reads the creature's senses and decides what to do each tick. Nothing is hand-scripted:

- **Senses in, actions out.** Every tick, a creature perceives its surroundings (nearby food, corpses, other creatures, flocking signals, time of day, its own energy) and its brain converts that into movement and behavior.
- **Evolution by mutation.** When a creature reproduces, its offspring's genome and brain are mutated. Brains can *grow* — mutation may add new hidden neurons — so network topology evolves over time, NEAT-style, rather than staying fixed.
- **A living ecosystem.** Food grows and depletes on a day/night cycle. Creatures spend energy to live and to think (bigger brains cost more energy). Herbivores and carnivores emerge from the diet gene. Dead creatures leave corpses that decay and can be eaten.
- **Flocking.** Boid-style separation, alignment, and cohesion signals are fed into each brain, so group behavior can emerge.

## Features

- Real-time 2D visualization of the world (creatures, food, corpses, day/night lighting) rendered with **PixiJS**.
- **Neural network inspector** — click a creature to see a live graph of its brain (nodes light up by activation) drawn with **Cytoscape.js**.
- Configurable simulation via a setup menu, with **presets** saved in the browser.
- Playback controls: pause/resume and adjustable simulation speed.
- **GPU acceleration** — sensing, feeding, boids, and brain inference are batched with **PyTorch** and run on GPU/MPS when available, with an adaptive scheduler that falls back to CPU based on measured tick times.
- Efficient **binary world state** streamed to the frontend over WebSocket for smooth rendering of large populations.

## How it works

The project is split into a Python simulation backend and a JavaScript frontend, connected over WebSocket.

**Backend (Python)**

| File | Role |
|------|------|
| `main.py` | Entry point and main simulation loop; steps the world and streams state to clients. |
| `world.py` | The world model: spatial grid for fast neighbor lookups, batched sensing, reproduction and death. |
| `creature.py` | `Creature` and `Genome` — a creature's traits, energy, and lifecycle. |
| `brain.py` | The `Brain` recurrent network, plus the CPU/GPU device scheduler and hidden-neuron bucketing. |
| `mutations.py` | Genome and brain mutation, including growing the network by adding neurons. |
| `ecology.py` | Food spawning and regrowth, day/night cycle, and batched feeding. |
| `boids.py` | Batched boid signals (separation, alignment, cohesion) for the whole population. |
| `corpse.py` | Corpses: decay over time and provide energy when eaten. |
| `ws_bridge.py` | WebSocket + HTTP server that bridges the simulation and the frontend and packs world state into binary. |
| `torch_test.py` | Small utility to check GPU/PyTorch availability. |

**Frontend (JavaScript)**

| File | Role |
|------|------|
| `frontend/index.html` | Page shell: setup overlay, stats panel, start button. |
| `frontend/js/ws.js` | WebSocket client; handles server messages and sends commands (start, pause, speed, inspect). |
| `frontend/js/renderer.js` | PixiJS renderer for the world, with a pannable/zoomable camera and creature selection. |
| `frontend/js/brain.js` | Cytoscape-based neural network visualization for the selected creature. |
| `frontend/js/ui.js` | Setup menu, configuration collection, and preset management. |
| `frontend/style.css` | Interface styling. |

## Tech stack

- **Python** with **PyTorch** for the simulation and vectorized/GPU compute.
- **websockets** + a static HTTP server for the backend bridge.
- **PixiJS 7** for world rendering and **Cytoscape.js** for brain visualization on the frontend.

## Getting started

> The exact dependency list may need adjusting — add a `requirements.txt` to pin versions for your environment.

**1. Install backend dependencies**

```bash
pip install torch websockets
```

Install the PyTorch build that matches your platform and GPU (CUDA / MPS / CPU) — see the [PyTorch install guide](https://pytorch.org/get-started/locally/). You can verify your setup with:

```bash
python torch_test.py
```

**2. Run the simulation**

```bash
python main.py
```

This starts the WebSocket server (default port `8765`) and the HTTP server that serves the frontend (default port `8080`).

**3. Open the interface**

Open the served frontend in your browser (by default `http://localhost:8080`), configure the world in the setup menu, and start the simulation.

## Roadmap

- [ ] **Memory** — give brains persistent internal state so creatures can remember.
- [ ] **Communication** — let creatures signal or exchange information with each other.
- [ ] **English interface** — translate the UI.
- [ ] **Balance tuning** — test and tune default parameters for stable, interesting ecosystems.

## Status

Early and experimental. Expect rough edges, and feel free to dig into the parameters — a lot of the fun is in finding settings where evolution does something surprising.
