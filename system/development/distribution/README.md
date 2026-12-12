# GPT Novel Skill Distribution

The distribution engine is system-level code. Its implementation and configuration live in `system/distribution/`; all engineering documentation lives in `system/development/distribution/`.

## Documentation

Read these before changing behavior:

1. [Architecture](ARCHITECTURE.md) — system boundaries, dependency closure, link/path policy, lifecycle.
2. [Development Rules](DEVELOPMENT_RULES.md) — invariants, safety rules, evidence standards, definition of done.
3. [Client Contract](CLIENT_CONTRACT.md) — adapter requirements, evidence matrix, WorkBuddy validation plan.
4. [Client Report Protocol](CLIENT_REPORT.md) — runtime-reported discovery targets and validation.
5. [Decision Record](DECISIONS.md) — accepted decisions ADR-001 onward.

These documents describe the target architecture, not a claim that all capabilities are implemented. The current implementation rejects symlinks inside skill packages. Since the dependency-closure work (issue #59) `export` materializes the declared dependency closure: the package is the skill's physical files plus its `required` dependencies and their transitive skill-owned dependencies under `external/`, and the in-package manifest `.gpt-novel-deps.json` records each resource's source skill, owner, and sha256. Since issue #85 stage 3a a declaration may also carry an optional `dest`, in which case the resource ships at that in-package path instead of `external/<repo-path>` and the manifest records both (see [Decision Record](DECISIONS.md) ADR-012); landing conflicts are rejected before anything is written, so a rejected export leaves no output tree. Client *loading* of exported packages remains unverified (ADR-009): package generation success is not a claim that WorkBuddy or any client can load it.

## Commands

List discovered skills:

```bash
python3 system/distribution/skillctl.py list
```

For a client adapter that has emitted a runtime-observed report, validate and install to that exact reported target:

```bash
python3 system/distribution/client_target.py validate --report /path/to/client-report.json
python3 system/distribution/client_target.py install --report /path/to/client-report.json --dry-run
python3 system/distribution/client_target.py install --report /path/to/client-report.json
python3 system/distribution/client_target.py verify --report /path/to/client-report.json
```

The legacy `skillctl.py install --client ...` and `verify --client ...` commands remain available as explicit operator-selected fallbacks. They use the configured path and do not constitute a client self-report.

For bundle/import clients, continue to export through the registered adapter:

```bash
python3 system/distribution/skillctl.py export --client workbuddy --output /tmp/gpt-novel-workbuddy-upload
```

Existing target skill directories are never overwritten silently. Use `--force` only after reviewing the target; replacements preserve timestamped backups. `--dry-run` performs discovery and hashing without writing files.

## Source and dependency boundary

The canonical skill sources remain in `system/skills/<name>/`. The repository currently contains 19 dynamically discovered skill packages. Package hashes cover regular files physically inside each individual skill directory, excluding legacy root `install.sh` and transient cache files. `export` additionally materializes the declared dependency closure (`required` dependencies plus their transitive skill-owned dependencies under `external/`, or at a declared `dest`; in-package manifest `.gpt-novel-deps.json`); `list`/`install`/`verify` over local directories still cover the physical skill directory only.

Known unresolved dependencies of `novel-spine-architect` remain owned by `novel-chapter-collab` and `system/writing-rules.md`; no duplicate canonical copies are introduced. See [Client Contract](CLIENT_CONTRACT.md) and [Decision Record](DECISIONS.md).

## Client evidence boundary

Office Raccoon isolated runtime discovery/read/file-symlink script execution passed; production installation remains separately gated. WorkBuddy remains UNCERTAIN pending independent runtime validation. Qoder and generic Agent Skills claims remain scoped to their recorded evidence.

The client-report ingestion protocol is implemented for direct-directory clients, but runtime report emitters are not yet implemented for every client. A protocol-valid report must be based on an actual runtime observation; static defaults and documentation are not sufficient. A successful install/hash check does not prove that the client has reloaded, discovered, or executed the skill.

No production deployment or merge is authorized by this documentation.
