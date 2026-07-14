# Contributing

Contributions are welcome when they preserve the Skill's evidence and approval boundaries.

## Development setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

## Pull request expectations

- keep user approvals session-scoped; do not introduce project-level approval locks;
- add regression tests before changing an established safety or production contract;
- do not weaken SVG, archive, path, routing or scope validation;
- do not add a network dependency to deterministic production;
- keep generated evidence free of credentials, personal data and machine-specific paths;
- run the full test suite and `python -m compileall -q scripts tests`;
- explain any change to manifest shape, package membership or renderer behavior.

Generated brand-package changes must be rebuilt from an approved master and pass independent verification. Do not edit generated files by hand.
