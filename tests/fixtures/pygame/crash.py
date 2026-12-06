import pygame

TITLE = '터지는 게임'


class Game:
    def __init__(self, scene=None):
        self.x = 0

    def update(self, dt, keys):
        self.x = 1 / 0

    def draw(self, screen):
        pygame.draw.rect(screen, (255, 0, 0), (self.x, 0, 10, 10))


def demo(scene, t):
    return {'right'}
