"""Physical model of one SmartAir classroom.

CO2 follows a single-zone mass balance:

    dC/dt = n * g * 1e6 / V  -  lambda * (C - C_out)

n = students in the room, g = CO2 exhaled per student (m3/s),
V = room volume (m3), lambda = air changes per second.
The equation is solved exactly over each time step, so it stays
stable even when the simulation clock runs fast.

Temperature and humidity drift slowly towards a target that
depends on how many people are in the room and whether the fan
is bringing in outdoor air.
"""

import math
import random
from dataclasses import dataclass, field

CO2_OUTDOOR_PPM = 420.0
CO2_PER_STUDENT_M3S = 4.5e-6  # about 0.0045 L/s for a seated child

# (start, end, students). Gaps between lessons are empty rooms.
DEFAULT_TIMETABLE = [
    ("07:30", "08:15", 25),
    ("08:20", "09:05", 25),
    ("09:10", "09:55", 23),
    # 09:55 to 10:20 break
    ("10:20", "11:05", 26),
    # 11:05 to 12:30 free period and lunch
    ("12:30", "13:15", 25),
    ("13:20", "14:05", 24),
]


def hhmm_to_s(text):
    h, m = text.split(":")
    return int(h) * 3600 + int(m) * 60


@dataclass
class Room:
    room_id: str
    volume_m3: float = 180.0        # 60 m2 floor, 3 m ceiling
    ach_closed: float = 1.0         # air changes per hour, fan off (leakage)
    ach_fan_extra: float = 8.0      # extra air changes per hour with the fan on
    timetable: list = field(default_factory=lambda: list(DEFAULT_TIMETABLE))
    co2: float = 450.0
    temp: float = 23.0
    rh: float = 45.0
    fan: int = 0
    seed: int = None

    def __post_init__(self):
        self._periods = [(hhmm_to_s(a), hhmm_to_s(b), n) for a, b, n in self.timetable]
        self._rng = random.Random(self.seed)
        self.students = 0

    def students_at(self, sim_s):
        t = sim_s % 86400
        for start, end, n in self._periods:
            if start <= t < end:
                return n
        return 0

    def step(self, sim_s, dt):
        """Advance the room by dt simulated seconds, using the occupancy at sim_s."""
        n = self.students_at(sim_s)
        self.students = n

        ach = self.ach_closed + (self.ach_fan_extra if self.fan else 0.0)
        lam = ach / 3600.0
        gen = n * CO2_PER_STUDENT_M3S * 1e6 / self.volume_m3      # ppm per second
        c_steady = CO2_OUTDOOR_PPM + gen / lam
        self.co2 = c_steady + (self.co2 - c_steady) * math.exp(-lam * dt)

        decay = math.exp(-dt / 1200.0)                           # 20 min time constant
        t_target = 23.0 + 0.09 * n + (0.6 if self.fan else 0.0)
        rh_target = 45.0 + 0.25 * n + (4.0 if self.fan else 0.0)
        self.temp = t_target + (self.temp - t_target) * decay
        self.rh = rh_target + (self.rh - rh_target) * decay

    def reading(self):
        """What the sensors report, with a little measurement noise."""
        g = self._rng.gauss
        return {
            "co2": max(400, int(round(self.co2 + g(0, 8)))),
            "temp": round(self.temp + g(0, 0.1), 1),
            "rh": round(min(100.0, max(0.0, self.rh + g(0, 0.5))), 1),
            "occupied": 1 if self.students > 0 else 0,
            "fan": self.fan,
        }
