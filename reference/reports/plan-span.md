# Plan Span

> **[Semantic Convention](../../docs/gen-ai/registry/spans/gen_ai.plan.internal.md)**

## Required

| Attribute | Supporting Libraries |
| --- | --- |
| gen_ai.operation.name | [crewai], [langchain] |

## Conditionally Required

| Attribute | Supporting Libraries |
| --- | --- |
| gen_ai.agent.name | [crewai] |

## Recommended

| Attribute | Supporting Libraries |
| --- | --- |
| gen_ai.trajectory.id | (none) |
| gen_ai.trajectory.root_id | (none) |

[crewai]: ../scenarios/crewai/scenario.py
[langchain]: ../scenarios/langchain/scenario.py
