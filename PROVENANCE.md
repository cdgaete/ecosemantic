# Provenance

The Python of this repository is written for it. What it takes from the frozen EcoSemantic system — nine private repositories under `github.com/kimeltech`, every commit in them Carlos Gaete-Morales's — is listed below: each source file, its commit, its destination and what changed. The page keeps its own record, `page/PROVENANCE.md`. Nothing is copied from openLCA or from Brightway.

## How the record was made

Two searches over the package's 143 Python source files outside `tests/` and against the frozen system's 523 Python files outside environments and caches:

- **Shared code.** Each file's lines, stripped of comments, imports, decorators and lines under twelve characters, cut into runs of four consecutive lines; a run present in both a package file and a frozen file is shared code. Seven pairs of files share a run, the largest two runs, and each is listed below.
- **Shared names.** Every function and class name of eight characters or more in the package's source outside `tests/` and `scripts/` (697) against the frozen system's (2,075). The 28 shared are the tool names of the MCP roster both systems serve, the four functions of the Monte Carlo summary and `evaluate`, listed below, and names a vocabulary shares without shared code: `__init__`, `database`, `download`, `lifespan`, `difference`, `get_version`, `read_log`, `unsubscribe_all`, `Activity`, `Exchange`, `ValidationReport`, `add_exchange`, `patch_exchange`, `_references`.

## The time zones' countries

The country of each time zone's name travels inside `ecosemantic`, in `app/ecosemantic/telemetry/data/zone_countries.tab`, and `ecosemantic.telemetry.location` reads it to send a country with the counts, and to show it.

| Source | Destination | Changed |
| ------ | ----------- | ------- |
| IANA time zone database 2026f, in the public domain, `https://data.iana.org/time-zones/tzdata-latest.tar.gz`, sha256 `01b4a91cec5167ed48c11e8ab78f2048cead78ce94b0cafcad0ae8c5a3044d3d`: `zone.tab` and `backward` | `app/ecosemantic/telemetry/data/zone_countries.tab`, sha256 `86dcf23568db9a677986c0d38ac6fbdacc866853ae2834b527f0173707dc787c` | the 418 zones of `zone.tab` under the country it gives, and 118 aliases of `backward` under the country of the name each stands for, its `#=` name where it has one. An alias is left out where ICU 78.2 gives another country (`Africa/Timbuktu`, `Antarctica/South_Pole`, `Atlantic/Jan_Mayen`, `Pacific/Yap`), where its link crosses a border ICU does not follow (`America/Coral_Harbour`, `Pacific/Johnston`) and where it names no place (`CET`, `EET`, `EST`, `HST`, `MET`, `MST`, `WET`). A zone `zone.tab` lists keeps its country whatever zone tzdata links it to |

## Taken from the frozen system

| Source | Destination | Changed |
| ------ | ----------- | ------- |
| `ecosemantic_lca_workers/workers/mc_stats.py`, commit `362e0bd` | `core/ecosemantic/compute/montecarlo.py` | written again after its four functions' names and roles, `summarize_samples`, `worst_rel_se`, `should_stop` and `paired_delta`, and its constant `Z95`: the summary centred on the median with its distribution-free interval in place of the mean and its standard error, the stop rule judging the median's relative error, a variant's delta the median of paired differences, and pydantic results in place of dictionaries; no line is shared |
| `ecosemantic_lca_api/api/parameter_eval.py`, commit `b5ba246`, and its copy `ecosemantic_lca_workers/workers/parameter_eval.py`, commit `6258bf7` | `core/ecosemantic/compute/parameters.py`, `engine/ecosemantic/model/entities.py` | the role of `evaluate`, parameters materialised in dependency order and formulas evaluated over them with asteval, written again with `graphlib` in place of bw2parameters; the parameter-name pattern `^[a-z_][a-z0-9_]{0,63}$` kept as `NAME_RE` in `entities.py` |
| `ecosemantic_lca_api/api/versioning.py`, commit `2c800dc` | `engine/ecosemantic/model/canonical.py` | the design of the content hash, a SHA-256 over a canonical projection of the result-relevant fields of processes (`code`, `name`, `unit`, `location`, `reference_product`) and exchanges, written again over the product-system model and extended with parameters, cases, the reference process, uncertainty and the database's fingerprint |
| `ecosemantic_lca_api/api/models.py`, commit `075aee8`, and `ecosemantic_lca_workers/workers/uncertainty.py`, commit `84f155f` | `engine/ecosemantic/model/entities.py` | two tables of the uncertainty vocabulary both follow from stats_arrays' conventions: the parameter names each distribution takes (`loc`, `scale`, `minimum`, `maximum`, `negative`) and the distributions' numeric ids (lognormal 2, normal 3, uniform 4, triangular 5) |
| `ecosemantic_lca_api/api/biosphere_search.py`, commit `810e7db`; `ecosemantic_mcp/tools/server_tools.py`, commit `afe1feb`; `ecosemantic_backend/src/app/api/v1/lca.py`, commit `4f4147a` | `mcp/ecosemantic/mcp/discovery.py`, `core/ecosemantic/backends/native/search.py`, `app/ecosemantic/workspace/__init__.py` | the names of the elementary-flow search's filters, `compartment`, `sub_compartment`, `flow_type`, `unit`, passed by keyword with `limit` and `cursor` |
| `ecosemantic_mcp/tools/server_tools.py`, commit `afe1feb` | `mcp/ecosemantic/mcp/*.py`, `app/ecosemantic/workspace/__init__.py` | the names of the tools both servers register: `search_methods`, `create_exchange`, `update_exchange`, `delete_exchange`, `set_parameters`, `create_scenario`, `delete_scenario`, `rebase_scenario`; their arguments, answers and descriptions are written for this repository |

## Taken from EcoSemantic Desktop

`packages/ecosemantic-desktop`, commit `ed32299`, holds a payload build and a third-party notice for its own installer, which `scripts/payload.py` was designed against: `scripts/build-python.ts`, `scripts/payload-lock.ts`, `scripts/payload-requirements.py`, `scripts/third-party-notices.ts` and `scripts/compiled-licences.ts`. What it takes from them, by source:

| Source | Destination | Changed |
| ------ | ----------- | ------- |
| `scripts/third-party-notices.ts:11` | `scripts/payload.py`, `LICENCE_FILE` | the pattern body copied word for word, `^(?:licen[cs]e|copying)`, spelling Python's case-insensitivity `re.IGNORECASE` where TypeScript writes `iu` |
| `scripts/payload-requirements.py`, `header`, `declared`, `documents` and `gaps` | `scripts/payload.py`, `requirement_gaps` | written again over `packaging`, or the copy pip vendors, with every metadata field read by `email.parser` in place of hand-cut header lines; the walk from `ecosemantic[mkl,tray]` along each requirement's markers and extras, and the report that names every gap with the requirement that asks for it, are that file's |

The payload build itself is written for this repository: the interpreter asset, its hash and the wheel set come from `installer/python.json` and `uv.lock`, the seven core distributions from `dist/`, and the two folder budgets from `installer/budgets.json`, none of which the desktop app has.

| Source | Destination | Changed |
| ------ | ----------- | ------- |
| `resources/brand/icon-64.png`, commit `ed32299` | `app/ecosemantic/tray/icon-64.png` | copied unchanged: the tray draws the same mark as the desktop app, with a disc in its corner for the engine's state |
| `resources/brand/icon.ico`, commit `ed32299` | `installer/windows/icon.ico` | copied unchanged: the installer's own icon, and the uninstaller's |

## Taken from the United Nations Statistics Division

The names ISIC Rev.4 publishes for its divisions and groups travel inside `ecosemantic-core`, in `core/ecosemantic/ports/data/isic_rev4_english_structure.csv`, and label the codes the explorer builds above the values a database stores. `NOTICE` credits the United Nations Statistics Division for them.

| Source | Destination | Changed |
| ------ | ----------- | ------- |
| International Standard Industrial Classification of All Economic Activities, Revision 4, English structure of 21 sections, 88 divisions, 238 groups and 419 classes, `https://unstats.un.org/unsd/classifications/Econ/Download/In%20Text/ISIC_Rev_4_english_structure.Txt`, SHA-256 `18b645efc5a0b001fda5852cfd0690eb579011651e405631e50cb2d271ee2cc6` | `core/ecosemantic/ports/data/isic_rev4_english_structure.csv` | unchanged |

## Fonts the looks carry

Each of the six looks the core ships carries its own fonts, so a typeset reads no font the machine holds and no font of another look, and each family's licence travels beside them. Each `*-copyright.txt` is the whole copyright file of the Debian package its fonts come from, which states the SIL Open Font License 1.1 and that package's own terms; `NOTICE` credits both families.

| Source | Destination | Changed |
| ------ | ----------- | ------- |
| `Lato-Bold.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-Bold.ttf`, sha256 `e0b1c4de011de8dd077cf21f97919fc31158eb290ee1176cbae06d500a6304bc` | unchanged |
| `Lato-Italic.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-Italic.ttf`, sha256 `bbc138d69289c5604474166e150d39995770ca98ffb9df02adb68666ec36cc37` | unchanged |
| `Lato-Regular.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-Regular.ttf`, sha256 `0ad460bd756454f8485609747b25c5644a54d307a65daabbb24c646c112ed541` | unchanged |
| `copyright` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/doc/fonts-lato/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/briefing/fonts/Lato-copyright.txt`, sha256 `7ecb5907dc26f5c7c5791f019c36b574b146276155b2de2841993ff3b6124c4f` | unchanged |
| `copyright` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/doc/fonts-liberation2/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/declaration/fonts/Liberation-copyright.txt`, sha256 `e4593eea6be55531c930388446f950ce97b5c730f5bc5dfd0167489402e91de4` | unchanged |
| `LiberationSans-Regular.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSans-Regular.ttf`, sha256 `8d91388f1d3604b3b8ae0e3ee2d140e50cd6122f9214514f4aca772540a4076d` | unchanged |
| `LiberationSerif-Bold.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSerif-Bold.ttf`, sha256 `446a4421f297698427170fd7db20e59169a4188baaaf940e9bea58af6341a723` | unchanged |
| `LiberationSerif-Italic.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSerif-Italic.ttf`, sha256 `c1830c433ab41379f1139fac388989d37c9f08c81e1bd643efdcc7946db30753` | unchanged |
| `LiberationSerif-Regular.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/declaration/fonts/LiberationSerif-Regular.ttf`, sha256 `29d12439831b7f59194efec85872f24f54eff05738933f9a860220d2abff88ba` | unchanged |
| `copyright` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/doc/fonts-liberation2/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/Liberation-copyright.txt`, sha256 `e4593eea6be55531c930388446f950ce97b5c730f5bc5dfd0167489402e91de4` | unchanged |
| `LiberationSerif-Bold.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/LiberationSerif-Bold.ttf`, sha256 `446a4421f297698427170fd7db20e59169a4188baaaf940e9bea58af6341a723` | unchanged |
| `LiberationSerif-Italic.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/LiberationSerif-Italic.ttf`, sha256 `c1830c433ab41379f1139fac388989d37c9f08c81e1bd643efdcc7946db30753` | unchanged |
| `LiberationSerif-Regular.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/LiberationSerif-Regular.ttf`, sha256 `29d12439831b7f59194efec85872f24f54eff05738933f9a860220d2abff88ba` | unchanged |
| `Lato-Bold.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-Bold.ttf`, sha256 `e0b1c4de011de8dd077cf21f97919fc31158eb290ee1176cbae06d500a6304bc` | unchanged |
| `Lato-Italic.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-Italic.ttf`, sha256 `bbc138d69289c5604474166e150d39995770ca98ffb9df02adb68666ec36cc37` | unchanged |
| `Lato-Regular.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-Regular.ttf`, sha256 `0ad460bd756454f8485609747b25c5644a54d307a65daabbb24c646c112ed541` | unchanged |
| `copyright` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/doc/fonts-lato/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/editorial/fonts/Lato-copyright.txt`, sha256 `7ecb5907dc26f5c7c5791f019c36b574b146276155b2de2841993ff3b6124c4f` | unchanged |
| `Lato-Bold.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/plain/fonts/Lato-Bold.ttf`, sha256 `e0b1c4de011de8dd077cf21f97919fc31158eb290ee1176cbae06d500a6304bc` | unchanged |
| `Lato-Italic.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/plain/fonts/Lato-Italic.ttf`, sha256 `bbc138d69289c5604474166e150d39995770ca98ffb9df02adb68666ec36cc37` | unchanged |
| `Lato-Regular.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/plain/fonts/Lato-Regular.ttf`, sha256 `0ad460bd756454f8485609747b25c5644a54d307a65daabbb24c646c112ed541` | unchanged |
| `copyright` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/doc/fonts-lato/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/plain/fonts/Lato-copyright.txt`, sha256 `7ecb5907dc26f5c7c5791f019c36b574b146276155b2de2841993ff3b6124c4f` | unchanged |
| `Lato-Bold.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-Bold.ttf`, sha256 `e0b1c4de011de8dd077cf21f97919fc31158eb290ee1176cbae06d500a6304bc` | unchanged |
| `Lato-Italic.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-Italic.ttf`, sha256 `bbc138d69289c5604474166e150d39995770ca98ffb9df02adb68666ec36cc37` | unchanged |
| `Lato-Regular.ttf` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/fonts/truetype/lato/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-Regular.ttf`, sha256 `0ad460bd756454f8485609747b25c5644a54d307a65daabbb24c646c112ed541` | unchanged |
| `copyright` of the Debian package `fonts-lato` 2.0-2.1, at `/usr/share/doc/fonts-lato/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/sheet/fonts/Lato-copyright.txt`, sha256 `7ecb5907dc26f5c7c5791f019c36b574b146276155b2de2841993ff3b6124c4f` | unchanged |
| `copyright` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/doc/fonts-liberation2/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/sheet/fonts/Liberation-copyright.txt`, sha256 `e4593eea6be55531c930388446f950ce97b5c730f5bc5dfd0167489402e91de4` | unchanged |
| `LiberationMono-Regular.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/sheet/fonts/LiberationMono-Regular.ttf`, sha256 `6b3809450cf6253b36d157198dc15004a5fbade9abad5543c377feb7bb29139c` | unchanged |
| `copyright` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/doc/fonts-liberation2/`, which states OFL-1.1 and the package's own terms | `core/ecosemantic/tables/typesetting/looks/technical/fonts/Liberation-copyright.txt`, sha256 `e4593eea6be55531c930388446f950ce97b5c730f5bc5dfd0167489402e91de4` | unchanged |
| `LiberationMono-Regular.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/technical/fonts/LiberationMono-Regular.ttf`, sha256 `6b3809450cf6253b36d157198dc15004a5fbade9abad5543c377feb7bb29139c` | unchanged |
| `LiberationSans-Bold.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/technical/fonts/LiberationSans-Bold.ttf`, sha256 `ba0e0dc3f7aca5b0afbc31e800531ee43be3aa79ae35b2ef1f6470a9547765c4` | unchanged |
| `LiberationSans-Italic.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/technical/fonts/LiberationSans-Italic.ttf`, sha256 `01f559e5c501d3d5777647c6a92b3ff37a4523bcf4f3b6e97ae052af567618b1` | unchanged |
| `LiberationSans-Regular.ttf` of the Debian package `fonts-liberation2` 2.1.5-1, at `/usr/share/fonts/truetype/liberation2/`, OFL-1.1 | `core/ecosemantic/tables/typesetting/looks/technical/fonts/LiberationSans-Regular.ttf`, sha256 `8d91388f1d3604b3b8ae0e3ee2d140e50cd6122f9214514f4aca772540a4076d` | unchanged |
