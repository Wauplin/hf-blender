import at_bill
import at_change
import at_film
import at_fleet
import at_price
import at_title
import at_write
from world import World


def build(ctx):
    world = World(ctx, "loop")
    for place in (at_write, at_price, at_fleet, at_film, at_bill, at_change, at_title):
        place.build(world)
    world.strip()
