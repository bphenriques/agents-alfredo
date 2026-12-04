import asyncio

import pytest

import budget as b

NOTE = """# Orçamento

## Rendimento
<!-- fin:budget type=income frequency=monthly -->

| Category | Description | Amount |
| -------- | ----------- | -----: |
| Salário  | Salário     |   2000 |

## Casa
<!-- fin:budget type=expense frequency=monthly split=0.5 -->

| Category     | Description | Amount | Frequency |
| ------------ | ----------- | -----: | --------- |
| Casa > Renda | Renda       |   1000 |           |
| Casa > IMI   | IMI         |    360 | yearly    |

## Pessoal
<!-- fin:budget type=expense frequency=monthly -->

| Category  | Description  | Amount | Frequency |
| --------- | ------------ | -----: | --------- |
| Telemóvel | Telemóvel    |     20 |           |
| Prendas   | Natal        |    120 | yearly    |
| Prendas   | Aniversários |     60 | yearly    |

## Poupança
<!-- fin:budget type=savings frequency=monthly -->

| Category   | Description | Amount |
| ---------- | ----------- | -----: |
| Emergência | Emergência  |    100 |
"""


@pytest.fixture
def note(tmp_path, monkeypatch):
    path = tmp_path / "orcamento.md"
    path.write_text(NOTE)
    monkeypatch.setattr(b, "ROOT", str(tmp_path))
    b.asked.clear()
    return path


def run(coroutine):
    return asyncio.run(coroutine)


def test_summary(note):
    assert run(b.budget_summary()) == (
        "Por mês: rendimento 2 000,00 €, despesas 550,00 € (pessoais 35,00 €, partilhadas 515,00 €), "
        "poupança 100,00 €, por alocar 1 350,00 €.\nTransferência para a conta conjunta: 515,00 €/mês.")
    assert "Por ano: rendimento 24 000,00 €" in run(b.budget_summary("year"))


def test_entries_match_without_accents(note):
    assert run(b.budget_entries("imi")) == "Casa > IMI: 360,00 €/ano · partilhada 50% · ≈ 15,00 €/mês"
    assert run(b.budget_entries("telemovel")) == "Telemóvel: 20,00 €/mês"
    assert run(b.budget_entries("carro")) == "Nada no orçamento com 'carro'."


def test_what_if_saves_nothing(note):
    assert run(b.budget_what_if("telemóvel", "+5")) == (
        "Se Telemóvel passar de 20,00 €/mês para 25,00 €/mês: por alocar 1 350,00 € → 1 345,00 €/mês, "
        "transferência conjunta 515,00 € → 515,00 €/mês. Nada foi gravado.")
    assert note.read_text() == NOTE


def test_several_matches_ask_which(note):
    assert run(b.budget_update("prendas", "130")) == "'prendas' pode ser: Prendas (Natal), Prendas (Aniversários). Qual?"


def test_update_asks_then_saves(note):
    assert run(b.budget_update("natal", "130", confirmed=True)).startswith("Altero")   # a "yes" nobody was asked
    assert note.read_text() == NOTE
    assert run(b.budget_update("natal", "130")) == "Altero Prendas (Natal) de 120,00 €/ano para 130,00 €/ano? Por alocar fica 1 349,17 €/mês."
    assert run(b.budget_update("natal", "130", confirmed=True)) == "Alterado: Prendas (Natal), 130,00 €/ano. Por alocar: 1 349,17 €/mês."
    assert "| Prendas   | Natal        |    130 | yearly    |" in note.read_text()


def test_add_asks_then_adds(note):
    assert run(b.budget_add("orcamento.md", "pessoal", "Ginásio", "30")) == "Adiciono Ginásio, 30, em orcamento.md › pessoal?"
    assert run(b.budget_add("orcamento.md", "pessoal", "Ginásio", "30", confirmed=True)) == "Adicionado: Ginásio, 30,00 €/mês. Por alocar: 1 320,00 €/mês."
    assert "| Ginásio   |              |     30 |           |" in note.read_text()


def test_remove_asks_then_removes(note):
    assert run(b.budget_remove("telemovel")) == "Removo Telemóvel (20,00 €/mês)? Por alocar fica 1 370,00 €/mês."
    assert run(b.budget_remove("telemovel", confirmed=True)) == "Removido: Telemóvel. Por alocar: 1 370,00 €/mês."
    assert "Telemóvel" not in note.read_text()


def test_fin_refusals_are_instructions(note):
    run(b.budget_add("orcamento.md", "pessoal", "X", "5", split="0.5"))
    with pytest.raises(b.ToolError, match="has no split column"):
        run(b.budget_add("orcamento.md", "pessoal", "X", "5", split="0.5", confirmed=True))
    assert note.read_text() == NOTE
