# Water at the door

**The question: the bulletin says "8.62 m at Austerlitz". What is that in my street?** One corner near the Gare de Lyon in Paris, at four levels of the Seine, seen from the pavement and from the air.
Eight pictures in HD: **2m36s and $0.11**; $0.39 with all the drafts.

![The same corner at four levels, with a person of 1.70 m and a striped pole](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/uses/flood-v1.jpg)

**This is not a hazard map.** The official one is the [State's](https://www.vigicrues.gouv.fr/). Say so next to every picture.

## Where it is right, and where it is wrong

| Check | Result |
|---|---|
| The water line, read back from the finished pictures | 34.03, 34.53 and 35.02 m, for 34.04, 34.54 and 35.02 asked |
| The water of 1910 against the plate surveyed on this corner | 4 cm apart |
| Depth at 4 surveyed marks in streets, this one included | from 0.05 to **0.3 m wrong** |
| Depth at 2 marks on the quay wall | **wrong**: 3.05 m for 0.79, and 1.41 for 0.82 |
| Flooded streets against the State's own study, at 8.12 to 9.10 m | we flood 73 to 95% of what it floods; 15 to 22% of ours is dry for it |
| The same at 7.19 and 7.58 m | **wrong**: 80 to 100% of what we flood stays dry |

Our water is a flat sheet that goes wherever the ground is lower and joined to the river. Quay walls and low walls hold a middling flood back, and the ground data do not contain them.
So it can say "how high here, in a very large flood". It cannot say whether a street floods in a smaller one.

**Measured**: ground, roofs, the level, the plate. **Assumed**: flat and still water. **Drawn for scale**: the door, the person of 1.70 m, the blank fronts. **Left out**: walls, pumps, sewers, cellars, current, bridges, and one tree in front of the camera.
One street of one city: it was not tried elsewhere.

## Make it

```bash
pip install numpy scipy shapely affine pyproj rasterio pillow
./fetch.sh data && python marks.py data          # open data, no account needed
python prepare.py data city.npz                  # about a minute on a laptop
hf scene image water_at_the_door.py --assets city.npz --vary level=6.10,8.12,8.62,9.10 --camera all --draft
```

`check.py` reads the water back from the finished pictures, `check_official.py` compares with the zones of the State.

## Data

| | Source | Terms |
|---|---|---|
| Ground and roofs, 0.5 m | [IGN LiDAR HD](https://geoservices.ign.fr/lidarhd) | Licence Ouverte |
| Outlines of buildings | [IGN BD TOPO](https://geoservices.ign.fr/bdtopo) | Licence Ouverte |
| Trees | [Ville de Paris](https://opendata.paris.fr/explore/dataset/les-arbres/) | ODbL |
| Zero of the gauge, level of 1910 | [Ville de Paris](https://www.paris.fr/pages/crues-5472) | public page |
| Surveyed marks of 1910 | [Repères de crues](https://www.reperesdecrues.developpement-durable.gouv.fr/) | Licence Ouverte 2.0 |
| Depth zones, for the check only | VIGINOND, on data.geopf.fr | Licence Ouverte |
