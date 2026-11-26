# System Architecture and Repository Boundaries

## 1. Repository layers

| Directory | Responsibility | Content |
|---|---|---|
| `system/` | Shared system rules and executable system modules | Cross-project rules, module code, configuration, tests |
| `development/` | Central development documentation | System architecture, module design, development rules, contracts, ADRs, validation evidence |
| `skills/` | Agent skill source of truth | Skill instructions and skill-owned resources |
| `projects/` | Novel/project source material | Worldbuilding, outlines, manuscripts, project-specific rules and acceptance records |

## 2. Code/documentation separation

Each system module has a code location and a corresponding documentation location:

- Implementation: `system/<module>/`
- Development documentation: `development/<module>/`

For example, Distribution implementation is in `system/distribution/`, while its development documentation is in `development/distribution/`. Tests that execute or validate a module are code and live beside that module, normally under `system/<module>/tests/` or as module-local test files.

## 3. Ownership rules

1. `system/` owns shared runtime rules and system-level implementation; it is not a catch-all for design documents.
2. `development/` owns engineering documentation; it is not a second home for source code or runtime configuration.
3. `skills/` owns canonical skill content. Distribution tools may package it but must not duplicate or author it.
4. `projects/` owns novel-specific content. System rules must not absorb project-specific names, paths, or plot assumptions.
5. Generated artifacts and client installations are outputs, not canonical sources.

## 4. Adding a module

A new system module must create its implementation under `system/<module>/`, create its documentation under `development/<module>/`, register both in the relevant directory indexes, document dependencies and boundaries, and add module-local tests with exact validation evidence.

Do not create separate root-level documentation directories for individual modules, and do not place module design documents beside executable code.
