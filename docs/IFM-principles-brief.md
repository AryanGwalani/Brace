# IFM and PAN 2: what they stand for, and how to build to it

A briefing for our team at the IFM PAN 2 World Model Build Day (Sunday, December 13, 2026, YesSF, San Francisco).

The short version: IFM is an open, academic AI lab that wants AI to be a shared resource with measurable benefit to society. Its world model, PAN 2, exists so that people and AI agents can see what an action would do before they do it. A project that wins here should look like those ideals in practice, not like a video generator with a story attached.

Quoted lines are IFM's own words. The grouping into principles and the design rules are our reading.

---

## 1. Who IFM is

- **The lab:** the Institute of Foundation Models, launched in May 2025 by MBZUAI, the AI university in Abu Dhabi. Labs in Abu Dhabi, Sunnyvale and Paris.
- **The founder:** Eric Xing, president of MBZUAI.
- **How they describe themselves:** "a global AI research lab dedicated to open and independent development of frontier-class foundation models."
- **Three model families:**
  - **K2:** fully open language models ("Frontier performance. Radical openness.").
  - **Jais:** Arabic-native models for more than 400 million speakers.
  - **PAN:** the world model for physical intelligence. This is what we build on.

Their homepage lists four responsibilities:

1. Building powerful, open, large-scale AI models
2. Advancing responsible, real-world generative AI research
3. Tackling global challenges through AI innovation
4. Connecting world-class talent across disciplines and borders

---

## 2. Their principles

### Openness is foundational
- "Our commitment to openness is foundational."
- They release weights, training code, checkpoints and, for the language models, training data.
- Their phrase for it: "A glass box, not a black box."
- PAN 2 ships with weights plus full training and inference code under Apache 2.0.

### AI as a shared resource
- The tagline on every page: "IFM is developing AI as a shared resource for everyone."
- Xing argues the standards for next-generation AI should not be set by a closed rival or by a company with its own financial interests built in.

### Independence
- An academic lab, positioned as an alternative to both closed corporate labs and open-weight models of unclear provenance.

### Rigour and reproducibility over secrecy
- Xing: academic research "champions not just performance, but also rigor and reproducibility."
- They judge PAN 2 "mainly by automated checks of what its simulations show," not by how good the video looks.

### Measurable social impact
- Mission: "to produce the world's leading models across modalities ... while ensuring our work drives measurable, positive impact for society."
- Xing: "Innovation carries responsibility, and our goal is to drive meaningful progress with social impact."

### Better, not just bigger
- "Generative AI's future is not only about building bigger models, but better ones – systems that are safer, fairer, and more aligned with human needs."

### Serve the people mainstream AI treats as an afterthought
- "Most leading AI models are designed primarily around English, with Arabic support adapted afterward. Jais 3 is built for Arabic from the start."
- The same logic applies to any group that technology is usually adapted for later, if at all.

### Useful in the real world
- Models are "tested against real-world applications to ensure practical value" and meant to be "fit-for-purpose."
- Xing: "openness is not a religion." The work has to perform first.

### Collaboration across borders
- IFM calls itself "a global platform for collaboration, innovation, and purpose-driven progress in AI."

### Honesty about limits
- Xing at Davos: "World models are still very primitive."
- The PAN 2 blog closes with: "Try it on your own scenes, build on it, and tell us what you simulate, and where it breaks."

---

## 3. Why they build world models

- **The core belief:** "A language model predicts the next word. PAN 2 predicts the next world."
- **The swimming line:** "A language model learns the world as it has been written down. That is book knowledge ... but you cannot learn to swim from a book."
- **The purpose:** let people and AI agents ask "what happens if I do this?" and see the answer before they act. IFM calls this *simulative reasoning*: learning and planning "without costly, slow, or irreversible real-world trials."
- **The pattern on their site:** analyse and plan, then simulate, then decide.
- **The standard they hold it to:** "Simulating physical reality, not painting pixels." Simulated futures "must be physically plausible sequences of consequences rather than renderings of whatever outcome that was requested."
- **Where it is going:** "The point of a world model is to give agents a place to practice." Xing compares it to a flight simulator for pilots.

### Their six tests of a good simulation
IFM scores simulations on six dimensions of physical intelligence:

| Dimension | Question it asks |
|---|---|
| Physical consistency | Does it obey physical laws? |
| Causal coherence | Do actions happen in order, with effects after causes? |
| Entity persistence | Do objects and people keep their identity and state? |
| Constraint satisfaction | Are prerequisites respected (a door opens only after it is unlocked)? |
| Viewpoint invariance | Does the world stay the same when the camera moves? |
| Objective dynamism | Does the world keep moving beyond the agent's own actions? |

### Three things they are proudest of
- **Time:** you choose when each action happens; change the timing and the outcome changes.
- **Physics:** outcomes follow physical laws, even for combinations not in the training data.
- **Space:** the camera can move without changing the world it shows.

### What they admit is weak
- PAN 2 completes 75.1% of single steps but only 34.0% of full multi-step plans, because errors compound.
- Long-term world consistency "remains an open challenge."
- In their own agent demo, the agent misjudged one clip, and some prompts and frames were fixed by hand.

---

## 4. What we actually build on: FastPAN2

FastPAN2 is the distilled, faster version of PAN 2, served through Reactor's Generations API.

| Item | Value |
|---|---|
| Model name | `reactor/fast-pan2` |
| How it works | One clip per `POST /generations` request, then poll until it finishes |
| Clip length | 5 to 20 seconds, whole seconds |
| Format | 1248×704, 24 fps, no audio, one continuous shot |
| Input | A text prompt (up to 1536 tokens) and an optional starting image |
| Output | `output.mp4`, `last_frame.png`, `result.json` |

- **Two prompt modes:** `rewrite` (default) turns a plain prompt into the structured caption the model was trained on. `raw` sends a structured caption exactly as written, with timed events and camera tags.
- **Chaining:** each request is independent. To continue a scene, upload the previous clip's `last_frame.png` and pass it as `starting_frame`.
- **Repeatability:** the same raw caption with a different seed changes only the video.
- **Hidden facts:** the text can state things the image does not show. IFM's blog uses this for a cap that is glued shut.
- **Speed:** IFM's blog reports a 10-second clip in about 5 seconds on eight GPUs. We have not confirmed what Reactor delivers today.

---

## 5. The event

- **Hacking:** 10:00 AM to 5:00 PM. Teams of 1 to 4.
- **Due at 5:00 PM:** project description, pitch deck, demo video, and an X or LinkedIn post tagging IFM.
- **Top 6 teams present** at 5:45 PM.
- **Prizes:** $2,500, $1,500, $1,000, plus internship and full-time conversations with IFM for standout builders.
- **Judged on:** use of PAN 2, technical execution, creativity, real-world impact, presentation, and social traction.
- **Two paths, one track:** build a tool (helps others use, evaluate or extend PAN 2) or build an application (a product powered by PAN 2's simulation).

---

## 6. Nine design rules for building to their ideals

Each rule turns one of IFM's principles into something a judge can see in our project.

| # | Rule | IFM principle it implements |
|---|---|---|
| 1 | **Simulate, then decide.** Show at least two candidate futures and a choice between them. | Simulative reasoning |
| 2 | **Pick an irreversible moment.** Target a situation where trial and error is impossible or harmful. | "Costly, slow, or irreversible" trials |
| 3 | **Build for an underserved group first.** | The Jais logic: built for them from the start |
| 4 | **Glass box.** Next to every clip, show the caption the model used, the seed, and each check's pass or fail. | "A glass box, not a black box" |
| 5 | **Check plausibility, not prettiness.** Run a vision model over each clip with yes/no questions based on the six dimensions. | Automated checks over looks |
| 6 | **Report one number.** For example, how often an outcome occurs across several seeds. | Measurable impact, rigour |
| 7 | **Publish where it broke.** Keep a log of failed simulations and show it. | "Tell us ... where it breaks" |
| 8 | **Open-source it.** Public repo, permissive licence, prompts and captions included. | Openness, shared resource |
| 9 | **Keep a human in charge.** Present outputs as simulations to inform a person, not as predictions or advice. | Responsible, safer, fairer |

Words to use in the pitch: *simulate*, *outcome*, *before you act*, *what if*. Avoid calling it a video generator.

---

## 7. Idea shortlist, checked against the rules

| Idea | What it does | Strongest fit | Weakest point |
|---|---|---|---|
| **First Time** | From a photo of a real place (dentist, MRI room, new classroom), builds a first-person preview of what will happen there, for autistic children and anxious patients. Branches such as "what if I need a break?" | Rules 2, 3, 9. Robust demo, since it does not depend on exact physics. | Needs clear branches to satisfy rule 1. |
| **FallProof** | From a photo of a hallway or bathroom, simulates an older adult moving through it, flags trip hazards, then re-simulates with the fix. | Rules 1, 2, 3, 6. Fits "simulate, then decide" naturally. | Needs the model to show a believable trip. |
| **RollThrough** | From a photo of an entrance, simulates a wheelchair user attempting it, with and without a ramp. | Rules 1, 3, 5. Maps directly to constraint satisfaction. | The model cannot measure real widths from a photo. |
| **No Words** | From a photo of a real worksite, shows the hazard and the safe way with no text or speech, for workers who do not read the local language. | Rule 3. The model's lack of audio becomes the point. | Closest to the event's own examples. |

Whichever we choose, rules 4, 7 and 8 are cheap to add and are the clearest signal that we built to IFM's ideals.

**Cautions:** any health or safety statistics in the pitch need checking before they go on a slide. Pitch these as tools for a therapist, family or safety lead, not as treatment or certification.

---

## 8. Our pick: Five Feet (wildfire)

**One line:** take a photo of the outside of your home, watch an ember storm hit it, and see which fix stops the fire reaching the wall.

**Why this one:** it follows IFM's own pattern (analyse, simulate, decide), it targets an irreversible event, and it is a California story with a current policy hook.

### How it works
1. **Analyse:** a vision model lists what sits within five feet of the house: a wood fence touching the wall, mulch, shrubs under windows, a woodpile.
2. **Simulate:** FastPAN2 runs the ember storm from the photo, several times with different seeds. Wind and dryness are stated in the text.
3. **Judge:** a vision model checks each clip: where did ignition start, and did it reach the wall? Result: "ignited in 3 of 3 futures."
4. **Decide:** rank the fixes, edit the photo to apply the top fix, and re-simulate to show the difference.

### How it implements IFM's ideals
- **Glass box:** the caption, seed and every check shown beside each clip.
- **Where it broke:** a visible log of simulations the checks rejected.
- **Open:** public repo, open licence, prompts included.
- **Human in charge:** labelled as a preparedness simulation, not a fire-risk assessment.

### Facts for the pitch
- The Palisades and Eaton fires of January 2025 destroyed about 16,200 structures (IBHS) and killed 31 people (California State Auditor, December 2026).
- Embers, not the flame front, are the main way homes ignite in wildfires (CAL FIRE, IBHS). The Governor's Executive Order N-18-25 names combustible material within five feet of a home as the greatest ember risk.
- California's Board of Forestry approved "Zone 0" rules for that five-foot strip on August 19, 2026. **Caution:** two industry sites say the rule took effect on November 30, 2026, but the Board's own page still describes a final review in progress. Say "approved this year" unless we confirm the effective date.

### Second mode: earthquake
The same engine pointed at a room: what falls in a magnitude 6.7 quake, and what to strap down.
- USGS: 72% chance of a magnitude 6.7 or larger quake in the Bay Area between 2014 and 2043.
- USGS: in the 1994 Northridge quake, 55% of injuries came from falling objects.

### Ground rules
- Use our own or licensed photos. Never use real victims' homes.
- Test early: we have not yet seen how FastPAN2 renders embers and ignition.

---

## 9. Sources

- IFM homepage: https://ifm.ai/
- About IFM: https://ifm.ai/about/
- PAN 2 overview: https://ifm.ai/pan/
- PAN 2 press release: https://ifm.ai/pan2/press-release/
- PAN 2 technical blog: https://ifm.ai/blog/pan2/
- FastPAN2 technical blog: https://ifm.ai/blog/fastpan2/
- K2 models: https://ifm.ai/k2/
- Jais models: https://ifm.ai/jais/
- FastPAN2 docs on Reactor: https://docs.reactor.inc/preview/fast-pan2-8q4x2m/overview
- Event page: https://luma.com/3gtnhmf6
- IBHS report, "The 2025 LA Conflagrations": https://ibhs1.wpenginepowered.com/wp-content/uploads/FINAL-compressed-The-2025-LA-Conflagrations-IBHS.pdf
- California State Auditor, Palisades and Eaton fires: https://www.auditor.ca.gov/reports/2025-114
- Board of Forestry, Zone 0: https://bof.fire.ca.gov/projects-and-programs/defensible-space-zones-0-1-and-2
- USGS Bay Area earthquake outlook: https://pubs.usgs.gov/fs/2016/3020/fs20163020.pdf
- Eric Xing at Davos (MBZUAI news): https://mbzuai.ac.ae/news-events/news/eric-xing-explores-the-next-phase-intelligence-davos
- Eric Xing on the DataFramed podcast: https://www.datacamp.com/podcast/will-world-models-bring-us-agi
