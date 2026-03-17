# Privacy

This repository is intended for open-source code sharing only.

## What is excluded from Git

- Real user health/workout/recovery data
- Generated reports/images containing personal information
- Local secrets and API credentials

## Local-only directories

- `data/`
- `reports/`
- `.secrets/`

These are gitignored by default except anonymized files under `data/examples/`.

## Recommended self-check before publishing

1. Search for local absolute paths (platform-specific home directories)
2. Search for personal identifiers (emails, real names, user IDs)
3. Search for secrets (`token`, `client_secret`, `api_key` values)
4. Verify no real JSON/CSV exports remain in tracked files
