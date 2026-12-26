# A 3D object from a photo or a sentence, and its motion

**First ask: is it quicker to model?** A box, a bottle, a phone, a logo, glass, something that opens, an exact size: write it in Python. Toys, animals, plants, tools, furniture, characters: make it.

```bash
hf blender asset make lamp.jpg                        # 4 takes in one Job: assets/lamp/lamp.glb + takes.jpg
hf blender asset make "a red tin toy robot, arms stretched out to the sides, legs apart" --name robot
hf blender asset make lamp.jpg chair.jpg plant.jpg    # several at once: one Job. --takes 1 when 4 of each are too many
hf blender asset make --name lamp --use take-2        # another take, free, no Job
```

1. **Open `takes.jpg`**: the takes side by side, front above, back below. The backs are invented, and no warning tells you that one is bad: look for smears, torn patches, colours of the front that leak behind. Choose (`assets pick`), tell the user which one and why, and give them the link of `takes.jpg` so that they can choose another. The suggested take only measures best. All backs bad: keep the camera in front, or the same command again for 4 more. Wrong object from a sentence: change the words.
2. Photo (JPG or PNG, not HEIC): three quarters, whole, alone, soft light, 300 pixels or more. A sentence: object, material, colours, pose; no light, no camera.
3. **A character that will move: arms away from the body, legs apart, hands empty.** Arms that hang down in the picture are drawn again by itself; heed the warning when that fails. Say what it is made of: "robot", "tin" or "wooden" give a body that stays stiff, "plush" one that bends.
4. About 3 minutes and $0.16 for 4 takes; `--takes 1` saves 45 s and $0.05. Tell the user the wait, work on the scene meanwhile with a simple stand-in.

```python
lamp = kit.asset.load(ctx.asset("lamp"), height=0.4, at=(0, 0, 0.75), facing=20)   # it has no real size: give the height. facing: degrees
```

## Motion

```bash
hf blender asset animate robot --motion "walks in and waves"      # prints the scene lines: paste them. Open motion.jpg
```

| Subject | Ask | Expect |
|---|---|---|
| two arms, two legs | walk, run, sneak, jump, wave, dance, cheer, bow, point, clap, talk, sing | good. Another sentence: only simple, large movements |
| animals on legs | walk, trot, run, sneak | very good |
| animals, soft toys | sit down, stretch, shake itself | very good, on the spot, 5 minutes and $0.23 |
| things without legs | dance, hop, nod, spin, sing | always works, by code: no command needed, see below |
| fish, birds, cars | swim, fly, drive | good |

It counts the legs of the mesh and says "I take it for ...": wrong? `--subject "a toy robot standing on two legs"` wins. Interrupted: the same command takes the result, free. All in code, on any asset, no Job:

```python
kit.asset.groove(lamp, ctx.beats)          # dances on the beats of the film's music
kit.asset.sing(lamp, ctx.words)            # nods and stretches on the words of a voice or a song. No mouth
kit.asset.hop(lamp, ctx.beats)             # jumps on the spot
kit.asset.spin(lamp, 160, 190)             # one turn between two frames
kit.asset.play(robot, "dance")             # a clip of a robot that went through `animate`; [(101, "idle"), (160, "wave")] for several
```

Read the head of `kit/asset.py` for their arguments. The GLB is part of the film: keep it, the same seed does not make it again.
All of it, the models, another model: [assets.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/assets.md). The user checks the licence of the models for their use.
