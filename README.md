# template_engine

A dependency-free, stdlib-only text/HTML template engine that compiles once and renders many times.

## What this is

`template_engine` is a small Python package (under `solution/`) that turns a template string into an AST **once** at construction and renders it **many** times against different contexts. It supports interpolation (`{{ expr }}` with dotted/bracket paths, literals, comparisons, `and`/`or`/`not`, and a left-to-right filter pipeline), conditionals (`{% if %}`/`{% elif %}`/`{% else %}`/`{% endif %}`), loops (`{% for x in items %}...{% endfor %}` with a `loop` helper exposing `index`, `index0`, `first`, `last`, `length`), includes (`{% include "name" %}` resolved through a consumer-supplied loader and cached per name), filters (built-in `upper`, `lower`, `length`, `default`; user filters may shadow built-ins), optional HTML autoescaping, and strict-or-lenient undefined handling. It uses the Python standard library only (no `eval`/`exec`/`compile`/`__import__`), is fully type-hinted, and is `ruff` + `pyright` clean. Syntax errors are raised at construction as `TemplateSyntaxError` with a 1-based `(line, col)` anchor; at render time the only exception that can escape is `TemplateRuntimeError`.

## Install

The library itself is standard-library only, so no installation is needed to use it &mdash; place `solution/` on the import path (for example `PYTHONPATH=solution`).

To install it as an editable package together with the test/dev tooling (pytest) and run the suite:

```
pip install -e solution[dev]
pytest
```

## Usage

The package exposes exactly five public names: `Template`, `Environment`, `TemplateError`, `TemplateSyntaxError`, `TemplateRuntimeError`.

### 1. Interpolation

```python
from template_engine import Template

Template("Hello {{ name }}!").render({"name": "World"})
```

Expected output:

```
'Hello World!'
```

### 2. Loop + filter + conditional

```python
from template_engine import Template

tpl = "{% for u in users %}{{ u.name | upper }}{% if not loop.last %}, {% endif %}{% endfor %}"
Template(tpl).render({"users": [{"name": "ada"}, {"name": "linus"}]})
```

Expected output:

```
'ADA, LINUS'
```

### 3. HTML autoescape

```python
from template_engine import Template

Template("{{ v }}", autoescape=True).render({"v": "<script>"})
```

Expected output:

```
'&lt;script&gt;'
```
