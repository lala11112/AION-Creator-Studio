import math
import random

import pygame

TITLE = '__TITLE__'
STAGE = __STAGE__   # 1: 한 번 점프 · 2: 2단 점프 · 3: 별 모으기
HUD = __HUD__       # the game's own words on the picture
NIGHT = __NIGHT__   # the stand-in for a Unity game wears a night sky
W, H = 960, 540
GROUND = 460
SPEED = 200.0
GRAVITY = 1800.0
JUMP = -620.0
SECOND_JUMP = -600.0
PLATFORM = pygame.Rect(450, 300, 210, 20)
STARS = [(200, 428), (545, 258), (722, 330)]
SKY = [(34, 30, 78), (48, 44, 104), (66, 60, 130)] if NIGHT else [(126, 198, 240), (150, 212, 244), (178, 226, 246)]
CLOUD = (96, 92, 164) if NIGHT else (255, 255, 255)
GRASS = [(74, 150, 138), (52, 118, 112)] if NIGHT else [(112, 196, 110), (84, 168, 92)]
BODY = (130, 232, 214) if NIGHT else (255, 190, 70)
INK = (26, 22, 56) if NIGHT else (38, 50, 86)
WORDS = (240, 240, 255) if NIGHT else INK


class Game:
    def __init__(self, scene=None):
        self.clouds = [[float(random.randrange(W)), random.randrange(50, 210), random.randrange(70, 130)] for _ in range(5)]
        self.x = 80.0
        self.y = float(GROUND)
        self.speed = 0.0
        self.jumps = 0
        self.held = False
        self.puffs = []
        self.stars = list(STARS)
        self.score = 0
        self.miss = 0.0
        self.clock = 0.0

    def land(self, height):
        self.y = float(height)
        self.speed = 0.0
        self.jumps = 0

    def update(self, dt, keys):
        self.clock += dt
        self.miss = max(0.0, self.miss - dt)
        for cloud in self.clouds:
            cloud[0] = (cloud[0] + 22 * dt) % (W + 260)
        if 'right' in keys:
            self.x += SPEED * dt
        if 'left' in keys:
            self.x -= SPEED * dt
        if self.x > W + 20:
            self.x = -20.0
            self.stars = list(STARS)
        if self.x < -20:
            self.x = W + 20.0
        pressed = 'space' in keys and not self.held
        self.held = 'space' in keys
        limit = 2 if STAGE >= 2 else 1
        if pressed and self.jumps < limit:
            self.speed = JUMP if self.jumps == 0 else SECOND_JUMP
            if self.jumps == 1:
                self.puffs = [[self.x + random.uniform(-18, 18), self.y, 0.0] for _ in range(6)]
            self.jumps += 1
        elif pressed:
            self.miss = 0.9
        before = self.y
        self.speed += GRAVITY * dt
        self.y += self.speed * dt
        over = PLATFORM.left - 16 < self.x < PLATFORM.right + 16
        if self.speed >= 0 and over and before <= PLATFORM.top <= self.y:
            self.land(PLATFORM.top)
        if self.y >= GROUND:
            self.land(GROUND)
        for puff in self.puffs:
            puff[1] += 40 * dt
            puff[2] += dt
        self.puffs = [p for p in self.puffs if p[2] < 0.45]
        if STAGE >= 3:
            for star in list(self.stars):
                if abs(self.x - star[0]) < 30 and abs(self.y - 22 - star[1]) < 32:
                    self.stars.remove(star)
                    self.score += 1

    def draw(self, screen):
        screen.fill(SKY[0])
        pygame.draw.rect(screen, SKY[1], (0, 150, W, 160))
        pygame.draw.rect(screen, SKY[2], (0, 310, W, 150))
        if NIGHT:
            pygame.draw.circle(screen, (250, 240, 190), (820, 96), 38)
            pygame.draw.circle(screen, SKY[0], (804, 86), 32)
        for x, y, size in self.clouds:
            left = int(x) - 130
            pygame.draw.ellipse(screen, CLOUD, (left, y, size, size // 2))
            pygame.draw.ellipse(screen, CLOUD, (left + size // 3, y - size // 5, size, size // 2))
        pygame.draw.rect(screen, GRASS[0], (0, GROUND, W, H - GROUND))
        pygame.draw.rect(screen, GRASS[1], (0, GROUND, W, 10))
        pygame.draw.rect(screen, (150, 104, 70), PLATFORM, border_radius=8)
        pygame.draw.rect(screen, GRASS[0], (PLATFORM.left, PLATFORM.top, PLATFORM.width, 8), border_radius=8)
        if STAGE >= 3:
            for star in self.stars:
                draw_star(screen, star, 15 + 2 * math.sin(self.clock * 6 + star[0]))
        for x, y, age in self.puffs:
            pygame.draw.circle(screen, (255, 255, 255), (int(x), int(y)), max(2, int(9 - age * 18)))
        body = pygame.Rect(0, 0, 44, 44)
        body.midbottom = (int(self.x), int(self.y))
        pygame.draw.rect(screen, BODY, body, border_radius=10)
        pygame.draw.rect(screen, INK, body, width=3, border_radius=10)
        pygame.draw.circle(screen, INK, (body.right - 13, body.top + 16), 4)
        pygame.draw.circle(screen, INK, (body.right - 27, body.top + 16), 4)
        if not HUD:
            return
        if self.miss > 0:
            text(screen, '한 번밖에 못 뛰어요!', (W // 2, 112), size=30, color=WORDS, center=True)
        text(screen, TITLE, (28, 20), size=28, color=WORDS)
        if STAGE >= 3:
            label = f'모은 별 {self.score}개'
        elif STAGE == 2:
            label = '2단 점프'
        else:
            label = '점프 1번'
        text(screen, label, (W - 150, 22), size=26, color=WORDS)
        if STAGE >= 2:
            for i in range(2):
                color = BODY if i >= self.jumps else (150, 150, 180)
                pygame.draw.circle(screen, color, (W - 190 - i * 26, 40), 9)


def draw_star(screen, center, radius):
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        reach = radius if i % 2 == 0 else radius * 0.45
        points.append((center[0] + reach * math.cos(angle), center[1] + reach * math.sin(angle)))
    pygame.draw.polygon(screen, (255, 214, 64), points)
    pygame.draw.polygon(screen, (214, 150, 30), points, width=2)


def demo(scene, t):
    keys = {'right'}
    lap = t % 5.0
    if 1.2 <= lap < 1.3 or 1.5 <= lap < 1.6:
        keys.add('space')
    return keys
