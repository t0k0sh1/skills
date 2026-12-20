# Lens: Performance

Find code whose cost grows faster than it should, or that does needless work on a path that runs often.

## Method

1. Find the hot paths: request handlers, loops over user-sized data, batch jobs, render loops, and code called from them. Start there; cost off a hot path rarely matters.
2. For each loop on a hot path, find what bounds its size, and what it does per iteration. Look for I/O, queries, network calls, allocation, regex compilation, sorting, and linear searches inside the loop.
3. Estimate the complexity in terms of input size, and look for nested loops over the same data, repeated scans that an index or map would replace, and string or list building by repeated concatenation.
4. Check data access: N+1 queries, missing pagination or limits, loading whole tables or files into memory, queries that cannot use an index, and caches that are never hit or never bounded.
5. Check blocking: synchronous I/O or CPU-heavy work on an event loop or UI thread, locks held across I/O, and sequential calls that could not interfere with each other.
6. If a benchmark or profiler is available and cheap, measure instead of estimating. Report the input size and the numbers with the finding.

## Common faults

Quadratic algorithms on growing data, N+1 queries, unbounded result sets, repeated work that could be hoisted out of a loop, missing or unbounded caches, blocking the event loop, chatty network calls, and serialization of large objects on every call.

## Not a finding

A micro-optimization with no growth in cost, or a slow path that runs once at startup on small, fixed input.
