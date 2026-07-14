# Module 16: Testing

## What exists
| File | Covers |
|---|---|
| `tests/test_departments.py` | Service-layer CRUD + uniqueness rules (Module 7's reference module) |
| `tests/test_auth_service.py` | Registration, login (incl. enumeration-safety), refresh rotation + reuse rejection, OTP lockout (Module 8) |
| `tests/test_complaint_transitions.py` | The full status-transition graph, including a completeness check that every non-terminal status has an outgoing edge (Module 9) |

All three follow the same pattern: **service-layer unit tests against fake in-memory repositories**, never a real database. This is a deliberate choice (documented in Module 7) — service tests should fail because of a business-rule bug, not a Postgres connection issue, and they run in milliseconds without any infrastructure.

## Testing strategy (full picture)

| Layer | Approach | Status in this build |
|---|---|---|
| Service-layer unit tests | Fake repositories, no DB | ✅ 3 modules covered (Departments, Auth, Complaints) |
| Repository/integration tests | Real Postgres (testcontainers or a CI service container, as set up in `.github/workflows/ci.yml`) | Not implemented — noted below |
| Router/API tests | `httpx.AsyncClient` against the FastAPI app, real DB | Not implemented |
| GIS tests | Point-in-polygon edge cases against known boundary fixtures | Not implemented |
| AI service tests | `/classify` contract test against the heuristic fallback | Not implemented |
| Frontend tests | N/A — no frontend was built in this session (see the top-level summary) | Not implemented |

## Honest gap statement

Given the scope of this build (an entire backend across 9 modules in one continuous pass), **integration and API-level tests were not written** — only service-layer unit tests, which verify business logic in isolation but don't catch wiring bugs (a wrong dependency injected, a missing `await`, a router path typo). The CI workflow (Module 17) is set up to run `pytest` against a real Postgres service container, so the *infrastructure* for integration tests exists — the test files themselves are the gap. A reasonable next increment: one `httpx.AsyncClient` test per router hitting the real (test) database, exercising the happy path plus the one or two most important failure modes per endpoint.

## Verification caveat (repeated from every module since Module 7)

This sandbox has no outbound network access — `pip install` and `pytest` could not actually be executed against any of this code. Every Python file across the whole backend was verified with `python -m py_compile` (all pass, checked repeatedly after every module). That confirms syntactic correctness, not runtime correctness. **Please run `pip install -r requirements.txt && pytest` yourself** before relying on this code — I've reasoned through the logic as carefully as I can, but reasoning is not a substitute for execution, especially across a build this size.
