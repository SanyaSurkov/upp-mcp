# Claude Code

With `upp-mcp` on `PATH`:

```bash
claude mcp add --transport stdio --scope user upp-mcp \
  --env UPP_MCP_CONFIG="C:/Users/YOUR_NAME/AppData/Roaming/upp-mcp/config.yaml" \
  -- upp-mcp
```

Set the configured password variable in the OS user environment before launching Claude Code. Use `/mcp` to inspect the connection.

For helper code/query/metadata tools, add the corresponding `TC1C_*` flags deliberately; they are not required for ordinary UI startup.
