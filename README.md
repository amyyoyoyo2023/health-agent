# Health Agent

Local-first health observation and training guidance agent.

This repository is sanitized for open-source publication:
- No private user data
- No generated private reports
- No local secret files

## Features

- Morning / evening / weekly report generation
- Multi-user data isolation with `--user-id`
- Recovery + workout based decision logic
- Optional Strava sync and Gmail delivery
- Optional image card generation via model APIs

## Project Structure

```text
health-agent/
├─ ai/                 # Collaboration context templates (privacy-safe)
├─ data/               # Local runtime data (ignored in Git)
│  └─ examples/        # Anonymous sample data committed to Git
├─ docs/               # Design and technical docs
├─ health_agent/       # Core Python package
├─ reports/            # Local generated outputs (ignored in Git)
├─ scripts/            # Utility scripts
└─ README.md
```

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .

# Build history from sample workouts
python3 -m health_agent.cli build-history \
  --workouts data/examples/sample_workouts.json \
  --output data/examples/sample_history.generated.json

# Generate sample morning report
python3 -m health_agent.cli morning \
  --input data/examples/sample_data_today.json \
  --recovery data/examples/sample_recovery_log.json \
  --history data/examples/sample_history.json \
  --workouts data/examples/sample_workouts.json \
  --allow-stale-workouts \
  --output reports/examples/sample_morning_report.json
```

## Multi-User Isolation

Use `--user-id` to isolate paths by user namespace.

```bash
python3 -m health_agent.cli morning --user-id demo_user
```

Default path behavior with `--user-id demo_user`:
- data: `data/users/demo_user/...`
- reports: `reports/users/demo_user/...`

Without `--user-id`, legacy default paths are used.

## Environment Variables

See `.env.example` for supported variables.

Typical providers:
- Strava API
- Gmail API
- OpenRouter API

## Security & Privacy

- Keep real data only in local `data/` (gitignored)
- Keep generated outputs only in local `reports/` (gitignored)
- Keep secrets in `.secrets/` or environment variables (gitignored)
- Never commit real refresh tokens, access tokens, emails, or user identifiers

## License

Add your preferred open-source license before publishing (MIT / Apache-2.0 recommended).
