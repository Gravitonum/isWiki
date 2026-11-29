## Executive summary

isWiki is a public, editable wiki (MkDocs static site) backed by a FastAPI + Postgres/pgvector control plane, a git-merging worker, and an optional LLM/RAG assistant. The dominant risk theme is **content-integrity compromise of the public site**: the worker merges and publishes edits that are still in `pending` status, so the moderator approval gate can be bypassed by any registered author (`services/worker/app/main.py:claim_one`). The second theme is **secret/credential management**: several security-critical secrets have weak in-code defaults and the production env template omits `SESSION_SECRET`, enabling session forgery and default-admin takeover if the operator does not override them (`services/api/app/config.py:19-25`, `deploy/.env.example`). Third, the browser-facing control plane has **no server-side CSRF enforcement** and **non-revocable 7-day session JWTs**, and the preview path has **over-broad token scope**. The build/CI path is a lower-likelihood but high-impact supply-chain surface (mutable action tags, unpinned Python deps).

## Scope and assumptions

**In scope (runtime + build):**
- `services/api/**` — FastAPI control plane (auth, edits, moderation, admin, preview verify, RAG chat).
- `services/worker/**` — git merge, mkdocs build/deploy, RAG reindex.
- `deploy/**` — Docker Compose, Caddy, env templates.
- `.github/workflows/deploy.yml` — CI build/deploy.
- `tools/**`, root `*.py` helper scripts — dev/CI tooling (treated as non-runtime).

**Out of scope:** the Markdown content of `docs/**` (data, not code), the generated `site/**` output, `.venv/**`, and the local `.claude/**` config.

**Assumptions (no clarifying questions asked, per user instruction):**
1. Production is the `deploy/docker-compose.yml` stack on a VPS, internet-exposed via Caddy on 80/443; the GitHub Pages workflow is a separate, lower-privilege publish path.
2. The wiki is intended to be publicly readable; registered "author" users are semi-trusted contributors, and "moderator"/"admin" are trusted operators.
3. Operators are expected to fill `deploy/.env` from `.env.example`; the in-code defaults are treated as reachable in misconfigured deployments.
4. The RAG/LLM provider is an external OpenAI-compatible API; `LLM_API_KEY`/embedding keys are production secrets.
5. Multi-tenancy is not a goal; the preview subdomain is a same-site sibling of the main domain.

**Open questions that would change ranking (unresolved):** Is a reverse proxy in front of Caddy that sets `X-Forwarded-For`? (affects rate-limit and audit-IP fidelity). Is `SESSION_SECRET` injected by the real deployment secret store? (affects TM-002). Are preview builds ever generated in the current code path? (affects TM-005).

## System model

### Primary components
- **Caddy** (`deploy/caddy/Caddyfile`): TLS terminator, static file server for `/srv/site`, `forward_auth` gate for the preview subdomain, reverse proxy for `/api/*`, `/edit/*`, `/moderation/*`.
- **FastAPI API** (`services/api/app/main.py`): session-cookie auth, edit submission, moderation/admin, preview-token verify, RAG chat (SSE). Runs as non-root uid 10002 (`services/api/Dockerfile:12-13`).
- **Worker** (`services/worker/app/main.py`): polls `suggested_edits`, merges via `git worktree` (`merge.py`), runs `mkdocs build`, swaps `/site`, reindexes RAG. Runs as non-root uid 10001.
- **Postgres 16 + pgvector**: users/roles, pages, suggested_edits, moderator_actions, audit_log, page_chunks; LISTEN/NOTIFY channels `edit_merge`, `site_rebuild`.
- **Redis 7**: present but optional for MVP.
- **External LLM/embedding provider** via `httpx` (`rag/llm_client.py`, `rag/embeddings.py`).
- **GitHub Actions** (`.github/workflows/deploy.yml`): lint/build `mkdocs` and deploy to GitHub Pages.

### Data flows and trust boundaries

- **Internet → Caddy → API** (HTTPS; HSTS, `X-Content-Type-Options`, `X-Frame-Options` set in `Caddyfile:35-41`). Data: JSON API calls, session cookie, CSRF cookie. Guarantees: TLS, CORS allow-list (`main.py:84-90`), slowapi rate limit. Validation: Pydantic schemas per route. **Gap:** no server-side CSRF token check; rate-limit key is `request.client.host` (Caddy IP) — `deps.py:18`.
- **Browser → API (auth)** (`routers/auth.py`): `POST /auth/register|login`, `password-reset/*`, `consent`, `DELETE /me`. Data: credentials, session JWT (HttpOnly/Secure/SameSite=Lax), CSRF cookie (non-HttpOnly). Guarantees: argon2 hashing (`security.py:16-28`), HMAC email (`security.py:32-36`), generic login errors. **Gap:** CSRF cookie never verified; session JWT not revocable.
- **Author → API (edits)** (`routers/edits.py`, `routers/pages.py`, `services/edit_service.py`): `POST /edits`, `/pages/new`, `/pages/{slug}/draft`. Data: `proposed_md` (≤200k), `path`/`slug`. Guarantees: auth required, per-author pending lock, path validator (`schemas/pages.py:27-35,46-54`). **Gap:** new-page `path` is only prefix/`..` checked; combined with worker auto-merge this is a write primitive.
- **API ↔ Postgres** (internal network, asyncpg, creds from env). Data: all domain state, embeddings. Guarantees: network isolation (`docker-compose.yml:143-145`), parameterized queries throughout (`repositories/*`, `rag/retriever.py:40-112`). No RLS.
- **API/Worker ↔ shared volumes** (`repo`, `site`, `previews`): API mounts `repo` read-only, worker read-write (`docker-compose.yml:54-57,87-90`). Boundary between control plane and content store.
- **Worker → git/mkdocs** (`worker/app/merge.py`, `main.py:build_site`): `subprocess` with argument lists (no shell). Data: `proposed_md`, `page_path`. Guarantees: `git worktree` isolation, `--no-ff` merge, conflict abort. **Gap:** merges `pending` edits without approval (TM-001).
- **Caddy preview → API forward_auth → `/srv/previews`** (`Caddyfile:54-74`, `routers/preview.py`): data: preview JWT (cookie/header/query). Guarantee: HS256 verify + exp. **Gap:** any valid token reads the whole previews tree; token accepted in query string.
- **API/Worker → external LLM** (`rag/llm_client.py:82-98`, `rag/embeddings.py`): data: user query + retrieved wiki chunks + API key in `Authorization`. Guarantee: TLS, key from env. **Gap:** unauthenticated chat endpoint (TM-006).
- **GitHub Actions → Pages** (`.github/workflows/deploy.yml`): data: built static site. Guarantee: least-privilege `permissions` block. **Gap:** mutable action tags, unpinned deps (TM-007).

#### Diagram

```mermaid
flowchart TD
  subgraph EXT["Internet"]
    U["User Browser"]
    A["Attacker"]
  end
  subgraph EDGE["Edge DMZ"]
    C["Caddy TLS proxy"]
  end
  subgraph APP["Application tier"]
    API["FastAPI API"]
    W["Worker"]
  end
  subgraph DATA["Internal data tier"]
    DB["Postgres pgvector"]
    R["Redis"]
  end
  subgraph STORE["Shared volumes"]
    REPO["Git repo docs"]
    SITE["Built site"]
    PREV["Preview builds"]
  end
  LLM["External LLM API"]
  CI["GitHub Actions"]
  GH["GitHub Pages"]

  U -->|https| C
  A -->|https| C
  C -->|http api| API
  C -->|static files| SITE
  C -->|forward auth| API
  C -->|static files| PREV
  API -->|sql| DB
  API -->|notify| DB
  W -->|listen notify| DB
  W -->|sql| DB
  API -->|read only| REPO
  W -->|read write| REPO
  W -->|build| SITE
  API -->|https key| LLM
  W -->|https key| LLM
  API -->|optional| R
  CI -->|build| GH
```

## Assets and security objectives

| Asset | Why it matters | Security objective (C/I/A) |
|---|---|---|
| Session JWT signing key (`SESSION_SECRET`) | Forge tokens → impersonate any user incl. admin | C/I |
| Bootstrap admin credentials (`ADMIN_EMAIL`/`ADMIN_PASSWORD`) | Direct full-control login | C/I |
| `SERVER_SECRET` (email HMAC + password-reset JWT) | Forge reset tokens / correlate emails | C/I |
| `PREVIEW_TOKEN_SECRET` | Forge preview access tokens | C/I |
| LLM/embedding API keys | Financial + data-exfil impact if leaked | C |
| User password hashes (argon2) | Credential theft → account takeover | C |
| User PII (email domain, nickname, audit IP) | Privacy/compliance | C |
| Wiki content in git (`docs/`) and built `site/` | Public integrity/defacement; malicious content injection | I |
| Moderation/audit logs | Accountability, abuse investigation | I/A |
| RAG index (`page_chunks`) + embeddings | Answer integrity, cost | I |
| Availability of API/worker/Postgres | Public service uptime | A |
| Build artifacts / CI | Supply-chain pivot to prod | I |

## Attacker model

### Capabilities
- Unauthenticated internet client able to reach Caddy on 80/443 and call any `/api/*` route, including `/api/v1/chat/completions` and `/api/v1/internal/preview/verify`.
- Registered "author" account (self-service signup) able to submit edits and new-page proposals.
- A malicious/compromised same-site sibling origin (preview subdomain) able to issue same-site requests.
- A network-position attacker able to read the `.env` or infer unchanged default secrets in a misconfigured deploy.
- A supply-chain attacker able to publish a mutable GitHub Action tag or PyPI version.

### Non-capabilities
- Cannot break TLS or read the internal Docker network (Postgres/Redis/worker have no published prod ports).
- Cannot control `LLM_BASE_URL`, `DATABASE_URL`, or other env vars in a correctly configured deploy.
- Cannot forge HS256 tokens without the relevant secret.
- Cannot execute shell metacharacters through git/mkdocs invocations (argument-list `subprocess`, no `shell=True`).

## Entry points and attack surfaces

| Surface | How reached | Trust boundary | Notes | Evidence |
|---|---|---|---|---|
| `POST /api/v1/auth/register`, `/login` | Internet | Internet→API | Self-service author accounts; nickname enumeration | `routers/auth.py:28-52`, `services/auth_service.py:15-56` |
| `POST /api/v1/auth/password-reset/*` | Internet | Internet→API | Token minted but not delivered (SMTP TODO); confirm uses `SERVER_SECRET` | `routers/auth.py:72-94`, `security.py:116-130` |
| `POST /api/v1/edits`, `/pages/new`, `/pages/{slug}/draft` | Internet (auth) | Author→API | `proposed_md` + `path`/`slug` write primitives | `routers/edits.py:18-25`, `routers/pages.py:58-82` |
| `POST /api/v1/chat/completions` | Internet (no auth) | Internet→API | Unauthenticated, rate-limited per IP; calls external LLM | `routers/chat.py:27-96` |
| `GET /api/v1/internal/preview/verify` | Internet (via `/api/*`) | Internet→API | Validates preview JWT; token accepted via query | `routers/preview.py:12-51`, `Caddyfile:15-17` |
| `GET /api/v1/moderation/*`, `/admin/*` | Internet (mod/admin) | Trusted→API | Role-gated; CSRF token not enforced | `routers/moderation.py`, `routers/admin.py`, `deps.py:76-88` |
| Worker queue (`suggested_edits`) | DB | API/DB→Worker | Worker claims `pending` rows with no approval/trust check | `worker/app/main.py:claim_one` (lines 84-106) |
| Preview file server | Internet (preview subdomain) | Internet→Caddy | Any valid token → whole `/srv/previews` tree | `Caddyfile:54-74` |
| GitHub Actions workflow | `push`/manual | Repo→CI | Mutable action tags; `pip install` unpinned | `.github/workflows/deploy.yml:21-35` |
| Dev bind mount (`REPO_HOST_PATH`) | Local host | Host→container | Dev only; host repo writable into containers | `docker-compose.dev.yml:51-56,88-92` |

## Top abuse paths

1. **Unmoderated content injection (TM-001).** Attacker registers an author account → submits an edit or new page with arbitrary Markdown → worker's `claim_one` picks the `pending` row and merges it → `mkdocs build` publishes it to the public site. Impact: defacement, malicious links/instructions, wiki-integrity loss.
2. **Default-admin takeover (TM-002).** Deployer skips setting `ADMIN_PASSWORD` → `seed_admin` creates `admin` / `admin` → attacker logs in at `/ui/auth.html` → full admin (role changes, bans, rebuild). Impact: total control-plane compromise.
3. **Session forgery (TM-002).** `SESSION_SECRET` unset → default `dev-session-secret` → attacker forges `{"sub":"1"}` admin JWT → sets `session` cookie → admin API access without credentials.
4. **CSRF against a moderator (TM-003).** Attacker lures a logged-in moderator to a same-site page → auto-submitted `POST /moderation/users/{id}/ban` or `/edits/{id}/approve` (SameSite=Lax permits same-site; token never checked). Impact: unauthorized moderation actions.
5. **Preview over-read (TM-005).** Attacker obtains any valid preview JWT (e.g., from a shared link) → requests arbitrary paths under the preview host → reads every preview build, including unreleased drafts. Impact: confidentiality of pre-publication content.
6. **Cost/resource abuse via RAG (TM-006).** Unauthenticated caller streams `/chat/completions` → per-IP limit collapses behind Caddy → sustained external-LLM spend and DB load. Impact: financial/availability.
7. **Supply-chain pivot (TM-007).** Compromise of a mutable action tag or a transitive PyPI release → malicious code executes in CI with `pages: write`/`id-token: write` → poisoned static artifact. Impact: build/artifact integrity.
8. **Path/slug write abuse (TM-008).** Author submits a new page with a crafted `docs/...` path → row created immediately → worker writes the file (with TM-001) → file planted under `docs/`. Impact: content-store integrity.

## Threat model table

| Threat ID | Threat source | Prerequisites | Threat action | Impact | Impacted assets | Existing controls (evidence) | Gaps | Recommended mitigations | Detection ideas | Likelihood | Impact severity | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TM-001 | Registered author | Author account; worker running | Submit `pending` edit/new page; worker merges without approval | Public content integrity compromise, defacement, malicious content | Wiki content, site, RAG index | Path validator (`schemas/pages.py`), git worktree isolation (`merge.py`) | `claim_one` selects `status='pending'` with no trust/approval check (`worker/app/main.py:84-106`) | Worker must claim only `status='merging'` with `reviewed_by` set; require `trust_level>=2` for auto-merge; enforce approval invariant in DB | Alert on `edit.approved_by_worker` where no prior moderator action; diff-rate anomalies | High | High | critical |
| TM-002 | Misconfig / network attacker | Operator leaves defaults; or secret read | Use default `admin`/`admin`, or forge JWT with default `session_secret`/`server_secret` | Auth bypass, privilege escalation to admin, account takeover | Session key, admin creds, `SERVER_SECRET` | argon2 hashing; generic errors; `.env.example` placeholders | In-code defaults `admin`/`dev-secret`/`dev-session-secret` (`config.py:19-25`); `SESSION_SECRET` absent from `.env.example` | Fail fast at startup if secrets equal defaults; require `SESSION_SECRET`; rotate `SERVER_SECRET`; seed admin only with strong password | Login from new IP as admin; startup config warnings; JWT `jti` anomaly | Medium | High | high |
| TM-003 | Malicious same-site origin | Victim moderator logged in | Cross-site/same-site form/fetch POST to state-changing endpoints | Unauthorized moderation/admin actions | Auth state, moderation integrity | SameSite=Lax cookies; CORS allow-list (`main.py:84-90`) | `X-CSRF-Token` generated but never validated (`security.py:102-113`, no server check) | Enforce double-submit CSRF on all non-GET; add Origin/Referer check; keep SameSite=Lax | 4xx spikes on POST without token; Origin mismatch logs | Medium | Medium | medium |
| TM-004 | Stolen/leaked session | Token exfiltrated | Replay 7-day JWT after logout/reset/ban | Persistent unauthorized access | Session key, user accounts | HttpOnly/Secure/SameSite; 7-day exp (`security.py:69-95`) | No revocation/version; logout only clears cookie; reset/ban don't invalidate tokens | Add session version/`jti` denylist; shorten TTL; rotate on password change/ban | Use of token after `jti` revoked; impossible-travel logins | Medium | Medium | medium |
| TM-005 | Any preview-token holder | Valid preview JWT | Request arbitrary paths on preview host | Disclosure of unreleased drafts | Preview builds | HS256 + exp verify (`security.py:48-65`) | Token not scoped to `jti`; Caddy serves whole `/srv/previews` (`Caddyfile:64-74`); token allowed in query | Map `jti`→subpath in Caddy; forbid query token; short TTL; noindex | Broad path enumeration on preview host; token in referrer logs | Low | Medium | medium |
| TM-006 | Unauthenticated internet | None | Stream `/chat/completions` repeatedly | External-LLM cost, DB/compute load | LLM keys (cost), availability | Per-IP slowapi limit (`chat.py:28`), `top_k` clamp | Auth absent; `request.client.host` is Caddy IP → shared bucket (`deps.py:18`) | Require auth or CAPTCHA for chat; trust `X-Forwarded-For` from Caddy; per-account quota | Spend/volume anomalies; 429 rates; per-IP concentration | High | Medium | medium |
| TM-007 | Supply-chain attacker | Publish mutable tag/release | Compromise action tag or PyPI dep used in CI | Build/artifact integrity, secret/token abuse | CI, build artifacts | Least-privilege `permissions` (`deploy.yml:8-11`) | Actions pinned to major tags; deps use `>=` ranges, no lockfile/SBOM | Pin actions to commit SHAs; pin/lock deps; generate SBOM; sign artifacts | Unexpected workflow changes; egress from runner; artifact hash drift | Low | High | medium |
| TM-008 | Registered author | Author account | Create page with crafted `docs/...` path/slug; worker writes file | Content-store integrity, file planting | Git repo, site | Prefix + `..` validator (`schemas/pages.py:27-54`) | No canonicalization/symlink check; duplicate-slug race; row created before approval | Canonicalize/realpath under `docs/`; reject symlinks; make new-page row pending-only | New page rows with no approval; writes outside expected tree | Low | Medium | low |
| TM-009 | Insider/compromised worker | DB write access | Forge `moderator_actions`/audit rows | Loss of accountability | Audit logs | DB constraints; append-only intent | Worker hardcodes `moderator_id=1`, audit `actor_id=NULL` (`worker/app/main.py:129-142`); no tamper protection | Use a system actor id; hash-chain/sign audit rows; restrict DB grants | Gaps in actor chain; rows with NULL actor on privileged actions | Low | Low | low |

## Criticality calibration

- **critical** — Unauthenticated or single-account path to full control-plane compromise or public-site integrity loss. Examples: TM-001 (any author publishes unmoderated content); a forged admin session via default `SESSION_SECRET` (TM-002 variant).
- **high** — Requires a misconfiguration or a trusted-role victim but yields admin/account takeover or broad data exposure. Examples: default `admin`/`admin` login (TM-002); moderator CSRF leading to mass ban/approve (TM-003 at high likelihood).
- **medium** — Requires specific conditions (token possession, same-site foothold) with bounded impact. Examples: preview over-read (TM-005); RAG cost abuse (TM-006); non-revocable sessions (TM-004).
- **low** — Defense-in-depth or low-sensitivity. Examples: audit-row integrity (TM-009); path canonicalization hardening (TM-008); info exposure via `/api/docs`.

## Focus paths for security review

| Path | Why it matters | Related Threat IDs |
|---|---|---|
| `services/worker/app/main.py` | `claim_one` auto-merges `pending` edits — the core integrity gate | TM-001, TM-008, TM-009 |
| `services/worker/app/merge.py` | Writes `proposed_md` to `page_path` and merges to main | TM-001, TM-008 |
| `services/api/app/config.py` | In-code default secrets and missing `SESSION_SECRET` | TM-002 |
| `services/api/app/security.py` | JWT mint/verify, CSRF helpers, cookie flags | TM-002, TM-003, TM-004 |
| `services/api/app/deps.py` | Auth/role dependencies and rate-limit key function | TM-003, TM-006 |
| `services/api/app/routers/preview.py` | Preview token validation and `jti` handling | TM-005 |
| `deploy/caddy/Caddyfile` | Preview file-server scope and forward_auth | TM-005 |
| `services/api/app/routers/chat.py` | Unauthenticated RAG endpoint and rate limit | TM-006 |
| `services/api/app/routers/moderation.py` / `services/moderation_service.py` | State-changing privileged actions, CSRF exposure | TM-003, TM-009 |
| `services/api/app/schemas/pages.py` / `routers/pages.py` | Path/slug validation and page-file read | TM-008 |
| `deploy/.env.example` | Production secret template completeness | TM-002 |
| `.github/workflows/deploy.yml` | Mutable actions and unpinned deps | TM-007 |
| `deploy/docker-compose.yml` | Network segmentation and volume mount modes | TM-001, TM-006 |

## Notes on use

- This model is grounded in the current `main` branch; re-run discovery if the worker claim logic, auth dependencies, or Caddy preview config change.
- The highest-leverage fixes are TM-001 (worker approval invariant) and TM-002 (fail-fast on default secrets); both are small, localized changes with large risk reduction.
- Items marked conditional (TM-005, TM-006 rate-limit fidelity) depend on the open questions in Scope; confirm deployment topology before final prioritization.