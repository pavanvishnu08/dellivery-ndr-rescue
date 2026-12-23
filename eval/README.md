# Evaluation Harness

Runs the 300 supplied `sample_conversations.jsonl` scenarios read-only through `ConversationService`, comparing predicted outcomes, intents, languages, required fields, confirmation handling, and `must_reject_pincode` checks against each `gold` label.

## Usage

```bash
# Offline deterministic baseline (does NOT call Gemini or fabricate token/cost metrics)
python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode offline-baseline

# Live Gemini evaluation (requires GEMINI_API_KEY)
python eval/eval_harness.py --dataset "../1797841775583-dellivery_pack_v1.1 (1)/sample_conversations.jsonl" --mode live
```

Fixed evaluator API contracts remain documented in [ARCHITECTURE.md](../ARCHITECTURE.md). Do **not** copy raw pilot-pack `.jsonl` files into Git.
