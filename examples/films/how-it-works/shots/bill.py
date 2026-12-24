import at_bill
import at_change
import at_film
from world import World


def build(ctx):
    world = World(ctx, "bill")
    at_film.build(world)
    at_bill.build(world)
    at_change.build(world)
    world.strip()
