# ADR 0001. Runtime and authority

Accepted for bootstrap. Booking and follow-up scheduling must survive process restarts and concurrent callers. Ship a FastAPI modular monolith and a separately runnable worker from the same release. PostgreSQL owns operational data; Kipps owns CRM identity and preferences. The transaction boundary stays inside PostgreSQL. CRM may briefly lag; generation checks, read-back and repair close that gap. No broker or second domain service is required.
