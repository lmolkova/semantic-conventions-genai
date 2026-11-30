# ATIF v2 trajectory events as OpenTelemetry events

Draft. The minimum set of OTel events from which a harness-emitted stream can be consolidated
into a basic ATIF v2 `trajectories` document
([RFC 0004](../../harbor/rfcs/0004-trajectory-format-v2.md)).

- [model/registry.yaml](model/registry.yaml) - attributes
- [model/events.yaml](model/events.yaml) - events
- [model/manifest.yaml](model/manifest.yaml) - depends on the GenAI registry in `../model`

## Events

| Event | ATIF equivalent | When emitted |
|---|---|---|
| `atif.trajectory.start` | first `{ trajectory }` (lineage, agent) | Trajectory created; MUST for subagent, fork, candidate, compaction, continuation |
| `atif.trajectory.rewind` | standalone `{ branch }` | User rewind or agent retry; points at the last kept event |
| `atif.step.start` | first `{ step }` slice | Agent step starts; carries content and usage known so far |
| `atif.step.update` | mid-stream `{ step }` slice | Optional; content or usage arrives mid-step |
| `atif.step.end` | last `{ step }` slice, user/system `{ step }` | Step ends; user/system steps use only this event |
| `atif.action.start` | `{ action }` declaration | Action invoked |
| `atif.action.update` | `{ action }` output chunk or approval | Partial output, approval decision |
| `atif.action.end` | `{ action }` final output | Action finished (background tasks: at launch) |

## Key choices

- `atif.event.id` is required: rewind targets and fork points can fall mid-step, so step and
  action ids are too coarse. It also dedups at-least-once OTLP delivery.
- Step start/update/end lifecycle events are the one deliberate addition over ATIF v2 (ATIF
  `Step` already has `start_time`/`end_time`). Explicit boundaries replace R5-R10 inference.
- Events are ordered by timestamp (OTel ns precision); `atif.event.sequence` (ATIF `seq?`) is
  an optional tie-breaker. `gen_ai.response.id` is copied to the step, not used for routing.
- Content uses OTel GenAI message parts ([models.py](../docs/gen-ai/non-normative/models.py))
  for one message. ATIF `text`/`reasoning`/media map to OTel `text`/`reasoning`/`uri` parts; the
  ATIF action marker is a `tool_call` part with only `id` = `atif.action.id`.
- `gen_ai.trajectory.id` is `gen_ai.*` because a linear agent run history is not ATIF-specific.
  `gen_ai.conversation.id` is the ATIF `session_id`.

## Field mapping

| ATIF field | OTel |
|---|---|
| `session_id`, `trajectory_id` | `gen_ai.conversation.id`, `gen_ai.trajectory.id` |
| `event_id`, `seq`, `timestamp` | `atif.event.id`, `atif.event.sequence`, event Timestamp |
| `response_id` | `gen_ai.response.id` |
| `branch.after_event_id`, `branch.reason` | `atif.rewind.after_event.id`, `atif.rewind.reason` |
| `parent_trajectory_id`, `parent_reason`, `parent_event_id`, `parent_action_id` | `atif.trajectory.parent.{id,reason,event.id,action.id}` |
| `status` | derived from the last step's `stop_reason` (Phase 3 rule 6) |
| `agent.name`, `agent.model.name` | `gen_ai.agent.name`, `gen_ai.request.model` |
| `Step` boundaries | `atif.step.start` / `atif.step.end` |
| `Step.source`, `agent_name`, `model.name` | `atif.step.source`, `gen_ai.agent.name`, `gen_ai.response.model` |
| `Step.content` | `atif.step.content` (append on start/update, replace on end) |
| `Step.stop_reason`, `error` | `atif.step.stop_reason` (`error.type` set when `errored`), `atif.step.error` |
| `Step.start_time`, `end_time` | first step event timestamp / max(`atif.step.end`, its actions' end) |
| `Step.compaction.trigger`, `summary` | `atif.compaction.trigger`, `atif.compaction.summary` |
| `metrics.{input,output,cache_read,cache_write,reasoning}_tokens` | `gen_ai.usage.{input_tokens,output_tokens,cache_read.input_tokens,cache_write.input_tokens,reasoning.output_tokens}` |
| `Action.action_id`, `type`, `name`, `arguments` | `atif.action.id`, `atif.action.type`, `gen_ai.tool.name`, `gen_ai.tool.call.arguments` |
| `Action.output`, `errored`, `task_id` | `atif.action.output`, `error.type` set, `atif.action.task.id` |
| `Action.approval.decision` | `atif.approval.decision` |
| `step_id`, `event_ids`, `parent_step_id`, `final_metrics`, timings | derived |

## Consolidation

- Phase 1: per `gen_ai.trajectory.id`, order by timestamp (tie-break on `atif.event.sequence`),
  dedup on `atif.event.id`,
  chain each event to the current head. `atif.trajectory.rewind` records the head as a
  discarded tip and moves the head to `atif.rewind.after_event.id`. Discarded branches become
  child trajectories (`<id>#<reason>-<k>`), as in ATIF.
- Phase 2, per linear path:
  - R1: trajectory start sets lineage and agent on `Trajectory`.
  - R2: action update/end change the action: output appends (start/update) or replaces (end).
  - R3/R4: user/system `atif.step.end` appends a step and closes the open step.
  - R5-R10: replaced by explicit lifecycle. Steps are sequential: `atif.step.start` opens a
    step (closing any open one), events until `atif.step.end` belong to it, and end closes it.
    Start and updates append content and replace usage; end sets stop reason and replaces content.
    `atif.step.end` marks the end of the model output, not of the ATIF step:
    `Step.end_time` = max(`atif.step.end` timestamp, end of its actions), as in R2.
  - `atif.action.start` registers the action on the open step, else the last agent step, and adds a `tool_call` marker if the content lacks
    one. Action update/end are keyed by `atif.action.id` (R2) and may arrive after
    `atif.step.end`.
- Phase 3: unchanged (step numbering, lineage resolution, status and totals).

### `session.atif-e.jsonl` as OTel events

All events carry `gen_ai.trajectory.id=traj-1`, `gen_ai.conversation.id=sess-1`, and
`atif.event.sequence` 1..9 (tie-breaker: `ev-3#1`/`ev-3` and `ev-6#1`/`ev-6` share timestamps).

| # | `atif.event.id` | Event | Key attributes |
|---|---|---|---|
| 1 | `ev-0` | `atif.trajectory.start` | `gen_ai.agent.name=claude-code`, `gen_ai.request.model=claude-sonnet-4-5` |
| 2 | `ev-1` | `atif.step.end` | `source=user`, `content=[{type: text, content: "Run pytest on auth."}]` |
| 3 | `ev-2` | `atif.step.start` | `source=agent`, `gen_ai.response.id=msg_01`, `content=[{type: reasoning, content: "I'll run pytest on test_auth.py."}]`, usage `1200/0/1000` |
| 4 | `ev-3#1` | `atif.action.start` | `action.id=toolu_01`, `action.type=tool`, `gen_ai.tool.name=Bash`, `gen_ai.tool.call.arguments={command: "pytest test_auth.py"}` |
| 5 | `ev-3` | `atif.step.end` | `source=agent`, `gen_ai.response.id=msg_01`, `content=[{type: reasoning, ...}, {type: text, content: "Running pytest now."}, {type: tool_call, id: toolu_01}]`, `stop_reason=tools`, usage `1200/45/1000` |
| 6 | `ev-4` | `atif.action.end` | `action.id=toolu_01`, `output=[{type: text, content: "1 passed in 0.12s"}]` (after step end) |
| 7 | `ev-5` | `atif.step.end` | `source=agent`, `gen_ai.response.id=msg_bad`, `content=[{type: text, content: " accidental extra edit..."}]`, `stop_reason=cancelled`, usage `1300/10/1200` |
| 8 | `ev-6#1` | `atif.trajectory.rewind` | `rewind.after_event.id=ev-4` (reason derived: `retry`) |
| 9 | `ev-6` | `atif.step.end` | `source=agent`, `gen_ai.response.id=msg_02`, `content=[{type: text, content: "All auth tests pass."}]`, `stop_reason=completed`, usage `1300/20/1200` |

`ev-7` (`status: completed`) is not emitted: status is derived from the last step's
`stop_reason` (`completed`).

Consolidates to `traj-1` steps 1-3 and `traj-1#retry-1` (`parent_event_id=ev-4`, step 3 =
`msg_bad`), matching `session.atif.jsonl` minus the deferred fields (environments, canonical,
cost, agent version/provider). Step 2 `event_ids` is `[ev-2, ev-3]` as in ATIF; `toolu_01` is
`[ev-3#1, ev-4]` (ATIF `[ev-3, ev-4]`) because `ev-3` fans out.

## Deferred

- Session metadata (`SessionPatch`, `atif.session.update`)
- Trajectory status/patch (`max_steps`, `context_limit` set by runner)
- Out-of-band extension records and namespaced extensions
- Truncation and blob references
- Trajectory title, tags, notes, version, error message
- Delta/self-contained prefix control and copied-step provenance
- Citations
- Agent catalog (system instructions, tools, skills, MCP servers, subagents)
- Model metadata and request parameters
- Environments
- Canonical actions
- Action executor, environment, URI, nesting, detached flag
- Approval details beyond decision
- Cost, latency, retries, RL token ids/logprobs, granular usage, final metrics
- Compaction range, boundary, token counts, compaction trajectory
- Content part extras (reasoning signature/summarized, `data` part, media digest/size)

## Content

When trajectory events are enabled, content is captured: the trajectory can't be rebuilt
without it.

## Candidates for OTel

- `atif.event.sequence`: generic log ordering, see
  [semantic-conventions#1701](https://github.com/open-telemetry/semantic-conventions/issues/1701).
- `gen_ai.trajectory.id`: see
  [semantic-conventions-genai#338](https://github.com/open-telemetry/semantic-conventions-genai/issues/338).

## Validation

`weaver registry check --v2` (v0.28.0) passes with no findings for `atif/model`, including the
repo policies. Run from the repo root:

```bash
docker run --rm -u $(id -u):$(id -g) -v "$PWD:/workspace" -w /workspace -e HOME=/tmp \
  otel/weaver:v0.28.0 registry check -r ./atif/model --v2
```

`gen_ai.trajectory.id` is also defined in the draft `model/gen-ai/trajectory.yaml`; weaver does
not flag the duplicate. Delete one before merging.
