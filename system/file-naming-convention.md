# File Naming Convention

Short rule for file names in this repository.

## Rule

- Use English only: ASCII letters, digits, and hyphens.
- Use lowercase kebab-case: words separated by single hyphens.
- No spaces, no underscores, no Chinese characters, no uppercase letters.
- Keep names short and descriptive.

## Scope

- Applies to new and renamed files under `system/` first.
- Applies to project data files (e.g. `outline/*.json` ledgers) when their migration scope runs.
- Other areas follow when their migration scope runs.
- Existing Chinese-named files stay until their scope runs.

## Examples

- Good: `writing-rules.md`, `file-naming-convention.md`, `state-snapshot.json`, `commitment-ledger.json`
- Avoid: `写作总则.md`, `WritingRules.md`, `writing_rules.md`, `状态快照表.json`
