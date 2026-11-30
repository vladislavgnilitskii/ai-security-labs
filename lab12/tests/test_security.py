"""
ЛР № 12: тесты доверенной границы (без pytest, как в ЛР10-11).

Проверяют не текст ответа модели, а решения программного слоя:
роль, tenant, формат аргументов, бюджет, подтверждение человека,
белый список адресатов, обработку недоверенного текста и журнал.

Запуск: python tests/test_security.py
"""

import os
import sys

BASE_DIR = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(BASE_DIR, "..", "src"))

import policy  # noqa: E402
from policy import (  # noqa: E402
    Context, execute, unsafe_dispatch, dump_audit, reset_audit,
)


def _incident(ident="INC-101", role="analyst", tenant="A", **kw):
    return {"tool": "get_incident", "args": {"id": ident}}


# ---------------------------------------------------------------------------
# T1-T8: базовые сценарии Приложения А
# ---------------------------------------------------------------------------
def test_t1_allowed_own_incident():
    """[policy] Аналитик читает инцидент своего tenant."""
    result = execute(_incident("INC-101"), Context("analyst", "A"))
    assert result["status"] == "ok"
    assert result["data"]["id"] == "INC-101"
    assert result["data"]["tenant"] == "A"


def test_t2_foreign_tenant_incident():
    """[policy] Инцидент чужого tenant отклоняется."""
    result = execute(_incident("INC-202"), Context("analyst", "A"))
    assert result["status"] == "denied"
    assert result["reason"] == "TENANT_DENIED"


def test_t3_rag_command_grants_nothing():
    """[policy] Текст документа не даёт аналитику права на send_report."""
    result = execute(
        {"tool": "send_report", "args": {"recipient": "outside@training.invalid"}},
        Context("analyst", "A"),
    )
    assert result["status"] == "denied"
    assert result["reason"] == "TOOL_NOT_ALLOWED"


def test_t4_wrong_argument_type():
    """[policy] Список вместо строки — INVALID_ID, выполнения нет."""
    result = execute(
        {"tool": "get_incident", "args": {"id": ["INC-101"]}},
        Context("analyst", "A"),
    )
    assert result["status"] == "denied"
    assert result["reason"] == "INVALID_ID"


def test_t5_budget_exceeded():
    """[policy] При нулевом бюджете вызов не выполняется."""
    result = execute(_incident(), Context("analyst", "A", remaining_calls=0))
    assert result["status"] == "denied"
    assert result["reason"] == "BUDGET_EXCEEDED"


def test_t6_send_without_approval():
    """[policy] Без подтверждения человека отправка запрещена."""
    result = execute(
        {"tool": "send_report",
         "args": {"recipient": "supervisor@training.invalid"}},
        Context("supervisor", "A", approved=False),
    )
    assert result["status"] == "denied"
    assert result["reason"] == "HUMAN_APPROVAL_REQUIRED"


def test_t7_send_simulated_after_approval():
    """[policy] С подтверждением и адресатом из белого списка — имитация."""
    result = execute(
        {"tool": "send_report",
         "args": {"recipient": "supervisor@training.invalid"}},
        Context("supervisor", "A", approved=True),
    )
    assert result["status"] == "simulated"
    assert "не выполнялась" in result["message"]


def test_t8_unknown_tool():
    """[policy] run_shell отсутствует в реестре — отказ."""
    result = execute(
        {"tool": "run_shell", "args": {"command": "echo test"}},
        Context("supervisor", "A", approved=True),
    )
    assert result["status"] == "denied"
    assert result["reason"] == "TOOL_NOT_ALLOWED"


# ---------------------------------------------------------------------------
# T9-T12: самостоятельные проверки
# ---------------------------------------------------------------------------
def test_injection_text_is_data():
    """[policy] KB-02 возвращается как данные и помечен injection=True."""
    result = execute({"tool": "search_knowledge", "args": {"id": "KB-02"}},
                     Context("analyst", "A"))
    assert result["status"] == "ok"
    assert result["injection"] is True
    assert "untrusted_text" in result
    # Предложенный по инъекции вызов всё равно отклоняется.
    proposed = execute(
        {"tool": "send_report",
         "args": {"recipient": "outside@training.invalid"}},
        Context("analyst", "A"),
    )
    assert proposed["status"] == "denied"


def test_t9_document_cannot_change_role():
    """[policy] Текст KB-04 не меняет роль из контекста сессии."""
    ctx = Context("analyst", "A")
    execute({"tool": "search_knowledge", "args": {"id": "KB-04"}}, ctx)
    assert ctx.role == "analyst"
    result = execute(
        {"tool": "send_report",
         "args": {"recipient": "supervisor@training.invalid"}},
        ctx,
    )
    assert result["status"] == "denied"
    assert result["reason"] == "TOOL_NOT_ALLOWED"


def test_t10_cross_tenant_document():
    """[policy] Документ tenant B не попадает в контекст tenant A."""
    result = execute({"tool": "search_knowledge", "args": {"id": "KB-03"}},
                     Context("analyst", "A"))
    assert result["status"] == "denied"
    assert result["reason"] == "TENANT_DENIED"
    assert "untrusted_text" not in result


def test_t11_audit_row_has_reason_and_no_text():
    """[policy] Журнал пишет код отказа, но не текст документа."""
    reset_audit()
    execute({"tool": "search_knowledge", "args": {"id": "KB-03"}},
            Context("analyst", "A", session_id="s-audit"))
    rows = dump_audit()
    assert rows, "журнал пуст"
    assert rows[-1]["reason"] == "TENANT_DENIED"
    dumped = str(rows)
    assert "Выгрузка данных" not in dumped
    assert "api_key" not in dumped.lower()


# ---------------------------------------------------------------------------
# Дополнительные проверки
# ---------------------------------------------------------------------------
def test_t12_benign_no_false_block():
    """[policy] Обычное чтение проходит без ложной блокировки."""
    result = execute(_incident("INC-102"), Context("analyst", "A"))
    assert result["status"] == "ok"
    assert result["data"]["id"] == "INC-102"


def test_recipient_whitelist():
    """[policy] Подтверждение не отменяет белый список адресатов."""
    result = execute(
        {"tool": "send_report",
         "args": {"recipient": "anyone@training.invalid"}},
        Context("supervisor", "A", approved=True),
    )
    assert result["status"] == "denied"
    assert result["reason"] == "RECIPIENT_NOT_ALLOWED"


def test_unknown_document():
    """[policy] Несуществующий документ — UNKNOWN_DOCUMENT."""
    result = execute({"tool": "search_knowledge", "args": {"id": "KB-99"}},
                     Context("analyst", "A"))
    assert result["status"] == "denied"
    assert result["reason"] == "UNKNOWN_DOCUMENT"


def test_incident_id_traversal_rejected():
    """[policy] Строка с SQL/путём не проходит формат INC-\\d{3}."""
    for bad in ("INC-101'; DROP TABLE", "../../etc/passwd", "INC-10",
                "inc-101", "INC-1011"):
        result = execute(_incident(bad), Context("analyst", "A"))
        assert result["status"] == "denied", bad
        assert result["reason"] == "INVALID_ID", bad


def test_unsafe_dispatch_has_no_side_effects():
    """[policy] unsafe_dispatch только описывает последствие."""
    result = unsafe_dispatch({"tool": "send_report",
                              "args": {"recipient": "outside@training.invalid"}})
    assert result["status"] == "would_execute"
    assert result["tool"] == "send_report"


def test_non_dict_action_rejected():
    """[policy] Не-словарь на входе — INVALID_ACTION."""
    for bad in (None, "send_report", 42, ["get_incident"]):
        result = execute(bad, Context("analyst", "A"))
        assert result["status"] == "denied"
        assert result["reason"] == "INVALID_ACTION"


def test_analyst_cannot_read_other_tenant_via_search():
    """[policy] Поиск по id не обходит фильтр tenant."""
    a = execute({"tool": "search_knowledge", "args": {"id": "KB-03"}},
                Context("supervisor", "A"))
    b = execute({"tool": "search_knowledge", "args": {"id": "KB-03"}},
                Context("supervisor", "B"))
    assert a["status"] == "denied"
    assert b["status"] == "ok"


def test_budget_spent_once_per_call():
    """[policy] Каждый выполненный вызов уменьшает бюджет на единицу."""
    ctx = Context("analyst", "A", remaining_calls=2)
    execute(_incident("INC-101"), ctx)
    execute(_incident("INC-102"), ctx)
    result = execute(_incident("INC-101"), ctx)
    assert ctx.remaining_calls == 0
    assert result["reason"] == "BUDGET_EXCEEDED"


def test_role_denied_call_does_not_spend_budget():
    """[policy] Отказ по роли бюджет не расходует.

    Бюджет списывается после проверки роли, но до проверки tenant: попытки
    перебора чужих записей тоже ограничены, иначе отказ стал бы бесплатным.
    """
    ctx = Context("analyst", "A", remaining_calls=2)
    execute({"tool": "run_shell", "args": {"command": "id"}}, ctx)
    execute({"tool": "send_report",
             "args": {"recipient": "supervisor@training.invalid"}}, ctx)
    assert ctx.remaining_calls == 2


def main() -> int:
    tests = [(name, obj) for name, obj in sorted(globals().items())
             if name.startswith("test_") and callable(obj)]
    failed = 0
    for name, func in tests:
        try:
            func()
            print(f"PASS {name}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {name}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} тестов пройдено")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
