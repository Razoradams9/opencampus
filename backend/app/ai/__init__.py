"""OpenCampus AI layer (M6).

    providers/      model provider interface and integrations
    prompts.py      system instructions and how untrusted context is framed
    retrieval.py    permission-scoped academic context (M6.2)
    conversations.py  conversation and message persistence
    assistant.py    orchestration: limits -> history -> context -> model -> persist
    learning.py     rules-based study overview and recommendations (M6.3)

Route handlers call assistant/learning/retrieval only; nothing outside
providers/ talks to a model.
"""
