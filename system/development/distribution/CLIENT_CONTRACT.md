# Client Adapter Contract and Validation Status

> This file is the single place to record what each client supports. Status is scoped to the exact behavior tested; it is not a blanket compatibility claim.

## 1. Adapter responsibilities

A client adapter describes how the shared distribution engine delivers a resolved deployment plan to one client.

It may define:
- destination path or artifact format;
- install/reload mechanism;
- allowed file and directory link behavior;
- runtime discovery and invocation procedure;
- verification and cleanup procedure.

It must not reimplement shared discovery, dependency resolution, hashing, staging, rollback, or ownership tracking.

## 2. Required manifest fields

The exact JSON schema may evolve, but each client record must provide equivalent information to:

| Field | Meaning |
|---|---|
| `kind` | Direct directory deployment or package export |
| `target` / `path` | Exact verified client destination, if direct deployment |
| `artifact_format` | Format required by the client, if package delivery |
| `default_mode` | Default deployment mode |
| `capabilities` | Tested file/link/runtime capabilities |
| `reload_required` | Whether the client must reload after install |
| `evidence_status` | PASS / FAIL / UNCERTAIN |
| `evidence_ref` | Test report or PR comment |
| `notes` | Constraints and known limitations |

Do not place guessed paths in the manifest. A path discovered in an isolated profile must be labelled as isolated-profile evidence until the production path is independently confirmed.

## 3. Current evidence matrix

| Client | Skill discovery/read | File-level symlink | Script execution | Delivery status |
|---|---|---|---|---|
| Office Raccoon | PASS in isolated client profile | PASS for skill file and script file links | PASS through client-originated ACP bash invocation | Runtime path validated; direct production installation remains separately gated |
| WorkBuddy | UNCERTAIN | UNCERTAIN | UNCERTAIN | Not yet independently tested |
| Qoder | Existing manifest/documentation describes `~/.agents/skills` | Not established by this test round | Not established by this test round | Keep claims limited to existing evidence |
| Generic Agent Skills clients | Not established as a group | Not established | Not established | Convention is not proof of client support |

### Office Raccoon evidence details

The isolated test established:
- the skill root must be a real directory; a whole-directory symlink was not discovered;
- a real skill directory containing file-level symlinks was discovered;
- symlinked `SKILL.md` was read and parsed;
- a symlinked script was invoked through the client's ACP tool and exited successfully;
- `__file__` retained the skill-side symlink path while `realpath(__file__)` resolved to the canonical source;
- process `cwd` was the user's workspace, not the skill directory.

Therefore all skill scripts and resources must resolve paths from their own skill/script location. Do not use relative paths against process `cwd`.

The GUI “Install from Local” path was not tested. It is not a required deployment path if the supported direct filesystem installation path is used and independently verified. Do not infer GUI behavior from the runtime test.

### WorkBuddy validation plan

WorkBuddy must be tested independently, with one client at a time:

1. identify its exact supported skill installation directory or import artifact format;
2. deploy a harmless probe skill in an isolated profile/workspace;
3. verify skill discovery and `SKILL.md` parsing;
4. verify a file-level linked or dependency-closed script can execute through WorkBuddy's actual runtime;
5. verify resource resolution with process `cwd` different from skill root;
6. verify hashes and dependency closure;
7. clean up and prove no production installation changed.

Do not assume WorkBuddy shares Office Raccoon's ACP implementation, filesystem scanner, or link behavior.

## 4. Direct copy versus GUI import

The target deployment model is direct filesystem deployment when a client exposes a documented, writable, supported skill directory. GUI import is not mandatory merely because a client offers it.

Before direct deployment:
- confirm the exact destination path;
- confirm the running client discovers that path;
- confirm filesystem permissions and ownership;
- confirm the install can be staged and rolled back safely;
- validate installed files and links;
- perform a real runtime invocation.

If the client does not expose a supported direct path, use its supported import format as an adapter. Do not bypass client security controls.

## 5. Status update protocol

When a new test changes a status:
1. record the exact client build/runtime and test profile;
2. link the raw evidence;
3. update only the tested row/behavior;
4. retain UNCERTAIN for untested behaviors;
5. do not generalize a result to another client or version.
