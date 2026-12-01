# Changelog

## [Unreleased]

### Added — Step 1
- `docs/scope.md`: full scope, data model, business rules, architecture, test matrix.

### Added — Step 2
- Project scaffold: full directory structure.
- `src/config.py`: environment loading & validation.
- `src/logging_config.py`: centralized logging.
- `src/models.py`: `Passenger`, `Ticket`, `SessionState`, `ToolResult`.
- `src/utils.py`: masking helpers, Tehran timezone date helpers, Jalali conversion, validators.
- `src/tools.py`: function stubs + `TOOL_DISPATCH`.
- `src/manager.py`: session store + stub `handle_message`.
- `prompts.py`: `SYSTEM_PROMPT_VERSION` + placeholder.
- `chainlit_app.py`: working chat UI.
- `run.py`: startup script.
- `data/`: 4 sample knowledge base files.
- `.env.example`, `.gitignore`, `README.md`.