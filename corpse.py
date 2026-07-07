# corpse.py
class Corpse:
    DECAY_TICKS = 300
    EAT_RADIUS  = 20.0
    BASE_ENERGY = 40.0  # переименовали ENERGY → BASE_ENERGY

    def __init__(self, x, y, size):
        self.x = x
        self.y = y
        self.size = size
        self.age = 0
        self.decayed = False
        # Крупное существо (size=1.0) даёт 100 энергии, мелкое (size=0.1) — ~46
        self.energy = self.BASE_ENERGY + size * 60.0

    def tick(self):
        self.age += 1
        if self.age > self.DECAY_TICKS:
            self.decayed = True