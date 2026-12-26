# Keep standards language-agnostic

The standards apply to all project languages. Current projects use Python, Go and Rust. Each standard states its intent independently of a language, and gives one tool for each supported language. For example, "data models are validated" maps to Pydantic in Python. A standard that applies to only one language must say so.

Changed by ADR 0006 on 2026-12-25: the template supports Python first. Go and Rust come when a repo needs them.
