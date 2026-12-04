# Claude Desktop

Add the local stdio server to Claude Desktop's MCP configuration:

```json
{
  "mcpServers": {
    "upp-mcp": {
      "command": "C:/Users/YOUR_NAME/.local/bin/upp-mcp.exe",
      "args": ["--config", "C:/Users/YOUR_NAME/AppData/Roaming/upp-mcp/config.yaml"],
      "env": {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

Use the actual executable path reported by `pipx`/`uv`. Set `UPP_MCP_PASSWORD` in the Windows user environment, then fully restart Claude Desktop. The configuration example intentionally contains no password or real infobase address.
