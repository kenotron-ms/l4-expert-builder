# template_engine

A dependency-free text / HTML template engine. Pure standard library, no
`eval` / `exec` / `compile` / `__import__`, fully type-hinted, `ruff` + `pyright`
clean.

## What it is

`template_engine` compiles a template string into an AST **once** at construction
and renders it **many** times against different contexts. It supports:

- **Interpolation:** `{{ expr }}` with dotted/bracket paths, literals,
  comparisons, `and` / `or` / `not`, and a left-to-right filter pipeline.
- **Conditionals:** `{% if %}` / `{% elif %}` / `{% else %}` / `{% endif %}`.
- **Loops:** `{% for x in items %}...{% endfor %}` with a `loop` helper exposing
  `index` (1-based), `index0`, `first`, `last`, and `length`.
- **Includes:** `{% include "name" %}` resolved through a consumer-supplied
  loader, compiled once per name and cached.
- **Filters:** built-in `upper`, `lower`, `length`, `default`; user filters may
  be registered and **shadow** built-ins by name.
- **Security:** any `_`-prefixed path segment (dunders and privates, in both the
  `.attr` and `["key"]` forms) is refused **before** access.

Syntax errors are raised at **construction** (`TemplateSyntaxError`) with a
1-based `(line, col)` anchor at the offending construct's `{`. At render time the
**only** exception that can escape is `TemplateRuntimeError` — every other fault
(missing attribute, bad index, non-iterable loop, a raising filter, an include
cycle) is wrapped.

## Public API

Five public names (`template_engine.__all__`):

```python
from template_engine import (
    Template,
    Environment,
    TemplateError,          # base class
    TemplateSyntaxError,    # raised at construction
    TemplateRuntimeError,   # the only error that crosses render()
)

# Standalone template (no includes without an environment):
Template("Hello {{ name }}!").render({"name": "World"})   # -> "Hello World!"

# Template(source, *, autoescape=False, strict_undefined=False, environment=None)
# Template.render(context=None) -> str

# Environment with a loader for includes + a filter registry:
env = Environment(loader=lambda name: FILES[name], autoescape=True)
env.add_filter("shout", lambda v: str(v).upper() + "!")
env.render("page", {"user": "sam"})

# Environment(loader=None, filters=None, autoescape=False, strict_undefined=False)
# Environment.add_filter(name, fn) -> None
# Environment.from_string(source) -> Template
# Environment.get_template(name) -> Template   # compiled once per name, cached
# Environment.render(name, context=None) -> str
```

The error hierarchy is `TemplateError(Exception)` with two leaves,
`TemplateSyntaxError` and `TemplateRuntimeError`.

## Documented ambiguity resolutions

The specification leaves three points open; this engine resolves each one
uniformly and documents the choice here (and in the module docstrings):

1. **Undefined values (lenient default).** In the default (lenient) mode a
   missing name is handled with ONE uniform rule at all three use sites:
   - interpolation `{{ x }}` → `""`
   - condition `{% if x %}` → `False` (branch not taken)
   - loop `{% for i in x %}` → no iteration (empty list)

   The `default` filter intercepts a missing/`None` value **before** coercion, so
   `{{ x | default("n/a") }}` yields `n/a` while falsy-but-present values
   (`0`, `0.0`, `""`, `[]`, `{}`, `False`) pass through unchanged. With
   `strict_undefined=True`, a missing name raises `TemplateRuntimeError` at every
   site instead of substituting.

   "Missing name" here means an absent top-level variable or an absent
   **dotted** attribute/key (`a.b.c`). A failed **bracket** subscript is a
   different thing: an out-of-range sequence index (`items[99]`) or an absent
   dict key (`a["nope"]`) is a *runtime failure*, so it raises
   `TemplateRuntimeError` in **both** lenient and strict mode (per the
   error-closure rule below), rather than being treated as an undefined name.

2. **Whitespace: no control / byte-exact.** There is no whitespace control or
   trimming syntax. Every character outside `{{ }}` / `{% %}` is emitted
   verbatim — tabs, spaces, and `\r\n` line endings are preserved exactly, and a
   tag-free template renders byte-for-byte identical to its source.

3. **Autoescape: explicit-over-inherited.** A `Template`'s own constructor flags
   are authoritative. A bare `Template(source)` (or one built with an explicit
   `autoescape=`) uses exactly that value and is unaffected by any environment,
   so a no-arg `Template` **never** escapes. An `Environment` supplies its
   `autoescape` / `strict_undefined` defaults only to templates it creates via
   `from_string` / `get_template`, forwarding them as explicit arguments. Thus an
   explicit setting always wins over an inherited one. When escaping is on,
   HTML-escaping (`& < > " '`) happens **after** the filter pipeline, and the
   `default` fallback string is escaped too.

## Architecture

One-way dependency order (no cycles): `errors → lexer → parser (+ expressions) →
runtime → renderer → template / environment`. The renderer consumes the AST only
and never re-invokes the lexer or parser.
