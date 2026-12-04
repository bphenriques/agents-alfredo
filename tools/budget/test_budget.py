import asyncio
import subprocess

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

## 💳 Pessoal
<!-- fin:budget type=expense frequency=monthly -->

| Category  | Description  | Amount | Frequency |
| --------- | ------------ | -----: | --------- |
| Telemóvel | Telemóvel    |     20 |           |
| Prendas   |              |     10 |           |
| Prendas   | Natal        |    120 | yearly    |
| Prendas   | Aniversários |     60 | yearly    |
| Reembolso | Seguro       |    -15 |           |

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
        "Por mês: rendimento 2 000,00 €, despesas 545,00 € (pessoais 30,00 €, partilhadas 515,00 €), "
        "poupança 100,00 €, por alocar 1 355,00 €.\nTransferência para a conta conjunta: 515,00 €/mês.")
    assert "Por ano: rendimento 24 000,00 €" in run(b.budget_summary("year"))


def test_entries(note):
    assert run(b.budget_entries("imi")) == "Casa > IMI: 360,00 €/ano · partilhada 50% · ≈ 15,00 €/mês"
    assert run(b.budget_entries("telemovel")) == "Telemóvel: 20,00 €/mês"
    assert run(b.budget_entries("carro")) == "Nada no orçamento com 'carro'."
    assert run(b.budget_entries()) == "Categorias: Salário, Casa, Telemóvel, Prendas, Reembolso, Emergência."


def test_what_if_saves_nothing(note):
    assert run(b.budget_what_if("telemóvel", difference="+5")) == (
        "Se Telemóvel passar de 20,00 €/mês para 25,00 €/mês: por alocar 1 355,00 € → 1 350,00 €/mês, "
        "transferência conjunta 515,00 € → 515,00 €/mês. Nada foi gravado.")
    with pytest.raises(b.ToolError, match="either `amount`"):
        run(b.budget_what_if("telemóvel", amount="5", difference="+5"))
    assert note.read_text() == NOTE


def test_an_exact_name_wins_and_the_rest_ask_which(note):
    assert run(b.budget_entries("prendas natal")) == "Prendas (Natal): 120,00 €/ano · ≈ 10,00 €/mês"
    assert run(b.budget_update("prendas", "15")).startswith("Altero Prendas de 10,00 €/mês para 15,00 €/mês?")
    assert run(b.budget_remove("aniversarios natal")) == "Não encontro 'aniversarios natal' no orçamento."
    assert run(b.budget_what_if("prenda", "1")) == "'prenda' pode ser: Prendas, Prendas (Natal), Prendas (Aniversários). Qual?"


def test_repeated_names_show_their_note(note, tmp_path):
    (tmp_path / "outra.md").write_text(NOTE.split("## 💳 Pessoal")[1].split("## Poupança")[0].replace(" Pessoal", ""))
    assert run(b.budget_remove("telemovel")) == "'telemovel' pode ser: Telemóvel (orcamento.md), Telemóvel (outra.md). Qual?"


def test_update_asks_then_saves(note):
    assert run(b.budget_update("natal", "130", confirmed=True)).startswith("Altero")   # a "yes" nobody was asked
    assert note.read_text() == NOTE
    assert run(b.budget_update("natal", "130")) == "Altero Prendas (Natal) de 120,00 €/ano para 130,00 €/ano? Por alocar: 1 354,17 €/mês depois."
    assert run(b.budget_update("natal", "130", confirmed=True)) == "Alterado: Prendas (Natal), 130,00 €/ano. Por alocar: 1 354,17 €/mês."
    assert "| Prendas   | Natal        |    130 | yearly    |" in note.read_text()


def test_negative_amounts_and_differences_save(note):
    run(b.budget_update("reembolso", "-20"))
    assert run(b.budget_update("reembolso", "-20", confirmed=True)).startswith("Alterado: Reembolso (Seguro), -20,00 €/mês.")
    run(b.budget_update("telemovel", difference="-5"))
    assert run(b.budget_update("telemovel", difference="-5", confirmed=True)).startswith("Alterado: Telemóvel, 15,00 €/mês.")


def test_a_row_edited_after_the_question_is_asked_again(note):
    run(b.budget_update("telemovel", difference="+5"))   # asks 20 → 25
    note.write_text(NOTE.replace("| Telemóvel | Telemóvel    |     20 |", "| Telemóvel | Telemóvel    |     30 |"))
    assert run(b.budget_update("telemovel", difference="+5", confirmed=True)).startswith("Altero Telemóvel de 30,00 €/mês para 35,00 €/mês?")
    assert "|     30 |" in note.read_text()


def test_add_finds_the_section_and_asks_then_adds(note):
    assert run(b.budget_add("pessoal", "Ginásio", "30")) == "Adiciono Ginásio, 30,00 €/mês, em 💳 Pessoal? Por alocar: 1 325,00 €/mês depois."
    assert run(b.budget_add("pessoal", "Ginásio", "30", confirmed=True)) == "Adicionado: Ginásio, 30,00 €/mês. Por alocar: 1 325,00 €/mês."
    assert "| Ginásio   |              |     30 |           |" in note.read_text()
    assert run(b.budget_add("carro", "X", "5")) == "Não encontro a secção 'carro'. Há: Rendimento, Casa, 💳 Pessoal, Poupança."


def test_values_stay_in_their_cell(note):
    with pytest.raises(b.ToolError, match="cannot contain line breaks"):
        run(b.budget_add("pessoal", "X", "5", description="a\n\n```js"))
    assert note.read_text() == NOTE


def test_fin_refusals(note):
    with pytest.raises(b.ToolError, match="has no split column"):
        run(b.budget_add("pessoal", "X", "5", split="0.5"))
    assert run(b.budget_add("casa", "X", "5", frequency="weekly")) == "Não gravei: a alteração deixaria a tabela com problemas. Vê a nota no Obsidian."


def test_an_unreadable_budget_is_a_reply(note, monkeypatch):
    monkeypatch.setattr(b, "ROOT", str(note.parent / "missing"))
    assert run(b.budget_summary()) == b.UNREADABLE
    monkeypatch.setattr(b, "FIN", "/nonexistent/fin")
    assert run(b.budget_summary()) == b.UNREADABLE

    def hang(*_, **__):
        raise subprocess.TimeoutExpired("fin", b.TIMEOUT)
    monkeypatch.setattr(b.subprocess, "run", hang)
    assert run(b.budget_entries("x")) == b.UNREADABLE
