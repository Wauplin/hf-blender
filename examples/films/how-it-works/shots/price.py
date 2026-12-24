import at_fleet
import at_price
import at_write
from world import World


def build(ctx):
    world = World(ctx, "price")
    at_write.build(world)
    at_price.build(world)
    at_fleet.build(world)
