# Knowledge and review implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn redacted PR history into searchable evidence and human-approved review guidance.

**Architecture:** Every reader uses the existing stores and a required REPOS allowlist. Independent commands index and mine durable records, so retrying does not require GitHub collection. Model access is opt-in. Expose bounded, read-only tools over authenticated MCP. Use the same approved guidance in a reusable advisory workflow.

**Tech Stack:** Python 3.12, uv, httpx, boto3, PostgreSQL with pgvector, FastMCP, GitHub Actions.

---

For each section, write focused tests first, confirm failure, implement and run the named suite, Ruff and redacted Gitleaks scans before committing locally. Use synthetic data and injected service doubles. Review selected source modules in memory and sanitize before writing. Keep the collector installable without optional server or database libraries. Add new packages and entry points to pyproject.toml, update tests/unit/test_package.py, README.md and .env.example as each feature lands. Use bounded sequential foreground checks. Never publish or use real credentials.

### Task 1 — Shared history and AI adapters

- [ ] Write tests/providers/test_history.py and tests/providers/test_ai.py. Cover case normalization, prefix boundaries, file symlink refusal, paginated S3 keys, unrelated repository denial, provider defaults, endpoint and secret handling, usage and malformed or incomplete responses. Run `uv run --offline --frozen pytest -q tests/providers`.
- [ ] Extend core/storage.py and providers/storage with iter_keys(prefix) for filesystem and S3. Create src/core/history.py with History(store, repos), History.from_env(), .store, .repos (normalized owner/name strings), .require(repo) returning canonical owner/name, .records(repo) yielding canonical PR dicts, and .record(repo, number) returning dict or None. Validate keys before use. Share storage configuration and factory with collector without requiring GitHub credentials for readers. Keep conditional lease support.
- [ ] Create src/providers/ai with disabled-by-default factories generator_from_env() and embedder_from_env(). Implement separate AI_PROVIDER and EMBEDDING_PROVIDER selectors (none, openai, ollama, bedrock). Support configurable OpenAI-compatible base URL and Ollama's OpenAI-compatible endpoint, Bedrock Converse and Titan embeddings. Use bounded timeouts, no automatic billed retries, explicit model settings, validated HTTPS or loopback HTTP endpoints, and sanitized errors. Return None for disabled. Expose these contracts in src/core/ai.py.

```python
from dataclasses import dataclass
from typing import Protocol

@dataclass(frozen=True)
class Generation:
    text: str
    input_tokens: int
    output_tokens: int

class Generator(Protocol):
    def generate(self, prompt: str, max_tokens: int) -> Generation: ...

class Embedder(Protocol):
    def embed(self, text: str) -> list[float]: ...
```

- [ ] Meter paid calls with explicit positive per-million token pricing and budget, reserve before dispatch, settle actual usage, fail closed on unknown usage, prevent concurrent oversubscription within the configured budget scope. Document scope. Only local loopback Ollama is exempt. Reject invalid vectors and incomplete generations. Keep untrusted provider text out of logs.

### Task 2 — Rules miner and approval

- [ ] Migrate reviewed rule extraction, grouping, consolidation, rules storage and evaluation modules into src/rules_miner. Adapt relevant synthetic tests in tests/unit and tests/integration. Run `uv run --offline --frozen pytest -q -k 'miner or rules or extract or cluster or consolidat or holdout'`.
- [ ] Use History and generator_from_env() for rules-miner and rules-miner-eval. Preserve evidence validation, unique PR support, bot and CI filtering, spend controls and bounded prompts. Keep evaluation read-only. Require explicit AI activation. Preserve prior output on failures, exhaustion or invalid responses. Store sanitized candidate JSON and Markdown in the existing rules layout and serialize updates with store leases.
- [ ] Provide a CLI approval command requiring the exact candidate hash. Expose rules_miner.rules_store.approved_rules(history, repo) returning only a verified, approved rules document or an empty dict. Bind approval to the reviewed content. Test tamper detection, disabled AI, partial failures, retry, and distinct repository boundaries. Persist running, failed and completed mining state per repository. Retry failed or interrupted mining from saved records after restart, without contacting GitHub. Test restart and document commands.

### Task 3 — Index and retrieve

- [ ] Implement src/knowledge_base with optional psycopg extra, tests/integration/test_knowledge.py and a pr-index command. Run `uv run --offline --frozen pytest -q tests/integration/test_knowledge.py`. Include a separate opt-in PostgreSQL integration check for a disposable pgvector database.
- [ ] Add disabled-by-default VECTOR_PROVIDER (none, pgvector, bedrock). Export knowledge_base.search(history, repo, query, top_k) returning a list of dicts with repo (owner/name), pr_number, text and score. Scope before retrieval, validate returned identities, limit results, redact and bound input. Raise a clear disabled error without touching a provider when disabled.
- [ ] Index rendered documents with embedder_from_env(), chunk long documents, validate dimensions and embedding identity, use parameterized SQL, idempotent transactional replacement and retry from durable records. Support managed Bedrock retrieval with organization and repository filters and validated source provenance, using the existing managed collector ingestion path. Test isolation, reindex, failure rollback and invalid vectors. Persist pending and failed indexing work per repository and retry from saved records after restart. For managed ingestion persist pending state before dispatch and job ID after submission separately from charged spend state. Add pr-index managed reconciliation to check job completion and retry failed ingestion without GitHub, retaining unknown or in-progress work without duplicate dispatch. Test restart, failure and completion. Document database initialization and commands.

### Task 4 — Authenticated MCP tools

- [ ] Add optional FastMCP dependencies and mcp-server. Migrate reviewed src/mcp_server response shaping, budget and tools. Run `uv run --offline --frozen pytest -q -k 'mcp or budget'` with the extra installed. Exercise actual tool registration, HTTP authentication and denied scopes.
- [ ] Serve list_repos, get_pr_record, get_repo_rules, search_pr_history and get_similar_prs. Authenticate every HTTP request with an explicit bearer secret, bind loopback by default. Enforce REPOS before any lookup. Use History, approved_rules and knowledge_base.search. Keep direct records and guidance independent of vector settings. Retain response budgets, bot filtering and diff pagination. Hide provider failures. Document transport, authentication and options.

### Task 5 — Review advisor and validation

- [ ] Implement src/review_advisor and .github/workflows/pr-review-advisor.yml. Run `uv run --offline --frozen pytest -q -k advisor` and `actionlint .github/workflows/pr-review-advisor.yml`. Test no rules, changed guidance, malicious text, duplicates, forks and unavailable providers.
- [ ] Provide reusable, nonblocking same-repository PR feedback grounded in approved MCP rules. Use a trusted workflow implementation, no checkout or execution of PR code, minimal permissions, bounded untrusted input and safe Markdown. Update only the workflow bot's own marked comment. Do not send the diff to a third party by default. Document opt-in setup and behavior.
- [ ] Run the complete offline suite with optional extras, Ruff, wheel import and CLI checks, scans of source and history and a synthetic end-to-end check. Record live versus simulated checks. Keep publication and hosted deployments out of scope.
