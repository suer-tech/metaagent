# MetaAgent

AI-фабрика агентов. Метаагент принимает описание задачи, проектирует архитектуру, генерирует код, тестирует и выдаёт готового агента.

## Архитектура

Система построена на 12 паттернах (s01–s12):

| Паттерн | Назначение |
|---------|-----------|
| s01 | ReAct цикл (думал → вызвал тул → наблюдал) |
| s02 | Tool dispatch + sandbox изоляция |
| s03 | TodoWrite — планирование по шагам |
| s04 | Subagents — изолированный контекст |
| s05 | Skills — двухслойная инъекция знаний |
| s06 | Сжатие контекста (3 ступени) |
| s07 | Task System — DAG задач с зависимостями |
| s08 | Фоновые задачи |
| s09 | Agent Teams — долгоживущие агенты |
| s10 | Protocols — протоколы согласования |
| s11 | Autonomous — самонастраивающиеся агенты |
| s12 | Worktree — git изоляция |

Метаагент использует эти паттерны **внутри себя** и **генерирует** их для создаваемых агентов.

## Установка

```bash
pip install -r requirements.txt
```

Переменные окружения (минимум одна):
```bash
export ANTHROPIC_API_KEY=sk-ant-...
# или
export OPENAI_API_KEY=sk-...
# или
export OPENROUTER_API_KEY=sk-or-...
```

## Использование

### Создать агента

```bash
# С описанием задачи
python main.py create "Агент для анализа CSV файлов"

# С указанием провайдера
python main.py create "Агент для мониторинга API" --provider openrouter

# Интерактивно (без аргумента — метаагент спросит)
python main.py create
```

Метаагент:
1. Анализирует требования, задаёт уточняющие вопросы
2. Проектирует архитектуру, показывает план на согласование
3. Генерирует код, конфиги, промпты
4. Запускает в песочнице, проверяет синтаксис
5. Валидирует, дорабатывает при ошибках

Результат: `./agents_registry/{имя_агента}/`

### Интерактивный чат

```bash
python main.py chat
```

Команды внутри чата:
- `status` — статус задач
- `quit` / `exit` — выход

### Список агентов

```bash
python main.py list-agents
```

### Запуск созданного агента

```bash
python main.py run my_agent
```

### Доступные скиллы

```bash
python main.py skills
```

Встроенные шаблоны архитектур:
- `react_agent` — ReAct цикл с tool-use
- `multi_agent` — мультиагентная система с teams/protocols
- `api_tool` — API-тулы с авторизацией
- `background_task` — фоновые задачи с очередью уведомлений

## Провайдеры

| Провайдер | ENV переменная | Модель по умолчанию |
|-----------|---------------|---------------------|
| anthropic | `ANTHROPIC_API_KEY` | claude-sonnet-4-20250514 |
| openai | `OPENAI_API_KEY` | gpt-4o |
| openrouter | `OPENROUTER_API_KEY` | anthropic/claude-sonnet-4 |
| local | — | llama3 (Ollama) |

Настройка в `config.yaml`:

```yaml
metaagent:
  provider: openrouter        # anthropic | openai | openrouter | local
  model: anthropic/claude-sonnet-4
  max_iterations: 50
  approval_mode: semi_autonomous  # interactive | semi_autonomous | autonomous
```

## Конфигурация

`config.yaml` — основной конфиг:

```yaml
providers:        # Настройки провайдеров
metaagent:        # Параметры метаагента
sandbox:          # Песочница (директория, лимиты)
context:          # Сжатие контекста (порог токенов)
generation:       # Генерация (параллелизм, итерации)
```

## Структура проекта

```
core/                  Базовый движок
  llm_provider.py      Мульти-провайдер LLM
  tool_registry.py     Dispatch map тулов
  agent_loop.py        ReAct цикл (LangGraph)
  context_manager.py   Сжатие контекста
sandbox/               Изолированная среда
task_system/           Управление задачами (Todo + DAG)
subagents/             Мультиагентность
  subagent.py          Одноразовый субагент
  background.py        Фоновые задачи
  message_bus.py       JSONL inbox
  teammate.py          Долгоживущий агент
  protocols.py         Протоколы согласования
  autonomous.py        Автономные агенты
  worktree.py          Git изоляция
skills/                Система скиллов
metaagent/             Ядро метаагента
  meta_core.py         5-фазный LangGraph оркестратор
  requirement_analyzer.py
  architect.py
  code_generator.py
  sandbox_runner.py
  validator.py
cli.py                 CLI интерфейс
config.yaml            Конфигурация
```

## Тесты

```bash
python tests/test_all.py
```
