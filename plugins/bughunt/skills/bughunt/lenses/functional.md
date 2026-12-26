# Lens: Functional

Find code that returns a wrong result, takes a wrong branch, or crashes on input it should handle.

## Method

1. For each unit in scope, find its contract: function names and signatures, types, docs, tests, call sites, and in range mode the commit messages. The contract is what callers rely on, not what the code happens to do.
2. Walk the inputs at the edges of the contract through the code: empty, one element, the limit, one past the limit, zero, negative, missing or null, duplicates, unsorted, Unicode and multi-byte text, very large values, time zones and DST, leap days, and locale.
3. At each branch, ask which inputs reach each side and whether that side is right for them. Look for inverted or off-by-one conditions, `<` versus `<=`, wrong operator precedence, floating-point equality, case-sensitivity mistakes, wrong regex anchoring, fall-through, a missing `else` or default case, copy-paste errors between parallel branches, and code that can never run but was meant to.
4. Follow each value across a boundary between functions or modules: units, encodings, ranges, integer overflow and truncation, indexing (0- or 1-based), argument order, ownership, shadowed or stale variables, and mutation of a shared default or of an argument the caller still uses.
5. Check what the tests assert against the contract. A path no test reaches, or a test that would still pass with the bug present, points at where to look harder.
6. In range mode, compare old and new behavior for every caller of changed code. A changed default, return shape, error, or ordering breaks callers that were not changed.

## Not a finding

Style, naming, or a design you would have done differently, when the behavior is right.
