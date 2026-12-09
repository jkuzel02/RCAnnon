# Changelog

All notable changes to RCAnnon are documented in this file.

Entries are generated automatically from [Conventional Commits](https://www.conventionalcommits.org/) via Release Please when versioned Release PRs are merged into `main`. Version tags (`X.Y.Z`) strictly match `[project].version` in `pyproject.toml`.

## [0.18.0](https://github.com/jkuzel02/RCAnnon/compare/0.17.0...0.18.0) (2026-12-09)


### Features

* **helm:** add RCAnnon Helm chart with separate-cluster and in-cluster modes ([6d0d19f](https://github.com/jkuzel02/RCAnnon/commit/6d0d19f9b075dd6cd35101336242f8ef892688cf)), closes [#201](https://github.com/jkuzel02/RCAnnon/issues/201)
* **k8s:** add Helm chart and opt-in in-cluster ServiceAccount auth ([a4b3e0f](https://github.com/jkuzel02/RCAnnon/commit/a4b3e0f2652e15c5e22bdb2042493067d6cb86d2))
* **k8s:** add opt-in RCANNON_K8S_IN_CLUSTER auth and kubeconfig reload tests ([ca1f552](https://github.com/jkuzel02/RCAnnon/commit/ca1f552e036c93fc74e8f049cee53dc037a3b88d)), closes [#201](https://github.com/jkuzel02/RCAnnon/issues/201)

## [0.17.0](https://github.com/jkuzel02/RCAnnon/compare/0.16.0...0.17.0) (2026-12-09)


### Features

* add a Grafana trace waterfall panel ([3f7caf4](https://github.com/jkuzel02/RCAnnon/commit/3f7caf452ec9b94b54240416e60b11f37e8518c7))
* add a live flame chart and service map ([ea42403](https://github.com/jkuzel02/RCAnnon/commit/ea424033646e91c3d82041e025e7cb6fae7f687a))
* integrate and refine the observability dashboards ([bb03236](https://github.com/jkuzel02/RCAnnon/commit/bb03236bc76e87827179d456ae33b63c91c0f666))
* let users choose recent traces in the flame viewer ([51b598e](https://github.com/jkuzel02/RCAnnon/commit/51b598e6f61ed225123fe2c93db8244f2b048ea1))
* **observability:** add Grafana dashboards, trace timeline, and Tempo service map ([0b34e77](https://github.com/jkuzel02/RCAnnon/commit/0b34e77aca34626647c36c951a4448b18515bf33))
* **observability:** redesign Grafana dashboards with KPI strips, workflow bar gauges, and 16-scenario data ([6424900](https://github.com/jkuzel02/RCAnnon/commit/6424900ce53c7b7a15cda5a8de826eb2db00098a))


### Bug Fixes

* **observability:** filter non-RCA probe errors from Correlated request logs ([ccd40a1](https://github.com/jkuzel02/RCAnnon/commit/ccd40a13211362f1f7f7a2a85ad0638756731c31))
* **observability:** select Trace ID in-place on click in Recent traces ([b1db84b](https://github.com/jkuzel02/RCAnnon/commit/b1db84b4a9a0e79aebdb50d38ab163cf4a9b829d))


### Code Refactoring

* **observability:** remove standalone trace-flame app and keep trace inspection in Grafana ([99bfadb](https://github.com/jkuzel02/RCAnnon/commit/99bfadb6cb8bdf0c37f96707283546009fbc9f99))

## [0.16.0](https://github.com/jkuzel02/RCAnnon/compare/0.15.5...0.16.0) (2026-12-09)


### Features

* add Compose dashboards and scenario evaluation export ([13f0bd4](https://github.com/jkuzel02/RCAnnon/commit/13f0bd493ca2ab2383470dd50a202b496e842f65)), closes [#118](https://github.com/jkuzel02/RCAnnon/issues/118)
* add OpenTelemetry observability and Grafana dashboards ([4d5a001](https://github.com/jkuzel02/RCAnnon/commit/4d5a0013e2e5e72f75269b9ae8801034ba6885e8))
* export privacy-safe RCA telemetry ([7a1c70f](https://github.com/jkuzel02/RCAnnon/commit/7a1c70f1e27d0ada16f96ca4be06a2591e3024f6)), closes [#118](https://github.com/jkuzel02/RCAnnon/issues/118)

## [0.15.5](https://github.com/jkuzel02/RCAnnon/compare/0.15.4...0.15.5) (2026-12-07)


### Bug Fixes

* **compose:** use host networking on loopback in root compose.yaml so plain docker compose up -d works with Kind ([f09dc01](https://github.com/jkuzel02/RCAnnon/commit/f09dc01b19b1e9a7e569a19e39a3afa110e1bb6c))
* **compose:** use host networking on loopback in root compose.yaml so plain docker compose up -d works with Kind ([61ca4cb](https://github.com/jkuzel02/RCAnnon/commit/61ca4cbee98e4d192c72f56ce6579ddeba104547))
* **prompts:** anchor optimal RCA prompt strictly on the reported incident workload ([711e19a](https://github.com/jkuzel02/RCAnnon/commit/711e19a1a084274e4eb5a9879c5d640d093a2566))
* **prompts:** anchor optimal RCA prompt strictly on the reported incident workload ([1a4e880](https://github.com/jkuzel02/RCAnnon/commit/1a4e88047fe0c1de2a37a5e1620d16e340ae6339)), closes [#229](https://github.com/jkuzel02/RCAnnon/issues/229)

## [0.15.4](https://github.com/jkuzel02/RCAnnon/compare/0.15.3...0.15.4) (2026-12-07)


### Bug Fixes

* **compose:** keep literal image and pull_policy in compose.yaml and move CI override to smoke runner ([bac6585](https://github.com/jkuzel02/RCAnnon/commit/bac65858969db2d3c7e63dbd9f4d8612caf06c5f))
* **compose:** keep literal image/pull_policy in compose.yaml and move CI override to smoke runner ([23f9361](https://github.com/jkuzel02/RCAnnon/commit/23f93614d4b5c5f52cfe0fc8cc94df63808a364f))

## [0.15.3](https://github.com/jkuzel02/RCAnnon/compare/0.15.2...0.15.3) (2026-12-07)


### Bug Fixes

* update docker compse file ([d0a98e9](https://github.com/jkuzel02/RCAnnon/commit/d0a98e91011b67333ff9bdc332535ec37b7106a1))
* update docker compse file ([83d7e1b](https://github.com/jkuzel02/RCAnnon/commit/83d7e1be6f513991d0a714c5a9c60cdb2a231a57))

## [0.15.2](https://github.com/jkuzel02/RCAnnon/compare/0.15.1...0.15.2) (2026-12-07)


### Miscellaneous Chores

* trigger release 0.15.2 ([8641caa](https://github.com/jkuzel02/RCAnnon/commit/8641caa455211582f3e349b168dcd23dde76dd8c))

## [0.15.1](https://github.com/jkuzel02/RCAnnon/compare/0.15.0...0.15.1) (2026-12-07)


### Code Refactoring

* **ui:** remove Web UI IP/loopback guards and rcannon-local-test startup refusal ([902ad22](https://github.com/jkuzel02/RCAnnon/commit/902ad229abf8a613b332f87e0e17aa1aae0f1040))
* **ui:** remove Web UI IP/loopback guards and rcannon-local-test startup refusal ([b13c183](https://github.com/jkuzel02/RCAnnon/commit/b13c1839090bd0896da55a98c74f382b0af53774)), closes [#216](https://github.com/jkuzel02/RCAnnon/issues/216)

## [0.15.0](https://github.com/jkuzel02/RCAnnon/compare/0.14.0...0.15.0) (2026-12-07)


### Features

* **ui:** add one-click Copy report action, dark-mode polish, and fuller GIF viewport ([0fdb346](https://github.com/jkuzel02/RCAnnon/commit/0fdb3466faf0cc9dae64a0f8914e351be8435426)), closes [#213](https://github.com/jkuzel02/RCAnnon/issues/213)
* **ui:** auto-sizing 3-row incident textarea, distinct Show more button, and representative namespace list ([897ff3d](https://github.com/jkuzel02/RCAnnon/commit/897ff3ded9146cc1af2b12989da323a62db8e0bc))
* **ui:** auto-sizing 3-row incident textarea, distinct Show more chevron button, and Kind list-namespaces RBAC ([a050104](https://github.com/jkuzel02/RCAnnon/commit/a0501044ca351e6cb5c4edd60654cd905ad6e62b)), closes [#213](https://github.com/jkuzel02/RCAnnon/issues/213)


### Code Refactoring

* **config:** standardize kubeconfig variable to RCANNON_KUBECONFIG_FILE ([3b66739](https://github.com/jkuzel02/RCAnnon/commit/3b66739a4721c489ee57be0a5598e96deefcf461)), closes [#213](https://github.com/jkuzel02/RCAnnon/issues/213)

## [0.14.0](https://github.com/jkuzel02/RCAnnon/compare/0.13.0...0.14.0) (2026-12-07)


### Features

* add RCANNON_RESTRICT_NAMESPACES flag, discover all namespaces, and polish form/evidence UI ([dbc6a42](https://github.com/jkuzel02/RCAnnon/commit/dbc6a42a161001d86ebf9a131ca92b009cc5b332))
* add RCANNON_RESTRICT_NAMESPACES flag, remove all option, and polish form/evidence UI ([f5f3d2b](https://github.com/jkuzel02/RCAnnon/commit/f5f3d2b99e064db48d0286f4f21d069f7bb405a6)), closes [#211](https://github.com/jkuzel02/RCAnnon/issues/211)
* dynamic namespace discovery and default "All namespaces" view ([fc64698](https://github.com/jkuzel02/RCAnnon/commit/fc646986fe7a3ee21e7bfe5a81d4800f70a24e5f))
* support dynamic namespace discovery and default all-namespaces view ([9b65ed0](https://github.com/jkuzel02/RCAnnon/commit/9b65ed06a7ac27fff66779778d57562dc6e5a1cf)), closes [#204](https://github.com/jkuzel02/RCAnnon/issues/204)
* **ui:** keep Analyze Incident form visible with Run/Rerun Analysis icons ([92c2f68](https://github.com/jkuzel02/RCAnnon/commit/92c2f686e13bb65c264ced1d70358d274b531d72))
* **ui:** keep Analyze Incident form visible with Run/Rerun Analysis icons ([e53c1f5](https://github.com/jkuzel02/RCAnnon/commit/e53c1f515117d2927512fb187c1c767c50771a4c)), closes [#209](https://github.com/jkuzel02/RCAnnon/issues/209)


### Bug Fixes

* **guardrails:** enforce default-deny Kubernetes RCA relevance check ([a53553c](https://github.com/jkuzel02/RCAnnon/commit/a53553c1ce7ff8aab129a8259525c3d7b6efe0f7))
* **guardrails:** enforce default-deny Kubernetes RCA relevance check ([3915268](https://github.com/jkuzel02/RCAnnon/commit/3915268f8d5e174439ac6131c0b36e37b8baa1c7)), closes [#203](https://github.com/jkuzel02/RCAnnon/issues/203)
* **smoke:** set RCANNON_RESTRICT_NAMESPACES=true in allowlist smoke tests ([07fa270](https://github.com/jkuzel02/RCAnnon/commit/07fa270f775443ec8570f27a2ede2f3d52d88731)), closes [#211](https://github.com/jkuzel02/RCAnnon/issues/211)

## [0.13.0](https://github.com/jkuzel02/RCAnnon/compare/0.12.0...0.13.0) (2026-12-07)


### Features

* **ui:** add RCAnnon logo to header and favicon and refine Show more ([328cdcf](https://github.com/jkuzel02/RCAnnon/commit/328cdcf93fc949247d85120b2042eb24a40ffd83)), closes [#197](https://github.com/jkuzel02/RCAnnon/issues/197)
* **ui:** add RCAnnon logo, Show more polish, and refreshed README demo ([d2c17ba](https://github.com/jkuzel02/RCAnnon/commit/d2c17baad9c7b1a1ab415f31d95c2cffe61ab066))
* **ui:** link header brand to repo and simplify browser tab title ([3f05c4e](https://github.com/jkuzel02/RCAnnon/commit/3f05c4e0288c3e3a15990233baab84236c148624)), closes [#199](https://github.com/jkuzel02/RCAnnon/issues/199)
* **ui:** make Web UI dark-only, remove form hints, and self-host Inter and JetBrains Mono ([6d895b1](https://github.com/jkuzel02/RCAnnon/commit/6d895b1933468f4a8c415224a65a9be91e3389c4)), closes [#199](https://github.com/jkuzel02/RCAnnon/issues/199)
* **workflows:** rename workflow identifiers to quick, balanced, and deep ([c5c2e00](https://github.com/jkuzel02/RCAnnon/commit/c5c2e001e18c763a324286760e48b72e192e3565)), closes [#199](https://github.com/jkuzel02/RCAnnon/issues/199)


### Bug Fixes

* **smoke:** respect RCANNON_IMAGE in mock-upstream Compose overlay ([9f6c632](https://github.com/jkuzel02/RCAnnon/commit/9f6c632e4889ec6f7321dac8fc94acc3f50743f9)), closes [#199](https://github.com/jkuzel02/RCAnnon/issues/199)


### Code Refactoring

* **ui:** remove token-usage text from workflow dropdown labels ([a99cfb4](https://github.com/jkuzel02/RCAnnon/commit/a99cfb4dcf414b38d8865ff81a44fdd3fa7c9671)), closes [#199](https://github.com/jkuzel02/RCAnnon/issues/199)
* **ui:** rename Browser UI references to Web UI ([e1514f1](https://github.com/jkuzel02/RCAnnon/commit/e1514f17c00d41c1f3d50fcacdbed195003627ab)), closes [#199](https://github.com/jkuzel02/RCAnnon/issues/199)

## [0.12.0](https://github.com/jkuzel02/RCAnnon/compare/0.11.0...0.12.0) (2026-12-06)


### Features

* **evidence:** build zero-token supporting evidence table ([8727fa3](https://github.com/jkuzel02/RCAnnon/commit/8727fa37156dd342630c0839e80ecaad54fe2a54)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **service:** reject off-topic non-Kubernetes requests ([ccf0492](https://github.com/jkuzel02/RCAnnon/commit/ccf049229d471fb6ad50887a19a232ceae463c20)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **service:** short-circuit connectivity test probes ([0a9c010](https://github.com/jkuzel02/RCAnnon/commit/0a9c010b6971f9847518d177210303d0c8c428cc)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **topology:** build zero-token Kubernetes topology diagram ([0b84a89](https://github.com/jkuzel02/RCAnnon/commit/0b84a89dc0be2769b81a944fd5d720fa5d687c3b)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **ui:** bundle Kubernetes resource SVG icons ([f33561a](https://github.com/jkuzel02/RCAnnon/commit/f33561a19d612f75eb21a3043761cf1196a610e0)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **ui:** implement issue [#193](https://github.com/jkuzel02/RCAnnon/issues/193) UI polish, guardrails, K8s topology, and evidence table ([9df20b2](https://github.com/jkuzel02/RCAnnon/commit/9df20b2918d43e70fa2ccf7f490f88c4e4048b0b))
* **ui:** render 3-column supporting evidence table with expand toggles ([969eb79](https://github.com/jkuzel02/RCAnnon/commit/969eb795469ea6a033b0c950d9c59d133bcb8e6a)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **ui:** render GFM Markdown pipe tables and safe br tags ([07d75fd](https://github.com/jkuzel02/RCAnnon/commit/07d75fd677f31251332ce2540c6c1fea334fe005)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)
* **ui:** render visual Kubernetes topology diagram ([8b5b324](https://github.com/jkuzel02/RCAnnon/commit/8b5b3242fe066235fa5fb1203d501b9c6d5fc44a)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)


### Bug Fixes

* **ui:** simplify 503 analysis error panel display ([c44801a](https://github.com/jkuzel02/RCAnnon/commit/c44801a8ab47320b4adff00fb7a6f308e668442d)), closes [#193](https://github.com/jkuzel02/RCAnnon/issues/193)

## [0.11.0](https://github.com/jkuzel02/RCAnnon/compare/0.10.0...0.11.0) (2026-12-06)


### Features

* **ui:** add token-free SVG root cause diagram for Optimal and MAS ([7b84449](https://github.com/jkuzel02/RCAnnon/commit/7b844494640e77c5ed86b4011fb53bde488e8a39))
* **ui:** add token-free SVG root cause diagram for Optimal and MAS ([bbf6edc](https://github.com/jkuzel02/RCAnnon/commit/bbf6edc194b91203640ce65e44b3dd35fd3e691d)), closes [#185](https://github.com/jkuzel02/RCAnnon/issues/185)
* **ui:** rename workflow modes to token-aware labels ([2d840ac](https://github.com/jkuzel02/RCAnnon/commit/2d840ac0532f850443fcf27d3b6cb6c1229e3657))
* **ui:** rename workflow modes to token-aware labels ([d66d56e](https://github.com/jkuzel02/RCAnnon/commit/d66d56e90a046b5459f12134bcdf62877cbc8ada)), closes [#186](https://github.com/jkuzel02/RCAnnon/issues/186)
* **ui:** render Markdown reports safely as formatted HTML ([c113e98](https://github.com/jkuzel02/RCAnnon/commit/c113e98ef751a532b811af12b8ff5519196f97ab))
* **ui:** render Markdown reports safely as formatted HTML ([18af9ab](https://github.com/jkuzel02/RCAnnon/commit/18af9abe843a064b0796bbb807508e1123d1b1a7)), closes [#184](https://github.com/jkuzel02/RCAnnon/issues/184)

## [0.10.0](https://github.com/jkuzel02/RCAnnon/compare/0.9.0...0.10.0) (2026-12-05)


### Features

* **ui:** submit incident analysis on Enter and newline on Shift+Enter ([b502032](https://github.com/jkuzel02/RCAnnon/commit/b5020325f188b35205f72643ca90f4141bd9a642))
* **ui:** submit incident analysis on Enter and newline on Shift+Enter ([ce4b5c1](https://github.com/jkuzel02/RCAnnon/commit/ce4b5c1d6adbe1f21e0051e1b06a3bcaa0083e4a)), closes [#178](https://github.com/jkuzel02/RCAnnon/issues/178)

## [0.9.0](https://github.com/jkuzel02/RCAnnon/compare/0.8.1...0.9.0) (2026-12-05)


### Features

* **ui:** give incident reports a focused reading layout ([117a73b](https://github.com/jkuzel02/RCAnnon/commit/117a73b26576f70b9e2473155378b0ce9610b322))
* **ui:** give incident reports a focused reading layout ([a4650fa](https://github.com/jkuzel02/RCAnnon/commit/a4650fa1292603c516a178338348e4ce9523f429)), closes [#170](https://github.com/jkuzel02/RCAnnon/issues/170)


### Bug Fixes

* **logging:** timestamp application and Uvicorn events in UTC ([8b46169](https://github.com/jkuzel02/RCAnnon/commit/8b461691ee56533f0a1b573b8a8e9e179e490aa5))
* **logging:** timestamp application and Uvicorn events in UTC ([3922740](https://github.com/jkuzel02/RCAnnon/commit/39227403183b51e59d2f72c02a688b27e22eddd5)), closes [#168](https://github.com/jkuzel02/RCAnnon/issues/168)
* **provider:** explain rejected model configuration ([c97074a](https://github.com/jkuzel02/RCAnnon/commit/c97074ab2b7d0fc577b5c3724f80f787324d94e7))
* **provider:** explain rejected model configuration ([d0837bd](https://github.com/jkuzel02/RCAnnon/commit/d0837bd5fc9ebbed1adf22ab9f43e44ef4feaa0e)), closes [#167](https://github.com/jkuzel02/RCAnnon/issues/167)
* **ui:** use moon and sun actions for themes ([0c9ac92](https://github.com/jkuzel02/RCAnnon/commit/0c9ac92e6eb7c0ae9d5aff6ce24e8ef55e3d1900))
* **ui:** use moon and sun actions for themes ([1fbe893](https://github.com/jkuzel02/RCAnnon/commit/1fbe89373bf38e637293530f5ca7a061865371dd)), closes [#169](https://github.com/jkuzel02/RCAnnon/issues/169)

## [0.8.1](https://github.com/jkuzel02/RCAnnon/compare/0.8.0...0.8.1) (2026-12-05)


### Bug Fixes

* **ui:** log analysis attempts and add light and dark modes ([346861c](https://github.com/jkuzel02/RCAnnon/commit/346861ca1ea12027a49b0ab12eb3859df3cc44a2))
* **ui:** log analysis attempts and add light and dark modes ([ce94ed6](https://github.com/jkuzel02/RCAnnon/commit/ce94ed6cf09fccac9c2ab4804f9e30a6817d6467))

## [0.8.0](https://github.com/jkuzel02/RCAnnon/compare/0.7.3...0.8.0) (2026-12-05)


### Features

* **logging:** add RCAnnon operational logs ([da6bfd0](https://github.com/jkuzel02/RCAnnon/commit/da6bfd09a6b6c6bfc4e0f2d6cd08721e352dc1d8))
* **logging:** add RCAnnon operational logs ([da115b9](https://github.com/jkuzel02/RCAnnon/commit/da115b9b27c34a2d7a142e07cffab64ffe81e6d3)), closes [#155](https://github.com/jkuzel02/RCAnnon/issues/155)
* **ui:** serve browser incident analysis in RCAnnon ([9cbb7a1](https://github.com/jkuzel02/RCAnnon/commit/9cbb7a1a75f1c6a1088addd5c74ac67e57fff550)), closes [#119](https://github.com/jkuzel02/RCAnnon/issues/119)
* **ui:** ship RCAnnon browser and verify its interfaces ([bcb8d29](https://github.com/jkuzel02/RCAnnon/commit/bcb8d29dc339630b01ec18131f698276d7f44c11))


### Bug Fixes

* allow local Compose smoke tests without kubeconfig ([47df5a9](https://github.com/jkuzel02/RCAnnon/commit/47df5a97c5b4d55a9ae98ab42ece31deb0e839dc))
* allow local Compose smoke tests without kubeconfig ([97a4d6e](https://github.com/jkuzel02/RCAnnon/commit/97a4d6e0b1dd4d432618a4c943e5ef4f8f00fc9a))
* preserve successful checks in Networking reports ([7b7bbec](https://github.com/jkuzel02/RCAnnon/commit/7b7bbec342062ed5a2951c6038d0fbb683ca8805))
* restore the standard Networking prompt structure ([ea5f848](https://github.com/jkuzel02/RCAnnon/commit/ea5f848e868260cc4ff2f6d1437dcbf1955154c4))

## [0.7.3](https://github.com/jkuzel02/RCAnnon/compare/0.7.2...0.7.3) (2026-12-04)


### Bug Fixes

* make Compose startup require only the provider key ([39bc3f7](https://github.com/jkuzel02/RCAnnon/commit/39bc3f705bc95298e8f682e5c80d2c87608fc50f))

## [0.7.2](https://github.com/jkuzel02/RCAnnon/compare/0.7.1...0.7.2) (2026-12-04)


### Bug Fixes

* default Compose to the current GHCR image ([2029846](https://github.com/jkuzel02/RCAnnon/commit/2029846b91d41e0fac11b047b1c5c24632b3792b))
* namespace the kubeconfig setting ([396a1ac](https://github.com/jkuzel02/RCAnnon/commit/396a1acb95debf7f90156d7f1be5513e9c55ad6c))

## [0.7.1](https://github.com/jkuzel02/RCAnnon/compare/0.7.0...0.7.1) (2026-12-04)


### Bug Fixes

* default Compose to the published 0.7.0 image ([927f832](https://github.com/jkuzel02/RCAnnon/commit/927f832a342824b20a728c41599f93200456b319))

## [0.7.0](https://github.com/jkuzel02/RCAnnon/compare/0.6.0...0.7.0) (2026-12-04)


### Features

* **compose:** use GHCR image by default and split build/local-mcp overlays ([78881c7](https://github.com/jkuzel02/RCAnnon/commit/78881c7dad894597d5e1ebc8e196165b160c9bcc))
* **compose:** use GHCR image by default and split build/local-mcp overlays ([049a7b6](https://github.com/jkuzel02/RCAnnon/commit/049a7b6f29e858a78f60e895e393760b8424b54b)), closes [#117](https://github.com/jkuzel02/RCAnnon/issues/117)
* package RCAnnon and benchmark shared evidence across modes ([0ad87bc](https://github.com/jkuzel02/RCAnnon/commit/0ad87bcc4c741e7d3b61b56eddcab6117ed65918)), closes [#117](https://github.com/jkuzel02/RCAnnon/issues/117)


### Bug Fixes

* **ci:** pass compose.build.yaml to compose smoke steps ([829146d](https://github.com/jkuzel02/RCAnnon/commit/829146d4df36b9b5163bd9ecd24de0e225c6785e)), closes [#117](https://github.com/jkuzel02/RCAnnon/issues/117)

## [0.6.0](https://github.com/jkuzel02/RCAnnon/compare/0.5.0...0.6.0) (2026-12-04)


### Features

* expose the RCA service through REST and local MCP ([24c70ad](https://github.com/jkuzel02/RCAnnon/commit/24c70adcba1c8adac74f858798ad3cfa42ae835b)), closes [#119](https://github.com/jkuzel02/RCAnnon/issues/119)

## [0.5.0](https://github.com/jkuzel02/RCAnnon/compare/0.4.0...0.5.0) (2026-12-04)


### Features

* add selectable LangGraph analysis workflows ([39e83b1](https://github.com/jkuzel02/RCAnnon/commit/39e83b1e88f239b77d58b83992f2ee6339f433f3)), closes [#116](https://github.com/jkuzel02/RCAnnon/issues/116)
* from 0 2 hero ([441f506](https://github.com/jkuzel02/RCAnnon/commit/441f506190b84b6084ed5ad48147924867a38409))
* from 0 2 hero ([ce69301](https://github.com/jkuzel02/RCAnnon/commit/ce6930108cfcc1813973b873e22d307d2f79f167))
* **k8s-evidence:** collect namespaced diagnostics read-only ([0593589](https://github.com/jkuzel02/RCAnnon/commit/0593589052d26be96a2642563a73fbac99833c0b)), closes [#115](https://github.com/jkuzel02/RCAnnon/issues/115)
* **packaging:** package RCAnnon and share runtime contracts ([b0450e1](https://github.com/jkuzel02/RCAnnon/commit/b0450e12a9c3b8dcc9058243665c26c711007db0)), closes [#114](https://github.com/jkuzel02/RCAnnon/issues/114)


### Bug Fixes

* all prompt tests & prompts ready ([e9b131a](https://github.com/jkuzel02/RCAnnon/commit/e9b131a4f10a73568121000172764270ee8db9ce))
* changes in networking agent prompt ([79e0009](https://github.com/jkuzel02/RCAnnon/commit/79e000982da36341dca1223f898b9fe77a15117f))
* fixes for the tests of baseline and optimal ([8a145c4](https://github.com/jkuzel02/RCAnnon/commit/8a145c408a3ba78a72886070735a76818bc4d596))
* works on networking agent ([5acdf43](https://github.com/jkuzel02/RCAnnon/commit/5acdf434323d96c7bda177b9d22fc0c500e004ea))


### Code Refactoring

* **config:** rename kubeconfig setting to kubeconfig_file ([9b8add5](https://github.com/jkuzel02/RCAnnon/commit/9b8add5241d2be452a45a422a50c4f39a9233168)), closes [#114](https://github.com/jkuzel02/RCAnnon/issues/114)
* **config:** rename Settings.api_token to rcannon_api_token ([03a1f6a](https://github.com/jkuzel02/RCAnnon/commit/03a1f6af646a4b6ee18d7e439e6353e905d516ae)), closes [#114](https://github.com/jkuzel02/RCAnnon/issues/114)

## [0.4.0](https://github.com/jkuzel02/RCAnnon/compare/0.3.2...0.4.0) (2026-11-29)


### ⚠ BREAKING CHANGES

* move prompts into src/rcannon and drop unimplemented files
* remove v1 infrastructure/compose directory
* reset to Architecture v2 blueprint with prompt-only tests

### Features

* change name of files ([2e6bbeb](https://github.com/jkuzel02/RCAnnon/commit/2e6bbeb685f104d181b39a7a371c305d4f17b8a3))


### Code Refactoring

* move prompts into src/rcannon and drop unimplemented files ([fc07b34](https://github.com/jkuzel02/RCAnnon/commit/fc07b3490fbad40080a1e343617294331b43f686)), closes [#111](https://github.com/jkuzel02/RCAnnon/issues/111)
* reset to Architecture v2 blueprint with prompt-only tests ([a937076](https://github.com/jkuzel02/RCAnnon/commit/a93707673078eeddac4659776c18a72464691ec3)), closes [#111](https://github.com/jkuzel02/RCAnnon/issues/111)


### Miscellaneous Chores

* remove v1 infrastructure/compose directory ([f5e3f4b](https://github.com/jkuzel02/RCAnnon/commit/f5e3f4b1a7840ba12662a26b17e4593b53681097)), closes [#111](https://github.com/jkuzel02/RCAnnon/issues/111)

## [0.3.2](https://github.com/jkuzel02/RCAnnon/compare/0.3.1...0.3.2) (2026-11-29)


### Code Refactoring

* slim down prompts and remove scenario/file leakage ([2194846](https://github.com/jkuzel02/RCAnnon/commit/2194846b950b2e056fba1724bdc61ab20e6974da))
* slim down prompts and remove scenario/file leakage ([7be763f](https://github.com/jkuzel02/RCAnnon/commit/7be763f71a37d86133d79ede16c7893a3b8e607e)), closes [#108](https://github.com/jkuzel02/RCAnnon/issues/108)

## [0.3.1](https://github.com/jkuzel02/RCAnnon/compare/0.3.0...0.3.1) (2026-11-29)


### Bug Fixes

* sync rca.json context.resources with minimal manifest.yaml files ([05d6784](https://github.com/jkuzel02/RCAnnon/commit/05d678496e9abd429846bc003e5e512899453444)), closes [#105](https://github.com/jkuzel02/RCAnnon/issues/105)

## [0.3.0](https://github.com/jkuzel02/RCAnnon/compare/0.3.0...0.3.0) (2026-11-28)


### ⚠ BREAKING CHANGES

* strip repo to minimal testable MVP (0.3.0)
* remove LibreChat and MongoDB for API-first deployment
* Existing Compose deployments must migrate the renamed RCAnnon and LibreChat services and regenerate any Kind override that targets the old API service name.

### Features

* add metrics-server ([db2255e](https://github.com/jkuzel02/RCAnnon/commit/db2255e0b80284def0b48b0fa5bae63067c96438))
* add project idea ([bd018a0](https://github.com/jkuzel02/RCAnnon/commit/bd018a0f53d24d087b3dc875d845411fda138460))
* **api:** expose RCAnnon via scoped FastAPI and streaming OpenAI facade ([21c4ad5](https://github.com/jkuzel02/RCAnnon/commit/21c4ad56096bfdcfce04bc22099d146063f559e0))
* **api:** expose RCAnnon via scoped FastAPI and streaming OpenAI facade ([55b827a](https://github.com/jkuzel02/RCAnnon/commit/55b827a58ec97d2b8b966d259c98c930a3b756de)), closes [#12](https://github.com/jkuzel02/RCAnnon/issues/12)
* building local cluster ([b967283](https://github.com/jkuzel02/RCAnnon/commit/b967283fc0e29a6d70dcbe1effc17c8d80600121))
* changed the process to FluxCD bootstrap ([19fcf6c](https://github.com/jkuzel02/RCAnnon/commit/19fcf6c53783d4465c4443b029890f9e3514c928))
* **ci:** add 3-model matrix for prompt checks and pytest workflow ([26ebff0](https://github.com/jkuzel02/RCAnnon/commit/26ebff01d57f7a989217488eda9a539cf18001ea))
* **ci:** add 3-model matrix for prompt checks and pytest workflow ([08c9032](https://github.com/jkuzel02/RCAnnon/commit/08c9032016ea047a77d4eb7f5d7a02e96bf23153)), closes [#25](https://github.com/jkuzel02/RCAnnon/issues/25)
* **ci:** evaluate RCA prompts on e-INFRA ([ac22051](https://github.com/jkuzel02/RCAnnon/commit/ac220515901ac9f0f967d8b8184b247001805164)), closes [#20](https://github.com/jkuzel02/RCAnnon/issues/20)
* **compose:** package RCAnnon as an independent Docker Compose deployment ([ea2e0b1](https://github.com/jkuzel02/RCAnnon/commit/ea2e0b105410540d1d8cc3315440570a67805cb3))
* **compose:** package RCAnnon as an independent Docker Compose deployment ([f6b1d4b](https://github.com/jkuzel02/RCAnnon/commit/f6b1d4b8fa982bdd4c6cb6830b9a6b30c692e60c)), closes [#13](https://github.com/jkuzel02/RCAnnon/issues/13)
* **compose:** simplify quick start with zero-touch docker compose up and Kind guide ([79dc1f6](https://github.com/jkuzel02/RCAnnon/commit/79dc1f612854f4e65d7c85a1ca2c95dc15dc0a09))
* **compose:** simplify quick start with zero-touch docker compose up and Kind guide ([c5f5e39](https://github.com/jkuzel02/RCAnnon/commit/c5f5e39011f3fcfe3b544ddadc7a602ac32eb452)), closes [#65](https://github.com/jkuzel02/RCAnnon/issues/65)
* **evidence:** implement read-only Kubernetes evidence collector ([3df5117](https://github.com/jkuzel02/RCAnnon/commit/3df51173919b80097c1096884f88fc095ad6907b))
* **evidence:** implement read-only Kubernetes evidence collector ([317efde](https://github.com/jkuzel02/RCAnnon/commit/317efded9ef06fb6a2377a1bc95c0d8ff625519e)), closes [#6](https://github.com/jkuzel02/RCAnnon/issues/6)
* **examples:** add 15 reproducible Kubernetes RCA scenarios ([4840fd7](https://github.com/jkuzel02/RCAnnon/commit/4840fd7a6f61a8375537a14a5c9143e7b4662f76))
* **examples:** add case 16 for CNI networking failure ([eb3ed66](https://github.com/jkuzel02/RCAnnon/commit/eb3ed661d19e22c0ca513d44617d8056d129bba2)), closes [#28](https://github.com/jkuzel02/RCAnnon/issues/28)
* **k8s:** add monitoring (kube-prometheus-stack) ([ab459f3](https://github.com/jkuzel02/RCAnnon/commit/ab459f3d4a31476b5fb8e1c5a8c1f4550a4e3b79))
* **k8s:** auto-wire read-only Kind kubeconfig and Compose override in bootstrap.sh ([73c9741](https://github.com/jkuzel02/RCAnnon/commit/73c9741c700b21ea851ae00c165bb9597ea3bcab))
* **k8s:** auto-wire read-only Kind kubeconfig and Compose override in bootstrap.sh ([05f4009](https://github.com/jkuzel02/RCAnnon/commit/05f4009ce3aba2e5373ca78dce06ca23f5ab7391)), closes [#68](https://github.com/jkuzel02/RCAnnon/issues/68)
* **k8s:** expose Grafana through the HTTPS gateway ([f251d72](https://github.com/jkuzel02/RCAnnon/commit/f251d72da1bfca2aca929e7785d60b6adff26eca))
* **prompts:** add baseline and optimized single-agent RCA prompts ([967b8f6](https://github.com/jkuzel02/RCAnnon/commit/967b8f67bf2f38517928817dedae71fe77995916)), closes [#19](https://github.com/jkuzel02/RCAnnon/issues/19)
* **prompts:** add multi-agent system prompts for Kubernetes RCA ([15b396e](https://github.com/jkuzel02/RCAnnon/commit/15b396ee93b5ec96b46d5696c3330599f5c11eda)), closes [#16](https://github.com/jkuzel02/RCAnnon/issues/16)
* **provider:** add shared e-INFRA adapter, contracts, and workflow registry ([68a63bf](https://github.com/jkuzel02/RCAnnon/commit/68a63bf508d4a49ee4294b58e80e96c268ea1029))
* **provider:** add shared e-INFRA adapter, contracts, and workflow registry ([c73929e](https://github.com/jkuzel02/RCAnnon/commit/c73929e8c270cf555c1caa8aed3acf2dddbfecca)), closes [#7](https://github.com/jkuzel02/RCAnnon/issues/7)
* **provider:** use OpenAI API directly across provider, compose, evaluation, and docs ([4dd04e8](https://github.com/jkuzel02/RCAnnon/commit/4dd04e82515bb4deff37d77673385574150dec70))
* **provider:** use OpenAI API directly across provider, compose, evaluation, and docs ([9d293c8](https://github.com/jkuzel02/RCAnnon/commit/9d293c86a4b33af3ab3a9751c264907624ab5d96)), closes [#62](https://github.com/jkuzel02/RCAnnon/issues/62)
* remove LibreChat and MongoDB for API-first deployment ([2ead200](https://github.com/jkuzel02/RCAnnon/commit/2ead200aa68b7724605e838c706eee8252417787)), closes [#85](https://github.com/jkuzel02/RCAnnon/issues/85)
* restore all 16 RCA scenarios in minimal single-manifest form ([3702b84](https://github.com/jkuzel02/RCAnnon/commit/3702b84e03cbd2e24d63b4413c6ae0ebe9da7869))
* restore all 16 RCA scenarios in minimal single-manifest form ([60cc9a0](https://github.com/jkuzel02/RCAnnon/commit/60cc9a03131eee45e9c21c9c61e3f856054008ab)), closes [#100](https://github.com/jkuzel02/RCAnnon/issues/100)
* simplify first use and make LibreChat optional ([966cdf0](https://github.com/jkuzel02/RCAnnon/commit/966cdf037872779d00df133124e0d5b6851c44be))
* simplify first use and make LibreChat optional ([da651d5](https://github.com/jkuzel02/RCAnnon/commit/da651d5c36f0605848ace444cfa980b51aa5d057)), closes [#80](https://github.com/jkuzel02/RCAnnon/issues/80)
* **ui:** integrate LibreChat v0.8.9 and idempotent admin bootstrap ([415a573](https://github.com/jkuzel02/RCAnnon/commit/415a5737756f71b2c7e9f1f5581814d57567046b))
* **ui:** integrate LibreChat v0.8.9 and idempotent admin bootstrap ([082316a](https://github.com/jkuzel02/RCAnnon/commit/082316a4d513a9bb1b4b21437414432f2e4eead4)), closes [#14](https://github.com/jkuzel02/RCAnnon/issues/14)
* **workflows:** implement four-call parallel MAS LangGraph workflow ([4a43244](https://github.com/jkuzel02/RCAnnon/commit/4a4324409fa22f71c66113ae5ee6d8c8def3b72f))
* **workflows:** implement four-call parallel MAS LangGraph workflow ([d7bcab2](https://github.com/jkuzel02/RCAnnon/commit/d7bcab2c6b130d25163c59c3e12ed911a526dcfa)), closes [#10](https://github.com/jkuzel02/RCAnnon/issues/10)
* **workflows:** implement one-call baseline LangGraph workflow ([a0a407e](https://github.com/jkuzel02/RCAnnon/commit/a0a407e2d723c0d60748f9882ce1c9b6246521df))
* **workflows:** implement one-call baseline LangGraph workflow ([f2e536c](https://github.com/jkuzel02/RCAnnon/commit/f2e536c7d0313e299041ead5b54fcc215d042a21)), closes [#8](https://github.com/jkuzel02/RCAnnon/issues/8)
* **workflows:** implement optimized LangGraph workflow with strict RCA validation ([54776d0](https://github.com/jkuzel02/RCAnnon/commit/54776d0e8cdef81b8f02399a7d24b32382ca0e26))
* **workflows:** implement optimized LangGraph workflow with strict RCA validation ([b91a911](https://github.com/jkuzel02/RCAnnon/commit/b91a911214985d7853381a9e50f624a5fbe5180c)), closes [#9](https://github.com/jkuzel02/RCAnnon/issues/9)
* **workflows:** validate MAS evidence claims and partial-source failures ([2095108](https://github.com/jkuzel02/RCAnnon/commit/2095108f806eb40f6b1ed07e0c9539d69cb88b0d))
* **workflows:** validate MAS evidence claims and partial-source failures ([7d75d17](https://github.com/jkuzel02/RCAnnon/commit/7d75d172f013eed925af19863079a86ce806dc6b)), closes [#11](https://github.com/jkuzel02/RCAnnon/issues/11)


### Bug Fixes

* adapt project paths for standalone RCAnnon ([2fa0049](https://github.com/jkuzel02/RCAnnon/commit/2fa0049bdcfdaf9a5786f368bf55653d16e6a8ef))
* automate prompt checks under the test suite ([4b9894e](https://github.com/jkuzel02/RCAnnon/commit/4b9894e00b019de5ed6808efbd9cd76a58887e7c))
* automate prompt checks under the test suite ([610dfa0](https://github.com/jkuzel02/RCAnnon/commit/610dfa08e1a3b65d747a1a49b25cca6ae3c40780)), closes [#77](https://github.com/jkuzel02/RCAnnon/issues/77)
* **ci:** exclude virtualenv directories from English-only doc test ([8796fa0](https://github.com/jkuzel02/RCAnnon/commit/8796fa0b801b1c52982939ccfea821f784e25bea)), closes [#5](https://github.com/jkuzel02/RCAnnon/issues/5)
* **ci:** remove PR path filters from required checks and stale exclusion ([381fd25](https://github.com/jkuzel02/RCAnnon/commit/381fd2558639b1a4ec58ab04995c0a3778471545))
* **ci:** remove PR path filters from required checks and stale exclusion ([e9c26cd](https://github.com/jkuzel02/RCAnnon/commit/e9c26cd5e2862797af850122649a650213105c58)), closes [#27](https://github.com/jkuzel02/RCAnnon/issues/27)
* **evaluation:** validate metrics reports and record prompt checks ([816218f](https://github.com/jkuzel02/RCAnnon/commit/816218f931282df923c4b441e0db40ba3e4f2584)), closes [#17](https://github.com/jkuzel02/RCAnnon/issues/17)
* **k8s:** defer Flux instance readiness checks to kubectl ([297b37a](https://github.com/jkuzel02/RCAnnon/commit/297b37a7e5268141754f4117164e37b7c4f9a599))
* mark the Compose deployment change as breaking ([e83c78c](https://github.com/jkuzel02/RCAnnon/commit/e83c78c8287d06887f6e51bba9dd486f032abb5d)), closes [#80](https://github.com/jkuzel02/RCAnnon/issues/80)
* show raw JSON in metrics prompt examples ([a6b4713](https://github.com/jkuzel02/RCAnnon/commit/a6b47134ab8ab647fb9b86f3f0444de746dc14fb)), closes [#77](https://github.com/jkuzel02/RCAnnon/issues/77)


### Code Refactoring

* align rca/ with PEP 8 and add thorough comments ([7bc6e86](https://github.com/jkuzel02/RCAnnon/commit/7bc6e86b673ed9e809974d493a31b155da30071a))
* align rca/ with PEP 8 and add thorough comments ([cb70cb7](https://github.com/jkuzel02/RCAnnon/commit/cb70cb797490b5093d1340eb1df523dc8d819e80)), closes [#92](https://github.com/jkuzel02/RCAnnon/issues/92)
* organize repository and remove Kagent ([02bb484](https://github.com/jkuzel02/RCAnnon/commit/02bb484460ebb2092f3c0a3723cfd1fade92de32))
* organize repository into functional directories ([b529118](https://github.com/jkuzel02/RCAnnon/commit/b52911875a9898761c29561a655fd07ced32a065)), closes [#3](https://github.com/jkuzel02/RCAnnon/issues/3)
* strip repo to minimal testable MVP (0.3.0) ([43cdf85](https://github.com/jkuzel02/RCAnnon/commit/43cdf85b2b3303017b955b7e55d88646952fc825)), closes [#97](https://github.com/jkuzel02/RCAnnon/issues/97)


### Miscellaneous Chores

* set next release version to 0.2.1 ([a49fce2](https://github.com/jkuzel02/RCAnnon/commit/a49fce22ea75830026f5b99356f0bf2bfaf00db1)), closes [#88](https://github.com/jkuzel02/RCAnnon/issues/88)
* set next release version to 0.3.0 ([ad5fb58](https://github.com/jkuzel02/RCAnnon/commit/ad5fb58ceb4f2049133beeb822e7d3af569aef44)), closes [#100](https://github.com/jkuzel02/RCAnnon/issues/100)

## [0.2.2](https://github.com/jkuzel02/RCAnnon/compare/0.2.1...0.2.2) (2026-11-28)


### Code Refactoring

* align rca/ with PEP 8 and add thorough comments ([7bc6e86](https://github.com/jkuzel02/RCAnnon/commit/7bc6e86b673ed9e809974d493a31b155da30071a))
* align rca/ with PEP 8 and add thorough comments ([cb70cb7](https://github.com/jkuzel02/RCAnnon/commit/cb70cb797490b5093d1340eb1df523dc8d819e80)), closes [#92](https://github.com/jkuzel02/RCAnnon/issues/92)

## [0.2.1](https://github.com/jkuzel02/RCAnnon/compare/0.2.0...0.2.1) (2026-11-27)


### ⚠ BREAKING CHANGES

* remove LibreChat and MongoDB for API-first deployment

### Features

* remove LibreChat and MongoDB for API-first deployment ([2ead200](https://github.com/jkuzel02/RCAnnon/commit/2ead200aa68b7724605e838c706eee8252417787)), closes [#85](https://github.com/jkuzel02/RCAnnon/issues/85)


### Miscellaneous Chores

* set next release version to 0.2.1 ([a49fce2](https://github.com/jkuzel02/RCAnnon/commit/a49fce22ea75830026f5b99356f0bf2bfaf00db1)), closes [#88](https://github.com/jkuzel02/RCAnnon/issues/88)

## [0.2.0](https://github.com/jkuzel02/RCAnnon/compare/0.1.8...0.2.0) (2026-11-27)


### ⚠ BREAKING CHANGES

* Existing Compose deployments must migrate the renamed RCAnnon and LibreChat services and regenerate any Kind override that targets the old API service name.

### Bug Fixes

* mark the Compose deployment change as breaking ([e83c78c](https://github.com/jkuzel02/RCAnnon/commit/e83c78c8287d06887f6e51bba9dd486f032abb5d)), closes [#80](https://github.com/jkuzel02/RCAnnon/issues/80)

## [0.1.8](https://github.com/jkuzel02/RCAnnon/compare/0.1.7...0.1.8) (2026-11-27)


### Features

* simplify first use and make LibreChat optional ([966cdf0](https://github.com/jkuzel02/RCAnnon/commit/966cdf037872779d00df133124e0d5b6851c44be))

## [0.1.7](https://github.com/jkuzel02/RCAnnon/compare/0.1.6...0.1.7) (2026-11-27)


### Bug Fixes

* automate prompt checks under the test suite ([4b9894e](https://github.com/jkuzel02/RCAnnon/commit/4b9894e00b019de5ed6808efbd9cd76a58887e7c))
* automate prompt checks under the test suite ([610dfa0](https://github.com/jkuzel02/RCAnnon/commit/610dfa08e1a3b65d747a1a49b25cca6ae3c40780)), closes [#77](https://github.com/jkuzel02/RCAnnon/issues/77)
* show raw JSON in metrics prompt examples ([a6b4713](https://github.com/jkuzel02/RCAnnon/commit/a6b47134ab8ab647fb9b86f3f0444de746dc14fb)), closes [#77](https://github.com/jkuzel02/RCAnnon/issues/77)

## [0.1.6](https://github.com/jkuzel02/RCAnnon/compare/0.1.5...0.1.6) (2026-11-26)


### Features

* **k8s:** auto-wire read-only Kind kubeconfig and Compose override in bootstrap.sh ([73c9741](https://github.com/jkuzel02/RCAnnon/commit/73c9741c700b21ea851ae00c165bb9597ea3bcab))
* **k8s:** auto-wire read-only Kind kubeconfig and Compose override in bootstrap.sh ([05f4009](https://github.com/jkuzel02/RCAnnon/commit/05f4009ce3aba2e5373ca78dce06ca23f5ab7391)), closes [#68](https://github.com/jkuzel02/RCAnnon/issues/68)

## [0.1.5](https://github.com/jkuzel02/RCAnnon/compare/0.1.4...0.1.5) (2026-11-26)


### Features

* **compose:** simplify quick start with zero-touch docker compose up and Kind guide ([79dc1f6](https://github.com/jkuzel02/RCAnnon/commit/79dc1f612854f4e65d7c85a1ca2c95dc15dc0a09))
* **compose:** simplify quick start with zero-touch docker compose up and Kind guide ([c5f5e39](https://github.com/jkuzel02/RCAnnon/commit/c5f5e39011f3fcfe3b544ddadc7a602ac32eb452)), closes [#65](https://github.com/jkuzel02/RCAnnon/issues/65)

## [0.1.4](https://github.com/jkuzel02/RCAnnon/compare/0.1.3...0.1.4) (2026-11-26)


### Features

* **provider:** use OpenAI API directly across provider, compose, evaluation, and docs ([4dd04e8](https://github.com/jkuzel02/RCAnnon/commit/4dd04e82515bb4deff37d77673385574150dec70))
* **provider:** use OpenAI API directly across provider, compose, evaluation, and docs ([9d293c8](https://github.com/jkuzel02/RCAnnon/commit/9d293c86a4b33af3ab3a9751c264907624ab5d96)), closes [#62](https://github.com/jkuzel02/RCAnnon/issues/62)

## [0.1.3](https://github.com/jkuzel02/RCAnnon/compare/0.1.2...0.1.3) (2026-11-26)


### Features

* **ui:** integrate LibreChat v0.8.9 and idempotent admin bootstrap ([415a573](https://github.com/jkuzel02/RCAnnon/commit/415a5737756f71b2c7e9f1f5581814d57567046b))

## [0.1.2](https://github.com/jkuzel02/RCAnnon/compare/0.1.1...0.1.2) (2026-11-26)


### Features

* **workflows:** validate MAS evidence claims and partial-source failures ([2095108](https://github.com/jkuzel02/RCAnnon/commit/2095108f806eb40f6b1ed07e0c9539d69cb88b0d))
* **workflows:** validate MAS evidence claims and partial-source failures ([7d75d17](https://github.com/jkuzel02/RCAnnon/commit/7d75d172f013eed925af19863079a86ce806dc6b)), closes [#11](https://github.com/jkuzel02/RCAnnon/issues/11)

## [0.1.1](https://github.com/jkuzel02/RCAnnon/compare/0.1.0...0.1.1) (2026-11-23)


### Documentation

* add Getting Started guide with architecture visualization ([e6a4a23](https://github.com/jkuzel02/RCAnnon/commit/e6a4a23554735be235fa50280449151511afd59f))
* add Getting Started guide with architecture visualization ([5d04e61](https://github.com/jkuzel02/RCAnnon/commit/5d04e61fca0d07a04d9b5d49bf86748b650a1db5)), closes [#41](https://github.com/jkuzel02/RCAnnon/issues/41)
* add overview, architecture diagram, and doc links to README ([368f049](https://github.com/jkuzel02/RCAnnon/commit/368f04902bb651b492a05d27854a11992b9301af)), closes [#41](https://github.com/jkuzel02/RCAnnon/issues/41)

## [0.1.0] - Initial Baseline

- Initial `0.1.0` development baseline implementing canonical `v1` contracts, e-INFRA CZ provider adapter, `base`/`optimal`/`mas` LangGraph workflows, read-only Kubernetes evidence collector, scoped FastAPI/OpenAI facade, and Docker Compose packaging.
