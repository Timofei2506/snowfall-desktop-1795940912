"""Click-free snowball rolling and snowman construction, independent of Qt."""
import math


class SnowmanGame:
    # Three balls: body, middle and head (screen-independent logical pixels).
    TARGETS = (32.0, 23.0, 15.0)
    HOLD_SECONDS = 1.2
    EDGE_ZONE = 140

    def __init__(self):
        self.reset()

    def reset(self):
        self.parts = []
        self.anchor_x = None
        self.ball_radius = 0.0
        self.ball_x = None
        self.previous = None
        self.still_time = 0.0

    @property
    def complete(self):
        return len(self.parts) == len(self.TARGETS)

    def update(self, x, y, width, height, dt):
        """Roll by horizontal cursor travel; hold still to place. Never reads clicks."""
        if self.complete:
            return
        # Only the bottom strip of this monitor starts rolling. A cursor on a
        # different monitor or lifted above the strip cannot accidentally place.
        if not (0 <= x < width and height - self.EDGE_ZONE <= y < height):
            self.previous = None
            self.still_time = 0.0
            return
        x = min(max(36.0, float(x)), max(36.0, width - 36.0))
        if self.previous is None:
            self.previous = (x, float(y))
            return
        dx = x - self.previous[0]
        dy = y - self.previous[1]
        self.previous = (x, float(y))
        movement = math.hypot(dx, dy)
        horizontal = abs(dx)
        target = self.TARGETS[len(self.parts)]
        if horizontal > 0:
            if self.ball_radius == 0:
                self.ball_radius = 5.0
            self.ball_radius = min(target, self.ball_radius + min(horizontal, 45.0) * 0.16)
            self.ball_x = x
        can_stack = self.anchor_x is None or abs(x - self.anchor_x) <= 55
        if self.ball_radius >= target and can_stack and movement < 1.5:
            self.still_time += max(0, min(dt, 0.1))
            if self.still_time >= self.HOLD_SECONDS:
                if self.anchor_x is None:
                    self.anchor_x = x
                self.parts.append(target)
                self.ball_radius = 0.0
                self.ball_x = None
                self.still_time = 0.0
                self.previous = None
        else:
            self.still_time = 0.0

    def centers(self, ground):
        """Placed circles, bottom to top; overlap slightly for a friendly shape."""
        out = []
        for radius in self.parts:
            if not out:
                cy = ground - radius
            else:
                _, prev_y, prev_radius = out[-1]
                cy = prev_y - (prev_radius + radius) * 0.80
            out.append((self.anchor_x, cy, radius))
        return out

    def ball_center(self, ground):
        if not self.ball_radius or self.ball_x is None:
            return None
        # When the full ball is close enough to its destination, preview its
        # eventual position on the stack instead of making it jump after placing.
        if self.anchor_x is not None and abs(self.ball_x - self.anchor_x) <= 55 and self.ball_radius >= self.TARGETS[len(self.parts)]:
            placed = self.centers(ground)
            _, y, previous_radius = placed[-1]
            return (self.anchor_x, y - (previous_radius + self.ball_radius) * 0.80, self.ball_radius)
        return (self.ball_x, ground - self.ball_radius, self.ball_radius)
