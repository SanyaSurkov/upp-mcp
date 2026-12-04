# Kimi Code / generic stdio MCP

Use the installed `upp-mcp` command. Keep the real YAML and password outside the repository.

```json
{
  "mcpServers": {
    "upp-mcp": {
      "type": "stdio",
      "command": "upp-mcp",
      "args": ["--config", "C:/Users/YOUR_NAME/AppData/Roaming/upp-mcp/config.yaml"],
      "env": {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

Set `UPP_MCP_PASSWORD` in the OS user environment and restart the client. Do not place the password value in this JSON.

Optional Testpilot helper capabilities are enabled separately:

```json
{
  "TC1C_CODE_EXECUTION": "true",
  "TC1C_QUERY_EXECUTION": "true",
  "TC1C_METADATA": "true"
}
```

Only add these environment flags after reviewing the write/access implications. `TC1C_CODE_ALLOWED_WORDS` can further restrict permitted BSL words.
