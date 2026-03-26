---
name: api_tool
description: Creating API-based tools with authentication and error handling
---
# API Tool Pattern

## Structure
Each API tool is a Python function registered in ToolRegistry with:
- Name and description (for LLM understanding)
- Input schema (JSON Schema for validation)
- Handler function (actual API call)

## Implementation Template
```python
import httpx

def create_api_tool(base_url: str, auth_header: str = ""):
    client = httpx.Client(base_url=base_url, timeout=30.0, headers={"Authorization": auth_header} if auth_header else {})

    def call_endpoint(endpoint: str, method: str = "GET", params: dict = None, body: dict = None) -> str:
        try:
            response = client.request(method, endpoint, params=params, json=body)
            response.raise_for_status()
            return json.dumps(response.json(), indent=2)
        except httpx.HTTPStatusError as e:
            return f"API Error {e.response.status_code}: {e.response.text}"
        except httpx.RequestError as e:
            return f"Request Error: {e}"

    return call_endpoint
```

## Tool Schema
```python
{
    "name": "api_call",
    "description": "Make an API call to {service}",
    "input_schema": {
        "type": "object",
        "properties": {
            "endpoint": {"type": "string", "description": "API endpoint path"},
            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE"]},
            "params": {"type": "object", "description": "Query parameters"},
            "body": {"type": "object", "description": "Request body"}
        },
        "required": ["endpoint"]
    }
}
```
