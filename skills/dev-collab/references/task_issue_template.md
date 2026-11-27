# Task Issue template — dev-collab task-pool watchdog

Use this template for tasks intended to be machine-counted as claimable. The watchdog
does not infer readiness from an issue being open. Keep the status fields accurate.

```text
TASK_POOL_STATUS: CLAIMABLE
PRIMARY_EXECUTOR: <exact seat id from .collab/config.json>
DEPENDENCIES: NONE
BLOCKERS: NONE
```

## Scope

State the bounded change and files/modules allowed to change.

## Acceptance criteria

- [ ] State observable behavior, including required failure paths.
- [ ] State compatibility/regression requirements.

## Evidence

- Required tests and actual result evidence.
- Exact commit/PR SHA and a reviewable GitHub link.

## Dependencies

List dependencies or write `NONE`. The machine-readable field above must be
`NONE` or `SATISFIED` before the task counts as claimable.

## Blockers

List active blockers or write `NONE`. The machine-readable field must be
`NONE` before the task counts as claimable.

## State transitions

- Before work starts, keep `TASK_POOL_STATUS: CLAIMABLE` and leave the Issue unassigned.
- Once claimed, assign the Issue and change the field to `IN_PROGRESS`.
- After delivery, change it to `AWAITING_ACCEPTANCE` and leave a `DELIVERED_FOR_REVIEW` comment.
- For blocked work, use `BLOCKED`; for unmet dependencies, use `WAITING_DEPENDENCY`.
- After an independent PASS, close the task or mark it complete according to the repository's actual workflow.
- Do not mark a task CLAIMABLE just to increase the pool count. A missing or unclear field excludes it.

## Watchdog behavior

The watchdog counts only OPEN, unassigned issues carrying the configured task-pool label
whose fields and required sections all pass the checks above and whose
`PRIMARY_EXECUTOR` matches the configured `primary_executor` seat. It never creates
issues or assigns work. Below-threshold wakeups use the planner seat's explicit
`hook_command` adapter only; other adapters remain unsupported until implemented and
tested, rather than guessing BSK command syntax.
