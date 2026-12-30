---
name: show-me
description: Pick and draw the smallest text visual (call tree, component tree, file tree, pseudocode, shape diff, Mermaid) that makes a structure, a flow, or a change clear. Use when the user asks to see or visualize how something works or what changed, when an explanation would make the reader rebuild a hierarchy, call order, or before/after from prose, or when another skill needs a visual, such as for a PR body. Not for charts of numbers or UI mockups.
user-invocable: false
---

# Show me

Draw the smallest view that makes the key point clear, next to the short text it supports. Without a topic from the caller, take the point under discussion.

## Pick the view

| The point is | Draw |
| --- | --- |
| Logic or an algorithm | Pseudocode |
| What calls what at runtime | Call tree |
| UI structure, state, and module boundaries | Component tree, with the file or package in parentheses |
| Which file is responsible for what | Shallow file tree, with a `#` note per entry |
| Messages between components over time, or a flow with branches that rejoin | Mermaid, where it renders |
| What changes in any of these | Shape diff |
| A shape that is mostly new, or that the reader will copy | The whole block, as real code |

One view is usually enough. Add a second only when it makes a different point.

Mermaid renders on GitHub and in most Markdown viewers, but a terminal shows its source. In a terminal reply, draw messages as a numbered list, and a flow with branches as pseudocode: `if`/`else`, then the step where the branches rejoin, once, after them.

## Shape diff

A shape diff is a `diff` block over a sketch, not over the source: it shows the change in structure without the lines that carry it out. Keep enough unchanged lines to place the change.

Call tree:

```diff
 submitForm
   createSession
     persistPrompt
+    expandSkillMention
     launchAgent
   navigateToSession
+    subscribeToEvents
```

File tree:

```diff
 src/
 ├── commands/
+│   └── show-me.ts       # expands the slash command
-└── transport.ts
+└── transport/
+    ├── client.ts
+    └── stream.ts
```

Pseudocode:

```diff
 on(save)
+  if content is unchanged
+    return cached result
   write new content
+  invalidate cache
```

## Keep it true and small

- Take names, order, and nesting from the code or document you read, not from memory. Mark a part that you did not check.
- Keep only the calls, files, props, states, and boundaries that the reader needs for this point. Show a cut with `...` when its absence would mislead.
