#!/usr/bin/env python
"""Five Feet: see what an ember storm does to your home before it happens.

  python run.py test "prompt" [--photo photos/house.jpg] [--seconds 5] [--seed 42]
      One clip, to see how FastPAN2 handles a scene. Needs only REACTOR_API_KEY.

  python run.py full --photo photos/house.jpg [--name myhouse] [--seeds 41 42 43]
      The whole pipeline: analyse, simulate, judge, apply the fix, re-simulate, compare.

  python run.py full --photo photos/house.png --plan plans/sample.json --no-judge
      Use a hand-written plan and skip the vision model (no ANTHROPIC_API_KEY needed).

  python run.py judge --name myhouse
      Fill in the vision judge's verdicts for a run made with --no-judge.
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fivefeet import media, reactor
from fivefeet.config import RESULTS, ROOT, VIDEOS, load_env


# What kind of run this is; set once per command so the judge helpers can read it.
CONTEXT = {"mode": "fire", "zone": ""}


def set_context(run):
    CONTEXT["mode"] = run.get("mode", "fire")
    CONTEXT["zone"] = run.get("analysis", {}).get("protect_zone", "")
    # The advice's list, checked for falling in every video: where each thing is in the photo,
    # and where it is after the rearranging.
    hazards = run.get("analysis", {}).get("hazards", []) if run.get("mode") == "quake" else []
    CONTEXT["fastened"] = bool(run.get("analysis", {}).get("after_note"))
    CONTEXT["held"] = {i + 1: h["item"] for i, h in enumerate(hazards) if h.get("held_by")}
    CONTEXT["things"] = {
        "before": [f"{h['item']} ({h['location']})" for h in hazards],
        "after": [f"{h['item']} (now: {h.get('where_to_keep') or h['location']})" for h in hazards],
    }


def event_prompt(analysis):
    return analysis.get("event_prompt") or analysis["ember_prompt"]


# An earthquake run is three clips per side: the same room in a low, a medium and a high quake.
LEVELS = ["low", "medium", "high"]


def prompts_for(run):
    """One prompt per clip. Runs made before the three strengths existed repeat one prompt."""
    analysis = run["analysis"]
    if run.get("levels"):
        return [analysis["event_prompts"][level] for level in run["levels"]]
    return [event_prompt(analysis)] * len(run["seeds"])


def rel(path):
    return str(Path(path).resolve().relative_to(ROOT))


def save(run, path):
    path.write_text(json.dumps(run, indent=2))
    write_index()


def write_index():
    """List of runs for the demo page."""
    runs = [p.parent.name for p in sorted(RESULTS.glob("*/run.json"), key=lambda p: p.parent.stat().st_birthtime)]
    (RESULTS / "index.json").write_text(json.dumps(runs))


def log(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


# ---------- test: one clip ----------

def cmd_test(args):
    folder = VIDEOS / f"test-{time.strftime('%H%M%S')}"
    starting = None
    if args.photo:
        start = media.prepare_start(args.photo, folder / "start.png")
        starting = reactor.upload(start)
        log(f"uploaded {rel(start)}")
    log("generating...")
    record = reactor.generate(args.prompt, folder, args.seconds, args.seed, starting, args.mode)
    (folder / "record.json").write_text(json.dumps(record, indent=2))
    log(f"done in {record['wall_seconds']} s -> {rel(folder / 'output.mp4')}")
    log(f"rewrite_status: {record['rewrite_status']}")


# ---------- full pipeline ----------

def judge_sim(sim):
    from fivefeet import vision

    frames = [(f["t"], ROOT / f["path"]) for f in sim["frames"]]
    if CONTEXT["mode"] == "quake":
        v = sim["verdict"] = vision.judge_quake(frames, sim["seconds"], CONTEXT["zone"], sim.get("level") or "high",
                                                CONTEXT.get("things", {}).get(sim["label"]),
                                                still_ok=sim["label"] == "after" and CONTEXT.get("fastened", False))
        log(f"  {sim['label']} seed {sim['seed']}: struck={v['struck_zone']} risk={v['injury_risk']} "
            f"usable={v['usable']} things fell: {v['things_fell']} traced: {v['landed_on_zone']} ignored: {v['ignored_on_zone']}")
    else:
        v = sim["verdict"] = vision.judge(frames, sim["seconds"]).model_dump()
        log(f"  {sim['label']} seed {sim['seed']}: ignition={v['ignition']} "
            f"wall={v['fire_reached_wall']} usable={v['usable']}")
    return sim


TRIES = 3   # videos made for one quake on one side, at most


def came_loose(verdict):
    """Things the second video was told are fastened that fell in it anyway. Such a video does not
    show what it was asked to show (the room if the fastening holds), so it is made again."""
    if not CONTEXT.get("fastened"):
        return []
    held = CONTEXT.get("held", {})
    return [held[t["number"]] for t in verdict.get("things", []) if t["state"] == "fell" and t["number"] in held]


def simulate(label, seed, prompt, starting_frame, seconds, name, with_judge, level=None, pair=None, earlier=()):
    """One future: generate the clip, sample frames, optionally ask the judge.

    With a level, the clip is made again with another seed (TRIES in all) when the judge cannot read
    it, or, on the rearranged side, when something that was not moved behaved differently from the
    video of the room as it is. The best try is kept: readable first, then the fewest such
    differences. The others stay on the record under "discarded". Extra tries stop once the run's
    spending cap is reached."""
    from fivefeet import vision
    tried = [(0, len(came_loose(r["verdict"])), 0, i, r, why) for i, (r, why) in enumerate(earlier)]
    for attempt in range(len(tried), TRIES if (level and with_judge) else 1):
        this_seed = seed + 10 * attempt
        tag = f"{level}-seed{this_seed}" if level else f"seed{this_seed}"
        folder = VIDEOS / name / f"{label}-{tag}"
        record = reactor.generate(prompt, folder, seconds, this_seed, starting_frame)
        frames = media.sample_frames(folder / "output.mp4", folder / "frames", count=8)
        record.update(
            label=label,
            level=level,
            video=rel(folder / "output.mp4"),
            frames=[{"t": t, "path": rel(p)} for t, p in frames],
            verdict=None,
        )
        log(f"  {label} seed {this_seed}{' (' + level + ')' if level else ''}: clip ready in "
            f"{record['wall_seconds']} s (rewrite {record['rewrite_status']})")
        if not with_judge:
            return record
        judge_sim(record)
        if not level:
            return record
        v, why = record["verdict"], ""
        if not v["usable"]:
            why = v["uncounted_reason"] or v["notes"]
        elif pair and pair["before"] and pair["before"]["usable"]:
            vision.reconcile(pair["before"], v, pair["plan"], pair["done"], pair["missing"], CONTEXT["zone"],
                             pair.get("fastened", ()))
            if v["carried_over"] or v["set_aside"]:
                why = ("Something that was not moved behaved differently from the video of the room as it is: "
                       + "; ".join(v["carried_over"] + v["set_aside"]) + ".")
                log(f"  {label} {level}: not moved, yet different: fell before only {v['carried_over']}, "
                    f"fell after only {v['set_aside']}")
        loose = came_loose(v) if label == "after" and v["usable"] else []
        if loose and not why:
            why = "The video was told these are fastened, and they came loose in it anyway: " + "; ".join(loose) + "."
            log(f"  {label} {level}: fastened, yet came loose: {loose}")
        differs = len(v.get("carried_over", [])) + len(v.get("set_aside", []))
        tried.append((0 if v["usable"] else 1, len(loose), differs, attempt, record, why))
        if not why:
            break
        if attempt + 1 < TRIES and vision.over_budget():
            log(f"  {label} {level}: spending cap reached, keeping the best video so far")
            break
        if attempt + 1 < TRIES:
            log(f"  {label} {level}: trying another seed")
    best = min(tried, key=lambda t: t[:4])
    record = best[4]
    rest = [t for t in tried if t is not best]
    if rest:
        record["discarded"] = [{"seed": t[4]["seed"], "video": t[4]["video"],
                                "generation_id": t[4]["generation_id"], "reason": t[5]} for t in rest]
    return record


def pair_context(run):
    """What the after-side needs to know: what the rearranging changed, and what it left."""
    used = run.get("fix_used") or {}
    chosen = next((a for a in run.get("fix_attempts", []) if a["seed"] == used.get("seed")), None)
    check = (chosen or {}).get("check") or {}
    return {"plan": run["analysis"].get("top_fix", ""), "done": check.get("changes_done", []),
            "missing": check.get("changes_missing", []),
            "fastened": [f"{h['item']} ({h['held_by']})" for h in run["analysis"]["hazards"] if h.get("held_by")]}


def pairs_for(run):
    context = pair_context(run)
    return [dict(context, before=s.get("verdict")) for s in run["before"]]


def run_branch(label, prompts, start_png, seeds, seconds, name, with_judge, levels=None, pairs=None):
    file_id = reactor.upload(start_png)
    if isinstance(prompts, str):
        prompts = [prompts] * len(seeds)
    levels = levels or [None] * len(seeds)
    pairs = pairs or [None] * len(seeds)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(simulate, label, s, p, file_id, seconds, name, with_judge, lv, pr)
            for s, p, lv, pr in zip(seeds, prompts, levels, pairs)
        ]
        return [f.result() for f in futures]


def finish_levels(run, start, fixed_start, recount=False):
    """Make what each magnitude still lacks, and nothing that already exists and can be read.
    A magnitude whose pair of videos could not be read gets the instruction with the line that keeps
    the room and the bed whole, on both sides, and both are made again."""
    from fivefeet import vision
    levels, prompts = run["levels"], run["analysis"]["event_prompts"]
    steady = vision.quake_prompts(CONTEXT["zone"])
    context = pair_context(run)
    after = run.get("after") or [None] * len(levels)
    readable = lambda s: bool(s and s.get("verdict") and s["verdict"]["usable"])
    ids = {"before": reactor.upload(start), "after": reactor.upload(fixed_start)}

    note = run["analysis"].get("after_note", "")

    def one(i):
        level, before, aft = levels[i], run["before"][i], after[i]
        if readable(before) and "things" not in before["verdict"]:
            judge_sim(before)       # judged before the list of things existed: look at the same video again
        if aft and note and not aft.get("fastened"):
            aft = None              # made before the second video was told what is fastened
        if not readable(before) or (aft and not readable(aft)):
            log(f"  {level}: could not be read before; making both sides again with the room and "
                f"{CONTEXT['zone'] or 'the bed'} kept whole")
            prompts[level] = steady[level]
            before = simulate("before", 42, prompts[level], ids["before"], run["seconds"], run["name"], True, level)
            aft = None
        pair = dict(context, before=before["verdict"])
        loose = came_loose(aft["verdict"]) if readable(aft) and not aft.get("loose_checked") else []
        if aft is None:
            aft = simulate("after", 42, prompts[level] + note, ids["after"], run["seconds"], run["name"], True, level, pair)
            aft["fastened"] = bool(note)
            loose = []
        elif loose and len(aft.get("discarded", [])) + 1 < TRIES:
            log(f"  {level}: fastened, yet came loose in the second video: {loose}; making it again")
            why = "The video was told these are fastened, and they came loose in it anyway: " + "; ".join(loose) + "."
            old = aft.pop("discarded", [])
            aft = simulate("after", 42 + 10 * len(old), prompts[level] + note, ids["after"], run["seconds"], run["name"],
                           True, level, pair, earlier=[(aft, why)])
            aft["discarded"] = old + aft.get("discarded", [])
            aft["fastened"] = True
            loose = []
        else:
            loose = None
        aft["loose_checked"] = True
        if loose is None and (recount or "carried_over" not in aft["verdict"]) and readable(before):
            vision.reconcile(before["verdict"], aft["verdict"], pair["plan"], pair["done"], pair["missing"],
                             CONTEXT["zone"], pair["fastened"])
        return before, aft

    with ThreadPoolExecutor(max_workers=3) as pool:
        done = list(pool.map(one, range(len(levels))))
    run["before"], run["after"] = [d[0] for d in done], [d[1] for d in done]


def summarise(sims):
    """'hit' is the outcome that matters: fire at the wall, or something heavy on the protect zone."""
    if any(s["verdict"] is None for s in sims):
        return {"futures": len(sims), "judged": False}
    usable = [s for s in sims if s["verdict"]["usable"]]
    key = "struck_zone" if CONTEXT["mode"] == "quake" else "fire_reached_wall"
    return {"futures": len(sims), "judged": True, "usable": len(usable),
            "hit": sum(s["verdict"][key] for s in usable)}


def log_failures(run):
    """Keep an honest log of everything that went wrong: clips the judge rejected,
    and prompt rewrites that did not complete cleanly."""
    sims = run.get("before", []) + run.get("after", []) + run.get("fix_attempts", [])
    seen = set()
    path = RESULTS / "failures.jsonl"
    if path.exists():
        seen = {json.loads(line)["key"] for line in path.read_text().splitlines() if line.strip()}
    with path.open("a") as handle:
        for sim in sims:
            problems = []
            if sim.get("rewrite_status") not in ("ok", "raw"):
                problems.append(("rewrite", f"{sim.get('rewrite_status')}: {sim.get('rewrite_reason')}"))
            if sim.get("verdict") and not sim["verdict"]["usable"]:
                problems.append(("judge", sim["verdict"].get("uncounted_reason") or sim["verdict"]["notes"]))
            if sim.get("check") and not sim["check"]["usable"]:
                problems.append(("fix", sim["check"]["notes"]))
            for kind, notes in problems:
                key = f"{sim['generation_id']}:{kind}"
                if key in seen:
                    continue
                handle.write(json.dumps({
                    "key": key, "run": run["name"], "kind": kind,
                    "label": sim.get("label", "fix"), "seed": sim["seed"],
                    "generation_id": sim["generation_id"], "video": sim["video"], "notes": notes,
                }) + "\n")


def finish(run, run_dir):
    run["before_summary"] = summarise(run["before"])
    if run.get("after"):
        run["after_summary"] = summarise(run["after"])
        if "compare" not in run:
            try:
                compare = media.side_by_side(
                    ROOT / run["before"][0]["video"], ROOT / run["after"][0]["video"],
                    run_dir / "compare.mp4",
                )
                run["compare"] = rel(compare)
            except Exception as error:  # a missing comparison clip should not lose the run
                log(f"  could not build the side-by-side clip: {error}")
    save(run, run_dir / "run.json")
    log_failures(run)
    b, a = run["before_summary"], run.get("after_summary")
    what = "something heavy hit the protect zone" if CONTEXT["mode"] == "quake" else "fire reached the wall"
    if b.get("judged"):
        log(f"BEFORE: {what} in {b['hit']} of {b['usable']} usable futures")
    if a and a.get("judged"):
        log(f"AFTER:  {what} in {a['hit']} of {a['usable']} usable futures")
    log(f"saved {rel(run_dir / 'run.json')}")


def cmd_full(args):
    args.seconds = args.seconds or (10 if args.mode == "quake" else 20)
    levels = LEVELS if (args.mode == "quake" and not args.seeds) else None
    args.seeds = args.seeds or ([42, 42, 42] if args.mode == "quake" else [41, 42, 43])
    with_judge = not args.no_judge
    name = args.name or time.strftime("run-%H%M%S")
    run_dir = RESULTS / name
    run_dir.mkdir(parents=True, exist_ok=True)
    run_path = run_dir / "run.json"
    run = {
        "name": name,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": reactor.MODEL,
        "judge_model": "claude-opus-5-5",
        "seeds": args.seeds,
        "seconds": args.seconds,
        "fix_seconds": args.fix_seconds,
        "source_note": args.source_note,
        "title": args.title or name,
        "mode": args.mode,
    }
    if levels:
        run["levels"] = levels

    # 0. Starting frame, cropped to the model's 1248x704
    start = media.prepare_start(args.photo, run_dir / "start.png")
    run["start"] = rel(start)

    # 1. Analyse: what is within five feet, and the two prompts
    if args.plan:
        analysis = json.loads(Path(args.plan).read_text())
        run["analysis_by"] = "hand-written plan"
    else:
        from fivefeet import vision
        log("analysing the photo...")
        if args.mode == "quake":
            analysis = vision.analyse_quake(start, args.fix_seconds).model_dump()
            analysis["event_prompt"] = vision.QUAKE_PROMPT
            analysis["event_prompts"] = vision.quake_prompts(analysis.get("protect_zone", ""))
        else:
            analysis = vision.analyse(start, args.seconds, args.fix_seconds).model_dump()
            analysis["event_prompt"] = vision.EMBER_PROMPT
        run["analysis_by"] = "claude-opus-5-5"
        if not analysis["usable"]:
            raise SystemExit(f"Photo not usable: {analysis['reason_if_not']}")
    run["analysis"] = analysis
    if args.mode == "quake" and not args.plan:
        from fivefeet import vision
        analysis["after_note"] = vision.fastened_note(analysis["hazards"])
    set_context(run)
    if args.mode == "quake" and not args.plan:
        try:
            add_layout(run)
        except Exception as error:  # the marked-up photo is a nicety; never lose a run over it
            log(f"  could not place pins on the photo: {error}")
    save(run, run_path)
    log(f"  {len(analysis['hazards'])} hazards; top fix: {analysis['top_fix']}")

    # 2. The ember storm on the home as it is
    log(f"simulating {len(args.seeds)} futures on the home as it is...")   # the progress screen reads this line
    if levels and "event_prompts" not in analysis:      # a hand-written plan
        from fivefeet import vision
        analysis["event_prompts"] = vision.quake_prompts(analysis.get("protect_zone", ""))
    run["before"] = run_branch(
        "before", prompts_for(run), start, args.seeds, args.seconds, name, with_judge, levels)
    save(run, run_path)

    # 3. Apply the fix: the world model simulates the homeowner's action,
    #    and its last frame becomes the "after" starting point.
    run["fix_seconds"] = args.fix_seconds
    fixed = make_fix(run, start, with_judge)
    save(run, run_path)
    if fixed is None:
        log("no usable 'after' frame; stopping after the baseline.")
        return finish(run, run_dir)
    fixed_start = run_dir / "fixed_start.png"
    fixed_start.write_bytes(fixed.read_bytes())
    run["fixed_start"] = rel(fixed_start)

    # 4. Same ember prompt, same seeds, on the fixed home: only the starting frame differs.
    log(f"simulating {len(args.seeds)} futures on the fixed home...")
    note = analysis.get("after_note", "") if levels else ""
    run["after"] = run_branch(
        "after", [p + note for p in prompts_for(run)], fixed_start, args.seeds, args.seconds, name, with_judge, levels,
        pairs_for(run) if (levels and with_judge) else None)
    for sim in run["after"]:
        sim["fastened"] = bool(note)
    if with_judge:
        add_plain(run)
    finish(run, run_dir)


# ---------- layout: pins on the photo and where each thing should go ----------

def add_layout(run):
    """Ask where each hazard is in the photo and where it should go, for the marked-up picture."""
    from fivefeet import vision

    a = run["analysis"]
    layout = vision.locate(ROOT / run["start"], a["hazards"], a.get("protect_zone", "")).model_dump()
    for place in layout["placements"]:
        if 0 <= place["index"] < len(a["hazards"]):
            h = a["hazards"][place["index"]]
            h["pin"] = {"x": place["x"], "y": place["y"]}
            h["move_to"] = None if place["to_x"] < 0 else {"x": place["to_x"], "y": place["to_y"]}
            h["leaves_room"] = place["leaves_room"]
            h.setdefault("where_to_keep", place["where_to_keep"])
    if not a.get("arrangement"):
        a["arrangement"] = layout["arrangement"]
        a["arrangement_note"] = "written after the simulation"


def cmd_layout(args):
    run_dir = RESULTS / args.name
    run = json.loads((run_dir / "run.json").read_text())
    add_layout(run)
    save(run, run_dir / "run.json")
    for h in run["analysis"]["hazards"]:
        log(f"  {h['item']}: pin {h.get('pin')} -> {h.get('move_to') or ('out of room' if h.get('leaves_room') else 'stays')}")


# ---------- judge: fill in verdicts later ----------

def cmd_judge(args):
    from fivefeet import vision

    run_dir = RESULTS / args.name
    run = json.loads((run_dir / "run.json").read_text())
    set_context(run)
    pending = [s for s in run.get("before", []) + run.get("after", []) if args.all or s["verdict"] is None]
    log(f"judging {len(pending)} clips...")
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(judge_sim, pending))
    for record in run.get("fix_attempts", []):
        if record.get("check") is None:
            record["check"] = vision.check_fix(
                ROOT / run["start"], ROOT / record["last_frame"],
                run["analysis"]["fixed_frame_should_show"], CONTEXT["mode"]).model_dump()
            log(f"  fix usable={record['check']['usable']}: {record['check']['notes']}")
    finish(run, run_dir)


# ---------- say it plainly ----------

def add_plain(run):
    """Ask for a plain-language account of the result: what happened at each magnitude, what
    rearranging changed, and what is still left to do. A nicety: never lose a run over it."""
    if run.get("mode") != "quake" or not run.get("levels") or not run.get("after"):
        return
    if any(s["verdict"] is None for s in run["before"] + run["after"]):
        return
    from fivefeet import vision

    a = run["analysis"]
    names = [h["item"] for h in a["hazards"]]

    def side(sims):
        out = {}
        for level, s in zip(run["levels"], sims):
            v = s["verdict"]
            out[level] = {k: v.get(k) for k in ("usable", "struck_zone", "injury_risk", "landed_on_zone", "fell",
                                                "uncounted_reason", "carried_over", "set_aside")}
            out[level]["things_fell"] = [names[n - 1] for n in v.get("things_fell", []) if 0 < n <= len(names)]
        return out
    data = json.dumps({
        "where_the_person_is": a.get("protect_zone"),
        "things_that_could_fall": [{"thing": h["item"], "where_to_keep": h.get("where_to_keep"), "how_to_secure": h.get("fix")}
                                   for h in a["hazards"]],
        "what_the_simulated_rearranging_did": a.get("top_fix"),
        "fastened_for_the_second_video": [f"{h['item']}: {h['held_by']}" for h in a["hazards"] if h.get("held_by")],
        "left_in_place_by_the_rearranging": (run.get("fix_used") or {}).get("left_in_place", []),
        "room_as_it_is": side(run["before"]),
        "after_rearranging": side(run["after"]),
    }, indent=1)
    try:
        run["plain"] = vision.explain_quake(data, a.get("protect_zone", "")).model_dump()
        log(f"  in plain words: {run['plain']['summary']}")
    except Exception as error:
        log(f"  could not write the plain-language summary: {error}")


def make_fix(run, start, with_judge=True, tag="fix"):
    """Simulate the rearranging, up to three tries. Returns the frame to shake next, or None."""
    name, analysis = run["name"], run["analysis"]
    file_id = reactor.upload(start)
    run["fix_attempts"] = []
    for attempt, seed in enumerate([141, 142, 143]):
        log(f"simulating the fix (attempt {attempt + 1})...")
        folder = VIDEOS / name / f"{tag}-seed{seed}"
        record = reactor.generate(analysis["fix_prompt"], folder, run.get("fix_seconds", 10), seed, file_id)
        record.update(video=rel(folder / "output.mp4"), last_frame=rel(folder / "last_frame.png"), check=None)
        if with_judge:
            from fivefeet import vision
            check = vision.check_fix(start, folder / "last_frame.png", analysis["fixed_frame_should_show"], run.get("mode", "quake"))
            record["check"] = check.model_dump()
            log(f"  fix usable={check.usable}: {check.notes}")
        run["fix_attempts"].append(record)
        if not with_judge or record["check"]["usable"]:
            run["fix_used"] = fix_used(record)
            return folder / "last_frame.png"
        if vision.over_budget():
            log("  spending cap reached, using the best rearranging video so far")
            break
    chosen = best_fix(run["fix_attempts"])
    if chosen is None:
        return None
    run["fix_used"] = fix_used(chosen)
    log(f"no try did everything; using seed {chosen['seed']}, which left: {run['fix_used']['left_in_place']}")
    return ROOT / chosen["last_frame"]


# ---------- replan: new advice that keeps everything in the room, then shake that ----------

def cmd_replan(args):
    """Bring a room that has its three quakes up to date: advice that keeps everything in the room,
    that rearranging simulated, the rearranged room shaken, and unmoved things counted the same on
    both sides. Every step that is already done is kept, so running it again costs only what is
    missing."""
    from fivefeet import vision
    run_dir = RESULTS / args.name
    run_path = run_dir / "run.json"
    run = json.loads(run_path.read_text())
    if not run.get("levels"):
        raise SystemExit("Run 'levels' on this room first.")
    set_context(run)
    start = ROOT / run["start"]
    analysis = run["analysis"]
    if not all("stays_put" in h for h in analysis["hazards"]):
        log("writing the advice again: everything stays in the room...")
        analysis = vision.analyse_quake(start, run.get("fix_seconds", 10)).model_dump()
        for key in ("event_prompt", "event_prompts"):
            analysis[key] = run["analysis"][key]
        run["analysis"] = analysis
        set_context(run)
        try:
            add_layout(run)
        except Exception as error:
            log(f"  could not place pins on the photo: {error}")
        for key in ("after", "after_summary", "compare", "fixed_start", "fix_used", "fix_attempts", "plain"):
            run.pop(key, None)
        save(run, run_path)
        log(f"  {len(analysis['hazards'])} hazards; rearranging: {analysis['top_fix']}")
    if not all(h.get("held_by") for h in analysis["hazards"]):      # advice written before held_by existed
        held = vision.holds(analysis["hazards"])
        for i, h in enumerate(analysis["hazards"]):
            h["held_by"] = held.get(i + 1, "")
    note = vision.fastened_note(analysis["hazards"])
    if analysis.get("after_note") and analysis["after_note"] != note:     # the sentence changed: videos made with the old one stay
        note = analysis["after_note"]
    analysis["after_note"] = note
    set_context(run)
    save(run, run_path)
    log(f"  the second video is told:{analysis['after_note']}")
    seed = (run.get("fix_used") or {}).get("seed")
    chosen = next((a for a in run.get("fix_attempts", []) if a["seed"] == seed and "/arrange-seed" in a["video"]), None)
    if chosen:
        log(f"keeping the rearranging video already made (seed {seed})")
        fixed = ROOT / chosen["last_frame"]
    else:
        for key in ("after", "after_summary", "compare", "fixed_start", "plain"):
            run.pop(key, None)
        fixed = make_fix(run, start, tag="arrange")
        save(run, run_path)
    if fixed is None:
        log("no usable 'after' frame; stopping after the baseline.")
        return finish(run, run_dir)
    fixed_start = run_dir / "fixed_start.png"
    fixed_start.write_bytes(Path(fixed).read_bytes())
    run["fixed_start"] = rel(fixed_start)
    save(run, run_path)
    log("simulating what is missing on the fixed home...")
    finish_levels(run, start, fixed_start, args.recount)
    run.pop("compare", None)
    save(run, run_path)
    add_plain(run)
    finish(run, run_dir)
    log(f"estimated spend on the vision model for this run: ${vision.SPENT:.2f}")


def cmd_spend(args):
    """Add up the estimated spend on the vision model, by day, from results/usage.jsonl."""
    path = RESULTS / "usage.jsonl"
    days = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        row = json.loads(line)
        day = days.setdefault(row["time"][:10], [0, 0.0])
        day[0] += 1
        day[1] += row["estimated_usd"]
    for day, (calls, cost) in sorted(days.items()):
        print(f"{day}: {calls} calls, about ${cost:.2f}")
    if not days:
        print("No calls recorded yet.")


# ---------- which tidy-up clip to simulate from ----------

def best_fix(attempts):
    """The first clip the check accepted in full. Failing that, the clip that is still the same room
    with a clear view and made the most of the named changes, as long as it made more than it missed."""
    full = next((a for a in attempts if a.get("check") and a["check"]["usable"]), None)
    if full:
        return full
    def score(a):
        return len(a["check"].get("changes_done", [])) - len(a["check"].get("changes_missing", []))
    ok = [a for a in attempts if a.get("check") and a["check"].get("same_house")
          and a["check"].get("scene_clear") and a["check"].get("changes_done") and score(a) > 0]
    return max(ok, key=score, default=None)


def fix_used(chosen):
    c = chosen.get("check") or {}
    full = bool(c.get("usable"))
    return {"seed": chosen["seed"], "accepted_by_check": full,
            "left_in_place": [] if full else c.get("changes_missing", [])}


# ---------- after: run the "after" side from a fix clip that already exists ----------

def cmd_after(args):
    """Use an existing fix clip as the 'after' starting frame, without re-running the baseline.
    Picks the clip with --fix-seed, else the first one the check accepted, else the last one."""
    run_dir = RESULTS / args.name
    run = json.loads((run_dir / "run.json").read_text())
    set_context(run)
    attempts = run.get("fix_attempts", [])
    if not attempts:
        raise SystemExit("This run has no fix clip yet.")
    if not args.no_judge:
        from fivefeet import vision
        for a in attempts:          # older checks did not list the changes one by one
            if not a.get("check") or "changes_done" not in a["check"]:
                a["check"] = vision.check_fix(
                    ROOT / run["start"], ROOT / a["last_frame"],
                    run["analysis"]["fixed_frame_should_show"], CONTEXT["mode"]).model_dump()
                log(f"  fix seed {a['seed']}: done {len(a['check']['changes_done'])}, missing {a['check']['changes_missing']}")
    chosen = next((a for a in attempts if a["seed"] == args.fix_seed), None) if args.fix_seed else None
    chosen = chosen or best_fix(attempts) or attempts[-1]
    fixed_start = run_dir / "fixed_start.png"
    fixed_start.write_bytes((ROOT / chosen["last_frame"]).read_bytes())
    run["fixed_start"] = rel(fixed_start)
    run["fix_used"] = fix_used(chosen)
    run.pop("compare", None)
    log(f"using fix clip seed {chosen['seed']}; simulating {len(run['seeds'])} futures on the fixed home...")
    run["after"] = run_branch(
        "after", prompts_for(run), fixed_start, run["seeds"], run["seconds"],
        run["name"], not args.no_judge, run.get("levels"))
    finish(run, run_dir)


# ---------- levels: re-run a room that was made with five quakes of one strength ----------

def cmd_levels(args):
    """Replace a room's quakes with one low, one medium and one high quake on each side. The photo,
    the advice and the rearranged starting frame are kept; the earlier result is saved beside it."""
    from fivefeet import vision
    run_dir = RESULTS / args.name
    run_path = run_dir / "run.json"
    run = json.loads(run_path.read_text())
    set_context(run)
    keep = run_dir / "run.same-strength.json"
    if not keep.exists():
        keep.write_text(run_path.read_text())
    run["levels"], run["seeds"] = LEVELS, [42, 42, 42]
    run["analysis"]["event_prompts"] = vision.QUAKE_LEVELS
    run.pop("compare", None)
    run.pop("after_summary", None)
    log("simulating a low, a medium and a high quake on the room as it is...")
    run["before"] = run_branch("before", prompts_for(run), ROOT / run["start"], run["seeds"],
                               run["seconds"], run["name"], True, LEVELS)
    had_after = bool(run.pop("after", None))
    save(run, run_path)
    if had_after and run.get("fixed_start"):
        log("simulating the same three quakes on the rearranged room...")
        run["after"] = run_branch("after", prompts_for(run), ROOT / run["fixed_start"], run["seeds"],
                                  run["seconds"], run["name"], True, LEVELS)
    finish(run, run_dir)


def main():
    load_env()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    test = sub.add_parser("test")
    test.add_argument("prompt")
    test.add_argument("--photo")
    test.add_argument("--seconds", type=int, default=5)
    test.add_argument("--seed", type=int, default=42)
    test.add_argument("--mode", default="rewrite", choices=["rewrite", "raw"])
    test.set_defaults(func=cmd_test)

    full = sub.add_parser("full")
    full.add_argument("--photo", required=True)
    full.add_argument("--plan", help="JSON file with hazards and prompts, instead of the vision model")
    full.add_argument("--no-judge", action="store_true", dest="no_judge")
    full.add_argument("--name")
    full.add_argument("--title", help="how this home is labelled on the page")
    full.add_argument("--mode", choices=["quake", "fire"], default="quake",
                      help="quake: a room in an earthquake (default). fire: a house exterior in an ember storm.")
    full.add_argument("--source-note", dest="source_note", default="photo supplied by the homeowner")
    full.add_argument("--seeds", type=int, nargs="+", help="default: five seeds for quake, three for fire")
    full.add_argument("--seconds", type=int, help="default: 10 for quake, 20 for fire")
    full.add_argument("--fix-seconds", type=int, default=10, dest="fix_seconds")
    full.set_defaults(func=cmd_full)

    judge = sub.add_parser("judge")
    judge.add_argument("--name", required=True)
    judge.add_argument("--all", action="store_true", help="score every clip again, not only unscored ones")
    judge.set_defaults(func=cmd_judge)

    layout = sub.add_parser("layout")
    layout.add_argument("--name", required=True)
    layout.set_defaults(func=cmd_layout)

    levels = sub.add_parser("levels")
    levels.add_argument("--name", required=True)
    levels.set_defaults(func=cmd_levels)

    spend = sub.add_parser("spend")
    spend.set_defaults(func=cmd_spend)

    replan = sub.add_parser("replan")
    replan.add_argument("--name", required=True)
    replan.add_argument("--recount", action="store_true",
                        help="count the videos already made again; makes no new video")
    replan.set_defaults(func=cmd_replan)

    after = sub.add_parser("after")
    after.add_argument("--name", required=True)
    after.add_argument("--fix-seed", type=int, dest="fix_seed")
    after.add_argument("--no-judge", action="store_true", dest="no_judge")
    after.set_defaults(func=cmd_after)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
