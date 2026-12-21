# Evaluation Harness

Reserved for Day 2+: runs the 300 `sample_conversations.jsonl` scenarios against the fixed evaluator endpoints:

- `POST /api/eval/conversations`
- `POST /api/eval/conversations/{id}/messages`

See [ARCHITECTURE.md](../ARCHITECTURE.md) for the locked request/response contracts.
Do **not** copy raw pilot-pack `.jsonl` files into Git.
