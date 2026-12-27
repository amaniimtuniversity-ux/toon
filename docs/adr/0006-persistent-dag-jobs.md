# ADR 0006: persistent DAG jobs and checkpoints

- Status: Accepted
- Date: 2026-12-27

## Context

A mock episode has dependent script, storyboard, voice, visual, animation, edit, and final stages and must survive interruption.

## Decision

Use validated DAG stages with declared inputs/outputs and stable topological ordering. Atomically persist stage and item checkpoints, content-addressed outputs, job state, cancellation, and time budgets. Resume skips matching completed stages and reuses completed items.

## Consequences

A paused or failed run can continue without repeating earlier work. Cancellation remains persistent across a new `run` call. Time budgets pause work rather than silently claiming completion. Exactly-once external side effects are not guaranteed by this local checkpoint design.
