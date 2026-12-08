# Dobby Local AI Agent

A Windows desktop assistant built with Python, Qt, Ollama, MCP, and SQLite. Dobby runs chat inference through a local Ollama service, reports CPU and memory usage through a read-only tool, and accepts planning requests from a trusted MCP client.

## Architecture

```mermaid
flowchart LR
    UI["Qt desktop or terminal chat"] --> Router["Greeting and command router"]
    Router --> Inference["Ollama client and Windows generation lock"]
    UI --> Desktop["Desktop MCP server"]
    Desktop --> Policy["Local permissions file"]
    Desktop --> Stats["CPU and RAM readings"]
    MCP["Trusted MCP client"] --> Supervisor["Planning MCP server"]
    Supervisor --> Inbox["SQLite task inbox"]
    Supervisor --> Guidance["SQLite guidance queue"]
    Inbox --> Worker["Text-only planning worker"]
    Worker --> Inference
    Worker --> Guidance
    Inference --> Ollama["Local Ollama"]
```

Ordinary chat uses Qwen 2.5 7B. Use `/think QUESTION` to select Qwen 3.5 9B explicitly. Greetings can bypass inference. The planning worker first classifies whether a task needs owner input and uses the higher model to draft text for review when enough context is available. The Windows byte-range lock serializes inference across Dobby processes and Dobby unloads the other configured model when switching.

The task inbox uses caller-generated UUIDs for idempotency and expiring leases for serial claims. The desktop MCP server exposes `get_system_status`. The planning MCP server exposes task submission and status, a ping, and guidance exchange over stdio.

## Setup

Use Windows, Python 3.15, and a running Ollama installation. The verification environment used Python 3.15.2 and SQLite 3.53.4. Run these commands from the repository root in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item permissions.example.json permissions.json
ollama pull qwen2.5:7b
ollama pull qwen3.5:9b-q4_K_M
.\.venv\Scripts\python.exe app\desktop_chat.py
```

For terminal chat run `.\.venv\Scripts\python.exe app\brain.py`. Try `hello`, `/status`, `/resources`, or `/think Explain why SQLite leases expire`. The desktop uses a built-in geometric avatar when the optional sprite sheet is absent.

To connect a trusted MCP client, use the virtual environment interpreter as its stdio command and pass the full path to `mcp_servers/second_master_server.py` as the argument. Submit a short prompt with a fresh UUID as `request_id` and poll `get_task_status` with the returned task ID.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe mcp_clients\desktop_client.py
.\.venv\Scripts\python.exe mcp_clients\second_master_client.py
```

Five automated tests passed for routing, guidance, queue claims and idempotency, and the sample permission policy. Both MCP clients passed their smoke checks against local subprocesses. An offscreen Qt check constructed the desktop with its fallback avatar. These checks cover selected paths and leave live planning quality and interactive UI behavior unmeasured.

## Measured Ollama latency

Measured December 8, 2026 on a Windows laptop with an AMD processor, 13.86 GiB visible RAM, and an NVIDIA GeForce RTX 3060 Laptop GPU. This was a direct loopback Ollama chat test. It measures model service latency without the Qt, MCP, and routing overhead. GPU offload was unmeasured.

| Model | First request | Warm median, 3 calls | Warm decode median | Generated tokens per call |
|---|---:|---:|---:|---:|
| `qwen2.5:7b` | 5.706 s | 1.784 s | 35.04 tokens/s | 61 |
| `qwen3.5:9b-q4_K_M` | 22.810 s | 11.599 s | 8.41 tokens/s | 96 |

Method. Send four sequential, non-streaming requests per model to Ollama's `/api/chat` with the same user prompt, “Explain why passwords should be unique in three short bullet points.” Use `think=false`, `keep_alive=2m`, and options `num_ctx=2048`, `num_predict=96`, `temperature=0`, and `seed=42`. Measure wall time and divide Ollama's `eval_count` by `eval_duration` in seconds for decode throughput. First-request model loads took 3.609 s and 11.688 s respectively. This single repeated prompt can benefit from caching, uses different output lengths across models, and provides no quality or workload-wide comparison.

## Limitations

- Windows-specific locking ties this implementation to Windows.
- The planning worker produces text for review. A task waiting for guidance requires follow-up and has no automatic resume path.
- The sample policy governs a single read-only desktop tool. Use stdio with trusted local clients because the servers have no multi-user authentication or isolation.
- SQLite stores task prompts, results, and guidance locally in plaintext. Configure retention and access at the operating-system level for your environment.
- Using an external MCP client can expose the prompts and outputs to that client's provider. Ollama inference in Dobby targets loopback.
- Switching models incurs load costs. The two models' output quality and resource requirements vary by hardware, configuration, and prompt.
- The portfolio copy ships without character artwork and uses an original geometric fallback. Model weights are downloaded separately under their respective publisher terms.
