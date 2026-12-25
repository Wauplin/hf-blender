# hf-blender studio: design note

**For whom.** Someone whose agent made videos or pictures overnight. Three questions, in this order: *what did I get? what did it cost? what can I throw away?*

**Idea: the cutting room.** Films and pictures are the interface, numbers are their captions. Dark is the projection booth, light is the light table.
One accent, the yellow of a tungsten lamp, marks what is selected or playing; red only ever means deletion. Wide letters for titles, like credits.
The signature is the **reel**: each project has one thin bar with everything it stores. Kept is solid, what a cleanup would free is hatched. The same
bar is on the card, in the project and in the cleanup, so "what would go" always has the same look.

**Screens**

| | Answers | Shows |
|---|---|---|
| Landing, signed out | what is this, can I trust it | the official sign-in button, what you get, what it asks for, how to install hf-blender. No sample data: the interface is for your own films |
| Home | what do I have | films, pictures, assets and songs (each counted apart), spend, storage, what can be freed; what runs now; posters that play on hover, up to three takes side by side for a project of pictures, up to three assets, or the first words of a song; search, sort, filters |
| Project | is it good, what did it take | player with formats, versions, side by side; cost split; runs with estimate against actual; shots with s/frame and price; stills; storage; source; commands. A draft has its own side of the player, a mark on the picture and a dashed edge: it is never a version, never counted as a film. The shots of a run at work, one by one as they arrive |
| Pictures of a project | is it good, which one do I take | the page opens on them when there is no film, else they come after it. Previews, never the full files. **A take is one line**: the same variant, camera and moment, in all its sizes, at one height; takes with one size share a line. A name says only what differs. A newer draft has its own side and a dashed edge, and is never counted. One picture alone: arrows, swipe, full size (one pixel for one pixel), download, settings, earlier versions behind a sliding edge. Transparent: on a checkerboard |
| Assets of a project | is it good, can it move, how do I use it | one tile per asset: its front, cut from the preview sheet only when the real size of the picture says it is a sheet of 3 by 2, else the whole picture. Warnings are counted on the tile. Open one: its sides, its moves, the file itself in 3D, the picture it was made from; its takes, with the command that chooses another; the lines to write in a scene |
| Songs of a project | which take do I keep | all takes on one time scale: words, sections, beats. One player: change takes while it plays and the next one goes on from the same second. The words light up as they are sung, and a word nobody heard is struck out. Style, tempo, price, and the lines for `film.toml` |
| Clean up | what goes, what do I lose | three levels in plain words, exact files, GB freed, price to render it again, held confirmation, progress, report |
| Live | what is burning money | active runs, progress, spend, finished shots to watch; stop, once Jobs access is given. Jobs are found by the label `hf-blender=1`, and named by `project`, else `group` |

**Rules for deletion** (`src/hf_blender/cleanup.py` and `js/plan.js`, the same cases test both)

1. Allow list: only frames, engine copies, `out/` of tests, simulation results. A file we do not recognise is shown as "not managed" and stays.
2. Never proposed by a level: films, finished pictures, `run.json`, source, `PROJECT.md`, audio, assets, `latest/`, `source/`. Earlier versions are a separate choice.
   So are the other takes of assets and songs (`takes_unused`): offered only when the chosen take has its own copy in the project, which stays with all its files.
   A run of pictures is current while it is the last to show one of them, by name. Films and pictures never replace each other.
3. Frames that are the only result (a render without video, an unreadable run) stay, and so does what somebody's own command wrote (kind `run`).
   A draft (kind `draft`) goes with the tests, once a later film shows all its shots, or all its pictures were made for good. So does work newer than the last film.
4. Refused: a run or bake that may be live, a file written in the last 5 minutes.
5. List again just before deleting. Delete only what is in the preview **and** in the new plan, under `<project>/`, in batches of 1,000, then list again and report.
6. Say the loss in dollars, from the recorded seconds per frame. Unknown is written "unknown", never 0.

**Permissions, one at a time.** Sign-in asks to read. Write is asked in a popup when you clean, kept in memory, forgotten when the page closes.
Jobs access also allows starting paid jobs, so it is optional: progress and spend are read from `state.json` in the bucket.

**Untrusted content.** The page holds a token, and a bucket holds files that agents wrote. No `innerHTML`: text nodes only. Strict CSP, Trusted Types, no third-party script.
A GLB is read by our own small viewer (`js/mesh.js`, WebGL2): every offset is checked against the size of the file, a picture inside it is decoded by the browser, and an address
inside it is never followed. It shows the still model, not its moves. `asset.json`, `song.json` and `captions.json` are read field by field (`js/makes.js`): a wrong type is left out.
Nothing private is written to disk, except a cache of `run.json` in the browser, erased at sign-out.

**Why no framework.** Plain ES modules, no build: what you read in `studio/` is what is served.

**What the Hub's API taught us**

- `tree/<folder>` is a prefix: `film` also lists `film-2`. The final slash is sent as `%2F`. At the root there is no slash: `tree/` answers with a redirect that has no CORS header.
- Pages come one after the other (5,000 files each). Large folders are cut in ranges with `startAfter`: 171,374 files in 9 s instead of 32 s.
- `<video>` cannot send a token. One request for the first byte gives an address of the CDN, signed for about an hour, that a tag can stream.
  `<audio>` is the same, one tag per take. When the address is too old, the page asks for another and goes on from the same second.
