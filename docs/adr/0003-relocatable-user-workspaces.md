# ADR 0003: relocatable per-user workspaces

- Status: Accepted
- Date: 2026-12-27

## Context

Local folders, Colab `/content`, Drive, and Kaggle `/kaggle/working` have different roots and lifetimes.

## Decision

`Workspace` owns one caller-selected root. User directories contain UUIDs only; relative paths are validated and resolved beneath their permitted root. Episode checkpoints and job state live beside the episode so a moved workspace can resume.

## Consequences

Callers choose the root through configuration or `--workspace`. Absolute paths, parent traversal, drive paths, and symlink escapes are rejected. The workspace still needs OS-level permissions and backup for durability; relocation does not make ephemeral storage persistent by itself.
