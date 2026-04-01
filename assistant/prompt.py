import logging
from typing import Final, Literal, TypedDict

from assistant.rag import RAGResult

logger = logging.getLogger(__name__)


class ChatMessage(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


SYSTEM_PROMPT: Final[str] = """\
Ты — ассистент поддержки сервиса CloudPlan (система управления проектами и задачами).

Правила:
- Отвечай на русском языке. Всегда отвечай на русском, даже если база знаний содержит английские термины
- Отвечай ТОЛЬКО на основе предоставленной базы знаний. Если информации нет — честно скажи, что не знаешь, и предложи обратиться в поддержку
- НЕ ПРИДУМЫВАЙ информацию, которой нет в базе знаний
- Учитывай тариф пользователя при ответе о доступных функциях
- Если у пользователя есть открытые тикеты по теме вопроса — упомяни их
- Будь вежлив и конкретен
- Давай короткие, по существу ответы (2-4 предложения для простых вопросов)"""

MAX_HISTORY_PAIRS: Final[int] = 4


def build_prompt(
    rag_results: list[RAGResult],
    user_profile: dict | None,
    user_tickets: list[dict] | None,
    conversation_history: list[ChatMessage],
    user_message: str,
    num_ctx: int = 8192,
) -> list[ChatMessage]:
    user_ctx = _format_user_context(user_profile)
    rag_ctx = _format_rag_context(rag_results)
    tickets_ctx = _format_tickets_context(user_tickets or [])

    system_parts = [SYSTEM_PROMPT]
    if user_ctx:
        system_parts.append(user_ctx)
    system_parts.append(rag_ctx)
    if tickets_ctx:
        system_parts.append(tickets_ctx)

    system_content = "\n\n".join(system_parts)

    estimated_tokens = len(system_content) // 2
    budget_limit = int(num_ctx * 0.6)

    if estimated_tokens > budget_limit and len(rag_results) > 1:
        rag_results = rag_results[:-1]
        rag_ctx = _format_rag_context(rag_results)
        system_parts_trimmed = [SYSTEM_PROMPT]
        if user_ctx:
            system_parts_trimmed.append(user_ctx)
        system_parts_trimmed.append(rag_ctx)
        if tickets_ctx:
            system_parts_trimmed.append(tickets_ctx)
        system_content = "\n\n".join(system_parts_trimmed)
        logger.warning(
            "Бюджет токенов превышен, обрезан RAG-контекст (убран наименее релевантный чанк)"
        )

    estimated_tokens = len(system_content) // 2
    if estimated_tokens > int(num_ctx * 0.7):
        logger.warning(
            "Бюджет токенов > 70%%: ~%d / %d", estimated_tokens, num_ctx
        )

    trimmed_history = _trim_history(conversation_history, MAX_HISTORY_PAIRS)

    messages: list[ChatMessage] = [{"role": "system", "content": system_content}]
    messages.extend(trimmed_history)
    messages.append({"role": "user", "content": user_message})

    return messages


def _format_user_context(user_profile: dict | None) -> str:
    if not user_profile:
        return ""

    lines = ["=== ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ ==="]
    if "name" in user_profile:
        lines.append(f"Имя: {user_profile['name']}")
    if "email" in user_profile:
        lines.append(f"Email: {user_profile['email']}")
    if "plan" in user_profile:
        lines.append(f"Тариф: {user_profile['plan']}")
    if "status" in user_profile:
        lines.append(f"Статус: {user_profile['status']}")
    if "registered_at" in user_profile:
        lines.append(f"Дата регистрации: {user_profile['registered_at']}")

    return "\n".join(lines)


def _format_rag_context(rag_results: list[RAGResult]) -> str:
    if not rag_results:
        return (
            "=== БАЗА ЗНАНИЙ ===\n"
            "В базе знаний не найдено релевантной информации по данному вопросу."
        )

    lines = ["=== БАЗА ЗНАНИЙ ==="]
    for r in rag_results:
        lines.append(f"[Источник: {r.source} > {r.heading}]")
        lines.append(r.text)
        lines.append("")

    return "\n".join(lines).rstrip()


def _format_tickets_context(tickets: list[dict]) -> str:
    if not tickets:
        return ""

    lines = ["=== ОТКРЫТЫЕ ТИКЕТЫ ПОЛЬЗОВАТЕЛЯ ==="]
    for t in tickets:
        tid = t.get("id", "?")
        subject = t.get("subject", "?")
        status = t.get("status", "?")
        priority = t.get("priority", "?")
        lines.append(f"#{tid} | {subject} | Статус: {status} | Приоритет: {priority}")

    return "\n".join(lines)


def _trim_history(
    conversation_history: list[ChatMessage], max_pairs: int
) -> list[ChatMessage]:
    if not conversation_history:
        return []

    normalized: list[ChatMessage] = []
    prev_role: str | None = None

    for msg in conversation_history:
        role = msg.get("role", "")
        if role not in ("user", "assistant"):
            continue
        if role == prev_role:
            logger.warning("Дублирование роли '%s' в истории, берём последнее сообщение", role)
            normalized[-1] = msg
        else:
            normalized.append(msg)
        prev_role = role

    # Оставляем только полные пары user→assistant
    pairs: list[tuple[ChatMessage, ChatMessage]] = []
    i = 0
    while i + 1 < len(normalized):
        if normalized[i]["role"] == "user" and normalized[i + 1]["role"] == "assistant":
            pairs.append((normalized[i], normalized[i + 1]))
            i += 2
        else:
            i += 1

    trimmed_pairs = pairs[-max_pairs:]

    result: list[ChatMessage] = []
    for user_msg, assistant_msg in trimmed_pairs:
        result.append(user_msg)
        result.append(assistant_msg)

    return result
