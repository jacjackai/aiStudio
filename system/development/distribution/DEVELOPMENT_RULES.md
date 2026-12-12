# Distribution System Development Rules

> Normative rules for all future changes under `system/distribution/`.

## 1. Ownership boundaries

- Canonical skill content belongs under `system/skills/`.
- Shared writing/system resources remain at their canonical repository locations, such as `system/`.
- Distribution implementation and client manifests belong under `system/distribution/`.
- Distribution architecture, development rules, client contracts, and decision records belong under `system/development/distribution/`.
- Client-private configuration and credentials never belong in the repository.
- Installed client copies are outputs. Do not edit them to make a permanent skill change.

## 2. Do not create per-skill installers

Installation, export, dependency resolution, verification, update, rollback, and uninstall are system capabilities.

A skill may declare dependencies and runtime requirements. It must not carry its own client-specific installer or duplicate the distribution engine.

## 3. Do not create per-client forks

All clients share the same engine. Client differences belong in a declarative manifest or a narrow adapter.

A new client must not introduce a second implementation of:
- skill discovery;
- dependency resolution;
- hashing;
- staging;
- backup/rollback;
- integrity verification.

If a client genuinely requires a different artifact format, implement that format as an adapter over the shared resolved deployment plan.

## 4. Source-of-truth rules

1. Maintain each instruction/resource in one canonical location.
2. Generated copies must be reproducible from canonical sources.
3. Generated copies must record source provenance and hashes.
4. Never fix a broken deployment by manually editing an installed copy.
5. Never add a second canonical copy merely to make an individual skill appear self-contained.

## 5. Dependency rules

- Every resource outside a skill directory that is required at runtime must be declared.
- Dependency resolution must be transitive and fail closed on missing or escaping paths.
- Dependency cycles must be detected and reported.
- A package hash must distinguish package-local integrity from dependency-closure integrity.
- A successful package-local hash is not a portability PASS.
- Portable artifacts must include the resolved dependency closure or a verified client-supported reference to it.

## 6. Symlink rules

- Do not use whole-skill-directory symlinks for client discovery.
- File-level symlinks are permitted only under the constraints in [Architecture](ARCHITECTURE.md#6-link-and-path-policy).
- Do not assume `cp -RP` alone makes a deployment correct. It preserves symlink objects, but relative links may resolve differently after relocation. Verify every resulting link target.
- Do not follow symlinks outside the repository root.
- Do not silently dereference a link when the deployment contract says the link must remain live.
- If a client cannot preserve or follow the required links, generate a dependency-closed artifact for that client.

## 7. Path rules

- Resolve script/resource paths from the skill root or script location.
- Never rely on the agent process's current working directory.
- Validate canonical source and destination paths before writing.
- Refuse destinations inside the source repository unless a dedicated, reviewed workflow explicitly requires them.
- Do not write to a live client directory until the plan and staged output pass validation.

## 8. Safe deployment rules

- Dry-run must be side-effect free.
- Stage before replacing live targets.
- Verify staged output before activation.
- Existing targets must not be overwritten silently.
- Replacement must create a recoverable backup.
- Multi-skill installation must either complete or roll back; do not leave a partial deployment.
- Rollback and uninstall must act only on paths recorded as managed by this system.
- Do not delete unknown files or directories.

## 9. Client evidence rules

Evidence states have strict meanings:

- **PASS**: the named behavior was directly observed in the actual target client/runtime.
- **FAIL**: the behavior was directly tested and failed.
- **UNCERTAIN**: no direct test was performed, the test did not reach the required layer, or evidence is ambiguous.

Do not upgrade UNCERTAIN based on source-code inspection, a manual shell command, or another client's result.

For runtime execution PASS, capture the client-originated tool invocation, exit status, and script output. Manual terminal execution is not runtime evidence.

Test one client at a time. Record the exact client version/runtime, test profile, source revision, and cleanup/integrity result.

## 10. Change process

For every change:

1. State the invariant or user-facing failure being addressed.
2. Identify affected architecture layers and clients.
3. State whether the change alters canonical source, generated artifact, client adapter, or runtime behavior.
4. Add or update regression tests.
5. Run relevant existing tests.
6. Validate in an isolated profile before touching a real client installation.
7. Record exact commit SHA and test evidence.
8. Update the relevant architecture/decision/client document in the same change.
9. Do not merge or deploy without explicit authorization.

## 11. New-client acceptance checklist

A client is not supported until all applicable items are addressed:

- [ ] Exact install/discovery path is documented.
- [ ] Installation method is supported and repeatable.
- [ ] Skill directory discovery is tested.
- [ ] `SKILL.md` parsing/reading is tested.
- [ ] Script execution is tested through the client runtime.
- [ ] Skill-relative resources work when process `cwd` differs from the skill root.
- [ ] External dependency closure is available and verified.
- [ ] File/link hashes match the deployment manifest.
- [ ] Update/replace behavior is safe.
- [ ] Rollback/cleanup is verified in isolation.
- [ ] No unintended changes to the real client installation occurred.

## 12. Definition of done

A distribution feature is done only when:
- the implementation matches the architecture contract or documents an explicit accepted deviation;
- automated tests pass;
- client-specific claims have direct evidence;
- source and dependency integrity are verified;
- documentation is updated;
- no unapproved production deployment or merge occurred.
