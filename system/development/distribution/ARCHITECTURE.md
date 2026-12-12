# Skill Distribution System Architecture

> Status: normative target architecture, version 1
>
> This document describes the intended system contract. It does not claim that every capability is implemented or that every client has passed runtime validation. See [Client Contract](CLIENT_CONTRACT.md), [Client Report Protocol](CLIENT_REPORT.md), and [Decision Record](DECISIONS.md) for verified state and open decisions.

## 1. Purpose

The distribution subsystem deploys repository-owned skills to multiple agent clients without creating multiple manually maintained copies of skill content.

It is a **system deployment capability**, not a skill. Individual skills describe what an agent should do; the distribution system discovers, packages, installs, verifies, updates, and removes those skills.

## 2. Core invariants

1. **One canonical source.** Skill content is maintained in this repository. Client installation directories are deployment outputs, never authoring locations.
2. **One distribution engine.** All supported clients use the same discovery, dependency, staging, integrity, and rollback logic.
3. **Thin client adapters.** Client-specific differences are configuration or small adapters: target location, artifact format, and verified filesystem/runtime capabilities. Do not fork the distribution algorithm per client.
4. **Dependency closure matters.** A skill is deployable only when every declared required resource is available in the target runtime or included in a generated deployment artifact.
5. **Fail closed.** Unknown clients, unsafe paths, unresolved dependencies, unsupported link types, and integrity mismatches stop deployment before the target is changed.
6. **Runtime evidence is separate from package evidence.** A successful copy/hash check does not prove the client discovered, loaded, or executed a skill.

## 3. Logical architecture

```text
Repository (canonical sources)
├── system/skills/<skill-id>/             skill instructions and owned assets
├── system/                        shared system-level rules/resources
└── other declared shared assets
          |
          v
Distribution engine (system/distribution/)
├── discover skills
├── resolve dependency closure
├── validate client report and destination
├── build deployment plan/artifact
├── stage and install atomically
├── verify hashes, links, and dependencies
└── update / rollback / uninstall managed outputs
          |
          +-------------------+-------------------+
          v                   v                   v
    Office Raccoon         WorkBuddy            Other clients
    runtime report         bundle/import        runtime report
    direct copy            adapter              direct copy
```

The engine owns policy and execution. A client adapter supplies facts about the running client; the engine validates those facts before using them.

## 4. Source model

### 4.1 Skill source

A skill package is discovered from `system/skills/<skill-id>/SKILL.md`. Its directory contains the skill's own instructions and assets, such as scripts, templates, and references.

The directory name is the stable skill identifier unless a future explicit manifest defines a different ID. The engine must not hard-code the current number of skills.

### 4.2 Shared canonical resources

Resources outside a skill directory remain owned by their canonical repository location, for example `system/` or another skill package. A consuming skill must declare such dependencies; it must not silently assume that a sibling directory or repository root exists on the client.

### 4.3 Generated deployment artifacts

A deployment artifact may contain generated copies of external dependencies when a client cannot access the repository checkout. Such copies are build outputs, not new sources of truth.

Every materialized dependency must carry provenance sufficient to identify:
- canonical repository-relative source path;
- owning skill or system area;
- source content hash;
- consuming skill(s);
- artifact/build identity.

Do not hand-edit generated dependency copies. Rebuild them from canonical sources.

## 5. Dependency model

The engine must distinguish:

- **intra-skill assets**: physically inside the skill package;
- **repository dependencies**: resources elsewhere in the same checkout;
- **client/runtime dependencies**: capabilities or files supplied by the client itself.

A dependency declaration must identify the dependency and its canonical source. Resolution must:
1. reject missing paths;
2. reject paths that escape the repository root;
3. detect dependency cycles;
4. calculate the transitive closure;
5. report which consuming skills require each resource;
6. record content hashes in the deployment manifest.

A skill is not marked portable merely because its own directory hash matches.

## 6. Link and path policy

### 6.1 Directory links

Directory-level symlinks are prohibited for client skill roots. Office Raccoon's tested runtime does not discover a skill when the entire skill directory is a symlink.

### 6.2 File-level links

File-level symlinks may be used only when:
- the target is within the canonical repository root;
- the link type is supported by the target client;
- the deployed link resolves after installation;
- the dependency is included in the deployment manifest and verification;
- the link does not become dangling when the package is moved.

Office Raccoon has passed isolated runtime discovery, reading, and ACP execution for a real skill directory containing file-level symlinks. This is evidence for that tested runtime path only; it is not evidence for WorkBuddy or every import mechanism.

A copy operation that preserves symlink objects must still validate the resulting link target. Preserving a relative link verbatim is not sufficient if moving the directory changes what the relative path resolves to. Where a client cannot safely follow a repository link, generate a self-contained dependency artifact instead.

### 6.3 Skill-relative paths

Scripts and resources must be resolved relative to the skill's own root or the script's own location, never relative to process `cwd`. Client sessions may run with the user's workspace as `cwd`.

## 7. Distribution lifecycle

The standard lifecycle is:

1. **Discover** canonical skills dynamically.
2. **Resolve** selected skills and their transitive dependencies.
3. **Request target report** from the client adapter/runtime.
4. **Validate** client identity, evidence level, destination, permissions, and capabilities.
5. **Plan** the exact files and operations; support dry-run.
6. **Stage** output outside the live target.
7. **Verify staged output** against expected file/link/dependency manifests.
8. **Install atomically**; do not partially replace a live skill set.
9. **Verify installed output** and record the deployment manifest.
10. **Runtime validate** using the actual client when the client or runtime contract changes.
11. **Rollback** to a verified prior state if installation fails.

Existing unmanaged files must never be silently overwritten or deleted. Updates must identify files owned by this distribution system. Uninstall must remove only outputs recorded as managed by it.

## 8. Client adapter contract

Each client entry must declare, at minimum:

- stable client key;
- deployment mechanism: direct directory install or generated package/import;
- report emitter/API or supported artifact format;
- supported link types and link traversal behavior;
- whether the client requires reload/restart;
- verification procedure;
- evidence status: `PASS`, `FAIL`, or `UNCERTAIN`;
- date/revision of the evidence.

Do not infer a client's support from another client or from a generic Agent Skills convention.

### 8.1 Runtime-reported discovery target

For direct-directory clients, the client adapter must emit the [Client Report Protocol](CLIENT_REPORT.md). The report identifies the exact discovery path observed by the running client, client version, platform, evidence source, install mode, and reload requirement.

The report is not trusted merely because it is valid JSON. The distribution engine independently verifies client registration, direct-directory support, path containment under the current user's home, symlink policy, directory type, and write access. Version 1 accepts only runtime-observed reports and copy deployment.

A report's evidence label is an adapter assertion, not a cryptographic attestation. It must be backed by the named client API/runtime probe and retained as evidence. Until a client emitter has been implemented and tested, that client remains UNCERTAIN for self-reporting. Bundle/import clients remain on their artifact adapter and do not pretend to have a direct filesystem target.

The existing static path in the client registry is a compatibility fallback, not proof of the active runtime target.

## 9. Verification layers

| Layer | What it proves | What it does not prove |
|---|---|---|
| Source validation | Skill structure and dependency declarations are valid | Client can load the skill |
| Client target report | Adapter claims the active runtime scans a particular path | Claim is authentic or skill is loaded |
| Artifact integrity | Files and links match the expected manifest | Runtime can resolve dependencies |
| Installation integrity | Installed output matches the artifact | Client has reloaded/discovered it |
| Runtime discovery/read | Client finds and reads skill instructions | Scripts work |
| Runtime execution | Client invokes scripts/resources successfully | Other clients behave the same |
| End-to-end skill test | A representative skill workflow completes | Every skill/client combination is covered |

## 10. Scope boundaries

The distribution subsystem does not:
- author or rewrite skill instructions;
- change novel-generation workflows;
- mutate canonical skill sources during deployment;
- store client credentials or private settings;
- assume that all clients scan `~/.agents/skills`;
- claim a client is supported without client-specific evidence.

Implementation status is tracked in the repository and PR. When implementation and this target contract differ, document the gap explicitly; do not silently weaken the contract to match incomplete code.
