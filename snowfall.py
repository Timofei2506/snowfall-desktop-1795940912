#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Snowfall — снег на рабочем столе для Windows и macOS.

Прозрачный слой поверх всех окон:
  • реалистичные процедурные снежинки (6 лучей с веточками) и мягкие хлопья;
  • физика: скорость зависит от размера, покачивание, ветер и реакция на курсор;
  • снег накапливается внизу экрана и на видимых верхних краях окон;
  • удобные настройки с применением на лету, иконка в трее, автозапуск системы.

Бесплатно и с открытым исходным кодом (MIT).
"""

import json
import math
import os
import plistlib
import random
import sys
import time
from pathlib import Path

from PySide6.QtCore import (QPointF, QSharedMemory, QStandardPaths, Qt, QTimer)
from PySide6.QtGui import (QBrush, QColor, QCursor, QGuiApplication, QIcon, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSlider, QSpinBox,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from snow_windows import list_windows, visible_shelves
from snowman import SnowmanGame

APP_NAME = "Snowfall"
APP_ID = "com.snowfall.desktop"
VERSION = "1.2.0"

DEFAULT_CONFIG = {
    "flake_count": 350,      # количество снежинок
    "size_min": 2.0,         # минимальный радиус снежинки, px
    "size_max": 7.0,         # максимальный радиус снежинки, px
    "speed": 1.0,            # скорость падения, множитель
    "wind": 20.0,            # ветер, -100..100
    "gusts": 40.0,           # порывы ветра, 0..100
    "opacity": 0.9,          # непрозрачность, 0..1
    "glow": 10.0,            # свечение, 0..100
    "style": "mixed",        # mixed | realistic | round
    "snowman_game": True,   # лепить снеговика курсором без кликов
    "window_snow": True,     # снег на верхних краях окон
    "cursor_effect": True,   # курсор отталкивает снег без нажатий
    "cursor_radius": 85,
    "accumulation": True,    # накапливать снег внизу экрана
    "melt": 0.15,            # скорость таяния, 0..1
    "fps": 30,               # лимит FPS
    "click_through": True,   # клики проходят сквозь снег
    "always_on_top": True,   # поверх всех окон
    "all_screens": True,     # на всех мониторах
    "autostart": False,      # запуск при старте системы
    "paused": False,         # пауза (не сохраняется как настройка пользователя)
}


# --------------------------------------------------------------------------
# Конфигурация
# --------------------------------------------------------------------------

def config_path() -> Path:
    loc = QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation)
    if not loc:
        loc = str(Path.home() / ".config" / "snowfall")
    return Path(loc) / "config.json"


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        p = config_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
                # Migrate only the untouched 1.0 performance defaults, preserving custom settings.
                if "window_snow" not in data and data.get("flake_count") == 600 and data.get("fps") == 60 and data.get("glow") == 30.0:
                    cfg.update(flake_count=350, fps=30, glow=10.0)
    except Exception:
        pass
    return cfg


def save_config(cfg: dict) -> None:
    try:
        p = config_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


# --------------------------------------------------------------------------
# Спрайты снежинок (предрендерятся один раз и переиспользуются)
# --------------------------------------------------------------------------

SIZE_BUCKETS = [2, 3, 4, 5, 6, 8, 10, 13, 16, 20, 26]
VARIANTS = 6


def _nearest_bucket(size: float) -> int:
    return min(SIZE_BUCKETS, key=lambda b: abs(b - size))


class SpriteCache:
    def __init__(self):
        self._cache = {}
        self._glow = {}

    def get(self, style: str, size: float):
        bucket = _nearest_bucket(size)
        key = (style, bucket)
        if key not in self._cache:
            self._cache[key] = [self._make(style, bucket, i) for i in range(VARIANTS)]
        return self._cache[key]

    def glow_sprite(self, size: float) -> QPixmap:
        bucket = _nearest_bucket(size)
        if bucket not in self._glow:
            self._glow[bucket] = self._make_glow(bucket)
        return self._glow[bucket]

    def _make_glow(self, r: int) -> QPixmap:
        d = int(r * 6)
        img = QImage(d, d, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QRadialGradient(d / 2, d / 2, r * 0.4, d / 2, d / 2, r * 3)
        grad.setColorAt(0.0, QColor(255, 255, 255, 90))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(QBrush(grad))
        p.setPen(Qt.NoPen)
        p.drawEllipse(0, 0, d, d)
        p.end()
        return QPixmap.fromImage(img)

    def _make(self, style: str, r: int, variant: int) -> QPixmap:
        rng = random.Random((hash((style, r, variant)) & 0xFFFFFFFF))
        pad = max(3, int(r * 0.5))
        d = int(r * 2 + pad * 2)
        img = QImage(d, d, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        cx = cy = d / 2.0
        if style == "round":
            # Мягкий хлопок: радиальный градиент + лёгкая «текстура»
            grad = QRadialGradient(cx, cy, r * 0.1, cx, cy, r)
            grad.setColorAt(0.0, QColor(255, 255, 255, 235))
            grad.setColorAt(0.55, QColor(255, 255, 255, 190))
            grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setBrush(QBrush(grad))
            p.setPen(Qt.NoPen)
            p.drawEllipse(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
            p.setBrush(QColor(255, 255, 255, 45))
            for _ in range(5):
                rr = rng.uniform(r * 0.15, r * 0.4)
                ox, oy = rng.uniform(-r * 0.4, r * 0.4), rng.uniform(-r * 0.4, r * 0.4)
                p.drawEllipse(int(cx + ox - rr), int(cy + oy - rr), int(rr * 2), int(rr * 2))
        else:
            # Реалистичная снежинка: 6 лучей с веточками и наконечниками
            lw = max(1.0, r * 0.16)
            p.setPen(QPen(QColor(255, 255, 255, 235), lw, Qt.SolidLine,
                          Qt.RoundCap, Qt.RoundJoin))
            base_rot = rng.uniform(0, 60)
            for k in range(6):
                ang = math.radians(base_rot + 60 * k)
                self._arm(p, cx, cy, ang, r, rng)
            # центральный шестиугольник
            p.setPen(QPen(QColor(255, 255, 255, 200), max(1.0, r * 0.12)))
            p.setBrush(Qt.NoBrush)
            pts = [QPointF(cx + r * 0.28 * math.cos(math.radians(60 * i + 30)),
                           cy + r * 0.28 * math.sin(math.radians(60 * i + 30)))
                   for i in range(6)]
            p.drawPolygon(pts)
        p.end()
        return QPixmap.fromImage(img)

    @staticmethod
    def _arm(p: QPainter, cx: float, cy: float, ang: float, r: float, rng) -> None:
        ex, ey = cx + r * math.cos(ang), cy + r * math.sin(ang)
        p.drawLine(QPointF(cx, cy), QPointF(ex, ey))
        for frac, blen in ((0.45, 0.38), (0.68, 0.30), (0.88, 0.20)):
            bx, by = cx + r * frac * math.cos(ang), cy + r * frac * math.sin(ang)
            for sgn in (-1, 1):
                bang = ang + sgn * math.radians(rng.uniform(32, 45))
                p.drawLine(QPointF(bx, by),
                           QPointF(bx + r * blen * math.cos(bang),
                                   by + r * blen * math.sin(bang)))
        for sgn in (-1, 1):
            bang = ang + sgn * math.radians(38)
            p.drawLine(QPointF(ex, ey),
                       QPointF(ex + r * 0.22 * math.cos(bang),
                               ey + r * 0.22 * math.sin(bang)))


# --------------------------------------------------------------------------
# Снежинка
# --------------------------------------------------------------------------

class Flake:
    __slots__ = ("x", "y", "size", "style", "variant", "phase", "sway_amp",
                 "sway_freq", "rot", "rot_speed", "alpha", "speed_k", "push_x", "push_y")

    def __init__(self, w: int, h: int, cfg: dict, rng, random_start: bool = True):
        self.reset(w, h, cfg, rng, random_start)

    def reset(self, w: int, h: int, cfg: dict, rng, random_start: bool = False) -> None:
        smin = float(cfg["size_min"])
        smax = max(smin + 0.5, float(cfg["size_max"]))
        # распределение со сдвигом в сторону мелких: крупных снежинок меньше
        t = rng.random() ** 1.4
        self.size = smin + (smax - smin) * t
        self.style = cfg["style"]
        if self.style == "mixed":
            self.style = "round" if rng.random() < 0.45 else "realistic"
        self.variant = rng.randrange(VARIANTS)
        self.x = rng.uniform(0, max(1, w))
        self.y = rng.uniform(0, max(1, h)) if random_start else -self.size * 2 - rng.uniform(0, 60)
        self.phase = rng.uniform(0, math.tau)
        self.sway_amp = rng.uniform(0.25, 1.0)
        self.sway_freq = rng.uniform(0.9, 2.6)
        self.push_x = self.push_y = 0.0
        self.rot = rng.uniform(0, 360)
        self.rot_speed = rng.uniform(-70, 70) / (0.6 + self.size * 0.12)
        # глубина: мелкие — дальше (прозрачнее и медленнее)
        depth = (self.size - smin) / max(0.001, (smax - smin))
        self.alpha = 0.45 + 0.55 * depth
        self.speed_k = 0.55 + 0.75 * depth


# --------------------------------------------------------------------------
# Прозрачный слой снега на весь экран
# --------------------------------------------------------------------------

class SnowOverlay(QWidget):
    STEP = 3  # ширина колонки карты снега, px

    def __init__(self, cfg: dict, sprites: SpriteCache, screen):
        super().__init__()
        self.cfg = cfg
        self.sprites = sprites
        self.rng = random.Random()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint |
                            (Qt.WindowTransparentForInput if cfg["click_through"] else Qt.Widget))
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, bool(cfg["click_through"]))
        self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(cfg["always_on_top"]))
        self.setGeometry(screen.geometry())
        self.flakes = []
        self.shelves = []
        self.snowman = SnowmanGame()
        self._shelf_depth = {}
        self._last_windows = 0.0
        self.depth = []
        self._reset_depth()
        self._sync_flakes()
        self.t = 0.0
        self._last = time.perf_counter()
        self._last_style = cfg["style"]
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self._restart_timer()

    # -- служебное ---------------------------------------------------------
    def _restart_timer(self):
        fps = max(10, int(self.cfg["fps"]))
        self.timer.start(max(1, int(1000 / fps)))

    def _reset_depth(self):
        n = max(1, self.width() // self.STEP)
        self.depth = [0.0] * n
        # неравномерность сугроба: каждая колонка растёт чуть по-своему
        self.depth_noise = [1.0 + 0.18 * math.sin(i * 0.025) + 0.08 * math.sin(i * 0.08) for i in range(n)]

    def _sync_flakes(self):
        want = int(self.cfg["flake_count"])
        w, h = self.width(), self.height()
        while len(self.flakes) < want:
            self.flakes.append(Flake(w, h, self.cfg, self.rng))
        del self.flakes[want:]

    def _depth_at(self, x: float) -> float:
        i = int(x // self.STEP)
        return self.depth[i] if 0 <= i < len(self.depth) else 0.0

    def _refresh_windows(self):
        if not self.cfg["window_snow"] or not self.cfg["accumulation"]:
            self.shelves = []
            self._shelf_depth.clear()
            return
        geo = self.geometry()
        try:
            windows = list_windows()
            self.shelves = visible_shelves(windows, (geo.x(), geo.y(), geo.width(), geo.height()))
        except Exception:
            self.shelves = []
        ids = {s[0] for s in self.shelves}
        self._shelf_depth = {k: v for k, v in self._shelf_depth.items() if k in ids}
        for ident, _, _ in self.shelves:
            self._shelf_depth.setdefault(ident, 0.0)

    # -- обновление --------------------------------------------------------
    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.0, now - self._last))
        self._last = now
        if self.cfg["paused"]:
            return
        self.t += dt
        if now - self._last_windows >= 0.5:
            self._last_windows = now
            self._refresh_windows()
        self._update(dt)
        self.update()

    def _update(self, dt: float):
        cfg = self.cfg
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        # ветер с порывами: сумма трёх синусов даёт «живой» ветер
        gust = (math.sin(self.t * 0.33)
                + 0.6 * math.sin(self.t * 0.81 + 1.7)
                + 0.4 * math.sin(self.t * 1.93 + 0.6)) / 2.0
        wind = cfg["wind"] * 1.4 + gust * (cfg["gusts"] / 100.0) * 130.0
        speed = cfg["speed"]
        accum = cfg["accumulation"]

        if cfg["style"] != self._last_style:
            self._last_style = cfg["style"]
            for f in self.flakes:
                f.reset(w, h, cfg, self.rng)

        cursor = self.mapFromGlobal(QCursor.pos()) if (cfg["cursor_effect"] or cfg["snowman_game"]) else None
        if cfg["snowman_game"] and cursor is not None:
            self.snowman.update(cursor.x(), cursor.y(), w, h, dt)
        cx = cursor.x() if cursor is not None and cfg["cursor_effect"] else -10000
        cy = cursor.y() if cursor is not None and cfg["cursor_effect"] else -10000
        radius = cfg["cursor_radius"]
        radius2 = radius * radius
        shelves = self.shelves if accum and cfg["window_snow"] else []
        if shelves:
            growth = 1.0 * (len(self.flakes) / 350.0) * speed * dt
            melt = cfg["melt"] * 0.6 * dt
            for ident, _, _ in shelves:
                self._shelf_depth[ident] = min(18.0, max(0.0, self._shelf_depth.get(ident, 0.0) + growth - melt))

        for f in self.flakes:
            dx, dy = f.x - cx, f.y - cy
            distance2 = dx * dx + dy * dy
            if 0.01 < distance2 < radius2:
                distance = math.sqrt(distance2)
                force = (1 - distance / radius) * 340 * dt
                f.push_x += dx / distance * force
                f.push_y += dy / distance * force
            damping = max(0.0, 1.0 - 2.2 * dt)
            f.push_x *= damping
            f.push_y *= damping
            previous_y = f.y
            vy = (16.0 + f.size * 9.0) * f.speed_k * speed
            f.y += (vy + f.push_y) * dt
            f.x += (wind + math.sin(self.t * f.sway_freq + f.phase) * f.sway_amp * 42.0 + f.push_x) * dt
            landed = False
            if f.y >= previous_y:
                for ident, top, spans in shelves:
                    height = self._shelf_depth.get(ident, 0.0)
                    edge = top - height
                    if previous_y <= edge <= f.y and any(a <= f.x <= b for a, b in spans):
                        self._shelf_depth[ident] = min(18.0, height + 0.015 * f.size)
                        f.reset(w, h, cfg, self.rng)
                        landed = True
                        break
            if landed:
                continue
            ground = h - (self._depth_at(f.x) if accum else 0.0)
            if f.y >= ground - f.size * 0.25:
                if accum:
                    i = int(f.x // self.STEP)
                    if 0 <= i < len(self.depth):
                        # маленький комочек на месте приземления
                        for j in range(max(0, i - 3), min(len(self.depth), i + 4)):
                            self.depth[j] = min(70.0, self.depth[j] + f.size * 0.015 * (1 - abs(i-j)/4))
                f.reset(w, h, cfg, self.rng)
            if f.x < -30:
                f.x += w + 60
            elif f.x > w + 30:
                f.x -= w + 60

        if accum:
            # сугроб растёт от интенсивности снегопада и тает
            growth = 0.55 * (len(self.flakes) / 600.0) * speed * dt
            melt = cfg["melt"] * 1.2 * dt
            self.depth = [min(70.0, max(0.0, d + growth * n - melt))
                          for d, n in zip(self.depth, self.depth_noise)]

        if len(self.flakes) != int(cfg["flake_count"]):
            self._sync_flakes()

    # -- отрисовка ---------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cfg = self.cfg

        # накопленный снег
        if cfg["accumulation"] and self.depth and h > 0:
            path = QPainterPath()
            path.moveTo(0, h)
            path.lineTo(0, h - self.depth[0])
            for i, d in enumerate(self.depth):
                path.lineTo(i * self.STEP, h - d)
            path.lineTo(w, h)
            path.closeSubpath()
            grad = QLinearGradient(0, max(0, h - 70), 0, h)
            grad.setColorAt(0.0, QColor(255, 255, 255, 235))
            grad.setColorAt(1.0, QColor(214, 228, 245, 245))
            p.setBrush(QBrush(grad))
            p.setPen(Qt.NoPen)
            p.drawPath(path)
            edge = QPainterPath()
            edge.moveTo(0, h - self.depth[0])
            for i, d in enumerate(self.depth):
                edge.lineTo(i * self.STEP, h - d)
            p.setPen(QPen(QColor(170, 195, 225, 120), 1.5))
            p.drawPath(edge)

        # Снег на видимых верхних границах окон; положение отслеживается системой.
        if cfg["accumulation"] and cfg["window_snow"]:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(235, 245, 255, 225))
            for ident, top, spans in self.shelves:
                depth = self._shelf_depth.get(ident, 0.0)
                if depth < 0.3:
                    continue
                for a, b in spans:
                    path = QPainterPath()
                    path.moveTo(a, top)
                    path.lineTo(a, top - depth * 0.5)
                    x = a
                    while x < b:
                        ripple = 0.83 + 0.10 * math.sin(x * 0.045) + 0.07 * math.sin(x * 0.09 + 1)
                        path.lineTo(x, top - depth * ripple)
                        x += 12
                    path.lineTo(b, top - depth * 0.5)
                    path.lineTo(b, top)
                    path.closeSubpath()
                    p.drawPath(path)

        # Снежинки используют предрендеренные спрайты без тяжёлого вращения на каждый кадр.
        op = cfg["opacity"]
        glow = cfg["glow"] / 100.0
        for f in self.flakes:
            sprites = self.sprites.get(f.style, f.size)
            spr = sprites[f.variant % len(sprites)]
            a = max(0.0, min(1.0, f.alpha * op))
            if glow > 0.01:
                gs = self.sprites.glow_sprite(f.size)
                p.setOpacity(a * glow * 0.8)
                p.drawPixmap(int(f.x - gs.width() / 2), int(f.y - gs.height() / 2), gs)
            p.setOpacity(a)
            p.drawPixmap(int(f.x - spr.width() / 2), int(f.y - spr.height() / 2), spr)
        p.setOpacity(1.0)
        if cfg["snowman_game"]:
            self._paint_snowman(p)
        p.end()

    def _paint_snowman(self, p):
        game = self.snowman
        if not game.parts and not game.ball_radius:
            return
        anchor = game.anchor_x if game.anchor_x is not None else game.ball_x
        ground = self.height() - (self._depth_at(anchor) if self.cfg["accumulation"] else 0.0)
        centers = game.centers(ground)

        def snowball(x, y, r):
            grad = QRadialGradient(x-r*0.30, y-r*0.38, r*1.8)
            grad.setColorAt(0, QColor(255, 255, 255, 255))
            grad.setColorAt(0.7, QColor(226, 239, 250, 255))
            grad.setColorAt(1, QColor(159, 191, 217, 255))
            p.setBrush(QBrush(grad))
            p.setPen(QPen(QColor(158, 187, 211, 220), 1.0))
            p.drawEllipse(QPointF(x, y), r, r)

        for x, y, r in centers:
            snowball(x, y, r)
        ball = game.ball_center(ground)
        if ball:
            snowball(*ball)
        # Simple decorative details only appear once the relevant ball is placed.
        if len(centers) >= 2:
            x, y, r = centers[1]
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(40, 54, 66))
            for dy in (-r*0.18, r*0.18, r*0.52):
                p.drawEllipse(QPointF(x, y+dy), 2.0, 2.0)
        if len(centers) >= 3:
            x, y, r = centers[2]
            p.setBrush(QColor(35, 49, 59))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x-r*0.30, y-r*0.20), 1.8, 1.8)
            p.drawEllipse(QPointF(x+r*0.30, y-r*0.20), 1.8, 1.8)
            p.setBrush(QColor(238, 136, 47))
            p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x+12, y+2), QPointF(x, y+4)]))
            p.setPen(QPen(QColor(157, 54, 67), 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x-r*0.8, y+r*0.78), QPointF(x+r*0.8, y+r*0.78))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reset_depth()


# --------------------------------------------------------------------------
# Окно настроек
# --------------------------------------------------------------------------

class SettingsWindow(QDialog):
    def __init__(self, cfg: dict, cb: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.cb = cb
        self._refreshers = []
        self.setWindowTitle(f"{APP_NAME} — Настройки")
        self.setMinimumSize(480, 520)

        outer = QVBoxLayout(self)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        form = QFormLayout(body)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self._add_range(form, "flake_count", "Количество снежинок", 50, 3000, 50, 0, " шт.")
        self._add_range(form, "size_min", "Размер снежинок, мин.", 1, 12, 0.5, 1)
        self._add_range(form, "size_max", "Размер снежинок, макс.", 2, 26, 0.5, 1)
        self._add_range(form, "speed", "Скорость падения", 0.2, 3.0, 0.1, 1, " ×")
        self._add_range(form, "wind", "Ветер", -100, 100, 5, 0)
        self._add_range(form, "gusts", "Порывы ветра", 0, 100, 5, 0, " %")
        self._add_range(form, "opacity", "Непрозрачность", 10, 100, 5, 0, " %", cfg_scale=100.0)
        self._add_range(form, "glow", "Свечение", 0, 100, 5, 0, " %")
        self._add_range(form, "melt", "Скорость таяния снега", 0, 100, 5, 0, " %", cfg_scale=100.0)
        self._add_range(form, "fps", "Лимит FPS", 24, 120, 1, 0)
        self._add_range(form, "cursor_radius", "Радиус действия курсора", 20, 250, 5, 0, " px")

        # стиль снежинок
        style_combo = QComboBox()
        style_combo.addItem("Смесь стилей", "mixed")
        style_combo.addItem("Реалистичные снежинки", "realistic")
        style_combo.addItem("Круглые хлопья", "round")
        style_combo.setCurrentIndex(max(0, style_combo.findData(cfg["style"])))
        style_combo.currentIndexChanged.connect(
            lambda i: self._set("style", style_combo.itemData(i)))
        form.addRow("Стиль снежинок", style_combo)
        self._refreshers.append(
            lambda: style_combo.setCurrentIndex(max(0, style_combo.findData(self.cfg["style"]))))

        # мониторы
        scr_combo = QComboBox()
        scr_combo.addItem("Все мониторы", True)
        scr_combo.addItem("Только основной", False)
        scr_combo.setCurrentIndex(0 if cfg["all_screens"] else 1)

        def _scr(i):
            self.cfg["all_screens"] = bool(scr_combo.itemData(i))
            self.cb["on_change"]()
            self.cb["on_screens"]()

        scr_combo.currentIndexChanged.connect(_scr)
        form.addRow("Мониторы", scr_combo)
        self._refreshers.append(
            lambda: scr_combo.setCurrentIndex(0 if self.cfg["all_screens"] else 1))

        def add_check(key, label, extra=None):
            ch = QCheckBox(label)
            ch.setChecked(bool(self.cfg[key]))

            def _t(state, key=key, ch=ch):
                self.cfg[key] = bool(state)
                self.cb["on_change"]()
                if extra:
                    extra(ch)

            ch.toggled.connect(_t)
            form.addRow("", ch)
            self._refreshers.append(
                lambda ch=ch, key=key: ch.setChecked(bool(self.cfg[key])))
            return ch

        add_check("accumulation", "Накапливать снег")
        add_check("window_snow", "Снег на верхних краях окон")
        add_check("cursor_effect", "Курсор раздвигает снег без нажатий")
        add_check("snowman_game", "Лепить снеговика курсором без кликов")
        snowman_help = QLabel("У нижнего края двигайте курсор влево-вправо, пока шарик не вырастет. "
                               "Остановитесь на секунду, чтобы поставить его. "
                               "Второй и третий шарик остановите рядом с первым — они сложатся в снеговика.")
        snowman_help.setWordWrap(True)
        form.addRow("Как лепить", snowman_help)
        new_snowman = QPushButton("Начать нового снеговика")
        new_snowman.clicked.connect(lambda: self.cb["on_new_snowman"]())
        form.addRow("", new_snowman)
        add_check("click_through", "Снег не мешает кликам (сквозь окна)",
                  lambda ch: self.cb["on_window_flags"]())
        add_check("always_on_top", "Поверх всех окон",
                  lambda ch: self.cb["on_window_flags"]())
        autostart_check = add_check("autostart", "Запускать при старте системы",
                                    lambda ch: self.cb["on_autostart"](ch))

        note = QLabel(f"{APP_NAME} v{VERSION} · бесплатно, без ограничений · "
                      "настройки применяются сразу, без перезапуска")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray;")
        outer.addWidget(note)

        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btn_reset = QPushButton("Сбросить настройки")
        btn_reset.clicked.connect(self._reset)
        btns.addButton(btn_reset, QDialogButtonBox.ActionRole)
        btn_economy = QPushButton("Меньше лагов")
        btn_economy.setToolTip("350 снежинок, 30 FPS, без свечения")
        btn_economy.clicked.connect(self._economy)
        btns.addButton(btn_economy, QDialogButtonBox.ActionRole)
        btns.rejected.connect(self.close)
        outer.addWidget(btns)

    # -- helpers -----------------------------------------------------------
    def _set(self, key, value):
        self.cfg[key] = value
        self.cb["on_change"]()

    def _add_range(self, form, key, label, lo, hi, step, decimals=0,
                   suffix="", cfg_scale=1.0):
        row = QWidget()
        hl = QHBoxLayout(row)
        hl.setContentsMargins(0, 0, 0, 0)
        factor = 10 ** decimals
        slider = QSlider(Qt.Horizontal)
        slider.setRange(int(lo * factor), int(hi * factor))
        slider.setSingleStep(max(1, int(step * factor)))
        slider.setPageStep(max(1, int(step * factor * 5)))
        spin = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            spin.setDecimals(decimals)
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setFixedWidth(96)

        def from_cfg():
            return float(self.cfg[key]) * cfg_scale

        def to_spin(x):
            return int(round(x)) if decimals == 0 else float(x)

        def apply(v):
            val = v / cfg_scale
            if decimals == 0 and cfg_scale == 1.0:
                val = int(round(val))
            if key == "size_min":
                val = min(val, self.cfg["size_max"])
            elif key == "size_max":
                val = max(val, self.cfg["size_min"])
            self.cfg[key] = val
            actual = val * cfg_scale
            slider.blockSignals(True)
            spin.blockSignals(True)
            slider.setValue(int(round(actual * factor)))
            spin.setValue(to_spin(actual))
            slider.blockSignals(False)
            spin.blockSignals(False)
            self.cb["on_change"]()

        def sync_from_slider(v):
            spin.blockSignals(True)
            spin.setValue(to_spin(v / factor))
            spin.blockSignals(False)
            apply(v / factor)

        def sync_from_spin(v):
            slider.blockSignals(True)
            slider.setValue(int(round(float(v) * factor)))
            slider.blockSignals(False)
            apply(float(v))

        slider.valueChanged.connect(sync_from_slider)
        spin.valueChanged.connect(sync_from_spin)
        slider.setValue(int(round(from_cfg() * factor)))
        spin.setValue(to_spin(from_cfg()))
        hl.addWidget(slider, 1)
        hl.addWidget(spin)
        form.addRow(label, row)

        def refresh():
            slider.blockSignals(True)
            spin.blockSignals(True)
            slider.setValue(int(round(from_cfg() * factor)))
            spin.setValue(to_spin(from_cfg()))
            slider.blockSignals(False)
            spin.blockSignals(False)

        self._refreshers.append(refresh)

    def _economy(self):
        self.cfg.update({"flake_count": 350, "fps": 30, "glow": 0})
        for refresh in self._refreshers:
            refresh()
        self.cb["on_change"]()

    def _reset(self):
        if self.cfg["autostart"]:
            set_autostart(False)
        self.cfg.update(DEFAULT_CONFIG)
        for r in self._refreshers:
            r()
        self.cb["on_change"]()
        self.cb["on_window_flags"]()
        self.cb["on_screens"]()


# --------------------------------------------------------------------------
# Автозапуск
# --------------------------------------------------------------------------

def set_autostart(enabled: bool) -> bool:
    try:
        if sys.platform == "win32":
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            if getattr(sys, "frozen", False):
                val = f'"{sys.executable}"'
            else:
                val = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}"'
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                                winreg.KEY_SET_VALUE) as key:
                if enabled:
                    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, val)
                else:
                    try:
                        winreg.DeleteValue(key, APP_NAME)
                    except FileNotFoundError:
                        pass
            return True
        elif sys.platform == "darwin":
            plist_dir = Path.home() / "Library" / "LaunchAgents"
            plist = plist_dir / f"{APP_ID}.plist"
            if enabled:
                plist_dir.mkdir(parents=True, exist_ok=True)
                args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(sys.argv[0]).resolve())]
                with plist.open("wb") as f:
                    plistlib.dump({"Label": APP_ID, "ProgramArguments": args, "RunAtLoad": True}, f)
            else:
                plist.unlink(missing_ok=True)
            return True
    except Exception:
        return False
    return False


# --------------------------------------------------------------------------
# Иконка приложения (рисуется кодом — без внешних файлов)
# --------------------------------------------------------------------------

def app_icon() -> QIcon:
    img = QImage(64, 64, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(43, 108, 176))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    p.setPen(QPen(QColor(255, 255, 255), 3, Qt.SolidLine, Qt.RoundCap))
    c = 32.0
    for k in range(6):
        a = math.radians(60 * k)
        p.drawLine(QPointF(c, c), QPointF(c + 20 * math.cos(a), c + 20 * math.sin(a)))
        for s in (-1, 1):
            ba = a + s * math.radians(40)
            bx, by = c + 12 * math.cos(a), c + 12 * math.sin(a)
            p.drawLine(QPointF(bx, by),
                       QPointF(bx + 8 * math.cos(ba), by + 8 * math.sin(ba)))
    p.end()
    return QIcon(QPixmap.fromImage(img))


# --------------------------------------------------------------------------
# Контроллер: слои, трей, настройки
# --------------------------------------------------------------------------

class Controller:
    def __init__(self):
        self.cfg = load_config()
        self.sprites = SpriteCache()
        self.overlays = []
        self.settings = None
        self.tray = None
        self.hidden = False
        self._rebuild_timer = QTimer()
        self._rebuild_timer.setSingleShot(True)
        self._rebuild_timer.setInterval(600)
        self._rebuild_timer.timeout.connect(self.rebuild_overlays)

    def start(self):
        self.rebuild_overlays()
        self.setup_tray()
        gui = QGuiApplication.instance()
        gui.screenAdded.connect(lambda s: self._rebuild_timer.start())
        gui.screenRemoved.connect(lambda s: self._rebuild_timer.start())
        self.open_settings()

    def rebuild_overlays(self):
        for o in self.overlays:
            o.close()
        self.overlays = []
        screens = list(QGuiApplication.screens())
        if not self.cfg.get("all_screens", True):
            screens = [QGuiApplication.primaryScreen()] if QGuiApplication.primaryScreen() else []
        for s in screens:
            o = SnowOverlay(self.cfg, self.sprites, s)
            if not self.hidden:
                o.show()
            else:
                o.timer.stop()
            self.overlays.append(o)

    # -- callbacks из окна настроек ---------------------------------------
    def on_change(self):
        if float(self.cfg["size_max"]) < float(self.cfg["size_min"]):
            self.cfg["size_max"] = self.cfg["size_min"]
        save_config(self.cfg)
        for o in self.overlays:
            if not self.hidden:
                o._restart_timer()

    def on_window_flags(self):
        for o in self.overlays:
            o.setAttribute(Qt.WA_TransparentForMouseEvents,
                           bool(self.cfg["click_through"]))
            o.setWindowFlag(Qt.WindowStaysOnTopHint, bool(self.cfg["always_on_top"]))
            o.setWindowFlag(Qt.WindowTransparentForInput, bool(self.cfg["click_through"]))
            if not self.hidden:
                o.show()

    def on_autostart(self, checkbox):
        ok = set_autostart(bool(self.cfg["autostart"]))
        if not ok:
            self.cfg["autostart"] = False
            checkbox.blockSignals(True)
            checkbox.setChecked(False)
            checkbox.blockSignals(False)
            save_config(self.cfg)
            QMessageBox.warning(checkbox, APP_NAME,
                                "Не удалось настроить автозапуск на этой системе.")

    def new_snowman(self):
        for overlay in self.overlays:
            overlay.snowman.reset()
            overlay.update()

    # -- окно настроек -----------------------------------------------------
    def open_settings(self):
        if self.settings is None:
            self.settings = SettingsWindow(self.cfg, {
                "on_change": self.on_change,
                "on_window_flags": self.on_window_flags,
                "on_screens": self.rebuild_overlays,
                "on_autostart": self.on_autostart,
                "on_new_snowman": self.new_snowman,
            })
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()

    # -- трей --------------------------------------------------------------
    def setup_tray(self):
        self.tray = QSystemTrayIcon()
        self.tray.setIcon(app_icon())
        self.tray.setToolTip(f"{APP_NAME} — снег на рабочем столе")
        menu = QMenu()
        self.menu = menu  # QSystemTrayIcon does not own the menu
        act_settings = menu.addAction("Настройки…")
        act_pause = menu.addAction("Пауза")
        act_pause.setCheckable(True)
        act_pause.setChecked(bool(self.cfg["paused"]))
        act_hide = menu.addAction("Скрыть снег")
        act_hide.setCheckable(True)
        menu.addSeparator()
        act_quit = menu.addAction("Выход")
        act_settings.triggered.connect(self.open_settings)
        act_pause.toggled.connect(self.toggle_pause)
        act_hide.toggled.connect(self.toggle_hide)
        act_quit.triggered.connect(QApplication.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()
        self.tray.showMessage(APP_NAME,
                              "Снег идёт! Двойной клик по иконке — настройки.",
                              QSystemTrayIcon.Information, 3500)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self.open_settings()

    def toggle_pause(self, on):
        self.cfg["paused"] = bool(on)
        save_config(self.cfg)

    def toggle_hide(self, on):
        self.hidden = bool(on)
        for o in self.overlays:
            if on:
                o.timer.stop()
                o.hide()
            else:
                o._last = time.perf_counter()
                o._restart_timer()
                o.show()


# --------------------------------------------------------------------------
# Точка входа
# --------------------------------------------------------------------------

def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Snowfall")
    app.setQuitOnLastWindowClosed(False)

    if "--self-test" in sys.argv:
        # Run after packaging as well as from source, without modifying user settings.
        QStandardPaths.setTestModeEnabled(True)
        current = os.environ.pop("QT_QPA_PLATFORM", None)
        try:
            assert isinstance(list_windows(), list)  # also checks bundled native imports
        finally:
            if current is not None:
                os.environ["QT_QPA_PLATFORM"] = current
        ctrl = Controller()
        ctrl.start()
        app.processEvents()
        assert ctrl.overlays and ctrl.settings and ctrl.menu
        for overlay in ctrl.overlays:
            overlay._update(1 / 30)
            overlay.cfg["snowman_game"] = True
            overlay.snowman.parts = list(SnowmanGame.TARGETS)
            overlay.snowman.anchor_x = overlay.width() / 2
            assert not overlay.grab().isNull()
            overlay.close()
        ctrl.tray.hide()
        return 0

    # один экземпляр приложения
    shared = QSharedMemory("SnowfallSingleInstance")
    if shared.attach():
        QMessageBox.information(None, APP_NAME,
                                "Snowfall уже запущен — смотрите иконку в трее.")
        return 0
    shared.create(1)
    app._shared = shared  # держим ссылку, пока живёт приложение

    controller = Controller()
    app._controller = controller
    controller.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
