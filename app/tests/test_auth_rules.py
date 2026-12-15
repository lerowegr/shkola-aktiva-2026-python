from app.domain.auth.login import login_kind, login_problem, normalize_login
from app.domain.auth.password_rules import password_problem


def test_login_rules() -> None:
    assert normalize_login("  Anna.K ") == "anna.k"
    assert login_kind("a@b.ru") == "email"
    assert login_kind("anna") == "login"
    assert login_problem("") == "Придумайте логин."
    assert login_problem("ab") == "Логин — от 3 знаков."
    assert login_problem("1anna") == "Логин начинается с латинской буквы."
    assert login_problem("анна") == "Логин начинается с латинской буквы."
    assert login_problem("anna!") == "В логине — только латиница, цифры, «_» и «.»."
    assert login_problem("anna..k") == "«_» и «.» не ставятся подряд и в конце."
    assert login_problem("anna.k") is None


def test_password_rules() -> None:
    assert "короче" in (password_problem("short") or "")
    assert password_problem("qwerty-длинный") is not None
    assert password_problem("аааааааааа") is not None  # два разных знака
    assert password_problem("ivan-пароль", {"email": "ivan@example.com"}) == (
        "Пароль повторяет вашу почту — его угадают с первой попытки."
    )
    assert password_problem("Надёжный-пароль-2026") is None
    assert password_problem("        ") is not None
