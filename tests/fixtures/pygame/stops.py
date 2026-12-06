import pygame

TITLE = '서는 게임'


class Game:
    def __init__(self, scene=None):
        self.x = 100.0

    def update(self, dt, keys):
        if 'right' in keys:
            self.x += 120 * dt

    def draw(self, screen):
        screen.fill((20, 40, 60))
        pygame.draw.rect(screen, (240, 180, 60), (int(self.x), 300, 40, 40))


def demo(scene, t):
    return {'right'} if t < 2 else set()
