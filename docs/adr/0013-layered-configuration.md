# ADR 0013: Explicit layered configuration

- Status: Accepted
- Date: 2026-12-27

## Context

Configuration can come from packaged defaults, hardware profiles, YAML, environment/dotenv, and CLI options. Undefined precedence causes surprising provider and workspace behavior.

## Decision

Apply layers from lowest to highest: built-in/packaged defaults, selected hardware profile, explicit YAML file, environment variables (including an optional dotenv source), then explicit CLI overrides. Validate the merged result with Pydantic. Never store provider secrets as ordinary configuration fields.

## Consequences

CLI config/profile options must select sources deterministically. Tests must prove that a higher layer wins without erasing unrelated lower-layer values. Packaged YAML remains available in non-editable installations.
