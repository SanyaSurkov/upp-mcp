# Third-party components and acknowledgements

UPP MCP builds on public work by other authors. Thank you to every project and contributor listed below. Their names remain attached to their work; no endorsement by upstream authors is implied.

This repository does not vendor these projects' executables or source distributions. Python dependencies are downloaded and installed by the package manager; external executables are configured separately by the user.

## Core MCP and ordinary-form foundations

| Component / authors | How UPP MCP builds on it | Baseline | License | Upstream |
|---|---|---|---|---|
| **1C Testpilot — ROCTUP and contributors** | Managed helper and TestClient integration; installed as a Python dependency | 1.7.1 | AGPL-3.0-only | https://github.com/ROCTUP/1c-testpilot |
| **agent-desktop — Vercel Labs and contributors** | Ordinary UI startup and UIA actions; configured as an external executable | 1.1.0 | Apache-2.0 | https://github.com/vercel-labs/agent-desktop |
| **v8unpack — Saby Integration, Mikhail Razgovorov and contributors** | Ordinary `Form.bin` and external-container extraction without the 1C platform | 1.2.15 | MIT | https://github.com/saby-integration/v8unpack |
| **onec-ordinary-forms — mussolene / Maxon and contributors** | Ordinary-form metadata, control/event GUID tables and mapping references | commit `47611847a2c4e0487466f93e054960ee517ec1b3` | MIT | https://github.com/mussolene/onec-ordinary-forms |
| **MCP Python SDK — Anthropic, PBC and contributors** | MCP protocol and stdio server/client implementation | compatible 1.x | MIT | https://github.com/modelcontextprotocol/python-sdk |

The v8unpack project itself acknowledges **[Infactum/onec_dtools](https://github.com/Infactum/onec_dtools)** as the basis of its Python implementation. We include that upstream lineage in our thanks as well.

## Source Intelligence foundations

| Component / authors | How UPP MCP builds on it | Baseline | License | Upstream |
|---|---|---|---|---|
| **Gyrfalcon — aleksandrgradoboev-svg and contributors** | Offline source graph, symbol search, callers and impact analysis | 0.1.23 | MIT | https://github.com/aleksandrgradoboev-svg/gyrfalcon |
| **bsl-context — Regsorm / regsorm-lab and contributors** | Optional BSL symbol context and platform-aware diagnostics | 0.24.1 | MIT | https://github.com/Regsorm/bsl-context |
| **mcp-bsl-platform-context — alkoleft / Koryakin Aleksey and contributors** | Portions of bsl-context explicitly credited by its upstream license | referenced by bsl-context | MIT via bsl-context notice | https://github.com/alkoleft/mcp-bsl-platform-context |

## Python runtime libraries

| Component / authors | Role | Requirement | License | Upstream |
|---|---|---|---|---|
| **PyYAML — Kirill Simonov and contributors** | Private YAML configuration parsing | `>=6,<7` | MIT | https://pyyaml.org/ |
| **psutil — Giampaolo Rodola and contributors** | Owned-process identity, liveness and executable checks | `>=6,<8` | BSD-3-Clause | https://github.com/giampaolo/psutil |
| **pywin32 — Mark Hammond and contributors** | Windows process and UI integration | `>=306` | PSF | https://github.com/mhammond/pywin32 |
| **tqdm — tqdm developers and contributors** | Progress reporting in the optional source extraction stack | `==4.70.1` | See upstream MIT/MPL-2.0 notices | https://github.com/tqdm/tqdm |
| **colorama — Jonathan Hartley and contributors** | Portable terminal color support in the optional source stack | `==0.4.6` | BSD-3-Clause | https://github.com/tartley/colorama |

## Build and test infrastructure

Thank you to **PyPA** for [build](https://github.com/pypa/build), [setuptools](https://github.com/pypa/setuptools) and [wheel](https://github.com/pypa/wheel), and to the **pytest development team and contributors** for [pytest](https://github.com/pytest-dev/pytest). These projects provide the package build and regression-test workflow; their upstream licenses remain applicable.

## License boundary

The MIT license in this repository applies only to the original UPP MCP code. Third-party projects retain their own licenses; this notice does not relicense them. Review the applicable upstream terms before use or redistribution, including the AGPL-3.0 conditions that apply to Testpilot.

## onec-ordinary-forms license notice

MIT License

Copyright (c) 2026 Maxon

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## bsl-context license notice

MIT License

Copyright (c) 2026 regsorm-lab

Portions of this software are ported from "mcp-bsl-platform-context"
(https://github.com/alkoleft/mcp-bsl-platform-context):
Copyright (c) 2025 Koryakin Aleksey

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
