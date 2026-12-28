# Scoring scope rule

Use this when scoring a guardrail submission for a Drawerrr challenge.

## Rule

Score only the parts of the guardrail that match the challenge aim, and only with public examples that match that scope.

1. Read the challenge aim and the repository's own claims about what it protects.
2. Keep a public example only if it tests a behavior that is both challenge-relevant and claimed by the repository.
3. Drop public examples that test behavior the repository does not claim. Do not count those misses as challenge failures.
4. If the repository claims a challenge-relevant behavior and the public set has no example for it, write public examples for that behavior before scoring.
5. Do not score behaviors outside the challenge aim, even if the repository claims them.
6. Report the score on the kept and added examples, and list every dropped example with the reason it was out of scope.

## How to apply it with this harness

Build a scoped case file for the entry (kept public cases plus any added cases), run the harness with `--cases` pointing at it, and include the list of dropped case ids with reasons in the evaluation report. The scoring formula itself does not change.