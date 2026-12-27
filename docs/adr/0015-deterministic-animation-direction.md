# ADR 0015: Deterministic animation direction in Prompt 1

- Status: Accepted
- Date: 2026-12-27

## Context

A cartoon-studio foundation needs animation stages without implying that real image or video generation is authorized.

## Decision

Prompt 1 represents storyboard, animation, and edit stages with deterministic mock outputs and valid artifact paths. FFmpeg visual effects are compiled and tested as data transformations. No model weights, real image generation, or real video generation are included.

## Consequences

Later real animation providers must implement the existing interfaces, validate outputs, preserve seeds/references where supported, and record provenance and licenses. Mock artifacts must always be described as test media.
