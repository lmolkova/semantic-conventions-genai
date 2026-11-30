# ATIF v2 and OTel: design notes

## Two ways to look at the same thing

- Trajectories are a different view of what happened. Trajectory streaming focuses on
  input/output; OTel focuses on instrumentable operations.
- If we designed the missing pieces in OTel, they would follow the operation lifecycle,
  since context propagation, correlation, and distributed tracing are built around it.
  We'd still emit events for operation/trajectory start, chunks, and updates. Span end is a
  natural step end.
- Trajectories could have been built on this model, but they are more linear and log-like.
  If OTel had influenced them from scratch, we'd model them differently in OTel.

## What we can do now

There may or may not be a path to OTel semconv v2 and ATIF v3. Regardless, admit there are
two worlds and figure out how to live in both:

- Define the OTel to ATIF v2 mapping in ATIF to start with. Donate/contribute what's generic
  to OTel once it's baked.
- ATIF v2 defines OTel events as a native format: harnesses can emit trajectory events via
  OTel. Benefits:
  - standard export path, OTel environments, and OTLP
  - standard envelope
  - trajectory events come with other correlated telemetry: other logs, GenAI and non-GenAI
    spans, metrics
  - useful for general observability, not only for recording trajectories: people can query
    them in their existing backends and use them for debugging alongside the rest of their
    telemetry
- ATIF v2 adopts OTel attributes and conventions where there's a strong match (e.g.
  `gen_ai.agent.name`, main agent entity).

## Mapping from existing OTel spans

| Trajectory event | Mapped from OTel spans |
|---|---|
| `trajectory.start` | none |
| `trajectory.rewind` | none |
| `step.start` | none |
| `step.update` | none |
| `step.end` (user) | `invoke_agent` |
| `step.end` (agent) | inference |
| `action.start` | none |
| `action.update` | none |
| `action.end` | `execute_tool` |

## Mapping from operation lifecycle events (hypothetical)

| Trajectory event | Mapped from OTel events |
|---|---|
| `trajectory.start` | `gen_ai.trajectory.start` (Harbor) |
| `trajectory.rewind` | `gen_ai.trajectory.rewind` (Harbor) |
| `step.start` (user) | `gen_ai.invoke_agent.start` |
| `step.end` (user) | `gen_ai.invoke_agent.start` |
| `step.start` (agent) | `gen_ai.inference.start`, `gen_ai.invoke_agent.start` |
| `step.update` (agent) | `gen_ai.inference.chunk`, `gen_ai.invoke_agent.chunk` |
| `step.end` (agent) | `gen_ai.client.inference.operation.details`, `gen_ai.invoke_agent.operation.details` |
| `action.start` | `gen_ai.execute_tool.start` |
| `action.update` | `gen_ai.execute_tool.update` |
| `action.end` | `gen_ai.execute_tool.operation.details` |
