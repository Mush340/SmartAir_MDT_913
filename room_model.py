"""Physical model of one SmartAir classroom.

CO2 follows a single-zone mass balance:

    dC/dt = n * a * g * 1e6 / V  -  lambda * (C - C_out)

n = students in the room, a = activity factor of the lesson (1.0 for seated
work, higher for active lessons), g = CO2 exhaled per seated student (m3/s),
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

# (start, end, students[, activity factor]). Gaps between lessons are empty rooms.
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

# Activity factors multiply the CO2 each student breathes out
ACTIVITY = {"seated": 1.0, "group work": 1.2, "after PE": 1.5}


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
    offset_min: int = 0             # this room's bell schedule runs this many minutes later
    fan_broken: bool = False        # fan accepts commands and reports ON, but moves no air
    co2: float = 450.0
    temp: float = 23.0
    rh: float = 45.0
    fan: int = 0
    seed: int = None

    def __post_init__(self):
        shift = self.offset_min * 60
        self._periods = []
        for entry in self.timetable:
            start, end, n = entry[:3]
            activity = entry[3] if len(entry) > 3 else 1.0
            self._periods.append((hhmm_to_s(start) + shift, hhmm_to_s(end) + shift, n, activity))
        self._rng = random.Random(self.seed)
        self.students = 0

    def occupancy_at(self, sim_s):
        """(students, activity factor) at simulated time of day sim_s."""
        t = sim_s % 86400
        for start, end, n, activity in self._periods:
            if start <= t < end:
                return n, activity
        return 0, 1.0

    def step(self, sim_s, dt):
        """Advance the room by dt simulated seconds, using the occupancy at sim_s."""
        n, activity = self.occupancy_at(sim_s)
        self.students = n

        moving_air = self.fan and not self.fan_broken
        ach = self.ach_closed + (self.ach_fan_extra if moving_air else 0.0)
        lam = ach / 3600.0
        gen = n * activity * CO2_PER_STUDENT_M3S * 1e6 / self.volume_m3   # ppm per second
        c_steady = CO2_OUTDOOR_PPM + gen / lam
        self.co2 = c_steady + (self.co2 - c_steady) * math.exp(-lam * dt)

        decay = math.exp(-dt / 1200.0)                           # 20 min time constant
        t_target = 23.0 + 0.09 * n * activity + (0.6 if moving_air else 0.0)
        rh_target = 45.0 + 0.25 * n + (4.0 if moving_air else 0.0)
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


# ---------- Generating a whole school ----------

# The school's lesson slots. Each room teaches in some of them and is empty in others.
LESSON_SLOTS = [
    ("07:30", "08:15"), ("08:20", "09:05"), ("09:10", "09:55"),
    ("10:20", "11:05"), ("11:10", "11:55"),
    ("12:30", "13:15"), ("13:20", "14:05"),
]
WEAK_FAN_SHARE = 0.05   # about 1 room in 20 has an undersized fan
MAX_OFFSET_MIN = 40     # bell schedules are staggered by 0 to 40 minutes


def fan_ach_needed(students, volume_m3, target_rise_ppm=300):
    """Total air changes per hour that hold an occupied room at about
    420 + 300 = 720 ppm, i.e. just below the 750 ppm OFF threshold."""
    gen_ppm_per_s = students * CO2_PER_STUDENT_M3S * 1e6 / volume_m3
    return gen_ppm_per_s * 3600 / target_rise_ppm


def pick_activity(rng):
    r = rng.random()
    if r < 0.10:
        return ACTIVITY["after PE"]
    if r < 0.30:
        return ACTIVITY["group work"]
    return ACTIVITY["seated"]


def make_room(index, fan_broken=False):
    """Build room number `index` (1 = R001) with its own size, class sizes,
    timetable, bell offset, lesson activities, leakage and fan.
    The same index always gives the same room.
    R001 stays the reference classroom used in the one-room tests."""
    if index == 1:
        return Room("R001", seed=1, fan_broken=fan_broken)
    rng = random.Random(1000 + index)

    volume = round(rng.uniform(150, 220))                 # m3
    base_class = rng.randint(18, 30)
    offset = rng.randint(0, MAX_OFFSET_MIN // 5) * 5      # minutes, in steps of 5

    timetable = []
    for start, end in LESSON_SLOTS:
        if rng.random() < 0.8:                            # about 1 free period in 5
            n = max(10, base_class + rng.randint(-2, 2))
            timetable.append((start, end, n, pick_activity(rng)))
    if not timetable:                                     # every room teaches at least once
        timetable.append((*LESSON_SLOTS[0], base_class, 1.0))

    ach_closed = round(rng.uniform(0.6, 1.5), 2)
    biggest = max(entry[2] for entry in timetable)
    needed = fan_ach_needed(biggest, volume)              # sized for seated lessons
    if rng.random() < WEAK_FAN_SHARE:
        fan_total = needed * rng.uniform(0.75, 0.9)       # cannot bring a full class below 750
    else:
        fan_total = needed * rng.uniform(1.05, 1.4)
    ach_fan_extra = round(max(1.0, fan_total - ach_closed), 2)

    return Room(
        room_id=f"R{index:03d}",
        volume_m3=volume,
        ach_closed=ach_closed,
        ach_fan_extra=ach_fan_extra,
        timetable=timetable,
        offset_min=offset,
        fan_broken=fan_broken,
        co2=rng.uniform(420, 480),
        temp=rng.uniform(22.5, 23.8),
        rh=rng.uniform(42, 50),
        seed=index,
    )


def warm_up(room, until_s, from_s=6 * 3600, step_s=30, on=850, off=750):
    """Run a room silently from early morning up to `until_s`, switching its fan
    with the same 850/750 rule as the rules engine, so a simulation that starts
    mid-day begins with realistic CO2, temperature, humidity and fan state."""
    t = from_s
    while t < until_s:
        dt = min(step_s, until_s - t)
        room.step(t, dt)
        if room.co2 >= on:
            room.fan = 1
        elif room.co2 <= off:
            room.fan = 0
        t += dt
