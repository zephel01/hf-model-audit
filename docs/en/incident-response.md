# If you get CRITICAL

[日本語](../ja/incident-response.md) · [README](../../README.md)

This page summarizes what to do when hf-model-audit reports `CRITICAL`. It follows the guidance in the [background article](https://note.com/zephel01/n/n7019ed2d0e1d) (Japanese). It is not a substitute for your organization's incident-response process.

## 1. Decide which situation you are in

| Situation | Where it was found | Go to |
|---|---|---|
| You have **not** downloaded the model | `repo` | [A. Not downloaded](#a-not-downloaded) |
| The file is on disk but was **never loaded** | `gguf`, `scan-dir`, `host` | [B. Downloaded, not run](#b-downloaded-not-run) |
| The model was **loaded or used with an agent**, or `host` found traces (`host.win_path`, `host.win_process`, `host.win_tasks`, `host.dns`) | any | [C. Possibly executed](#c-possibly-executed) |

## A. Not downloaded

1. Do not download it.
2. Look for the same model from the official publisher or an established quantizer.
3. If the repository is not yet disabled, consider reporting it to Hugging Face, and open a **New IOC** issue here.

## B. Downloaded, not run

The GGUF payload in the incident did not run by itself; it was launched by a command that the **chat template** asked the model to emit, and that an agent then executed.

1. Do not load the file in llama.cpp, Ollama, LM Studio, or any agent.
2. Record the evidence before removing anything:
   ```bash
   hf-model-audit gguf suspicious.gguf --json > evidence.json
   shasum -a 256 suspicious.gguf   # Windows: certutil -hashfile suspicious.gguf SHA256
   ```
3. Remove the model from every store (`ollama rm`, Hugging Face cache, LM Studio folder).
4. Run `hf-model-audit host --deep` to make sure no other copy remains.

## C. Possibly executed

The reported malware ("ollie") steals saved browser passwords and crypto-wallet extension data, logs keystrokes, reads the clipboard, captures the screen and webcam, mines Monero, talks over Tor, persists with a task that runs every 10 minutes, and marks itself as a critical process.

1. **Disconnect the machine from the network.**
2. **Change passwords and end sessions from a different, clean device.** Start with email, password manager, cloud consoles, Git hosting and banking.
3. **Crypto wallets:** treat any seed phrase typed on this machine as exposed. Move funds to a **new** wallet created on a clean device.
4. **Keep the evidence. Do not force-kill the process** — it is marked critical, and killing it can crash Windows. Record what you see:
   - `%APPDATA%\ollie`, `%TEMP%\d.exe`, `C:\Windows\Temp\payload.ps1`
   - Scheduled tasks repeating every 10 minutes
   - `hf-model-audit host --deep --json > host-evidence.json`
5. **Reinstall the OS** from clean media.
6. **Report:**
   - Work device → your IT / security team.
   - Personal device (Japan) → IPA 情報セキュリティ安心相談窓口, or a professional incident-response provider.
7. **If you used the timdedid-type template with an agent:** the payload of the hidden directive is unknown. Rotate **every credential the agent could read**: API keys, cloud access keys, SSH keys, tokens in `.env` files, and Git credentials.

## Prevent the next one

- Set your agent to **ask before every command**. Template instructions are invisible in chat, but the command still appears in the confirmation prompt.
- Treat LLM output like a message from a stranger. Do not run commands you do not understand.
- Red flags in a proposed command: downloads from the internet, writing and launching files, bypassing execution policy, hidden windows.
- Pin a reviewed template: `--chat-template-file` in llama.cpp, `TEMPLATE` in an Ollama Modelfile.
- Run `hf-model-audit repo` before every pull of a model from an unfamiliar publisher.
