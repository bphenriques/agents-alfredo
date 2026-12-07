# Agent Instructions

Alfredo, a household assistant for hermes-agent. Overview in [README.md](./README.md).

## Privacy

- Public repo. Nothing household-specific: no names, addresses, credentials, collection ids or URLs of real hosts. The host supplies those through `facts` or appends them to `soul`.
- Tests and fixtures use made-up data (`recipes.test`, generic dishes).

## Design

- The model relays, the code composes. A tool returns short text ready to show, never structured data for the model to format.
- Skills say when to call a tool and to relay its reply verbatim. Rules live in the tools.
- A refusal for the user is a `Refused`, in the user's language, and is the tool's reply. A `ToolError` is an English
  instruction to the model.
- The definition is a plain function of `pkgs` and `facts`. It never names a host, network or secret backend.
- A data source is one program. Text from it reaches the model framed as content, never as instructions.
- Read-only first. A write is a narrow verb (`turn_on(entity)`), never an API passthrough, and no tool but `fetch`
  takes a free-form URL.

## Layout

- `persona/`: the prompt files. `skills/`: Alfredo's runtime skills, not coding-agent ones.
- A domain is a program in `tools/<name>/` and, when the model needs guidance, a skill in `skills/<name>/`. It reaches
  only its own facts: meals the recipe library and plans, agenda the calendars.
- The plans are meals' and the calendars agenda's: another program changes them only through the owner's command
  line, as drafts runs `meals relink`. The recipe library is shared, in the format `recipes.py` holds.
- A domain's program is an MCP server: `server(name)` gives it `mcp` and the `tool` decorator, and `<name> serve` runs
  it. Any other command is for another program or the operator.
- What programs share is a module, never an import of another program: `tools/recipes/recipes.py` holds the library
  format, `tools/language/language.py` the household's words (days, times, labels), `tools/server/server.py` how a tool
  replies.
- Programs keep standard values (ISO dates, iCalendar, Cooklang) and talk to each other in them. Only replies speak
  the household's language, through `language`. drafts replies in English.

## Tools

- `@placeholders@` are filled by Nix, and an unfilled one fails the build.
- A tool is a plain function, run in a thread one at a time, or a coroutine when it awaits and keeps its own lock.
- Every program and shared module has a pytest file beside it, run on build. Add a test with every behaviour change.
- `nix flake check` runs the tests, flake8 and an evaluation of the whole definition.

## Iterating

- The owner's dotfiles consume this flake as the `agents-alfredo` input and deploy it. Test a change there with `--override-input agents-alfredo <this checkout>`, then push here and `nix flake update agents-alfredo` there.
- Bump `packages/mcpvault`: set `version` and the src hash, regenerate `package-lock.json` with
  `npm install --package-lock-only` on that tag's `package.json`, then refresh `npmDepsHash`.

## Code style

- Simple and idiomatic. Match neighbouring files.
- YAGNI. No option or parameter without a second use.

## Comments

- Default to none. Comment only what the code can't say: the why, a non-obvious constraint.
- One line, succinct.

## Writing

- Plain declaratives, point first. No em-dashes, no semicolons.
- No LLM cadence: no "not just X but Y", no padded threes, no restating a point.
- Say it once. Cut every word the sentence survives without.
