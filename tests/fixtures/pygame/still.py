import pygame

TITLE = '멈춘 게임'


class Game:
    def __init__(self, scene=None):
        self.box = pygame.Rect(400, 220, 160, 100)

    def update(self, dt, keys):
        pass

    def draw(self, screen):
        screen.fill((30, 30, 50))
        pygame.draw.rect(screen, (200, 120, 220), self.box)


def demo(scene, t):
    return set()
