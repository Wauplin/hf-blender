import at_film
import at_fleet
import at_price
from world import World


def build(ctx):
    world = World(ctx, "fleet")
    at_price.build(world)
    at_fleet.build(world)
    at_fleet.flying(world)
    at_film.build(world)
