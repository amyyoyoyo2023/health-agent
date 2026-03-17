# Health Agent

## 中文概述（产品用途）

Health Agent 是一个本地优先（local-first）的健康观测与训练决策助手。
它用于把“恢复数据 + 运动数据”连接起来，自动生成晨报、晚报与周报，帮助用户做更连续的训练安排。

核心用途：
- 基于睡眠/HRV/静息心率/Body Battery 等恢复指标，给出当天训练建议
- 结合已完成运动进行晚间复盘与次日调整
- 支持多用户隔离（`--user-id`），避免数据混用

本仓库为开源发布版，已做隐私清理：
- 不包含真实个人数据
- 不包含真实报告产物
- 不包含本地密钥文件

## 特殊事项（请先看）

示例流程中可能会用到以下外部能力（均为可选）：
- OpenRouter（LLM 分析）
- Gmail API（发送邮件）
- Strava API（同步运动）

你可以根据实际情况决定是否启用：
- 不配置 Strava：可直接使用本地 `data/examples` 示例数据
- 不配置 Gmail：可只生成本地 JSON 报告
- 不配置 OpenRouter：可用规则兜底/本地流程调试（模型相关能力会受限）

请勿把真实 token、邮箱、用户标识提交到 Git。

---

## English Overview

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
