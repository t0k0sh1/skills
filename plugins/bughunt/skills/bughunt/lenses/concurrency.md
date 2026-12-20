# Lens: Concurrency

Find defects that appear only when two or more threads, tasks, processes, or signal handlers interleave.

## Method

1. Find the concurrent actors in scope: threads, thread pools, async tasks, goroutines, worker processes, signal and interrupt handlers, callbacks run by a framework on its own threads, and other instances of the same service sharing a database, file, or cache.
2. List the shared mutable state: globals, statics, singletons, fields of objects reachable from more than one actor, caches, files, and database rows.
3. For each piece of shared state, list every access site and which lock, transaction, or other guard is held there. An access with no guard, or with a different guard than the others, is where to look.
4. Find check-then-act sequences and read-modify-write sequences on shared state (`if not exists: create`, `x = get(); set(x + 1)`), and check whether they are atomic.
5. For each lock, find the order in which locks are taken across the code. Two paths that take the same locks in opposite orders can deadlock. Also check locks held while calling unknown code, waiting on I/O, or awaiting.
6. In async code, check for blocking calls on the event loop, shared state changed across an `await`, tasks that are never awaited, and cancellation that leaves state half-updated.
7. Check the memory model where it matters: publication of objects to other threads without a happens-before edge, double-checked locking, and non-atomic updates to 64-bit or compound values.

## Common faults

Data races, lost updates, check-then-act races, deadlock from lock ordering, lock held across I/O, non-thread-safe collections or libraries shared across threads, unsafe lazy initialization, async functions that are not awaited, and signal handlers that call non-reentrant functions.

## Not a finding

State used by a single actor only, or code the framework is documented to serialize. Report an interleaving as confirmed only when every step of it is allowed; otherwise label it plausible and name the step.
