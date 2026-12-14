# Brace

**Know what falls. Fix it first.** See what an earthquake does to your own room, and how to arrange it so less lands on your bed.

You add one photo. Brace simulates a low, a medium and a high magnitude quake in that room, tells you what to move or fasten, then runs the same quakes on the rearranged room so you can watch the difference.

Built by Aryan Gwalani at the IFM PAN 2 World Model Build Day (December 13, 2026) on **FastPAN2**, served by **Reactor**.

## What it looks like

| The photo | High magnitude, as it is | Same quake, after rearranging |
|---|---|---|
| ![A crowded bedroom](docs/img/photo.jpg) | ![Suitcases in the air and the wardrobe tipping toward the bed](docs/img/before-high.jpg) | ![The bed is clear](docs/img/after-high.jpg) |

Every risky thing is marked on your photo, with where it goes or how to fix it where it stays. Nothing has to leave the room.

![The app's "How to arrange" step](docs/img/arrange.png)

## How it works

1. **Analyse.** A vision model finds where a person would be, lists what could fall on them, and says where each thing should go or how to fasten it.
2. **Simulate.** FastPAN2 continues the photo as three 10-second videos: low, medium and high magnitude.
3. **Judge.** The vision model checks every listed thing in every video (stayed, shifted or fell) and whether anything heavy landed on the bed.
4. **Rearrange and repeat.** FastPAN2 simulates the room being rearranged, the same three quakes run again, and the result is written in plain words.

## How it uses IFM PAN 2

PAN 2 does all the simulating, through **FastPAN2** on Reactor's Generations API, and it is used in two different ways:

- **As the earthquake.** FastPAN2 continues the photo as a 10-second video for each magnitude. The prompt only describes how hard the building shakes; PAN 2 decides what slides, tips and falls.
- **As the person rearranging.** FastPAN2 also simulates the room being rearranged. The last frame of that video becomes the starting picture for the second round of quakes.

One room is 7 or more FastPAN2 videos: three quakes, one rearranging video, three quakes again. A video the judge cannot read (the bed bends, the camera drifts) is remade with another seed.

## Tech stack

| Part | What does it |
|---|---|
| World model | IFM PAN 2 (FastPAN2), image to video, served by Reactor |
| Vision and language | Claude Opus 5.5: reads the photo, judges every video thing by thing, writes the plain-language result |
| Pipeline | Python (`run.py`), `ffmpeg` and Pillow for frames |
| App | One HTML page with plain JavaScript, served by a small Python server |

## Results on three rooms

Quakes (out of 3) in which something heavy hit the bed:

| Room | As it is | After rearranging |
|---|---|---|
| Crowded bedroom (generated) | 2 | 0 |
| An uploaded room photo | 2 | 0 |
| Tidy sample bedroom (generated) | 0 | 0 |

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install requests anthropic pillow
cp .env.example .env    # then add REACTOR_API_KEY and ANTHROPIC_API_KEY
.venv/bin/python serve.py   # open http://localhost:8765
```

`ffmpeg` must be installed. The repo holds the code only; add a photo to make your first room.

Your photo stays on your computer, except that it is sent to Reactor (for the video) and Anthropic (to read the picture).

## Limits

- **AI-made videos show what could happen, not what will.** Low, medium and high are strengths described to the video model, not measured magnitudes.
- **One video per quake.** Chance still moves a single result, so this is a demonstration, not a measurement.
- **Straps are told, not tested.** A strap cannot be seen in a photo, so the second video is told which things are fastened. It shows what happens if they hold. A second-round video in which a fastened thing came loose anyway is remade (this happened twice in the three rooms), and the rejected video stays on the record.
- **Things nobody moved count the same on both sides,** so luck is not mistaken for progress.
- Videos the judge cannot read are remade (three tries at most), and every rejected one is logged in `results/failures.jsonl`.

## Code

| Path | What it is |
|---|---|
| `index.html`, `serve.py` | The app's page and its local server |
| `run.py` | The pipeline and command line |
| `fivefeet/reactor.py` | FastPAN2 client |
| `fivefeet/vision.py` | Analysis, the judge and the plain-language summary |
| `fivefeet/media.py` | Photo cropping and frame sampling |
