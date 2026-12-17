# EcoSemantic

Life cycle assessment on your own machine, modelled by talking to an agent, from Python or from the command line. EcoSemantic installs a background database — ecoinvent built under your own licence, USLCI, BAFU, or any openLCA JSON-LD zip — and serves product systems over it: exact scores, contributions by process, flow and path, the inventory and Monte Carlo. A chatbot reaches it through an MCP server, a person watches and reviews the model on a page the server serves beside it, and `import ecosemantic as es` opens the same workspace from Python.

## Install

uv is the installer: one line on Windows, one on macOS and Linux, each as [uv's installation page](https://docs.astral.sh/uv/getting-started/installation/) gives it.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then the command, with a Python of its own, and the PARDISO solver where that solver publishes wheels:

```bash
uv tool install --python 3.12 ecosemantic
uv tool install --python 3.12 "ecosemantic[mkl]"   # PARDISO, on Linux and Windows x86-64
```

`--python 3.12` has uv use Python 3.12 or newer, downloading one when the machine holds only an older Python. `pip install ecosemantic` installs the seven distributions with the ecoinvent dependencies into an environment of Python 3.12 or newer.

## Connect a chatbot, then restart it

```bash
ecosemantic init                          # every chatbot found
ecosemantic init --client claude-desktop  # or the ones you name
ecosemantic connect vscode --workspace path/to/project
```

`init` writes this server into the MCP configuration of each chatbot it finds — Claude Desktop or Cursor, where the platform keeps their configuration — and keeps every other server those files name. VS Code keeps a configuration per workspace, which `init` does not find, so `connect` writes that one. Restart the chatbot: it starts the server over standard input and output, and the server opens the EcoSemantic page in your browser. `ecosemantic doctor` reports what the install holds and lacks.

## A first database

The page's Databases editor lists the installed databases and the four sources a database installs from, each saying what it needs: an openLCA JSON-LD zip you hold; USLCI, which asks nothing of you; BAFU, which asks for an openLCA Nexus account and the release's terms; and ecoinvent, which downloads the release with your own account and builds it under your own licence. Pick a source, take a version, enter the account it asks for, and watch the install's steps. A database is served as soon as its install ends, by every server running on the data directory, with no restart.

A terminal installs the same four sources.

```bash
ecosemantic setup openlca --package my-database.zip --name my-database --version 1
ecosemantic setup uslci
ecosemantic setup bafu --accept-terms
ecosemantic setup ecoinvent 3.12
```

[Getting a database](docs/getting-a-database.md) says what each source needs, and what the builder's own steps are.

## A first model

Ask the agent, in the chat: *"On ecoinvent-3.12-cutoff, model one bicycle frame of 2 kg of low-alloyed steel tube, with 8 % scrap as a parameter; calculate its climate change score and show the contribution by process."* The agent reads the guide on building a model, calls the tools, and every write lands in the product system's change log. The model lands on the page as it is built, and the page takes your requests, which the agent answers.

## From any chat: the bridge

`ecosemantic serve --bridge` serves the engine and connects it out to the EcoSemantic bridge, so the same tools answer from a chat on any machine while this one runs. The first start opens the bridge's sign-in in your browser and keeps the credential in your operating system's store; later starts reuse it and open nothing. Add `https://bridge.ecosemantic.com/mcp` as a custom connector in your chat, and sign in there with the same account.

That one sign-in asks Logto for the tunnel's resource and for the cloud's, which the bridge's discovery document publishes, with the `copies` scope, and renews both tokens together, so the same credential sends product systems to the cloud and brings them down. An engine token reaches the tunnel alone, and a copy with one is refused naming `ecosemantic bridge sign-in`.

Ask the agent to send a product system and it answers a link to the engine's own page, where you confirm the copy: nothing leaves this computer until you do. You confirm it on the computer where the engine runs or, with the bridge on, on your page through the bridge, which you sign in to and no chat reaches. A link across the network shows the copy and confirms nothing, since the token it carries is one an agent may hold; that page, and the agent's answer, name where to confirm it. Bringing a model down is your own request and needs no second word; a copy needs the same database on both sides, and one this engine lacks is refused naming `install_database`.

- `ecosemantic bridge sign-in --device` signs a machine in without a browser: the command prints a code and an address, and you enter the code from any other device.
- `ecosemantic bridge sign-in --credential-file PATH` keeps the credential in that file, for a machine whose operating system has no credential store; `ecosemantic serve --bridge --credential-file PATH` reads the same file.
- `ECOSEMANTIC_BRIDGE_TOKEN_FILE` names the engine token an unattended server reads instead of signing in, and `ECOSEMANTIC_BRIDGE_TOKEN` holds one directly.
- `ecosemantic bridge status` says whether this engine is signed in, the address its page answers at and where the credential is kept, and renews nothing; on a machine with no credential store it says so and names the two sign-ins that need none. `ecosemantic bridge sign-out` revokes the sign-in, answers that nothing was revoked when this systems directory holds no credential, and refuses while an engine token gives this engine its sign-in.

## On Windows without a terminal

The installer carries the engine and a Python of its own, so Windows needs neither `uv` nor a terminal: `EcoSemantic-Engine-Setup-<version>.exe`, named `EcoSemantic-Engine-Setup-<version>-unsigned.exe` while it is unsigned. It installs for you alone into `%LOCALAPPDATA%\Programs\EcoSemantic Engine`, asks for no administrator rights, needs Windows 10 or later on x86-64, and gives you a Start menu shortcut and an entry that starts the tray at every login.

It asks for the two folders the engine uses. Databases holds the background databases, which are large and can be installed again from their sources; Models holds your product systems with their versions and change logs, the runs they produce, the calls the agent records, and the nonces the engine proves a handover with. Both default under `%USERPROFILE%\EcoSemantic`, and each is held to what Windows reads: a databases folder of at most 82 characters and a models folder of at most 131, the longest path the engine writes beneath it included. The installer refuses a folder longer than that, one it cannot write in, and one at or under the program's own folder or the engine's own folder under `%LOCALAPPDATA%\EcoSemantic Engine`, which an uninstall removes. It copies nothing until both pass, and it makes both folders before it writes its settings.

When it finishes it starts the tray, which opens the bridge's sign-in in your browser whenever Windows' credential store holds no sign-in for your models folder: on this first run, at a start with the bridge on, and on `Connect to the bridge`. The tray sits in the notification area and runs the engine with the PARDISO solver the payload carries. Its menu opens with where the engine is reached and how its bridge stands — `This computer, through the bridge — connected as <handle>`, `This computer, through the bridge — offline, reconnecting`, `This computer — signed out of the bridge`, `This computer — the bridge is off`, which reads `This computer — the bridge is off, set by your company` or `This computer — the bridge is off, set by you` where a policy file turned it off, `Starting…`, `Stopped` or `Failed — see the logs` — and offers `Open my page`, `Open my account`, `Copy this computer's connector address`, `Database accounts…`, which opens a page on this computer to enter an ecoinvent or Nexus account, `Disconnect from the bridge` or `Connect to the bridge`, `Sign out` or `Sign in…`, `Start at login`, `Start the engine` while it is stopped or failed, `Open the logs` and `Quit`. `Start at login` ticks itself from the `EcoSemantic Engine` value Windows runs at every login, and reads `Start at login (turned off in Windows settings)`, unticked and not choosable, when you turned it off in Windows' own settings.

While the installer is unsigned, SmartScreen stops it with `Windows protected your PC`: choose More info, then Run anyway. With Smart App Control on, Windows 11 can refuse it outright; the installer runs once Smart App Control is off, or once it is signed.

A later version installs over this one and keeps what you chose: the folder pages are skipped, `settings.json` stays byte for byte as it was, and `Start at login` stays as you left it. The installer refuses to move the two folders — uninstall first if they have to move — and, on a machine whose `settings.json` cannot be read, it names that file instead of asking you for the folders again.

Uninstalling removes the program, its Start menu shortcut, the value that starts it at login and the engine's own folder under `%LOCALAPPDATA%\EcoSemantic Engine` with the settings and logs in it. Your two folders and your bridge sign-in stay, and the uninstaller says so:

> Your two folders and your bridge sign-in are kept. Remove this engine from your account page at https://cloud.ecosemantic.com/account if you no longer use it.

### A company's policy

An administrator can place a policy file that sets what this engine may reach, whatever you or an agent asks it to do. It sits in one place on each operating system, never a place a setting points at: `%ProgramData%\EcoSemantic\policy.json` on Windows, `/etc/ecosemantic/policy.json` on Linux and `/Library/Application Support/EcoSemantic/policy.json` on macOS.

The file is JSON and names up to four fields; one it leaves out is not ruled by the company:

- `bridge` — `true` or `false`, whether the engine may serve this machine to chats through the bridge.
- `cloud` — `"none"`, `"bring"` or `"send-and-bring"`, what the engine may reach in EcoSemantic Cloud: nothing, the product systems it brings back, or those and the copies it sends.
- `organisations` — the handles of the cloud organisations the engine may send copies to.
- `telemetry` — `true` or `false`, whether servers may count their starts and their calls.

So a company that keeps product systems on its own machines and counts nothing writes:

```json
{
  "bridge": false,
  "cloud": "bring",
  "organisations": ["acme"],
  "telemetry": false
}
```

A `policy.json` of your own in the databases folder names the same four fields, and can only be stricter than the company's: it can turn the bridge, sending or telemetry off, narrow the cloud's reach and cut the list of organisations down, and it cannot turn back on anything the company's file turned off. A file placed in either place that cannot be read — invalid JSON, an unknown field, a wrong type — stops the engine, naming the file, so nothing runs under a rule nobody wrote.

`ecosemantic policy` prints what holds: each field with its value, the side that set it — `company`, `person`, or `not ruled` — and the file it was read from. `--data-dir` names the databases folder whose own `policy.json` sits under the company's, and `--json` answers one document.

## From Python

```python
import ecosemantic as es

with es.open() as ws:
    db = ws.database("ecoinvent-3.12-cutoff")
    steel = db.search_processes("market for steel, low-alloyed", location="GLO").items[0]
    method = next(
        hit
        for hit in db.search_methods("IPCC 2021 climate change fossil").items
        if hit.impact_method == "IPCC 2021" and hit.impact_category == "climate change: fossil"
    )

    frame = ws.create_product_system("bicycle frame", database=db)
    tube = frame.create_process(
        "tube", "frame tube drawing", unit="kilogram", reference_product="frame tube"
    )
    frame.update_product_system(reference_process="tube")
    tube.create_exchange(type="product", formula="2", input=steel)

    score = frame.calculate_impact(method_id=method.id).value.scores[0]
    print(score.value, score.unit)
```

`es.open()` takes the data and systems directories the server takes, and `es.open(data_dir=..., systems_dir=...)` names others. Each method answers what the tool of that name answers, as typed objects: `.value` holds the result, and a refusal raises the typed error from `ecosemantic.errors`.

## Documents

- [Quickstart: a chatbot](docs/quickstart-chat.md) — install, connect, a first database, a first model and its result.
- [Quickstart: Python](docs/quickstart-python.md) — `import ecosemantic as es`, from a workspace to a result, with the conventions a caller needs.
- [Getting a database](docs/getting-a-database.md) — the page and the command line, what each of the four sources needs, and the builder's own steps.
- [Building a model](mcp/ecosemantic/mcp/guides/building-a-model.md), [interpreting a result](mcp/ecosemantic/mcp/guides/interpreting-a-result.md) and [a sensitivity study](mcp/ecosemantic/mcp/guides/sensitivity-study.md) — the three guides the server serves as resources, so every chatbot reaches them.
- [Telemetry](TELEMETRY.md) — the pseudonymous counts of server starts and tool calls, the country sent only after your yes, exactly what is sent, and how to turn it off with `ecosemantic telemetry off`.
- [CHANGELOG.md](CHANGELOG.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [PROVENANCE.md](PROVENANCE.md).

## What this repository holds

Seven distributions under one version, published together:

| Distribution | What it holds |
| ------------ | ------------- |
| `ecosemantic-engine` | `errors`, `model` and `engine`: the product-system vocabulary, its typed errors, and the exact computation with Monte Carlo |
| `ecosemantic-relay` | the bridge tunnel: its messages and frames, the bridge's discovery document and the Ed25519 proof a bridged request carries |
| `ecosemantic-core` | the ports and the types they carry, the pure computations, the portable package, the tables folder, the event bus, the drawing, and the backends that serve the ports from installed bundles and a folder of product systems |
| `ecosemantic-mcp` | the MCP tools, the server that registers them, the run watcher, and the three guides |
| `ecosemantic-view` | the page's API and the built page |
| `ecosemantic-databases` | the ecoinvent builder with its release profiles, the USLCI and BAFU sources, the openLCA `.zolca` reader, and the `ecosemantic-databases` command |
| `ecosemantic` | `cli`, `console`, `local`, `installs`, `runs`, `serve`, `settings`, `telemetry`, `bridge` and `workspace`: the `ecosemantic` command and `import ecosemantic as es` |

`pip install ecosemantic` installs all seven. The `ecoinvent` extra stays on `ecosemantic-databases` for a person who installs the builder alone, as `ecosemantic-databases[ecoinvent]`.

## Licence

PolyForm Noncommercial License 1.0.0, copyright Carlos Gaete-Morales: `LICENSE` and `NOTICE`. Any noncommercial purpose is permitted, by individuals and by charities, schools, public research and government bodies; commercial use needs a separate licence from him (cdgaete@gmail.com). EcoSemantic is his trademark, and the licence grants no right to use that name (`TRADEMARK.md`). The page bundles third-party software under its own licences, listed in the view's `ecosemantic/view/static/THIRD_PARTY_NOTICES.txt`; `PROVENANCE.md` and `page/PROVENANCE.md` record what the code takes from elsewhere. Contributions come under the Developer Certificate of Origin (`CONTRIBUTING.md`), vulnerabilities are reported privately (`SECURITY.md`), and the community keeps `CODE_OF_CONDUCT.md`.

The first version is published from https://github.com/cdgaete/ecosemantic.
