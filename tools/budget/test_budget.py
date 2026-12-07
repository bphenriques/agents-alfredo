import asyncio
import subprocess

import pytest

import budget as b
import server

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
    server.asked.clear()
    return path


def run(coroutine):
    return asyncio.run(coroutine)


def test_summary(note):
    assert run(b.budget_summary()) == (
        "Orçamento por mês:\n- Rendimento: 2 000,00 €\n- Despesas: 545,00 € (pessoais 30,00 €, partilhadas 515,00 €)\n"
        "- Poupança: 100,00 €\n- **Por alocar: 1 355,00 €**\n- Transferência para a conta conjunta: 515,00 €\n"
        "- Pôr de parte para despesas não mensais: 30,00 €"
    )
    assert run(b.budget_summary("year")).startswith("Orçamento por ano:\n- Rendimento: 24 000,00 €")


def test_entries(note):
    assert run(b.budget_entries("imi")) == "Casa > IMI: 360,00 € por ano · partilhada 50% · ≈ 15,00 € por mês"
    assert run(b.budget_entries("telemovel")) == "Telemóvel: 20,00 € por mês"
    assert run(b.budget_entries("carro")) == "Nada no orçamento com 'carro'."
    assert run(b.budget_entries()) == (
        "Despesas por mês:\n- Casa: 515,00 €\n- Prendas: 25,00 €\n"
        "- Telemóvel: 20,00 €\n- Reembolso: -15,00 €\nPoupança por mês:\n- Emergência: 100,00 €\nRendimento por mês:\n"
        "- Salário: 2 000,00 €\nSecções por mês: Rendimento 2 000,00 €, Casa 515,00 €, 💳 Pessoal 30,00 €, Poupança 100,00 €."
    )


def test_what_if_saves_nothing(note):
    assert run(b.budget_what_if("telemóvel", difference="+5")) == (
        "Se Telemóvel passar de 20,00 € por mês para 25,00 € por mês: por alocar passa de 1 355,00 € para 1 350,00 €. "
        "Nada foi gravado."
    )
    with pytest.raises(b.ToolError, match="either `amount`"):
        run(b.budget_what_if("telemóvel", amount="5", difference="+5"))
    assert note.read_text() == NOTE


def test_an_exact_name_wins_and_the_rest_ask_which(note):
    assert run(b.budget_entries("prendas natal")) == "Prendas (Natal): 120,00 € por ano · ≈ 10,00 € por mês"
    assert run(b.budget_update("prendas", "15")).startswith("Altero Prendas de 10,00 € para 15,00 € por mês?")
    assert run(b.budget_remove("aniversarios natal")) == "Não encontro 'aniversarios natal' no orçamento."
    assert (
        run(b.budget_what_if("prenda", "1"))
        == "'prenda' pode ser: Prendas, Prendas (Natal), Prendas (Aniversários). Qual?"
    )


def test_repeated_names_show_their_note(note, tmp_path):
    (tmp_path / "outra.md").write_text(NOTE.split("## 💳 Pessoal")[1].split("## Poupança")[0].replace(" Pessoal", ""))
    assert (
        run(b.budget_remove("telemovel"))
        == "'telemovel' pode ser: Telemóvel (orcamento.md, 20,00 € por mês), Telemóvel (outra.md, 20,00 € por mês). Qual?"
    )


def test_update_asks_then_saves(note):
    assert run(b.budget_update("natal", "130", confirmed=True)).startswith("Altero")  # a "yes" nobody was asked
    assert note.read_text() == NOTE
    assert (
        run(b.budget_update("natal", "130"))
        == "Altero Prendas (Natal) de 120,00 € para 130,00 € por ano? Por alocar passa de 1 355,00 € para 1 354,17 €."
    )
    assert (
        run(b.budget_update("natal", "130", confirmed=True))
        == "Alterado: Prendas (Natal), 130,00 € por ano. Por alocar: 1 354,17 €."
    )
    assert "| Prendas   | Natal        |    130 | yearly    |" in note.read_text()


def test_negative_amounts_and_differences_save(note):
    run(b.budget_update("reembolso", "-20"))
    assert run(b.budget_update("reembolso", "-20", confirmed=True)).startswith(
        "Alterado: Reembolso (Seguro), -20,00 € por mês."
    )
    run(b.budget_update("telemovel", difference="-5"))
    assert run(b.budget_update("telemovel", difference="-5", confirmed=True)).startswith(
        "Alterado: Telemóvel, 15,00 € por mês."
    )


def test_a_row_edited_after_the_question_is_asked_again(note):
    run(b.budget_update("telemovel", difference="+5"))  # asks 20 → 25
    note.write_text(NOTE.replace("| Telemóvel | Telemóvel    |     20 |", "| Telemóvel | Telemóvel    |     30 |"))
    assert run(b.budget_update("telemovel", difference="+5", confirmed=True)).startswith(
        "Altero Telemóvel de 30,00 € para 35,00 € por mês?"
    )
    assert "|     30 |" in note.read_text()


def test_add_finds_the_section_and_asks_then_adds(note):
    assert run(b.budget_add("Ginásio", "30", "pessoal")) == (
        "Adiciono Ginásio, 30,00 € por mês, em 💳 Pessoal? Categoria nova: Ginásio. Por alocar passa de 1 355,00 € para 1 325,00 €."
    )
    assert (
        run(b.budget_add("Ginásio", "30", "pessoal", confirmed=True))
        == "Adicionado: Ginásio, 30,00 € por mês. Por alocar: 1 325,00 €."
    )
    assert "| Ginásio   |              |     30 |           |" in note.read_text()
    assert (
        run(b.budget_add("X", "5", "carro"))
        == "Não encontro a secção 'carro'. Há: Rendimento, Casa, 💳 Pessoal, Poupança."
    )


def test_fin_refusals(note):
    with pytest.raises(b.ToolError, match="has no split column"):  # a usage error is for the model
        run(b.budget_add("X", "5", "pessoal", split="0.5"))
    assert run(b.budget_add("X", "5", "casa", frequency="weekly")) == (
        "Não gravei: a nota ficaria com um problema (frequency must be monthly, quarterly or yearly, got 'weekly')."
    )


def test_an_unreadable_budget_is_a_reply(note, monkeypatch):
    monkeypatch.setattr(b, "ROOT", str(note.parent / "missing"))
    assert run(b.budget_summary()) == b.UNREADABLE
    monkeypatch.setattr(b, "FIN", "/nonexistent/fin")
    assert run(b.budget_summary()) == b.UNREADABLE

    def hang(*_, **__):
        raise subprocess.TimeoutExpired("fin", b.TIMEOUT)

    monkeypatch.setattr(b.subprocess, "run", hang)
    assert run(b.budget_entries("x")) == b.UNREADABLE


def test_what_if_names_a_changed_transfer(note):
    assert run(b.budget_what_if("renda", difference="+100")) == (
        "Se Casa > Renda passar de 1 000,00 € por mês para 1 100,00 € por mês: por alocar passa de 1 355,00 € para "
        "1 305,00 €, e a transferência conjunta de 515,00 € para 565,00 €. Nada foi gravado."
    )


def test_remove_shows_the_change(note):
    assert (
        run(b.budget_remove("telemovel"))
        == "Removo Telemóvel (20,00 € por mês)? Por alocar passa de 1 355,00 € para 1 375,00 €."
    )


def test_words_match_the_start_of_words(note):
    assert run(b.budget_entries("renda")) == "Casa > Renda: 1 000,00 € por mês · partilhada 50% · ≈ 500,00 € por mês"


def test_rename_a_row_in_place(note):
    assert (
        run(b.budget_update("telemovel", category="Serviços > Telemóvel"))
        == "Altero Telemóvel para Serviços > Telemóvel?"
    )
    assert (
        run(b.budget_update("telemovel", category="Serviços > Telemóvel", confirmed=True))
        == "Alterado: Serviços > Telemóvel, 20,00 € por mês."
    )
    assert "| Serviços > Telemóvel | Telemóvel    |     20 |" in note.read_text()


def test_rename_and_reprice_together(note):
    assert run(b.budget_update("prendas natal", amount="150", description="Natal e Reis")) == (
        "Altero Prendas (Natal) para Prendas (Natal e Reis), de 120,00 € para 150,00 € por ano? "
        "Por alocar passa de 1 355,00 € para 1 352,50 €."
    )
    assert run(b.budget_update("prendas natal", amount="150", description="Natal e Reis", confirmed=True)) == (
        "Alterado: Prendas (Natal e Reis), 150,00 € por ano. Por alocar: 1 352,50 €."
    )
    with pytest.raises(b.ToolError, match="Pass what changes"):
        run(b.budget_update("telemovel"))


def test_html_escaped_arguments_are_decoded(note):
    assert (
        run(b.budget_update("telemovel", category="Serviços &gt; Telemóvel"))
        == "Altero Telemóvel para Serviços > Telemóvel?"
    )


def test_rename_a_category_asks_then_renames_every_row(note):
    assert (
        run(b.budget_rename_category("prendas", "Presentes"))
        == "Renomeio a categoria Prendas para Presentes? Muda 3 linha(s) em 1 nota(s): Prendas."
    )
    assert (
        run(b.budget_rename_category("prendas", "Presentes", confirmed=True))
        == "Renomeado: Prendas → Presentes, 3 linha(s)."
    )
    assert note.read_text().count("| Presentes ") == 3 and "Prendas" not in note.read_text()


def test_rename_a_sub_category_or_merge(note):
    assert run(b.budget_rename_category("casa renda", "Casa > Aluguer")).startswith(
        "Renomeio a categoria Casa > Renda para Casa > Aluguer? Muda 1 linha(s)"
    )
    assert run(b.budget_rename_category("reembolso", "Telemóvel")).endswith("Telemóvel já existe: as linhas juntam-se.")
    assert run(b.budget_rename_category("carro", "X")) == "Não encontro a categoria 'carro'."


def test_rename_a_category_that_changed_meanwhile_is_asked_again(note):
    run(b.budget_rename_category("prendas", "Presentes"))
    note.write_text(
        NOTE.replace(
            "| Reembolso | Seguro       |",
            "| Prendas   | Páscoa       |     10 |           |\n| Reembolso | Seguro       |",
        )
    )
    assert run(b.budget_rename_category("prendas", "Presentes", confirmed=True)).startswith(
        "Renomeio a categoria Prendas para Presentes? Muda 4 linha(s)"
    )
    assert "Presentes" not in note.read_text()


def test_words_with_punctuation_match_like_the_names(note):
    assert (
        run(b.budget_entries("casa > renda"))
        == "Casa > Renda: 1 000,00 € por mês · partilhada 50% · ≈ 500,00 € por mês"
    )
    assert run(b.budget_update("Casa>Renda", "1100")).startswith(
        "Altero Casa > Renda de 1 000,00 € para 1 100,00 € por mês?"
    )
    assert run(b.budget_entries("prendas (natal)")) == "Prendas (Natal): 120,00 € por ano · ≈ 10,00 € por mês"


def test_add_takes_the_section_its_category_lives_in(note):
    assert run(b.budget_add("prendas", "15", description="Páscoa")) == (
        "Adiciono Prendas (Páscoa), 15,00 € por mês, em 💳 Pessoal? Por alocar passa de 1 355,00 € para 1 340,00 €."
    )
    assert run(b.budget_add("Casa > Água", "40")).startswith(
        "Adiciono Casa > Água, 40,00 € por mês, em Casa? Categoria nova: Casa > Água."
    )
    assert (
        run(b.budget_add("Ginásio", "30")) == "Em que secção fica Ginásio? Há: Rendimento, Casa, 💳 Pessoal, Poupança."
    )


def test_add_names_a_new_category_and_similar_ones(note):
    assert run(b.budget_add("Telemovel", "5", "pessoal")).startswith(
        "Adiciono Telemóvel, 5,00 € por mês, em 💳 Pessoal? Por alocar"
    )
    assert run(b.budget_add("Telemóveis", "5", "pessoal")) == (
        "Adiciono Telemóveis, 5,00 € por mês, em 💳 Pessoal? Categoria nova: Telemóveis. Parecidas: Telemóvel. "
        "Por alocar passa de 1 355,00 € para 1 350,00 €."
    )


def test_add_confirms_the_row_shown_however_the_amount_is_written(note):
    run(b.budget_add("Ginásio", "30", "pessoal"))
    assert run(b.budget_add("Ginásio", "30,00", "pessoal", confirmed=True)).startswith("Adicionado: Ginásio")


def test_a_change_to_the_same_value_is_a_reply(note):
    assert run(b.budget_update("telemovel", "20")) == "Telemóvel já está assim."
    assert run(b.budget_rename_category("prendas", "Prendas")) == "A categoria já se chama Prendas."


def test_rename_names_the_kinds_it_spans(note):
    note.write_text(NOTE.replace("| Emergência | Emergência  |", "| Casa       | Obras       |"))
    assert run(b.budget_rename_category("casa", "Habitação")).endswith("Abrange despesas e poupança.")


def test_summary_names_categories_spelled_two_ways(note):
    note.write_text(NOTE.replace("| Reembolso | Seguro       |", "| telemovel | Seguro       |"))
    assert run(b.budget_summary()).endswith("Categorias escritas de mais de uma forma: Telemóvel / telemovel.")


def test_a_confirmation_expires(note):
    run(b.budget_remove("telemovel"))
    server.asked[next(iter(server.asked))] -= server.CONFIRM_FOR * 2
    assert run(b.budget_remove("telemovel", confirmed=True)).startswith("Removo Telemóvel")
    assert note.read_text() == NOTE


def test_a_second_yes_does_not_add_twice(note):
    run(b.budget_add("Ginásio", "30", "pessoal"))
    run(b.budget_add("Ginásio", "30", "pessoal", confirmed=True))
    assert run(b.budget_add("Ginásio", "30", "pessoal", confirmed=True)).startswith("Adiciono Ginásio")
    assert note.read_text().count("Ginásio") == 1
