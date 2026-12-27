# ADR 0008: validated effects and FFmpeg discovery

- Status: Accepted
- Date: 2026-12-27

## Context

Effect descriptions can come from untrusted text and the test environment may not have system FFmpeg.

## Decision

Validate and optionally clamp audio/visual effect parameters before compilation. Compile to FFmpeg filter graphs without a shell. Discover system FFmpeg first, then the `imageio-ffmpeg` binary; tests exercise every audio effect with real FFmpeg.

## Consequences

Unexpected LLM/provider output cannot directly become an unsafe command or unbounded parameter. Visual effects are compiled as foundation graphs, not a claim of finished video rendering. FFmpeg errors are reported as actionable diagnostics.
