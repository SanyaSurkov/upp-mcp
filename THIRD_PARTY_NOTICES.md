# Third-party components and acknowledgements

UPP MCP builds on public work by other authors. In particular, thank you to the **ROCTUP / 1C Testpilot** contributors for the TestClient MCP integration, to the **Vercel Labs / agent-desktop** contributors for the computer-use CLI used by the ordinary UI startup and UIA layer, and to **mussolene / onec-ordinary-forms** for the ordinary-form metadata and event-mapping references. Thanks also to the authors and contributors of the optional Source Intelligence tools listed below.

This repository does not vendor these projects' executables or source distributions. No endorsement by upstream authors is implied.

| Component | Role | Baseline | License | Upstream |
|---|---|---|---|---|
| 1C Testpilot | Managed helper and TestClient integration; installed as a Python dependency | 1.7.1 | [AGPL-3.0-only](https://github.com/ROCTUP/1c-testpilot/blob/v1.7.1/LICENSE) | https://github.com/ROCTUP/1c-testpilot |
| agent-desktop | Ordinary UI startup and UIA actions; configured as an external executable | 1.1.0 | [Apache-2.0](https://github.com/vercel-labs/agent-desktop/blob/main/LICENSE) | https://github.com/vercel-labs/agent-desktop |
| onec-ordinary-forms | Ordinary-form metadata and event-mapping references | commit `47611847a2c4e0487466f93e054960ee517ec1b3` | [MIT](https://github.com/mussolene/onec-ordinary-forms/blob/47611847a2c4e0487466f93e054960ee517ec1b3/LICENSE) | https://github.com/mussolene/onec-ordinary-forms |
| Gyrfalcon | Optional offline source index | 0.1.23 | See upstream | https://github.com/aleksandrgradoboev-svg/gyrfalcon |
| bsl-context | Optional BSL symbol context | 0.24.1 | See upstream | https://github.com/Regsorm/bsl-context |
| MCP Python SDK | MCP protocol implementation | compatible 1.x | See upstream | https://github.com/modelcontextprotocol/python-sdk |
| v8unpack | Optional ordinary-form extraction | 1.2.15 | See upstream | https://pypi.org/project/v8unpack/ |

Python dependencies are downloaded and installed by the package manager. External executables are configured separately by the user.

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
