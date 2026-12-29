# Custom Agent Example

Build your own agent on the Archetype AI platform: write a **blueprint** that wires the platform's agent nodes into a new graph, then create it in a project, package it, and run it in batch or serving like any other agent. This repository has four worked examples, the data to run them, a script that does every step, and the blueprints we tried that **don't work yet**, with the exact error each one gets.

| Example | What it does | Lifecycle |
|---|---|---|
| [1. Omega embeddings + channel statistics](#example-1-omega-embeddings--channel-statistics) | Cleans and validates sensor windows, sends each to the Omega encoder and to per-channel statistics, and joins both into one row per window | create → batch, serving |
| [2. Trainable Omega anomaly detector](#example-2-a-trainable-omega-anomaly-detector-on-tennessee-eastman) | The same front end, followed by a Local Outlier Factor head fitted on normal data from the Tennessee Eastman Process | create → optimize → promote → eval → batch, serving |
| [3. Video summary with Newton C 2.6 or Newton Fusion](#example-3-video-summary-with-newton-c-26-or-newton-fusion) | Reads a video's frames and transcribes its audio, then asks a Newton model to summarize it with your own prompt | create → batch (`-batch` variant), serving |
| [4. Detect, then explain](#example-4-detect-then-explain-capture--interpretation-agent) | Example 2's detector also captures each anomalous window with its context; the platform's interpretation agent explains them in plain language | create → optimize → promote → batch, then a second agent in serving |

[What works on production](#what-works-on-production) has the full matrix, and [What doesn't work yet](#what-doesnt-work-yet) the graphs that fail and what to do instead.

For the concepts, see [Custom Agent](https://docs.archetypeai.app/core-concepts/agents/custom-agents) in the docs. To have a coding agent (Claude Code, Cursor, Codex, …) do these steps for you, install the [`atai-custom-agent`](https://github.com/archetypeai/agent-skills/tree/main/skills/atai-custom-agent) agent skill.

## Contents

```
blueprints/
  omega-embed-stats.yaml                    Example 1
  omega-ad-custom.yaml                      Example 2 (trainable: empty detector + metrics)
  newton-c-video-summary.yaml               Example 3, serving (ends in TextSink)
  newton-c-video-summary-batch.yaml         Example 3, batch (parser -> RecordsSink)
  newton-fusion-video-summary.yaml          Example 3 with Newton Fusion, serving
  newton-fusion-video-summary-batch.yaml    Example 3 with Newton Fusion, batch
  omega-ad-capture.yaml                     Example 4 (Example 2 + DetectionCaptureNode + a second sink)
  not-working-yet/                          graphs that fail today; each file starts with the error
optimize/
  omega-ad-tep.json                         Example 2: pinned values, search space, ground truth
  omega-ad-capture-tep.json                 Example 4: the same, plus capture and the sensors' context
data/
  synthetic_2ch_100hz.csv                   2 channels at 100 Hz, 2,048 rows (Example 1)
  three_steps.mp4                           21 s clip: three coloured scenes, narrated "Step one … Step three" (Example 3)
  tep/                                      Tennessee Eastman role files: library/, validation/, test/, delivery/, labels/, manifest.json, zscore_stats.json (Examples 2 and 4)
custom_agent.py                             every step: registry, check, create, batch, serve, optimize, promote, eval, cleanup
explain_detections.py                       Example 4: the interpretation agent in serving
requirements.txt
.env.example
```

Both scripts run on the official Python client, [`archetypeai`](https://github.com/archetypeai/python-client).

## Setup

You need:

- Python 3.10 or later.
- An Archetype AI API key with the **Developer** or **Admin** role, on a full account. The free trial can't create blueprints (403 `capability_locked`), and a custom agent has no other way in.

```sh
git clone https://github.com/archetypeai/custom-agent-example && cd custom-agent-example
pip install -r requirements.txt    # the official Python client
cp .env.example .env        # set ATAI_API_KEY; ATAI_API_ENDPOINT=https://platform.u1.archetypeai.app/api
python3 custom_agent.py registry
```

`registry` lists the nodes and connectors you can build with. If it prints a table, your key and endpoint work. Variables already set in your shell win over `.env`: if you get `org_trial_expired` or a 401, check `echo $ATAI_API_KEY`.

## How a custom agent runs

```
blueprint.yaml ─► check ─► create (in a project) ─► copy with values ─► package ─► deployment ─► session ─► results
                  local                   │                                         batch | serving
                                          └─► optimize ─► promote ─► eval ──────────────▲   (trainable graphs only)
```

- **Create.** Every blueprint belongs to a project. The first `create` with a new state file makes a project called "Custom Agents"; pass `--project prj_…` to use one you already have. A blueprint's `blueprint_key` must be unique in your organization. The examples use a `custom-` prefix (`custom-omega-embed-stats`), so your keys never collide with the platform's own blueprints. Version them (`-v2`) when you change one.
- **Copy with values.** A blueprint leaves some settings open, such as which columns to read. A package carries no values of its own, so `custom_agent.py create --values '{…}'` creates the blueprint as `<key>-template`, copies it as `<key>` with those values set, and packages the copy. One template serves many datasets: copy it once per set of columns or window size.
- **Deploy.** A **batch** deployment processes files, one session per input. A **serving** deployment answers queries one at a time and holds a worker until you stop it.

Each command writes the IDs it creates to a state file (`--state`, default `custom_agent_state.json`), so the next command picks them up. Use one state file per agent.

## Example 1: Omega embeddings + channel statistics

```
source ─► interpolate ─► window ─► windowInterpolate ─► samplingRate ─► limitValues ─► tee ─┬─ emb ─► encoder (Omega 1.5) ─┐
                                                                                              └─ feat ─► features ──────────┴─► fuse ─► sink (jsonl)
```

`TeeNode` sends each window to two branches, and `ConcatColumnsNode` joins them again row by row. No canonical agent outputs embeddings and statistics together.

```sh
S="--state embed.json"
python3 custom_agent.py $S check  blueprints/omega-embed-stats.yaml
python3 custom_agent.py $S create blueprints/omega-embed-stats.yaml --key custom-omega-embed-stats \
    --values '{"timestamp_column": "timestamp", "data_columns": ["sensor_a", "sensor_b"]}'
python3 custom_agent.py $S batch  --input data/synthetic_2ch_100hz.csv --out results/embed
python3 custom_agent.py $S serve-records --input data/synthetic_2ch_100hz.csv \
    --columns sensor_a,sensor_b --window 256 --step 128
```

**Output, one JSON line per window:** `start_timestamp`, `finish_timestamp`, `sensor_a` and `sensor_b` (a 768-dimensional embedding each), and `sensor_a_features` and `sensor_b_features` (`[mean, std, slope]`). The sample file gives 15 windows: (2,048 − 256) / 128 + 1.

**Serving** sends one window per query, channel-first, with no timestamps. Each answer is the same record the batch run wrote for that window:

```json
{"query": "", "events": [{"type": "data.numeric_array",
  "event_data": {"contents": [[...256 values of sensor_a...], [...256 values of sensor_b...]]}}]}
```

## Example 2: a trainable Omega anomaly detector on Tennessee Eastman

`omega-ad-custom.yaml` is Example 1's front end followed by an `AnomalyDetectorNode`: a Local Outlier Factor fitted on normal data only, with PCA. Two things make it trainable:

1. **A head with fittable state, left empty**: `models: { detection_head: }`. Each optimization trial fits it, and promoting a trial fills it in.
2. **A `metrics:` section** naming what to score. Here that's the `anomaly` target, compared with the labels by timestamp, maximizing `anomaly.macro_f1`.

The data is the Tennessee Eastman Process, already split into role files:

| Folder | Use |
|---|---|
| `library/` | 10 normal runs; the detector is fitted on these |
| `validation/` | normal data and incidents; used to choose settings |
| `test/` | held-out normal data and incidents; scored once |
| `delivery/` | new data with labels held back in `labels/` |

```sh
S="--state ad.json"
python3 custom_agent.py $S create   blueprints/omega-ad-custom.yaml --key custom-omega-ad --no-package
python3 custom_agent.py $S optimize --roles data/tep --spec optimize/omega-ad-tep.json
python3 custom_agent.py $S promote  --key custom-omega-ad-tep       # best trial -> blueprint + package
python3 custom_agent.py $S eval     --roles data/tep --spec optimize/omega-ad-tep.json
python3 custom_agent.py $S batch    --input data/tep/delivery/delivery_01.csv --out results/ad
```

`optimize/omega-ad-tep.json` holds what's specific to this agent and this data:

| Field | What it sets |
|---|---|
| `primary` | the objective to maximize, from the blueprint's `metrics` |
| `values` | settings fixed for every trial: window 48, step 8, 16 PCA components, threshold 1.215, features. The columns come from `data/tep/manifest.json` |
| `search_space` | what the trials vary: `n_neighbors` (5, 10) and `interpolation_method` (`linear`, `ffill`). Categorical values must be integers or strings, not booleans |
| `max_trials` | the budget |
| `ground_truth` | the library is all `normal`; scored files carry a `label` column, and a window takes the label of its last row |

**Output, one row per window:** `predicted_label` (`normal` or `anomaly`), `anomaly_score`, `invalid`, and the window's timestamps.

What each step creates:

| Step | Creates |
|---|---|
| `create` | `custom-omega-ad`: the template, with the detector empty and `threshold` required |
| `optimize` | one fitted candidate per trial, each scored on validation |
| `promote` | `custom-omega-ad-tep`: the best trial's values plus its fitted detector, then a package |
| `eval` | nothing; it scores `custom-omega-ad-tep` once on test |

## Example 3: video summary with Newton C 2.6 or Newton Fusion

```
source.video ─► splitter ─┬─► VideoReader ─► VideoPreprocessor ──────────┐
                          └─► AudioReader ─► Whisper ─────────────────────┼─► prompt ─► Newton C 2.6 ─► TextSink
source.text (your question) ──────────────────────────────────────────────┘
```

The serving blueprint ends in a `TextSink`, which returns the model's answer. A `TextSink` graph doesn't run in batch yet, so the `-batch` variant ends the way the canonical Manual Generation blueprint does: a results parser, then a `RecordsSink` that writes one JSON file per video. That parser expects numbered steps, so the batch variant keeps the default instruction.

**Batch** (one session per video):

```sh
S="--state video-batch.json"
python3 custom_agent.py $S create blueprints/newton-c-video-summary-batch.yaml --key custom-newton-c-video-summary-batch
python3 custom_agent.py $S batch  --input data/three_steps.mp4 --out results/video
```

The output is `{"id", "results": [{"step", "instruction", "timestamp_start", "timestamp_end", "frame_start", "frame_end"}]}`.

**Serving** (one video per query, sent inline):

```sh
S="--state video.json"
python3 custom_agent.py $S create blueprints/newton-c-video-summary.yaml --key custom-newton-c-video-summary
python3 custom_agent.py $S serve-video --input data/three_steps.mp4 \
    --prompt "Summarize what happens in this video as a short numbered list of steps."
```

```json
{"query": "Summarize what happens in this video as a short numbered list of steps.",
 "file_ids": ["base64:<the .mp4, base64-encoded>"]}
```

Send the video inline as `base64:…`. A serving session refuses uploaded file ids ("file ids are not supported by this endpoint"). The answer text is at `response.response.response[0]`. Newton Fusion puts an empty `<think>\n\n</think>` block before it.

For Newton Fusion, use the `newton-fusion-video-summary*.yaml` files instead. A video serving deployment needs a GPU and downloads its model the first time (Newton C 2.6 about 17.5 GB, Newton Fusion about 36.6 GB), so allow several minutes to a quarter of an hour. If it fails with "there was no capacity to start the deployment's agent", no GPU serving worker is free: deploy again later.

## Example 4: detect, then explain (capture + interpretation agent)

An anomaly score says *that* something is off. This example adds *what*: the detector also captures each anomalous window, with your description of the sensors and the states, and a second agent, the platform's `interpretation-agent`, turns each capture into a plain-language explanation.

```
Agent 1, batch (omega-ad-capture.yaml):
  … ─► tee ─┬─ emb ─► encoder ─┐
            ├─ feat ─► features ┴─► fuse ─► detection_head ─► capture ─┬─ out ─────► sink (csv, one row per window)
            └─ raw ─────────────────────────────────────────► capture.raw  └─ capture ─► capture_sink (DetectionSink, jsonl)

Agent 2, serving (a copy of the canonical interpretation-agent):
  detection ─► InterpretationPromptGeneratorNode ─► InterpretationAgentNode ─► explanation
```

`omega-ad-capture.yaml` is Example 2 with a `DetectionCaptureNode` after the detector and a second sink. The capture needs `state_definitions` (what `normal` and `anomaly` mean), and `sensor_metadata` helps the explanation (what each channel measures, in which units). Capture is off in the template (`enable_capture: false`), because the platform refuses capture without `state_definitions` at create. `optimize/omega-ad-capture-tep.json` turns it on and sets both for the Tennessee Eastman channels.

```sh
S="--state capture.json"
python3 custom_agent.py $S create   blueprints/omega-ad-capture.yaml --key custom-omega-ad-capture --no-package
python3 custom_agent.py $S optimize --roles data/tep --spec optimize/omega-ad-capture-tep.json
python3 custom_agent.py $S promote  --key custom-omega-ad-capture-tep
python3 custom_agent.py $S batch    --input data/tep/delivery/delivery_01.csv --out results/capture
python3 explain_detections.py --state capture.json --detections results/capture/<the .jsonl file> --top 3
```

The batch run writes two files: the per-window CSV, as in Example 2, and a `.jsonl` with one record per detection (`id`, `origin`, `detection` with the window's raw data, `context` with your sensor and state descriptions). `explain_detections.py` copies `interpretation-agent` into your project, serves it, and sends each record as the query:

```json
{"request": {"id": "…", "origin": {…}, "detection": {…}, "context": {…}}}
```

The explanation is at `response.data.text`. The more specific your `state_definitions` and `sensor_metadata`, the more specific the explanation: with the generic definitions in this example, one explanation named a likely cause (a drop in the D feed valve's response) and two stayed general.

For complete interpretation examples on real equipment, see [interpretation-agent-example-metropt-quickstart](https://github.com/archetypeai/interpretation-agent-example-metropt-quickstart) and [interpretation-agent-example-ctu-ahu-quickstart](https://github.com/archetypeai/interpretation-agent-example-ctu-ahu-quickstart).

## What works on production

Tested on `https://platform.u1.archetypeai.app/api` with a **Developer** key on 2026-12-02 and 2026-12-03. These ran again on 2026-12-29, before and after both scripts moved to the official Python client, with the same results: example 1 in batch and serving; example 2's optimization, eval and batch; example 3's Newton C batch; and example 4, where all 439 detections were identical and one of three explanations was worded differently. Not run again: example 2 in serving and the Newton Fusion blueprints.

| Blueprint | Create | Batch | Serving | Optimize / Eval |
|---|---|---|---|---|
| 1. `omega-embed-stats` | ✅ | ✅ 15 windows in 137 s; 768-d embedding and 3 statistics per channel | ✅ ready in 11 s; 15/15 windows match batch (max difference 2.6×10⁻⁶); median 0.23 s per query | N/A |
| 2. `omega-ad-custom` → `custom-omega-ad-tep` | ✅ | ✅ `delivery_01`: 835 windows in 137 s, 30 of them invalid. Flag rate 0.5% on normal data; 95–100% on four of the six faults, 44% on IDV10 and 2% on IDV15, which this detector barely sees | ✅ ready in 11 s; 40/40 labels match batch, scores within 10⁻³ | ✅ validation macro-F1 0.842 (best of 4 trials); test macro-F1 0.746, precision 1.0, recall 0.70 |
| 3. `newton-c-video-summary-batch` | ✅ | ✅ 470 s; 3 steps | N/A | N/A |
| 3. `newton-fusion-video-summary-batch` | ✅ | ✅ 654 s; 3 steps | N/A | N/A |
| 3. `newton-c-video-summary` / `newton-fusion-video-summary` | ✅ | ❌ see [below](#what-doesnt-work-yet) | ✅ 2026-12-03: C 2.6 ready in 437 s, Fusion in 795 s (cold start); both answered the same 3 steps as batch in under 2 s. Video must be sent inline as `base64:`; uploaded file ids are refused | N/A |
| 4. `omega-ad-capture` → `custom-omega-ad-capture-tep` | ✅ | ✅ two outputs: 835 windows and 439 detections | N/A | ✅ validation macro-F1 0.842 |
| 4. `interpretation-agent` (copy) | ✅ | N/A | ✅ ready in 11 s; 3 detections explained in 4.7–7.0 s each | N/A |

## What doesn't work yet

These graphs are in [`blueprints/not-working-yet/`](blueprints/not-working-yet/), each with the error at the top. They show limits of the platform today, so you can design around them.

| Blueprint | What we tried | What happens | Do this instead |
|---|---|---|---|
| `omega-knn-c26`, `omega-knn-fusion` | Omega + kNN classifier, its verdict fed into Newton C 2.6 / Fusion in the same graph | Create is refused: "incompatible contracts on edge `classifier.out` -> `newton_c.in`: MultiModalPrompt cannot accept values of Record". No node turns a record into a prompt | Two agents, as in Example 4: the detector or classifier writes records, and a second agent or request explains them |
| `omega-c26-mixture(-batch)`, `omega-fusion-mixture(-batch)` | A sensor branch (Omega) and a video branch (Newton) side by side in one graph, two sources | Create and package work. **Batch:** a session with two named sources is refused (400 `invalid_request_body`); with both files in one source the job fails after "Parsing blueprint" with "internal error". **Serving:** refused, "needs exactly one source and one sink" | One agent per input type |
| `omega-ad-interpret` | Example 4 in one graph: the interpretation nodes after the capture, in batch | Create and package work (with the promoted values written into the document). The batch job fails right after "Parsing blueprint" with "internal error". Serving is refused: two sinks | Example 4's two agents |
| `newton-c-video-summary`, `newton-fusion-video-summary` in batch | The serving blueprints (ending in `TextSink`) in a batch session | The model loads, then the job fails with "internal error" | The `-batch` variants (RecordsSink) |

Limits these show:

- **Serving** needs exactly one source and one sink, from a fixed list: sources `RecordsSource`, `MultiModalSource`, `ConversationSource`, `SignalsSource`, `AudioSource`; sinks `RecordsSink`, `TextSink`, `ConversationSink`, `SignalsSink`, `AudioSink`.
- **Batch** runs one source per session. Several sinks are fine (Example 4).
- **A failed batch job can leave its session `running`.** Read the job's events; `custom_agent.py batch` stops at the first `ERROR` event and prints them.
- **A copy can't change a value a fitted model depends on**, such as the columns or a validation setting: the platform refuses it and names the model. Set those values before you optimize, or write them into the document and create a new blueprint.

## Writing your own

1. **Find your nodes.** `python3 custom_agent.py registry` lists every node and connector with its ports and types. `registry <NodeKey>` prints one node's config fields and defaults. Registries differ between deployments of the platform, so build against the one you'll run on.
2. **Start from the closest example** and change one thing at a time.
3. **Check it locally** with `python3 custom_agent.py check my-agent.yaml`. It catches unknown node keys, unknown ports and the source and sink count before you create anything. The platform's own validation at create is the authority: it also checks types along every edge, config fields, and refuses fields the document doesn't define.

The rules that matter:

- **Connectors** go under `connectors`: one source; one sink for serving, one or more for batch.
- **Port names come from each node's contract** (`source.out`, `window.in`). `TeeNode` and `ConcatColumnsNode` take theirs from `config.ports`: `ports: [emb, feat]` gives `tee.emb` and `tee.feat`.
- **Types must match along every edge.** A mismatch is refused at create with the edge and both types named.
- **`values` are the interface.** Reference them as `${values.name}` and models as `${models.name}`. Leave what you can't know in advance as `null`, and set it on the copy. Use `${required}` for a value that must come from the copy or an optimization's search.
- **Batch graphs end in a `RecordsSink`** (or a `DetectionSink` for captures). `TextSink` is for serving.

Things to check after a batch run:

- **Timestamps must be in seconds.** With epoch milliseconds every window fails validation, yet the session still completes. `custom_agent.py` refuses a CSV whose first timestamp looks like milliseconds.
- **A completed session can still be all invalid.** Look at the `invalid` column, not only the status. `custom_agent.py batch` warns when more than half the windows are invalid.

## Cleanup

```sh
python3 custom_agent.py --state embed.json cleanup              # delete the sessions and the batch deployment
python3 custom_agent.py --state embed.json cleanup --packages   # and delete the package
```

`serve-records`, `serve-video` and `explain_detections.py` stop and delete their serving deployment when they finish. A serving deployment holds a worker, so delete any you start yourself. Blueprints and projects stay until you delete them.

## Related

- [Custom Agent](https://docs.archetypeai.app/core-concepts/agents/custom-agents): the docs page
- [Optimizations and Evals](https://docs.archetypeai.app/core-concepts/agents/optimize-and-eval)
- [`atai-custom-agent`](https://github.com/archetypeai/agent-skills/tree/main/skills/atai-custom-agent): the agent skill
- [anomaly-discovery-agent-example-tep-quickstart](https://github.com/archetypeai/anomaly-discovery-agent-example-tep-quickstart): the canonical Anomaly Discovery agent on the same data, including how the role files are made
- [interpretation-agent-example-metropt-quickstart](https://github.com/archetypeai/interpretation-agent-example-metropt-quickstart) and [interpretation-agent-example-ctu-ahu-quickstart](https://github.com/archetypeai/interpretation-agent-example-ctu-ahu-quickstart): detect-then-explain on real equipment

## License and data attribution

The code is under the [Apache License 2.0](LICENSE). `custom_agent.py` comes from the [`atai-custom-agent`](https://github.com/archetypeai/agent-skills/tree/main/skills/atai-custom-agent) skill, also Apache 2.0.

`data/tep/` comes from **Additional Tennessee Eastman Process Simulation Data for Anomaly Detection Evaluation** by Cory A. Rieth, Ben D. Amsel, Randy Tran and Maia B. Cook (Harvard Dataverse, 2017, [doi:10.7910/DVN/6C3JR1](https://doi.org/10.7910/DVN/6C3JR1)). The dataset is dedicated to the public domain. The original process is from Downs, J. J., & Vogel, E. F. (1993), *A plant-wide industrial process control problem*, Computers & Chemical Engineering, 17(3), 245–255. Neither the authors nor Pacific Science & Engineering Group, Inc. are involved in this example or endorse it.

What was changed: a subset of runs was selected; 33 of the 52 variables were kept; every channel was z-scored with the library runs' statistics; timestamps were added (180 s per sample, with a day's gap between runs); and runs were joined into the role files, with labels taken from the documented fault onset.

`data/synthetic_2ch_100hz.csv` and `data/three_steps.mp4` were made for this repository.
