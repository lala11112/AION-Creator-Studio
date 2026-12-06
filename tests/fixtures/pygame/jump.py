import random

import pygame

TITLE = '점프 게임'
SKIES = [(46, 52, 96), (36, 104, 92), (112, 52, 84), (84, 70, 30)]
GROUND = 440


class Game:
    def __init__(self, scene=None):
        number = scene['number'] if scene else 0
        self.sky = SKIES[number % len(SKIES)]
        self.stars = [(random.randrange(960), random.randrange(300)) for _ in range(30)]
        self.x = 120.0
        self.y = float(GROUND)
        self.speed = 0.0

    def update(self, dt, keys):
        if 'right' in keys:
            self.x = (self.x + 240 * dt) % 960
        if 'left' in keys:
            self.x = (self.x - 240 * dt) % 960
        if 'space' in keys and self.y >= GROUND:
            self.speed = -620.0
        self.speed += 1800 * dt
        self.y = min(GROUND, self.y + self.speed * dt)
        if self.y >= GROUND:
            self.speed = 0.0

    def draw(self, screen):
        screen.fill(self.sky)
        for star in self.stars:
            pygame.draw.circle(screen, (255, 244, 200), star, 2)
        pygame.draw.rect(screen, (96, 200, 120), (0, GROUND, 960, 540 - GROUND))
        body = pygame.Rect(0, 0, 48, 48)
        body.midbottom = (int(self.x), int(self.y))
        pygame.draw.rect(screen, (255, 206, 84), body, border_radius=10)
        pygame.draw.circle(screen, (40, 40, 40), (body.right - 12, body.top + 16), 5)
        text(screen, TITLE, (480, 48), size=44, center=True)


def demo(scene, t):
    keys = {'right'}
    if t % 1 < 0.1:
        keys.add('space')
    return keys
