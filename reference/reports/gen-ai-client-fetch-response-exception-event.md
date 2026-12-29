# Client Fetch Response Exception Event

> **[Semantic Convention](../../docs/gen-ai/registry/events/gen_ai.client.fetch_response.exception.md)**

## Conditionally Required

| Attribute | Supporting Libraries |
| --- | --- |
| exception.message | [openai] |
| exception.type | [openai] |

## Recommended

| Attribute | Supporting Libraries |
| --- | --- |
| exception.stacktrace | [openai] |
| gen_ai.trajectory.id | (none) |
| gen_ai.trajectory.root_id | (none) |

[openai]: ../scenarios/openai/scenario.py
