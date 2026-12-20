# Lens: Resource leaks

Find resources that are acquired and not released on every path, and memory that grows without bound.

## Method

1. List every acquisition in scope: file and socket handles, database connections and cursors, transactions, locks, threads, processes, timers, event listeners and subscriptions, temporary files, native memory, GPU buffers, and pooled objects.
2. For each, find where it is released, then walk every path from the acquisition to the end of its owner's life: normal return, early return, `break` and `continue`, thrown exceptions, cancellation, timeouts, and errors raised by the release itself.
3. Check that the release is tied to scope by the language's mechanism (`with`, `try`/`finally`, `defer`, `using`, RAII, `try-with-resources`), and that ownership is clear when the resource is passed to or returned from another function.
4. Find long-lived containers: module-level or static collections, caches, registries, listener lists, and maps keyed by request, user, or session. Check what removes entries. A container that only grows is a memory leak.
5. Check references that keep large objects alive: closures captured by long-lived callbacks, back references, and listeners never removed from a longer-lived emitter.
6. For goroutines, threads, tasks, and child processes, check that each one ends: who waits for it, cancels it, or closes the channel it blocks on.

## Common faults

A handle closed only on the success path, a connection not returned to the pool after an exception, a lock not released on error, an unbounded cache, a listener added per request, a goroutine or task blocked forever on a channel or future, and a child process that is never reaped.

## Not a finding

A resource whose lifetime is the whole process and that the process does not acquire again, or one the runtime is documented to release for you.
