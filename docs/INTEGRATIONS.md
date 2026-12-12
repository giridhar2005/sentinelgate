# SentinelGate Client & IDE Integrations

SentinelGate exposes OpenAI-compatible and Anthropic-compatible endpoints. Any client, editor, or agent framework supporting custom base URLs can route through SentinelGate.

---

## 1. Editor & Coding Agent Integrations

### Cursor / Cline / Continue.dev

In your editor or extension settings, configure custom OpenAI provider settings:

- **Base URL:** `http://localhost:8000/v1`
- **API Key:** `demo` for explicit local demo mode, or an issued virtual key. Set `SENTINELGATE_CLIENT_KEY` before using the examples below.
- **Model:** `auto` (or explicit target models such as `gpt-4o-mini`, `claude-3-5-sonnet`)

Requests are subject to the configured cache, request controls, and provider
policy. `auto` uses deterministic routing rules; it does not enable learned
routing. Configure and verify the selected upstream before sending application
traffic.

### Claude Code CLI

SentinelGate supports the Anthropic Messages API at `/v1/messages`. You can direct Claude Code to SentinelGate by exporting environment variables:

```bash
export ANTHROPIC_BASE_URL="http://localhost:8000/v1"
export ANTHROPIC_API_KEY="$SENTINELGATE_CLIENT_KEY"
claude
```

SentinelGate accepts Messages requests at `/v1/messages`; check configured
provider compatibility and the OpenAPI schema for the currently supported
request fields and response behavior.

---

## 2. Local Model Runtimes (Ollama & LM Studio)

Local runtimes are not automatically detected. Configure a local endpoint and
the models it serves explicitly, then verify its network boundary and model
names before routing requests.

- **Ollama:** `http://127.0.0.1:11434`
- **LM Studio:** `http://127.0.0.1:1234`

When local servers are detected and configured in `config.yaml`, SentinelGate routes prompts locally with zero cloud egress cost:

```yaml
providers:
  ollama:
    base_url: "http://127.0.0.1:11434/v1"
    api_keys: ["ollama-local"]
    models:
      llama3.2:
        input_cost_per_m: 0.0
        output_cost_per_m: 0.0
        fallbacks: []
      qwen2.5-coder:
        input_cost_per_m: 0.0
        output_cost_per_m: 0.0
        fallbacks: []
```

No cloud egress is implied by this configuration example; confirm the base URL
resolves to the intended local service. Other configured providers can send
requests to external services and may incur charges.

---

## 3. SDK Code Examples

### Python (OpenAI SDK)

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url="http://localhost:8000/v1",
    api_key=os.environ["SENTINELGATE_CLIENT_KEY"],
)

response = client.chat.completions.create(
    model="auto",
    messages=[
        {"role": "system", "content": "You are a backend assistant."},
        {"role": "user", "content": "How do database connection pools work?"},
    ],
    temperature=0.2,
)

print(response.choices[0].message.content)
```

For server-sent streaming responses, use the SDK's streaming interface and
consume the iterator until completion:

```python
stream = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Explain SQLite WAL briefly."}],
    stream=True,
)
for chunk in stream:
    text = chunk.choices[0].delta.content
    if text:
        print(text, end="", flush=True)
print()
```

### Python (Anthropic SDK)

```python
import os
import anthropic

client = anthropic.Anthropic(
    base_url="http://localhost:8000",
    api_key=os.environ["SENTINELGATE_CLIENT_KEY"],
)

message = client.messages.create(
    model="claude-3-5-sonnet-20241022",
    max_tokens=1024,
    messages=[
        {"role": "user", "content": "Explain write-ahead logging."},
    ],
)

print(message.content[0].text)
```

### Node.js / TypeScript (OpenAI SDK)

```typescript
import OpenAI from "openai";

const openai = new OpenAI({
  baseURL: "http://localhost:8000/v1",
  apiKey: process.env.SENTINELGATE_CLIENT_KEY,
});

async function main() {
  const completion = await openai.chat.completions.create({
    model: "auto",
    messages: [{ role: "user", content: "Summarize HTTP/2 multiplexing" }],
  });
  console.log(completion.choices[0].message.content);
}

main();
```

---

## 4. cURL Requests

### OpenAI Chat Completion (`/v1/chat/completions`)

```bash
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $SENTINELGATE_CLIENT_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "messages": [
      {"role": "user", "content": "Ping"}
    ]
  }'
```

### Anthropic Messages (`/v1/messages`)

```bash
curl -X POST http://localhost:8000/v1/messages \
  -H "x-api-key: $SENTINELGATE_CLIENT_KEY" \
  -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "claude-3-5-sonnet-20241022",
    "max_tokens": 512,
    "messages": [
      {"role": "user", "content": "Hello"}
    ]
  }'
```
