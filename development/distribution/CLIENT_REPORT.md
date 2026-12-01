# Client-Reported Discovery Target Protocol v1

## Purpose

A client must report the skill discovery target observed by its own runtime or supported client API. The distribution engine must not treat a path guessed from a static manifest as proof of the client's active install location.

clients.json remains the registry of known client identities and delivery kinds. For direct-directory clients, the report supplies the per-machine target path.

## Report contract

A report is UTF-8 JSON with this shape:

```json
{
  "schema_version": 1,
  "client_id": "office-raccoon",
  "client_version": "1.4.2",
  "platform": "macOS 15.2 arm64",
  "reported_at": "2026-11-25T10:00:00Z",
  "discovery": {
    "kind": "directory",
    "path": "/Users/example/Library/Application Support/office-raccoon/agent/skills",
    "evidence": "runtime-observed",
    "source": "Office Raccoon runtime discovery API",
    "install_mode": "copy",
    "reload_required": true
  }
}
```

Required fields:
- schema_version: exactly 1.
- client_id: an existing key in system/distribution/clients.json.
- client_version, platform, reported_at: non-empty strings; timestamp must be ISO-8601.
- discovery.kind: directory for this protocol version.
- discovery.path: absolute path reported by the client.
- discovery.evidence: exactly runtime-observed for an unattended direct install.
- discovery.source: identifies the client API/probe that observed the path.
- discovery.install_mode: exactly copy in v1.
- discovery.reload_required: boolean.

A report is data, not authority. The distributor independently checks that:
1. the client is registered and supports direct directory delivery;
2. the path is an absolute user-home subdirectory, not the home root or repository;
3. the reported target itself is not a symlink;
4. an existing target is a directory;
5. the nearest existing parent is writable;
6. the selected install mode is supported.

Reports based only on documentation, remembered defaults, environment guesses, or manual operator input do not authorize a direct install. They remain useful diagnostic evidence but must be marked UNCERTAIN and require a separately reviewed fallback.

## Commands

Validate without writing:

```bash
python3 system/distribution/client_target.py validate --report /path/to/client-report.json
```

Install to the exact runtime-reported path:

```bash
python3 system/distribution/client_target.py install --report /path/to/client-report.json --dry-run
python3 system/distribution/client_target.py install --report /path/to/client-report.json
```

Verify against the canonical checkout, or against a pinned skillctl fetch result:

```bash
python3 system/distribution/client_target.py verify --report /path/to/client-report.json
python3 system/distribution/client_target.py install --report /path/to/client-report.json --from /path/to/fetched-skills
```

The existing skillctl.py install --client ... interface remains an explicit operator-selected fallback. It does not claim that the client itself reported or verified the path.

## Client adapter responsibilities

A client adapter/emitter must:
- query the running client or its supported configuration API;
- report the exact directory the runtime currently scans, not merely an installer default;
- include the client version and the probe/API source;
- mark the report runtime-observed only when the active runtime's discovery target was actually observed;
- write the report locally and pass its path to client_target.py.

The distribution repository currently implements report validation and target-directed install/verify. It does not yet include runtime emitters for every client. Until an emitter is implemented and tested on a client, that client remains UNCERTAIN for self-reporting. In particular, this protocol implementation does not upgrade Office Raccoon, Qoder, or WorkBuddy runtime evidence by itself.

## Deliberate v1 limits

- Direct directory targets only. Bundle/import clients such as WorkBuddy continue through their existing export/import path.
- Copy only. No report can request symlink installation.
- Paths outside the current user's home are rejected.
- A valid report proves what the probe reported, not that the client subsequently loaded or executed the installed skill. Runtime discovery/read and execution remain separate acceptance layers.
