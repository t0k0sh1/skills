# Lens: Error handling and data integrity

Find failures that are hidden, mishandled, or that leave persistent state wrong.

## Method

1. List the operations in scope that can fail: I/O, network, parsing, external calls, allocation, and anything documented to throw or return an error.
2. For each, follow what happens on failure. Look for errors swallowed by an empty or overly broad `catch`, ignored return codes, errors logged and then treated as success, fallback values that callers cannot tell from real data, and retries that hide a permanent failure.
3. For each write to persistent state (database, files, queues, external APIs), find what happens if the process fails halfway: partial writes, missing transactions, multi-step updates with no rollback or compensation, and files written in place instead of written then renamed.
4. Check retries and redelivery: whether the retried operation is idempotent, whether retries have a bound and backoff, and whether a message can be processed twice or lost.
5. Check validation at boundaries: data accepted from outside is parsed into the internal types at the boundary, and invalid data is rejected there rather than stored.
6. Check conversions and encodings that can lose data: truncation, precision loss, time zone loss, and lossy character encoding on the way to storage.

## Not a finding

A broad `catch` at a top-level boundary that logs and reports the error, or a best-effort operation whose loss is documented as acceptable.
