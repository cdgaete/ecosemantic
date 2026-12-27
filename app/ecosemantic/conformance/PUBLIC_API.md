# The public API of the core

A program outside this repository imports the names this file lists, and no other name of the core.

A line that names a module and ends in `.*` stands for that module, every public name it defines and no module below it.

`ecosemantic.conformance.api` is the one reading of this file: `public_names()` answers these lines and `is_public(dotted)` says whether a dotted name is one of them.

A listed name changes or leaves only in a release that raises the minor version, with a line under *Changed* in `CHANGELOG.md` naming it.

## The typed errors and their envelope

```
ecosemantic.errors.*
```

## The types the ports carry

```
ecosemantic.model.entities.*
ecosemantic.model.refs.*
ecosemantic.model.separate.Separate
ecosemantic.model.summary.Summary
ecosemantic.model.summary.SummaryItem
ecosemantic.model.summary.SummaryScore
```

## The ports, the refusals they name and the helpers a store shares

```
ecosemantic.ports.activity.*
ecosemantic.ports.brand.*
ecosemantic.ports.calculation.*
ecosemantic.ports.failures.*
ecosemantic.ports.images.*
ecosemantic.ports.install.*
ecosemantic.ports.inventory.*
ecosemantic.ports.looks.*
ecosemantic.ports.posted.*
ecosemantic.ports.records.*
ecosemantic.ports.reports.*
ecosemantic.ports.resolver.*
ecosemantic.ports.run.*
ecosemantic.ports.search.*
ecosemantic.ports.storage.*
ecosemantic.ports.templates.*
ecosemantic.ports.types.*
```

## The engine and the package

```
ecosemantic.engine.solver.SolverName
ecosemantic.engine.solver.DEFAULT_SOLVER
ecosemantic.engine.solver.SOLVERS
ecosemantic.package.model_package.export_model_package
ecosemantic.package.model_package.export_stored_model
ecosemantic.package.model_package.import_model_package
ecosemantic.package.model_package.read_model_package
ecosemantic.package.systems.StoredSystems
ecosemantic.package.reports.StoredReports
ecosemantic.package.resolver.InventoryResolver
ecosemantic.package.working.restore_systems
```

## The server, the page and the events

```
ecosemantic.mcp.context.ServerContext
ecosemantic.mcp.context.Callers
ecosemantic.mcp.context.AccountStart
ecosemantic.mcp.door.Door
ecosemantic.mcp.door.ENGINE_DOOR
ecosemantic.mcp.door.engine_opening
ecosemantic.mcp.door.engine_place
ecosemantic.mcp.door.no_update
ecosemantic.mcp.server.build_server
ecosemantic.mcp.host.OPERATOR_INSTALLS
ecosemantic.view.app.build_view
ecosemantic.events.*
```

## The composition a host binds

```
ecosemantic.local.DatabasePorts
ecosemantic.local.database_ports
ecosemantic.local.bound_context
ecosemantic.runs.worker.carry_run
```

## What a company's policy file and the person's setting rule

```
ecosemantic.policy.Policy
ecosemantic.policy.Ruling
ecosemantic.policy.Rule
ecosemantic.policy.ruling
ecosemantic.policy.read_policy
ecosemantic.policy.company_path
ecosemantic.policy.program_data
ecosemantic.policy.rules_for
```

## The conformance suites

```
ecosemantic.conformance.activity.*
ecosemantic.conformance.api.*
ecosemantic.conformance.background.*
ecosemantic.conformance.brand.*
ecosemantic.conformance.calculation.*
ecosemantic.conformance.data.*
ecosemantic.conformance.dict_resolver.*
ecosemantic.conformance.fixtures.*
ecosemantic.conformance.installs.*
ecosemantic.conformance.inventory.*
ecosemantic.conformance.launchers.*
ecosemantic.conformance.records.*
ecosemantic.conformance.reports.*
ecosemantic.conformance.resolver.*
ecosemantic.conformance.runs.*
ecosemantic.conformance.search.*
ecosemantic.conformance.storage.*
ecosemantic.conformance.systems.*
ecosemantic.conformance.templates.*
```

