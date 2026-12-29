from .controller import BOOT_MS


class AntiPinch:
    name = "R1_anti_pinch"
    def __init__(self): self.since = None
    def check(self, now, events, c):
        if c.obstacle and c.win["front"].motion < 0:
            self.since = now if self.since is None else self.since
            return now - self.since >= 100
        self.since = None
        return False


class ChildLock:
    name = "R2_child_lock"
    def check(self, now, events, c):
        w = c.win["rear"]
        return c.child_lock and w.motion != 0 and w.src == "rear"


class NoMotionAfterReboot:
    name = "R3_reboot_quiet"
    def __init__(self): self.reboot_at = None
    def check(self, now, events, c):
        for ev in events:
            if ev == "reboot":
                self.reboot_at = now
            elif (self.reboot_at is not None and now >= self.reboot_at + BOOT_MS
                  and ev.startswith(("driver_", "rear_", "remote_", "rain_on"))):
                self.reboot_at = None
        return self.reboot_at is not None and any(w.motion for w in c.win.values())


class RemoteSignalLoss:
    name = "R4_signal_loss"
    def __init__(self): self.lost_at = None
    def check(self, now, events, c):
        for ev in events:
            if ev == "signal_lost" and self.lost_at is None:
                self.lost_at = now
            elif ev == "signal_back":
                self.lost_at = None
        return (self.lost_at is not None and now - self.lost_at > 500 and
                any(w.motion and str(w.src).startswith("remote") for w in c.win.values()))


class RainClose:
    name = "R5_rain_close"
    def __init__(self): self.deadline, self.boot_until = None, 0
    def check(self, now, events, c):
        for ev in events:
            if ev == "reboot":
                self.deadline, self.boot_until = None, now + BOOT_MS
            elif ev == "rain_on" and c.parked and now >= self.boot_until:
                self.deadline = self.deadline if self.deadline is not None else now + 10_000
            elif (ev in ("drive", "rain_off", "obstacle_on") or ev.startswith(("driver_", "remote_"))
                  or (ev.startswith("rear_") and not c.child_lock)):
                self.deadline = None
        if c.obstacle:
            self.deadline = None
        if self.deadline is not None and now >= self.deadline:
            self.deadline = None
            return any(w.pos > 0 for w in c.win.values())
        return False


RULES = (AntiPinch, ChildLock, NoMotionAfterReboot, RemoteSignalLoss, RainClose)
