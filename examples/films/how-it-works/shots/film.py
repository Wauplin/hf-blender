import at_bill
import at_film
import at_fleet
from world import World


def build(ctx):
    world = World(ctx, "film")
    at_fleet.build(world)
    at_fleet.flying(world)
    at_film.build(world)
    at_bill.build(world)
    world.strip()
