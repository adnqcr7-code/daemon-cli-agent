# Ollama setup

Moved from the README so the front page stays short.

### Use a local Ollama model

Install and start Ollama, then run:

```powershell
.\.venv\Scripts\daemon.exe auth add --provider ollama
.\.venv\Scripts\daemon.exe models list
.\.venv\Scripts\daemon.exe
```

Choose the exact model id printed by `models list`, for example
`gemma4:e4b`. Ollama model ids are exact: `gemma4:e4b` is not the same as
`gemma4:cloud`. To select one:

```powershell
.\.venv\Scripts\daemon.exe models set default gemma4:e4b
.\.venv\Scripts\daemon.exe models set coding gemma4:e4b
.\.venv\Scripts\daemon.exe run "Inspect this project and fix the failing tests."
```

For a model that is not installed yet:

```powershell
ollama pull gemma4:e4b
```

### Use Ollama Cloud

There are two Ollama cloud paths. If the Ollama desktop app exposes a
`*-cloud` model in `ollama list`, use the local `ollama` profile:

```powershell
ollama signin
.\.venv\Scripts\daemon.exe auth add --provider ollama
.\.venv\Scripts\daemon.exe models list
```

For direct access to `https://ollama.com/v1`, create an Ollama API key at
<https://ollama.com/settings/keys>, set it in the current PowerShell session,
and use the `ollama-cloud` profile:

```powershell
$env:OLLAMA_API_KEY = "paste-your-key-here"
.\.venv\Scripts\daemon.exe auth add --provider ollama-cloud --env OLLAMA_API_KEY
.\.venv\Scripts\daemon.exe auth models ollama-cloud
```

`ollama signin` signs the Ollama CLI into the Ollama app; it does not create
the `OLLAMA_API_KEY` environment variable needed by the direct cloud profile.
Do not guess a cloud model name. Copy the exact id from `daemon models list`
or `daemon auth models ollama-cloud` and set it with
`daemon models set default <id>`.


### Change a direct cloud API key

To replace a direct Ollama Cloud API key, create a new key at
<https://ollama.com/settings/keys>, then run these commands in PowerShell:

```powershell
$env:OLLAMA_API_KEY = "paste-the-new-key-here"
.\.venv\Scripts\python.exe -m daemon.cli auth remove ollama-cloud
.\.venv\Scripts\python.exe -m daemon.cli auth add `
  --provider ollama-cloud `
  --env OLLAMA_API_KEY
.\.venv\Scripts\python.exe -m daemon.cli auth test
```

For future PowerShell windows, save the new key as a Windows user environment
variable, then open a new terminal:

```powershell
[Environment]::SetEnvironmentVariable(
  "OLLAMA_API_KEY", "paste-the-new-key-here", "User")
```

Never commit API keys, put them in source files, or paste them into project
configuration.

### Change the Ollama CLI account

This is separate from Daemon's API-key profile. Run these commands yourself;
Daemon will not sign in or handle your credentials:

```powershell
ollama signout
ollama signin
ollama run gemma4:cloud
```

For direct cloud API use, create or revoke keys at
<https://ollama.com/settings/keys>. For the current setup, use the
`OLLAMA_API_KEY` steps above.

### Useful checks

```powershell
.\.venv\Scripts\daemon.exe doctor
.\.venv\Scripts\daemon.exe auth list
.\.venv\Scripts\daemon.exe models list
.\.venv\Scripts\daemon.exe config get default_model
.\.venv\Scripts\daemon.exe config get models.coding
```

If `daemon` is not recognized, use the explicit `.venv\Scripts\daemon.exe`
path shown above. The package entry point is created inside the virtual
environment; Python module execution is also available as
`.\.venv\Scripts\python.exe -m daemon.cli`.

