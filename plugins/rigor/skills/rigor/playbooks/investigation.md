# Investigation

Read-only. The output is a cited explanation or a recommendation, not a code change.

1. Before reading any code, restate in your own words, in plain language: the question, the problem behind it that the user is trying to solve, and what the answer will be used for. Keep your own theory of the answer out of it. Stop and wait for the user to confirm or correct it, and restate again after a correction.
2. Trace the code the question is about. For "why is it like this" questions, also read the history: `git log -L` or `git blame` on the relevant lines, and the commits and PRs that introduced and changed them.
3. Check each claim against the code or a run before stating it. Mark anything you could not confirm as inferred.
4. Produce the answer: overview, key concepts, how it works, where things live (file:line), gotchas. If the request is a choice between alternatives, give a recommendation with a trade-offs table instead.
5. If the investigation shows a code change is needed, stop and hand back to the user. Do not switch to Bug fix or Feature on your own.

The report must contain: the answer with file:line citations, which claims are inferred rather than confirmed, and for "are we sure?" questions your real judgment with reasons. Push back if the premise of the question is wrong.
