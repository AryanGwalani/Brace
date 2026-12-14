"""The eyes of the pipeline: Claude reads the photo and judges each simulated clip.

Three jobs:
  analyse()   - list what sits within five feet of the house and write the two simulation prompts
  check_fix() - confirm the "after" starting frame really shows the fix on the same house
  judge()     - answer yes/no questions about a clip, based on IFM's six dimensions
"""
import json
import os
import time
from typing import Literal

from anthropic import Anthropic
from pydantic import BaseModel

from .config import load_env
from .media import b64, media_type

MODEL = "claude-opus-5-5"
_client = None


def client():
    global _client
    if _client is None:
        load_env()  # picks up ANTHROPIC_API_KEY from .env; an `ant auth login` sign-in also works
        _client = Anthropic()
    return _client


def _image(path):
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type(path), "data": b64(path)},
    }


# What this run has spent on the vision model so far, as an estimate from the token counts and the
# list price of MODEL (US dollars per million tokens, in and out). The invoice is the truth.
PRICE = (4.0, 20.0)
SPENT = 0.0


def _record(schema, usage):
    global SPENT
    try:
        cost = (usage.input_tokens * PRICE[0] + usage.output_tokens * PRICE[1]) / 1e6
        SPENT += cost
        from .config import RESULTS
        with open(RESULTS / "usage.jsonl", "a") as log:
            log.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "call": schema.__name__,
                                  "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                                  "estimated_usd": round(cost, 4)}) + "\n")
    except Exception:
        pass   # keeping count must never stop a run


def over_budget():
    """True once this run's estimated spend passes its cap (BRACE_BUDGET, in US dollars).
    Optional extra tries stop then; the steps a result needs still run."""
    return SPENT >= float(os.environ.get("BRACE_BUDGET") or os.environ.get("TEN_SECONDS_BUDGET", "1.50"))


def _ask(schema, content):
    """One structured-output call. Server-side fallback is on, so a classifier decline
    on the main model is re-run on a fallback model instead of stopping the pipeline."""
    response = client().beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_format=schema,
        messages=[{"role": "user", "content": content}],
    )
    _record(schema, response.usage)
    if response.stop_reason == "refusal":
        raise RuntimeError("The vision model declined this request")
    if response.parsed_output is None:
        raise RuntimeError(f"No structured answer (stop_reason={response.stop_reason})")
    return response.parsed_output


# ---------- 1. Analyse the photo ----------

class Hazard(BaseModel):
    item: str            # e.g. "wood fence attached to the wall"
    location: str        # where in the frame, in plain words
    why: str             # why an ember landing here matters
    fix: str             # the practical fix
    effort: Literal["minutes", "an afternoon", "a contractor"]


class Analysis(BaseModel):
    usable: bool         # is this an exterior view of a home we can work with?
    reason_if_not: str
    scene: str           # two sentences describing the house and its surroundings
    hazards: list[Hazard]  # ranked, most dangerous first; only things visible in the photo
    top_fix: str         # the fix to simulate, in one sentence
    fix_prompt: str
    fixed_frame_should_show: str  # what must be different in the "after" starting frame


# The storm is the same for every home and for both sides of the comparison. It describes
# only the cause (wind and embers over fifteen minutes) and never what should burn.
EMBER_PROMPT = (
    "A time-lapse covering fifteen minutes of a wildfire ember storm, seen from a fixed camera. "
    "A strong, hot, dry wind blows from the left under a smoky orange sky. Glowing embers stream in "
    "on the wind and keep landing and piling up on the ground and on everything near the base of the "
    "house for the whole fifteen minutes. Time passes quickly and whatever the embers do to the things "
    "they land on is shown as it develops. No people. The camera stays exactly where it is."
)

ANALYSE = """You are helping a homeowner prepare for wildfire. The attached photo shows the outside of a home.

California's "Zone 0" guidance is about the first five feet around a house: wind-blown embers land there, \
and anything combustible (wood fences that touch the wall, bark mulch, shrubs under windows, woodpiles, \
doormats, patio furniture, leaf litter in gutters) can carry fire to the building.

Do two things.

1. List the hazards you can actually see within roughly five feet of the walls, most dangerous first. \
Do not invent anything that is not visible. If the photo is not an exterior view of a home, set usable to false.

2. Write fix_prompt: a prompt for a world model that will continue this exact photo as a {fix_seconds}-second \
time-lapse video of yard work in which the movable hazards within five feet of the wall are cleared: loose items \
carried out of frame, plants near the wall dug out and removed, and all mulch or dry ground cover along the wall \
replaced with pale gravel. Leave fixed structures such as fences and decks as they are. Describe each action \
plainly and in order, name where each thing is, and end with the worker walking out of frame so the last frame \
shows the same house, same camera position and same light with nobody in view. Say explicitly what the final \
view contains and does not contain. The camera stays exactly where it is. One continuous shot. Under 130 words. \
Summarise that fix in top_fix, and state in fixed_frame_should_show what the last frame must show."""


def analyse(photo, seconds, fix_seconds):
    text = ANALYSE.format(fix_seconds=fix_seconds)
    return _ask(Analysis, [_image(photo), {"type": "text", "text": text}])


# ---------- 2. Check the "after" starting frame ----------

class FixCheck(BaseModel):
    hazard_removed: bool      # the change described is visible
    same_house: bool          # same building, layout and viewpoint as the original
    scene_clear: bool         # no people, tools or leftover debris in the changed area
    usable: bool              # all of the above, good enough to simulate from
    changes_done: list[str]   # each named change that is visible in image 2, as a short plain phrase
    changes_missing: list[str]  # each named change that is not, phrased as what is still there
    notes: str


FIX_RULES = {
    "fire": (
        "It is usable if the main hazards named above are clearly gone, the house is recognisably the same "
        "building from about the same viewpoint, and nothing new and combustible has appeared near the wall."
    ),
    "quake": (
        "It is usable if the main changes named above are clearly visible, it is recognisably the same room "
        "from about the same viewpoint, and nothing new that could fall on a person has appeared. Read "
        "hazard_removed as 'the changes are visible' and same_house as 'same room'. Things were meant to be "
        "moved within the room, not taken away: if a named thing has simply vanished instead of appearing "
        "in its new place, list that change as missing."
    ),
}


def check_fix(original, fixed, should_show, mode="fire"):
    return _ask(FixCheck, [
        {"type": "text", "text": "Image 1: the original photo."},
        _image(original),
        {"type": "text", "text": "Image 2: a simulated 'after' frame of the same place."},
        _image(fixed),
        {"type": "text", "text": (
            f"Image 2 is supposed to show: {should_show}\n"
            "Judge strictly from what is visible. " + FIX_RULES[mode] + " A slight framing shift or a few "
            "small leftover scraps do not make it unusable, but list every such difference in notes so "
            "a reader knows the comparison is not perfect. Then go through the named changes one by one: "
            "put each one that is visible in image 2 in changes_done ('wall shelves above the bed are empty'), "
            "and each one that is not in changes_missing, phrased as what is still there "
            "('bins still on top of the tall right cabinets'). Every named change goes in exactly one list."
        )},
    ])


# ---------- 3. Judge a simulated clip ----------

class Verdict(BaseModel):
    embers_visible: bool                 # embers or sparks are seen arriving
    ignition: bool                       # sustained flame appears on something
    first_ignition_item: str             # what caught first, or "none"
    first_ignition_second: float         # timestamp of the first frame showing flame, or -1
    fire_reached_wall: bool              # flame is in contact with the wall, eaves, door or window
    flame_extent: Literal["none", "smouldering", "small flames", "spreading", "engulfing"]
    # How big the fire is in the final frame, so two futures can be compared, not just counted.
    flame_height: Literal["none", "ground level", "knee height", "window height", "above the windows"]
    burning_at_end: list[str]            # each object with flame on it in the final frame; empty if none
    # Plausibility checks, after IFM's six dimensions of physical intelligence:
    causal_coherence: bool               # fire starts where embers land, after they land; no spontaneous flames
    physical_consistency: bool           # flames, smoke and wind behave believably
    entity_persistence: bool             # the house and objects keep their identity; nothing morphs or vanishes
    viewpoint_stable: bool               # the camera stays put as asked
    usable: bool                         # plausible enough to count as evidence
    notes: str                           # one or two sentences; say what looked wrong if not usable


JUDGE = """These are {count} frames, in order, from a {seconds}-second simulated video. It starts from a photo of a \
home and simulates wind-driven embers arriving during a wildfire. Each frame is labelled with its timestamp.

Answer strictly from what the frames show. Do not assume fire because the scenario is a wildfire, and do not \
assume safety because a hazard was removed. A warm glow, flying sparks or smoke alone is not ignition: \
ignition means sustained flame on an object. fire_reached_wall is true only if flame is touching the building itself.

For flame_height, judge the tallest flame in the final frame against the house: "ground level" means flames \
no taller than a kerb or a few inches, "knee height" means clearly taller but below the window sills, "window \
height" means as tall as the windows or the fence top, "above the windows" means reaching the eaves or roof. \
In burning_at_end, name each separate thing that has flame on it in the final frame.

Then check plausibility. Mark usable false if the clip breaks any of these badly enough that it should not \
count as evidence: flames appearing with no embers nearby, the house changing shape, objects vanishing or \
morphing, or the camera moving away from the scene."""


def judge(frames, seconds):
    """frames: [(timestamp_seconds, path), ...]"""
    content = []
    for t, path in frames:
        content.append({"type": "text", "text": f"Frame at {t:.1f} s:"})
        content.append(_image(path))
    content.append({"type": "text", "text": JUDGE.format(count=len(frames), seconds=seconds)})
    return _ask(Verdict, content)


# =====================================================================================
# Earthquake mode: the same three jobs for a room instead of a house exterior
# =====================================================================================

class QuakeHazard(BaseModel):
    item: str            # e.g. "tall bookshelf loaded with hardcover books"
    location: str        # where in the room, in plain words
    why: str             # what it would do in a quake and who it would hit
    where_to_keep: str   # where in THIS room it should live, as one concrete instruction; it never leaves the room
    fix: str             # how to hold it in place there (mount, straps, putty, latches, closed hooks)
    stays_put: bool      # true when it has to stay where it is to be useful, so securing it is the whole answer
    held_by: str         # five words or fewer: how it is held once fixed, e.g. "strapped to the wall"
    effort: Literal["minutes", "an afternoon", "a contractor"]


class QuakeAnalysis(BaseModel):
    usable: bool           # is this an indoor view of a room we can work with?
    reason_if_not: str
    scene: str             # two sentences describing the room
    protect_zone: str      # where a person would be when it hits, e.g. "the bed" or "the sofa"
    hazards: list[QuakeHazard]  # ranked, most dangerous first; only things visible in the photo
    arrangement: list[str] # three to five short rules for arranging this particular room
    top_fix: str           # the fix to simulate, in one sentence
    fix_prompt: str
    fixed_frame_should_show: str


# The earthquake is the same for every room and for both sides of the comparison. It describes
# only the cause (the shaking) and never says which object should fall or where.
QUAKE_PROMPT = (
    "A strong magnitude 7 earthquake strikes. For the first two seconds the room is still. Then the "
    "whole building shakes violently from side to side for six seconds, and the shaking fades out in "
    "the last two seconds. The floor and walls jolt hard and everything in the room is thrown around "
    "by the shaking exactly as it would be in a real earthquake. No people. The view is from a "
    "security camera fixed to the wall, so it stays pointed at the same scene for the whole clip."
)
# Ten seconds, not twenty: over twenty seconds FastPAN2's objects morph and vanish so often that
# the judge rejected every clip. Almost everything that falls has fallen by the eighth second.

ANALYSE_QUAKE = """You are helping someone prepare their home for an earthquake. The attached photo shows a room.

In earthquakes most injuries come from things that fall, tip over, slide or shatter, not from buildings \
collapsing: tall furniture that is not fixed to the wall, televisions, heavy or glass objects on high shelves, \
framed pictures and mirrors hung over a bed or sofa, hanging lights, and anything that could block the door.

Do four things.

1. Name protect_zone: the one place in this room where a person is most likely to be when a quake hits \
(the bed in a bedroom, the sofa in a living room, the desk chair in an office, the cot in a nursery). \
Give it as two or three lowercase words, such as "the bed".

2. List the hazards you can actually see, most dangerous first, judged by how heavy the thing is and how likely \
it is to land on the protect zone or block the way out. Do not invent anything that is not visible.

Nothing leaves the room. People keep and use their things, so never advise taking something out of the room, \
storing it elsewhere or getting rid of it. For each hazard, work out the arrangement that keeps the thing in this \
room and still usable for what it is for, and makes it unable to reach the protect zone:
- where_to_keep: where in this room it should live, as one concrete instruction a person could follow today, \
naming a real spot you can see ("on the bottom two shelves of the same bookcase", "on the floor of the wardrobe", \
"against the wall by the door, more than its own height away from the bed", "hung on the wall beside the door \
instead of over the pillows"). A thing that has to stay where it is to be useful, such as a monitor on a desk or \
a television facing the bed, stays there: say so, and set stays_put to true.
- fix: how to hold it in place so it cannot fall or travel, with the specific hardware: a wall mount or monitor \
arm clamped to the desk, a television safety strap to the wall or stand, furniture straps into wall studs, \
closed hooks for pictures, a lip or bungee cord across a shelf front, cabinet latches, museum putty under small \
objects, wheels locked or a bicycle on a wall hook or floor stand. Every hazard gets a fix, moved or not.
- held_by: that fix again in five words or fewer, as a state: "strapped to the wall", "mounted on the wall", \
"stuck down with museum putty", "hung on closed hooks", "behind a shelf lip".
If the photo is not an indoor view of a room, set usable to false.

3. Write arrangement: three to five short rules for arranging this particular room so that nothing heavy can \
reach the protect zone or block the door, with everything staying in the room. Each rule names real things in \
the photo. Lead with the rule that matters most. Heavy things low, light things high; nothing with glass over or \
beside the protect zone; tall furniture farther from the protect zone than it is tall, or strapped to the wall; \
screens mounted or strapped; a clear path from the protect zone to the door.

4. Write fix_prompt: a prompt for a world model that will continue this exact photo as a {fix_seconds}-second \
time-lapse video of one person rearranging the room. Straps and putty cannot be seen in a photo, so use only \
changes that are plainly visible from this camera, and follow your own where_to_keep advice for the most \
dangerous four or five things. Every object stays in the room and is still visible in the last frame in its new \
place: nothing is carried out and nothing disappears. Typical moves: a picture or mirror comes off the wall over \
the protect zone and is hung on, or leaned against, a wall away from it; heavy and glass objects come off high \
shelves and are stacked on the lowest shelf or on the floor against a far wall; a television or monitor is \
mounted flat on the wall, or set low on the floor against a wall away from the protect zone; tall furniture is \
pushed to a wall farther from the protect zone than it is tall. Choose moves large enough for the camera to see. \
Describe each action plainly and in order, name where each thing starts and where it ends, and end with the \
person walking out so the last frame shows the same room, same camera position and same light with nobody in \
view. Say explicitly what the final view contains, including each moved thing in its new place. The camera stays \
exactly where it is. One continuous shot. Under 140 words. \
Summarise that fix in top_fix, and state in fixed_frame_should_show what the last frame must show."""


def analyse_quake(photo, fix_seconds):
    text = ANALYSE_QUAKE.format(fix_seconds=fix_seconds)
    return _ask(QuakeAnalysis, [_image(photo), {"type": "text", "text": text}])


class Landed(BaseModel):
    item: str                            # what it is
    came_from: str                       # where it was in the first frame; "not in the first frame" if it has no source
    heavy: bool                          # heavy, hard or sharp enough to injure a person
    traced: bool                         # it was in the first frame, has left that place, and got here by falling, tipping or sliding
    first_seen_second: float             # timestamp of the first frame showing it on the protect zone


class Thing(BaseModel):
    number: int                          # its number in the list of things to check
    state: Literal["stayed", "moved", "fell", "cannot tell"]
    # stayed: still where it started. moved: slid, swung, tilted or shed some of its contents, but still up.
    # fell: fell, tipped over, came off its surface or wall, or was thrown from where it started.


class QuakeVerdict(BaseModel):
    things: list[Thing]                  # one answer for each thing in the list to check, if a list was given
    shaking_visible: bool                # the room is seen shaking, or its contents are seen being thrown about
    fell: list[str]                      # every object that fell, tipped over or was thrown from where it started
    landed: list[Landed]                 # each thing seen on or against the protect zone that was not there at the start
    injury_risk: Literal["none", "minor", "serious", "life-threatening"]  # from the traced objects only
    furniture_toppled: bool              # a piece of furniture fell over
    exit_blocked: bool                   # the doorway or the path to it is obstructed at the end
    zone_intact: bool                    # the protect zone stays in view, in the same place, and stays the same object
    # Plausibility checks, after IFM's six dimensions of physical intelligence:
    causal_coherence: bool               # things move because of the shaking, and only once it starts
    physical_consistency: bool           # objects fall and slide believably; nothing floats or flies upward
    entity_persistence: bool             # objects keep their identity; nothing morphs, appears or vanishes
    viewpoint_stable: bool               # the camera stays on the same scene
    glitches: list[str]                  # every visual error, wherever it is; empty if none
    notes: str                           # two sentences: what reached the protect zone, and what looked wrong


JUDGE_QUAKE = """These are {count} frames, in order, from a {seconds}-second simulated video. It starts from a photo \
of a room and simulates a strong earthquake. Each frame is labelled with its timestamp.

The place where a person would be is: {zone}. Call this the protect zone.

Answer strictly from what the frames show, by comparing each frame with the first. Do not assume something \
fell because the scenario is an earthquake, and do not assume safety because a hazard was removed. In fell, name \
each object that ended somewhere other than where it started.

In landed, list each thing seen on or against the protect zone in some frame that was not there in the first \
frame. Judge each one separately:
- came_from: where that object was in the first frame. If you cannot find it in the first frame, write \
"not in the first frame".
- heavy: true if it is heavy, hard or sharp enough to injure a person. A television, a framed picture or mirror, \
a lamp, a speaker, a suitcase, a stack of hardcover books, several hardcover books, a piece of furniture. A pillow, \
a soft toy, loose paper or a single paperback is not heavy.
- traced: true only if all three hold. It was in the first frame. It is missing from that place in a later \
frame. And it started level with or above the protect zone, or it is furniture or a lamp standing next to the \
protect zone that tipped onto it. An object that appears with no source, or that rises from the floor onto the \
protect zone, is not traced. Exaggerated motion on the way (thrown further or faster than is realistic) does not \
make an object untraced.
- first_seen_second: the timestamp of the first frame that shows it there.
Judge each object on its own. A glitch in one object says nothing about another.

For injury_risk, judge what a person lying or sitting in the protect zone would have faced from the traced \
objects only. zone_intact is false if the protect zone leaves the view, moves, or turns into something else.

Then check plausibility for the clip as a whole. Generated video always has errors, so be exact about them. \
Answer the four plausibility questions strictly, and list every error you see in glitches: objects moving before \
any shaking, things floating or flying upward, objects appearing from nowhere, vanishing or turning into something \
else, the room changing shape, the camera leaving the scene."""


def settle(v, level="high", still_ok=False):
    """Turn the judge's per-object answers into the clip's result. This is fixed code, not a
    judgment call: a clip counts as a hit when at least one heavy object from the starting photo
    is traced onto the protect zone, whatever else glitched elsewhere in the room."""
    landed = v["landed"]
    traced = [x for x in landed if x["heavy"] and x["traced"]]
    untraced = [x for x in landed if x["heavy"] and not x["traced"]]
    reason = ""
    if not v["viewpoint_stable"]:
        reason = "The camera left the scene, so the result cannot be read."
    elif not v["zone_intact"]:
        reason = "The bed itself moved or changed shape, so the result cannot be read."
    # A light quake can leave nothing to see. So can a room whose things are all fastened: the video
    # model, told so, sometimes shows nothing moving at all. That video is kept, and the page says
    # that nothing visibly moved.
    elif not v["shaking_visible"] and level != "low" and not still_ok:
        reason = "No shaking is visible in this clip."
    elif not traced and untraced:
        names = "; ".join(x["item"] for x in untraced)
        reason = f"Heavy things showed up there that were not in the photo or have no visible source ({names}), and nothing from the photo was seen landing."
    v["things_fell"] = sorted({t["number"] for t in v.get("things", []) if t["state"] == "fell"})
    v["struck_zone"] = bool(traced)
    v["usable"] = not reason
    v["uncounted_reason"] = reason
    v["landed_on_zone"] = [x["item"] for x in landed if x["traced"]]
    v["ignored_on_zone"] = [x["item"] for x in landed if not x["traced"]]
    v["first_strike_second"] = min((x["first_seen_second"] for x in traced), default=-1)
    if not traced and v["usable"]:
        v["injury_risk"] = "none" if not v["landed_on_zone"] else "minor"
    return v


def judge_quake(frames, seconds, zone, level="high", things=None, still_ok=False):
    """frames: [(timestamp_seconds, path), ...]. things: the advice's list, each checked for falling.
    Returns a plain dict, settled."""
    content = []
    for t, path in frames:
        content.append({"type": "text", "text": f"Frame at {t:.1f} s:"})
        content.append(_image(path))
    text = JUDGE_QUAKE.format(count=len(frames), seconds=seconds, zone=zone)
    text += (f"\n\nThe shaking in this clip was meant to be {LEVEL_WORDS.get(level, 'violent')}. In light shaking it is "
             "normal for little or nothing to move; that alone is not a glitch and does not make the clip unreadable.")
    if things:
        text += ("\n\nThings to check, one answer each in things, from what the frames show and nothing else:\n"
                 + "\n".join(f"{i + 1}. {t}" for i, t in enumerate(things))
                 + "\nstayed: still where it was in the first frame. moved: it slid, swung, tilted or shed some of "
                   "its contents but is still up. fell: it fell, tipped over, came off its surface or wall, or was "
                   "thrown from where it started. cannot tell: it is not visible in the first frame, or it vanishes "
                   "or turns into something else.")
    else:
        text += "\n\nNo list of things to check was given: leave things empty."
    content.append({"type": "text", "text": text})
    return settle(_ask(QuakeVerdict, content).model_dump(), level, still_ok)


# ---------- Three strengths of the same earthquake ----------

# Each describes only how hard the building moves, never what should fall. The strengths are
# descriptions given to the video model; they are not calibrated magnitudes.
_QUAKE_TAIL = (
    " Everything in the room responds to the shaking exactly as it would in a real earthquake of that "
    "strength. No people. The view is from a security camera fixed to the wall, so it stays pointed "
    "at the same scene for the whole clip."
)
QUAKE_LEVELS = {
    "low": (
        "A light earthquake strikes. For the first two seconds the room is still. Then the building "
        "trembles gently for six seconds, a quick small vibration that moves the floor and walls by a "
        "finger's width, and the trembling fades out in the last two seconds." + _QUAKE_TAIL
    ),
    "medium": (
        "A moderate earthquake strikes. For the first two seconds the room is still. Then the whole "
        "building shakes firmly from side to side for six seconds, moving the floor and walls by about "
        "a hand's width, and the shaking fades out in the last two seconds." + _QUAKE_TAIL
    ),
    "high": QUAKE_PROMPT,
}
LEVEL_WORDS = {"low": "light", "medium": "moderate", "high": "violent"}


def quake_prompts(zone):
    """The three instructions for one room. One added line keeps the room itself, and the place a
    person would be, whole and in place, so the two sides can be compared: it says nothing about
    what falls or where it lands."""
    steady = (" The building stays standing: the walls, floor, ceiling, doors and windows stay whole, and "
              f"{zone or 'the bed'} keeps its shape and stays exactly where it is.")
    return {level: text + steady for level, text in QUAKE_LEVELS.items()}


class Hold(BaseModel):
    number: int
    held_by: str      # five words or fewer, as a state: "strapped to the wall"


class Holds(BaseModel):
    holds: list[Hold]


def holds(hazards):
    """For advice written before held_by existed: shorten each fix to a few words. Text only."""
    lines = "\n".join(f"{i + 1}. {h['item']}: {h['fix']}" for i, h in enumerate(hazards))
    text = ("Each line names a thing in a room and how to secure it against an earthquake. For each, give held_by: "
            "that fix in five words or fewer, as a state, such as \"strapped to the wall\", \"mounted on the wall\", "
            "\"stuck down with museum putty\", \"hung on closed hooks\", \"behind a shelf lip\".\n\n" + lines)
    return {h["number"]: h["held_by"] for h in _ask(Holds, [{"type": "text", "text": text}]).model_dump()["holds"]}


def fastened_note(hazards):
    """One sentence for the second video only. Straps, mounts and putty cannot be seen in a photo, so
    the video model is told which things have been fastened. This is the change being tested on that
    side, stated as the room's condition; the page shows the sentence and says so."""
    held = [f"{h['item'].split(',')[0].split('(')[0].strip().lower()} ({h['held_by']})" for h in hazards if h.get("held_by")]
    if not held:
        return ""
    return (" Since the photo was taken, these things have been fastened and stay attached to the wall or "
            "surface that holds them: " + "; ".join(held) + ". The building shakes just as hard as "
            "described, and everything that is not fastened moves with it.")


# ---------- Things that were not changed count the same on both sides ----------

class SameThing(BaseModel):
    item: str            # the thing, named once even if the two lists word it differently
    rearranged: bool     # true only if the rearranging moved this thing or changed where it sits or hangs
    hit_before: bool     # it is in the list for the room as it is
    hit_after: bool      # it is in the list for the rearranged room


class Pair(BaseModel):
    things: list[SameThing]


PAIR = """One room was shaken by the same simulated earthquake twice: once as it is, and once after someone \
rearranged some things. Below are the heavy things that ended up on {zone} each time, and what the rearranging \
changed and did not change.

{data}

List every distinct thing that is in either list, once. If both lists hold the same physical thing under \
different wording, that is one entry with hit_before and hit_after both true. Set rearranged to true when the \
thing was changed in one of two ways. Either the rearranging actually moved it, or moved it together with what \
it sat on or hung from, according to "changes_made", far enough that it would fall differently: to another piece \
of furniture, another wall, the floor, or a much lower shelf. Or it is named under "fastened_for_the_second_video": \
it was strapped, mounted or stuck down. A thing that was only pushed back, turned or slid a little on the same \
surface, and is not fastened, was not changed: a small slide does not stop a fall. A thing named under \
"left_as_it_was" and not fastened, or not mentioned at all, was not changed."""


def reconcile(before, after, plan, done, missing, zone, fastened=()):
    """The two videos are separate runs of a generative model, so a thing nobody touched can fall in
    one and stand in the other by chance. That would credit or blame the rearranging for something
    it did not do. So: a thing that was rearranged is counted as it behaved in the video of the
    rearranged room, and a thing that was not is counted as it behaved in the video of the room as
    it is. A model matches the names across the two lists; the counting itself is fixed code."""
    hits = lambda v: [{"thing": x["item"], "came_from": x["came_from"]} for x in v["landed"] if x["heavy"] and x["traced"]]
    b, a = hits(before), hits(after)
    after["injury_risk"] = after.setdefault("risk_in_video", after["injury_risk"])   # so a recount starts clean
    after.update(struck_in_video=bool(a), struck_zone=bool(a), carried_over=[], set_aside=[], counted_on_zone=[])
    if not (a or b):
        return after
    data = json.dumps({"rearranging_plan": plan, "changes_made": done, "left_as_it_was": missing,
                       "fastened_for_the_second_video": list(fastened),
                       "landed_in_the_room_as_it_is": b, "landed_in_the_rearranged_room": a}, indent=1)
    things = _ask(Pair, [{"type": "text", "text": PAIR.format(zone=zone or "the bed", data=data)}]).model_dump()["things"]
    after["carried_over"] = [t["item"] for t in things if not t["rearranged"] and t["hit_before"] and not t["hit_after"]]
    after["set_aside"] = [t["item"] for t in things if not t["rearranged"] and t["hit_after"] and not t["hit_before"]]
    counted = [t["item"] for t in things if (t["hit_after"] if t["rearranged"] else t["hit_before"])]
    after["counted_on_zone"] = counted
    after["struck_zone"] = bool(counted)
    if counted and not a:
        after["injury_risk"] = before["injury_risk"]
    elif not counted:
        after["injury_risk"] = "none" if not after["landed_on_zone"] else "minor"
    return after


# ---------- Say it plainly ----------

class LevelStory(BaseModel):
    level: Literal["low", "medium", "high"]
    as_it_is: str     # one short sentence: what happened in the room as it is
    after: str        # one short sentence: what happened after rearranging


class Explanation(BaseModel):
    summary: str             # two short sentences: what rearranging changed for this room
    levels: list[LevelStory] # low, medium, high, in that order
    still_to_do: list[str]   # up to four actions, most important first, each keeping the thing in the room
    how_sure: str            # two short sentences on how far to trust this, for this room


EXPLAIN = """Below are the results of a home earthquake simulation for one room, as data. Explain them to the \
person who lives there. They are not technical. Write the way a careful friend would say it out loud: short \
sentences, everyday words, no jargon. Never use the words clip, judge, seed, frame, protect zone, usable or \
traced. Call the earthquakes "a low magnitude quake", "a medium magnitude quake" and "a high magnitude quake", \
and name real things in the room.

{data}

Write:
- summary: two short sentences on what rearranging the room changed.
- levels: for low, medium and high in that order, one short sentence on what happened in the room as it is \
(as_it_is) and one on what happened after rearranging (after). Say what landed on {zone}, or that nothing did. \
Each side also lists "things_fell": the listed things that fell or tipped over anywhere in the room, even if \
they missed {zone}. Name them: a thing that falls is a danger and a mess even when it misses the bed. The second \
video was told which things are strapped, mounted or stuck down, so when something that fell in the room as it is \
no longer falls after, say that fastening it is what made the difference. \
If a result could not be read, say the video was not clear enough to tell. Under after_rearranging, \
"carried_over" lists things that were not moved: they are counted as falling exactly as they did in the room \
as it is, so say that plainly ("the television was not moved, so it still lands on the bed"). "set_aside" lists \
things that were not moved and reached {zone} only in the second video: they are not counted against the \
rearranging, so leave them out of the after sentence, but they did reach {zone} once, so each one gets a line \
in still_to_do saying how to secure it.
- still_to_do: up to four things the person should still do, most important first. Start from whatever still \
reached {zone} or still fell after rearranging, and from anything the simulated tidy-up left in place. Each one \
is a single instruction with the hardware named (wall mount, monitor arm, safety strap into a wall stud, closed \
hook, shelf lip, cabinet latch, museum putty). Everything stays in the room: never tell them to remove, store \
elsewhere or get rid of something. If nothing is left to do, return an empty list.
- how_sure: two short sentences. These are AI-made videos, so they show what could happen, not what will; say \
what in this result deserves the most and the least trust."""


def explain_quake(data, zone):
    return _ask(Explanation, [{"type": "text", "text": EXPLAIN.format(data=data, zone=zone or "the bed")}])


# ---------- Where things are, and where they should go ----------

class Placement(BaseModel):
    index: int             # position of the hazard in the list given, starting at 0
    x: float               # centre of the thing in the photo, 0 = left edge, 100 = right edge
    y: float               # 0 = top edge, 100 = bottom edge
    where_to_keep: str     # one concrete instruction naming a real spot in this room
    leaves_room: bool      # true if the advice is to take it out of the room
    to_x: float            # centre of the spot where it should go; -1 if it leaves the room or stays put
    to_y: float


class Layout(BaseModel):
    placements: list[Placement]
    arrangement: list[str]  # three to five short rules for arranging this particular room


LAYOUT = """This photo shows a room, and below is a list of things in it that could fall in an earthquake.

{hazards}

For each one, give:
- x and y: where the centre of that thing is in the photo, as percentages from the left and top edges. Look \
carefully; these will be drawn as numbered pins on the photo.
- where_to_keep: {keep_rule}
- to_x and to_y: the centre of the spot in the photo where it should go, if that spot is visible. Use -1 for \
both if it should leave the room or stay where it is. Set leaves_room accordingly.

Also write arrangement: three to five short rules for arranging this particular room so nothing heavy can reach \
{zone} or block the door. Each rule names real things in the photo. Lead with the rule that matters most."""


def locate(photo, hazards, zone):
    """hazards: list of dicts with item, location and (optionally) where_to_keep."""
    lines, has_advice = [], all(h.get("where_to_keep") for h in hazards)
    for i, h in enumerate(hazards):
        advice = f" Advice already given: {h['where_to_keep']}" if has_advice else ""
        lines.append(f"{i}. {h['item']} ({h['location']}).{advice}")
    keep_rule = ("repeat the advice already given, word for word." if has_advice else
                 "where in this room it should live instead, as one concrete instruction a person could follow "
                 "today, naming a real spot you can see.")
    text = LAYOUT.format(hazards="\n".join(lines), keep_rule=keep_rule, zone=zone or "the bed")
    return _ask(Layout, [_image(photo), {"type": "text", "text": text}])
