from dataclasses import dataclass
from enum import StrEnum


class CardShape(StrEnum):
    CHIP = "chip"
    TICKET = "ticket"
    CAPSULE = "capsule"
    LEAF = "leaf"
    POSTAL = "postal"


class CardColor(StrEnum):
    MAGENTA = "magenta"
    CYAN = "cyan"
    LIME = "lime"
    ORANGE = "orange"
    VIOLET = "violet"
    GRAPHITE = "graphite"


class CardFinish(StrEnum):
    HOLO = "holo"
    GRID = "grid"
    WAVES = "waves"
    PLAIN = "plain"


class CardIcon(StrEnum):
    RUBRO = "rubro"
    LOGO = "logo"
    CUP = "cup"
    SCISSORS = "scissors"
    FORK = "fork"
    COMB = "comb"
    HEART = "heart"
    BALL = "ball"
    BAG = "bag"
    STAR = "star"
    PAW = "paw"
    TOOTH = "tooth"
    FLOWER = "flower"
    PIZZA = "pizza"
    BURGER = "burger"
    BREAD = "bread"
    ICECREAM = "icecream"
    BEER = "beer"
    CAR = "car"
    WRENCH = "wrench"
    BOOK = "book"
    DUMBBELL = "dumbbell"
    CROWN = "crown"
    BOLT = "bolt"
    GEM = "gem"
    MUSIC = "music"
    CAMERA = "camera"


@dataclass(frozen=True, slots=True)
class CardDesign:
    shape: CardShape = CardShape.CHIP
    color: CardColor = CardColor.MAGENTA
    finish: CardFinish = CardFinish.HOLO
    icon: CardIcon = CardIcon.RUBRO
    phrase: str = ""
