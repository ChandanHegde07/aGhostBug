BOOT_MS, REMOTE_LATENCY_MS, WATCHDOG_MS, FULL_OPEN = 200, 200, 300, 400
BUGS = ("pinch_edge", "lock_ongoing", "reboot_resume", "remote_latency", "lock_stops_rain",
        "pinch_rearm_race", "reboot_pending_race", "rain_unlock_race")


class Window:
    def __init__(self):
        self.pos, self.motion, self.src = 200, 0, None

    def move(self, motion, src):
        self.motion, self.src = motion, src

    def stop(self):
        self.motion, self.src = 0, None


class Controller:
    def __init__(self, bugs=()):
        self.bugs = set(bugs)
        self.win = {"front": Window(), "rear": Window()}
        self.child_lock = self.obstacle = False
        self.parked = True
        self.lost_at = None          # time the remote signal was lost
        self.pending_remote = None   # time a remote close will take effect
        self.boot_until = 0
        self.saved = {}
        self.pinch_pattern, self.pinch_blind_until = [], 0
        self.remote_pattern, self.rain_pattern = [], []
        self.reboot_race_armed = False

    def handle(self, ev, now):
        front, rear = self.win["front"], self.win["rear"]
        if "pinch_rearm_race" in self.bugs:
            self.pinch_pattern = [(t, e) for t, e in self.pinch_pattern if now - t <= 40]
            self.pinch_pattern.append((now, ev))
            if [e for _, e in self.pinch_pattern[-5:]] == [
                    "driver_up", "obstacle_on", "obstacle_off", "driver_up", "obstacle_on"]:
                times = [t for t, _ in self.pinch_pattern[-5:]]
                if all(b - a <= 20 for a, b in zip(times, times[1:])):
                    self.pinch_blind_until = now + 150
        if "reboot_pending_race" in self.bugs:
            self.remote_pattern = [(t, e) for t, e in self.remote_pattern if now - t <= 40]
            self.remote_pattern.append((now, ev))
            tail = [e for _, e in self.remote_pattern[-3:]]
            if tail == ["remote_close", "signal_lost", "reboot"]:
                times = [t for t, _ in self.remote_pattern[-3:]]
                if all(b - a <= 20 for a, b in zip(times, times[1:])):
                    self.pending_remote = now + 200
                    self.reboot_race_armed = True
            elif [e for _, e in self.remote_pattern[-2:]] == ["remote_close", "signal_lost"]:
                times = [t for t, _ in self.remote_pattern[-2:]]
                self.reboot_race_armed = all(b - a <= 20 for a, b in zip(times, times[1:]))
        if "rain_unlock_race" in self.bugs:
            self.rain_pattern = [(t, e) for t, e in self.rain_pattern if now - t <= 30]
            self.rain_pattern.append((now, ev))
        # Physical world state changes even while the ECU is booting.
        if ev == "obstacle_on":
            self.obstacle = True
            if "pinch_edge" in self.bugs and now >= self.boot_until and front.motion < 0:
                front.move(1, "pinch")
        elif ev == "obstacle_off":
            self.obstacle = False
        elif ev == "signal_lost":
            if self.lost_at is None:
                self.lost_at = now
            if ("remote_latency" not in self.bugs and
                    not ("reboot_pending_race" in self.bugs and self.reboot_race_armed)):
                self.pending_remote = None
        elif ev == "signal_back":
            self.lost_at = None
        elif ev in ("park", "drive"):
            self.parked = ev == "park"
        elif ev == "reboot":
            self.saved = {n: (w.motion, w.src) for n, w in self.win.items() if w.motion}
            for w in self.win.values():
                w.stop()
            if not ("reboot_pending_race" in self.bugs and self.reboot_race_armed):
                self.pending_remote = None
            self.boot_until = now + BOOT_MS
            self.reboot_race_armed = False
        elif now < self.boot_until:
            return  # commands are ignored during boot
        elif ev.startswith(("driver_", "rear_")):
            who, action = ev.split("_")
            if who == "rear" and self.child_lock:
                return
            w = front if who == "driver" else rear
            self.pending_remote = None
            if action == "stop":
                w.stop()
            else:
                w.move(-1 if action == "up" else 1, who)
        elif ev == "child_lock_on":
            self.child_lock = True
            if ((rear.src == "rear" and "lock_ongoing" not in self.bugs)
                    or (rear.src == "rain" and "lock_stops_rain" in self.bugs)):
                rear.stop()
        elif ev == "child_lock_off":
            self.child_lock = False
            if "rain_unlock_race" in self.bugs:
                tail = [e for _, e in self.rain_pattern[-3:]]
                times = [t for t, _ in self.rain_pattern[-3:]]
                if tail == ["rain_on", "child_lock_on", "child_lock_off"] and all(
                        b - a <= 15 for a, b in zip(times, times[1:])):
                    rear.stop()
        elif ev == "remote_close" and self.lost_at is None:
            self.pending_remote = now + REMOTE_LATENCY_MS
        elif ev == "remote_stop" and self.lost_at is None:
            self.pending_remote = None
            for w in self.win.values():
                w.stop()
        elif ev == "rain_on" and self.parked:
            self.pending_remote = None
            for w in self.win.values():
                w.move(-1, "rain")

    def step(self, now):
        if now < self.boot_until:
            return
        if self.saved:
            if "reboot_resume" in self.bugs:
                for name, (motion, src) in self.saved.items():
                    self.win[name].move(motion, src)
            self.saved = {}
        if self.pending_remote is not None and now >= self.pending_remote:
            self.pending_remote = None
            for w in self.win.values():
                w.move(-1, "remote")
            # Buggy version only watches motion that existed when the signal dropped.
            if "remote_latency" in self.bugs and self.lost_at is not None:
                for w in self.win.values():
                    w.src = "remote_late"
        if self.lost_at is not None and now - self.lost_at >= WATCHDOG_MS:
            for w in self.win.values():
                if w.src == "remote":
                    w.stop()
        front = self.win["front"]
        if ("pinch_edge" not in self.bugs and self.obstacle and front.motion < 0
                and not ("pinch_rearm_race" in self.bugs and now < self.pinch_blind_until)):
            front.move(1, "pinch")
        for w in self.win.values():
            if w.motion:
                w.pos = max(0, min(FULL_OPEN, w.pos + w.motion))
                if w.pos in (0, FULL_OPEN):
                    w.stop()
