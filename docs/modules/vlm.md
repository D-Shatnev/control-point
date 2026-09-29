# VLM-клиент

Модуль [`vlm`](../../src/control_point/vlm) — единая граница для вызовов OpenAI-compatible visual language model. Он используется для анализа контекста площадки в [`PPRGenerator`](../../src/control_point/ppr/generator/generator.py) и для создания провайдера агента-экстрактора ППР в [`get_agent()`](../../src/control_point/ppr/extractor/agent.py).

## Конфигурация

Параметры берутся из окружения и валидируются [`VLMSettings`](../../src/control_point/vlm/config.py):

| Переменная | Назначение |
| --- | --- |
| `VLLM_API_KEY` | Ключ доступа к провайдеру. Обязателен. |
| `VLLM_BASE_URL` | URL OpenAI-compatible chat endpoint. Обязателен. |
| `VLLM_MODEL_CLIENT_NAME` | Имя модели. Обязательно; в [`.env.example`](../../.env.example) задано значение по умолчанию. |

[`get_client()`](../../src/control_point/vlm/__init__.py) и [`get_agent()`](../../src/control_point/ppr/extractor/agent.py) используют один и тот же validated configuration. Секрет не хранится в исходном коде.

## Вызов модели

[`VLMClient.ask()`](../../src/control_point/vlm/client.py) выполняет один HTTP `POST` с теми же полями OpenAI-compatible payload:

```text
model
messages: [{ role: "user", content: [text, image_url, ...] }]
temperature
max_tokens
```

Локальные изображения передаются как base64 `data:` URL. По умолчанию `ask()` использует `temperature=0.2`, `max_tokens=8192`; [`VLMClient.ask_json()`](../../src/control_point/vlm/client.py) — `max_tokens=16384`.

Клиент не делает повторных запросов, не меняет prompt и не выполняет автоматическую коррекцию ответа. Метод `ask_json()` только сохраняет прежнюю совместимость с markdown fence вокруг JSON.

## Ошибки

Все ошибки внешней LLM-границы наследуются от [`VLMError`](../../src/control_point/vlm/errors.py):

| Ошибка | Ситуация |
| --- | --- |
| `VLMConfigurationError` | Не задан обязательный `VLLM_*` параметр. |
| `VLMTransportError` | Timeout, connection error или другая ошибка `requests`. |
| `VLMHTTPError` | Провайдер вернул HTTP status, отличный от `200`; текст тела сохраняется полностью. |
| `VLMResponseFormatError` | HTTP body не JSON либо не соответствует `choices[0].message.content`. |
| `VLMStructuredOutputError` | Результат `ask_json()` не декодируется как JSON. |

Исходная внешняя ошибка сохраняется в `__cause__` там, где она доступна.
