# Ten Seconds

See what a strong earthquake does to your own room before it happens, and whether making it safer changes what lands on your bed.

In an earthquake, much of the harm comes from what falls on you: televisions, shelves, picture glass. Ten Seconds takes a photo of a room, simulates ten seconds of strong shaking with a world model, then simulates it again after the room has been made safer, so the difference is something you can watch.

Built at the IFM PAN 2 World Model Build Day (December 13, 2026) on **FastPAN2**, served by **Reactor**.

## What we found on three rooms

Each room is shaken three times as it is and three times after the simulated rearranging: a low, a medium and a high magnitude quake, ten seconds each. Low, medium and high are strengths described to the video model, not measured magnitudes.

| Room | As it is: something heavy hit the bed | After rearranging |
|---|---|---|
| Sample bedroom (bookcase by the bed, picture over the pillow, TV on a dresser) | In none of the three. At high magnitude the books and the top of the bookcase fell to the floor | High only: the TV came off the dresser, although that video was told it was strapped |
| Crowded bedroom (loaded shelf, mirror and speakers over the pillows, packed bookcase, suitcases on the wardrobe) | Medium and high (books from the shelf over the bed, a suitcase) | In none of the three |
| An uploaded room photo (trophies and books on shelves over the bed, bins on tall cabinets, a bicycle) | Medium and high (books, trophies) | Medium only: light books from the top shelf. Clear at high |

**Nothing leaves the room.** The advice keeps every thing in the room and usable: each item is either moved to a named safer spot ("books on the bottom two shelves of the same bookcase", "the picture on the wall by the door") or stays where it is and gets fixed there (a safety strap on the television, straps into a wall stud for the bookcase, museum putty under a lamp). The simulated rearranging follows the same rule.

**Things nobody moved count the same on both sides.** The two videos of a quake are separate runs of a generative model, so an untouched lamp can land on the bed in one and behind it in the other by chance. A thing that was rearranged is counted as it behaved in the video of the rearranged room; a thing that was not, including one only slid a little on the same surface, is counted as it behaved in the video of the room as it is. It still appears under "what is still left to do" if it reached the bed in either video. In the crowded bedroom this set aside books from the bookcase and a floor lamp that reached the bed only in the second high-magnitude video.

**Every listed thing is checked in every video.** Beside "did anything heavy reach the bed", the judge says for each thing on the list whether it stayed, shifted (slid, tilted or shed some of what was on it) or fell. In the crowded bedroom's high magnitude quake, 2 of 8 things fell and 2 shifted as it is; after rearranging none fell and 2 shifted.

**The second video is told what is fastened.** Straps, mounts and putty cannot be seen in a photo, so the instruction for the rearranged room adds one sentence naming the things that have been fastened and what holds them. That video shows what happens if the fastening holds; it does not test the fastening. The model does not always obey: the sample bedroom's TV still came off its dresser.

One video per magnitude and side is a demonstration, not a measurement: chance still moves a single video. The earlier version ran five quakes of one strength per side; those results are kept beside each room as `run.same-strength.json`.

## Where it broke

- **The first judge threw out too much.** It gave one verdict per clip and rejected the whole clip if anything in the room glitched: 5 of 10 clips in each example, and all 10 for an uploaded photo of the same crowded room. Looking at those clips, the books plainly land on the bed. The judge now assesses each object separately (step 3 below); on that uploaded room all 10 clips count, with a hit in 5 of 5 before and 4 of 5 after. The first judge's verdicts are kept in `results/*/run.judge-v1.json`. Both example rooms were re-judged with the new method on December 13, 2026, which took the clips left out from 10 of 20 down to 5 of 20.

- **Some videos cannot be read, so they are made again.** In the five-quake version 5 of 20 clips were left out, mostly because the bed itself changed shape. Now a video the judge cannot read is remade with another seed, three tries at most. When all three tries of one high-magnitude quake bent the bed, the instruction gained one line (the walls, floor, ceiling and the bed keep their shape and place), used on both sides of that quake; new rooms use it for every quake.
- **The rearranging video never does everything.** In all three rooms none of the three tries made every change, and some things vanished instead of moving (a lamp, a suitcase, a pair of shoes). The try that did the most is used, and the app says what it left in place.
- **Twenty seconds was worse.** On 20-second clips the judge found 7 or 8 visual errors in every clip (a television turning into a tray, a picture falling and then rising back up the wall) and rejected most of them (all six on the first pass, four of six on a more lenient second pass). Most of what falls has fallen by the eighth second, so we shortened the quake.
- **Straps cannot be tested.** The most important real fix is strapping furniture to the wall. That is invisible in a photo, so the second video is only told which things are fastened, and sometimes shows one coming loose anyway.
- **The rewriter decides the outcome.** Our instruction only describes the shaking. FastPAN2 rewrites it into a detailed caption after looking at the picture, and that caption says what falls. We show it in full for every clip.

Every rejected clip is kept in `results/failures.jsonl` with the judge's reason.

## How it works

1. **Analyse.** A vision model names where a person would be (the bed, the sofa), lists what could fall on them, and says where in that room each thing should be kept instead, with a few rules for arranging the room.
2. **Simulate.** FastPAN2 continues the photo as a 10-second clip of shaking, three times: low, medium and high magnitude.
3. **Judge.** A vision model compares the frames and lists each thing that ends up on the bed, one object at a time: where it was in the photo, whether it is heavy, and whether it can be traced from its starting place. Fixed code then settles the clip. It counts as a hit when at least one heavy, traced object reaches the bed. Objects that appear from nowhere are ignored. A clip is left out only when the camera or the bed changes, no shaking is visible, or the only heavy things on the bed have no source.
4. **Decide.** FastPAN2 simulates a person making the room safer. The last frame of that clip becomes the new starting picture, and the same three quakes are run again. A last step writes the result in plain words: what happened at each magnitude, what is still left to do, and how far to trust it.

## What makes the comparison fair

- **The instruction never states the outcome.** It describes only the shaking. FastPAN2's own prompt rewriter looks at the picture and writes a detailed caption, and that caption is where the model decides what the shaking does. We show it in full for every clip.
- **Same shaking on both sides.** The "before" and "after" videos of a quake get the same description of the shaking. The "after" video starts from the rearranged picture and is also told which things have been fastened. Things nobody moved or fastened are counted the same on both sides.
- **Every clip is inspectable.** The page shows the caption the model wrote for itself, the seed, the generation id and each check.
- **Failures are kept.** Rejected clips and steps that did not run cleanly are logged to `results/failures.jsonl` and shown on the page.

The judge's checks follow IFM's six dimensions of physical intelligence: causal coherence, physical consistency, entity persistence and viewpoint stability are each scored per clip.

## Use it

```bash
python3 -m venv .venv && .venv/bin/pip install requests anthropic pillow
cp .env.example .env    # then add REACTOR_API_KEY and ANTHROPIC_API_KEY
.venv/bin/python serve.py   # open http://localhost:8765
```

`ffmpeg` must be installed.

The app has three screens, and the same bar on every one: Home, Example rooms (the two generated examples only), My rooms (every photo you have added), How to use, Add a photo.

1. **Add a photo.** Choose or drag a photo of your room, or open one of the examples.
2. **Wait a few minutes.** A progress list shows the four steps as they run.
3. **Your result, in three steps.** *Watch the quake*: pick low, medium or high magnitude and play the room as it is beside the rearranged room. *How to arrange*: each hazard marked on your photo, with where it goes or that it stays, how to fix it there, and a tick box. *What it means*: in plain words, what happened at each magnitude, what is still left to do and how sure you can be, with the technical record folded underneath.

**What a run costs.** Each video judged is one paid call to the vision model, about $0.055 at the time of writing; a new room is roughly a dozen calls. Every call is logged with its tokens and estimated cost in `results/usage.jsonl` (`.venv/bin/python run.py spend` adds it up), and extra tries stop once a room's estimate passes `TEN_SECONDS_BUDGET` (default 1.50 US dollars). Video generation on Reactor is billed separately. `run.py replan --name ROOM` brings a room up to date and only makes what is missing; `--recount` counts existing videos again without making any.

**What happens to your photo.** The app runs on your own computer and listens only there. The photo is re-saved without its location and camera metadata, kept in `photos/uploads/`, and sent to two services to make the simulation: Reactor (FastPAN2, for the video) and Anthropic (Claude, to read the picture). One run is 11 or more video generations and about 14 vision calls.

The same pipeline runs from the command line: `.venv/bin/python run.py full --photo photos/your-room.jpg --name my-room`.

## Layout

| Path | What it is |
|---|---|
| `run.py` | The pipeline and command line |
| `fivefeet/reactor.py` | FastPAN2 client: upload, submit, poll, download |
| `fivefeet/vision.py` | Hazard analysis, fix check, clip judge, the unmoved-things rule and the plain-language summary |
| `fivefeet/media.py` | Photo cropping and frame sampling |
| `index.html`, `serve.py` | The app's page, and the local server that takes a photo and starts a run |

## What this is not

A preparedness simulation, not a structural or safety assessment. A simulated future is one plausible outcome from a generative model, not a prediction, and it does not replace advice from a qualified professional. The sample rooms are generated by FastPAN2 from text descriptions and are not real places.
