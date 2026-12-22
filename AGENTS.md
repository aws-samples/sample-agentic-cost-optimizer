# AGENTS.md

An AI agent on Amazon Bedrock AgentCore that analyzes AWS Lambda functions and writes a cost optimization report to S3.

## Commands

| Task | Command |
|---|---|
| Install everything (uv groups `agents`, `dev`, `eval`, plus `infra/` npm) and pre-commit hooks | `make setup` |
| Lint and format (ruff, prettier via pre-commit) | `make check` |
| All tests (pytest with coverage, then `infra/` vitest) | `make test` |
| One Python test | `uv run pytest tests/test_storage.py::TestStorageTool::test_write_to_s3_success -v` (tests live in classes), or `-k <name>` |
| One infra test | `cd infra && npm test -- test/evals.spec.ts` (builds first) |
| CDK synth (what the `cdk-nag-test` CI job runs) | `cd infra && npm run synth` |
| Run the agent locally on :8080 | `make run-agent-local`, then `make invoke-agent-local` in a second terminal |
| Agent evals against real Bedrock | `make eval AGENT=analysis` or `make eval AGENT=report` |
| Deploy, trigger, tear down | `make cdk-deploy`, `make trigger-workflow`, `make cdk-destroy` |

`npm run build`, `npm test`, `synth` and `deploy` in `infra/` all run the `prebuild` hook first, which:

- generates `infra/constants/event-statuses.ts` with the system `python3`, which must be on `PATH`;
- runs `scripts/build-deployment-package.sh`, which exports the `agents` group from `uv.lock` and installs aarch64 manylinux wheels into `infra/dist/build-agent/`, so it needs `uv` and network access;
- copies `infra/lambda/*.py` and `src/shared/` into `infra/dist/build-lambda/`.

The CDK stack reads `dist/build-lambda/` and `dist/agentcore_runtime.zip` as assets, and `workflow.ts` imports the generated file. On a fresh clone, anything that loads the CDK app without `npm run build` fails, including `npx vitest`, `npx cdk ...` and `make cdk-destroy`. Run `cd infra && npm run build` first.

PR titles must follow Conventional Commits, because the Semantic PR check enforces it.

## Architecture

Execution flow: EventBridge rule → Step Functions → Lambda `session_initializer` → Lambda `agent_invoker` → AgentCore Runtime → Step Functions polls DynamoDB.

- **Fire-and-forget invoke.** `invoke` in `src/agents/main.py` starts `background_task` with `asyncio.create_task` and returns at once, so the Lambda never waits out the agent's runtime. The `@app.async_task` decorator keeps the AgentCore session `HEALTHY_BUSY` until the task finishes.
- **Completion signal is the DynamoDB journal, not the invoke response.** The state machine in `infra/lib/workflow.ts` queries the journal table for the session right after invoking the agent, and then every 10 s. It branches only on `AGENT_BACKGROUND_TASK_COMPLETED` or `AGENT_BACKGROUND_TASK_FAILED`. Any other status, including `AGENT_RUNTIME_INVOKE_FAILED`, keeps it polling until its 60-minute timeout, so every agent failure path must end in `record_event(..., AGENT_BACKGROUND_TASK_FAILED)`.
- **Event statuses have one source of truth:** `src/shared/event_statuses.py`. `scripts/generate-event-statuses.py` generates `infra/constants/event-statuses.ts` from it during `prebuild`. The generated file is gitignored, so don't edit it; change the Python file and rebuild.
- **Two-agent graph.** The `analysis` agent feeds the `report` agent through `strands.multiagent.GraphBuilder`, with a 900 s execution timeout. Prompts live in `src/agents/analysis_prompt.md` and `src/agents/report_prompt.md`.
- **Session scoping through `invocation_state`.** The graph is invoked with `invocation_state={"session_id": ...}`. The `journal` and `storage` tools are `@tool(context=True)`, and they read the session ID from `tool_context.invocation_state`. S3 keys are `{session_id}/{filename}`, which isolates each run's files.
- **Shared code across runtimes.** The Lambdas import `src.shared`, which is why `prepare-lambda` copies it into the Lambda asset. They read their own env vars directly.
- **Environment gating.** `infra/bin/infra.ts` enables the daily schedule and Online Evals only when `ENVIRONMENT=prod`, and `ENABLE_EVALS` and `ENABLE_SCHEDULED_TRIGGER` override this. The manual EventBridge trigger rule is not deployed in prod, so `make trigger-workflow` has no effect there.

## Gotchas

- **Unit tests never import the real `strands` or `strands_tools`.** `tests/conftest.py` swaps them for `MagicMock`s in `sys.modules` and sets fake env vars. A broken agent dependency can therefore pass CI. After dependency changes, check with `uv run python -c "from strands_tools import calculator, use_aws"`.
- **`strands-agents-tools` is pinned `>=0.8.12,<0.9`.** In 0.9.0 every tool raises `ImportError`, and the old `>=0.2.21` floor resolved to releases that cap pillow below 13.
- **`aws-cdk-lib` and the `aws-cdk` CLI must be bumped together.** A newer lib writes a cloud assembly schema that an older CLI refuses to read, and `cdk synth` fails.
- **Agent config loads at import time.** Importing `src.agents.main` or `src.tools` runs `src/shared/config.py`, which raises unless `S3_BUCKET_NAME` and `JOURNAL_TABLE_NAME` are set. `tests/conftest.py` fakes them, and `make run-agent-local` reads them from a deployed `InfraStack`'s outputs.
- **The runtime version comes from `RUNTIME_VERSION`, default `v2`, not `VERSION`.** The Makefile echoes `VERSION` (default `v1`), but `infra/bin/infra.ts` reads `RUNTIME_VERSION`, and changing it renames the AgentCore runtime.
- **Evals call real Bedrock but use mocked AWS tool data.** They need AWS credentials with Bedrock access, and `evals/conftest.py` holds the fixtures.
