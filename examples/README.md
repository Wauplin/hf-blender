# Examples

Decisions first, then pictures and films made for the pleasure of it. Every folder has its code, its price and its limits.
Copy the nearest one, or give its address to your agent.

## To decide something

| The question | What was compared | |
|---|---|---|
| **[Will the wheelchair turn?](places/README.md#a-bathroom-and-a-wheelchair)** | a small bathroom: today, a shower and a cabinet instead of the bath, neither of them | invented room, wanted sizes from a French rule |
| **[Can we pass each other in the kitchen?](places/README.md#a-kitchen-for-two)** | an L, or two lines that face each other, with the oven open | invented room; sizes of bodies and oven are assumed ranges, so one answer is only "close" |
| **[Does the driver see the child in time?](places/README.md#a-crossing-and-a-child-behind-a-van)** | five versions of a crossing, seen by the driver | invented street, checked by a second program |
| **[How much shade will the trees give, and when?](places/README.md#a-square-in-july)** | five versions of a square in Paris, hour by hour | open data, invented plans, checked on an aerial photo |

The shortest one to copy is [a yard and its wall](places/yard/yard.py): 40 lines, the sun of one day, the shade in %.

## To explain, or to teach a machine

| | What you get | What we checked |
|---|---|---|
| **[A manual without words](manual)** | steps, exploded view, what a release changed, from the CAD file of a real part | sizes, and that each part can get in. Nobody has built from it yet |
| **[Training pictures with exact labels](labels)** | 2,000 pictures of six parts, with 6,720 boxes | the boxes, and a detector on 350 real photos |
| **[Water at the door](flood)** | what a river level means at one street corner | the water of 1910, and where our water is wrong |

## Pictures

Invented products and scenes. No downloaded model, no texture file: [code, commands, prices](images).

| | |
|---|---|
| <a href="images"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-tomato-16x9.webp" width="380" alt="A red pocket radio on red steps, with shadows of palm leaves"></a><br>**[Radio](images/product/radio.py)**, three colours in three formats, 4K: 9 pictures, 1m08s, $0.46 | <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/book-nook-8k.png"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/book-nook.webp" width="380" alt="A lamplit alley in a wooden box between old books"></a><br>**[Book nook](images/miniature/book_nook.py)**, in 8K: 2m07s, $0.14 |
| <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/tide-a3.png"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/tide.webp" width="242" alt="A poster of cut paper: a boat, a low sun, a whale"></a><br>**[Poster](images/poster)**, A3 at 300 dpi: 1m12s, $0.09 | <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/echeveria-square.png"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/echeveria.webp" width="242" alt="A succulent in a stoneware pot, without background"></a><br>**[Cut-out](images/cutout/echeveria.py)**, with its shadow: 35 s, $0.05 |

## Films

Click for the film. Time and price are those of the last render, read back from the Jobs API; with all its tests, a film costs 2 to 10 times more.

| | |
|---|---|
| <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.jpg" width="380" alt="Five versions of the same street, seen by the driver"></a><br>**[Three questions](films/three-questions)**, 70 s: a bathroom, a crossing, a square, and the numbers that answer: 4m40s, $4.59 | <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/paper-plane/paper-plane-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/paper-plane/paper-plane-v1-highlight.webp" width="380" alt="A paper plane crosses a neon city, a canyon and a sea of clouds"></a><br>**[Paper Plane](films/paper-plane)**, 40 s, a loop through seven worlds |
| <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/how-it-works/how-it-works-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/how-it-works/how-it-works-highlight-v1.webp" width="380" alt="A paper boat sails through a paper world"></a><br>**[How it works](films/how-it-works)**, 39 s with a voice: 2m52s, $0.18 | <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/readme/first-film-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/readme/first-film-1.webp" width="380" alt="A small totem builds itself, then a garden of them"></a><br>**[The film of `hf scene init --film`](../src/hf_scene/film/templates/totem)**, 10 s, yours to change: 1m50s, $0.37 |
| <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/social-ad/solzu-cycles-9x16-v2.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/social-ad/solzu-highlight-v2.webp" width="380" alt="A can of citrus drink slams into a pool of juice"></a><br>**[An ad](films/social-ad)** for a drink that does not exist, 14 s in three formats: 5m27s, $1.47 | <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/space-museum/space-museum-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/space-museum/space-museum-v1.webp" width="380" alt="A museum of space: a ringed planet hangs in a hall, a helmet reflects the Earth"></a><br>**An invented museum of space**, 15 s, made by an agent that had only read our page: 3m12s, $0.92 |

## Loops and building blocks

| | |
|---|---|
| <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/loops/daylight-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/loops/daylight-1.webp" width="380" alt="Glass tubes of light: hours of daylight in nine cities"></a><br>**[Daylight](loops/daylight.py)**, a chart in glass: 9m11s, $0.27 | <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/loops/marbles-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/loops/marbles-1.webp" width="380" alt="Marbles bounce on the beat"></a><br>**[Marbles](loops/marbles.py)**, rigid bodies: 2m59s, $0.08. [All five loops](loops/README.md) |
| <a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/v2/transitions.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/v2/transitions-preview.webp" width="380" alt="Twelve transitions"></a><br>**[Every transition](transitions)**, 25 s: 4m41s, $0.92. New post-production only: 64 s, $0.001 | **[Text styles](text-styles)**: titles, captions, lists.<br>**[Heavy scenes](../benchmarks/scenes)**: an interior, glass, fog, to measure the price of a second |

`FRICTION.md` next to an example lists what went wrong while it was made.

## And one for fun

<a href="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/generate/monday-lamp-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/generate/monday-lamp-v1.webp" width="380" alt="A brass lamp on a desk dances and sings about Mondays"></a><br>**A lamp sings about Monday**, 43 s: 1m47s, $1.65. The [lamp](../docs/assets.md) was made from a sentence, the [song](../docs/songs.md) from its words, for $0.20
