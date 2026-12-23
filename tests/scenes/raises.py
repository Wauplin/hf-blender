"""Test scene: build() raises."""


def build(ctx):
    radius = ctx.params["radius"]  # KeyError unless --params '{"radius": 1}'
    print(radius)
