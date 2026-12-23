"""A branch of glass coral on a block of wood: the souvenir of the reef."""

import craft
import numpy as np


def sample(at, size):
    import reef

    from hf_blender.kit import material, stage

    branch = reef.staghorn(np.random.default_rng(5)).build("Glass branch", craft.principled("Red glass", "#FF6A6A", roughness=0.03, transmission_weight=1.0, ior=1.45)[0], True)
    branch.location, branch.scale = (at[0], at[1], at[2] + 0.28), (size,) * 3
    block = stage.box((at[0], at[1], at[2] + 0.15), (0.62, 0.62, 0.3), 0.03, "Block")
    block.data.materials.append(material.wood("#3B2618", 0.8, name="Ebony"))
