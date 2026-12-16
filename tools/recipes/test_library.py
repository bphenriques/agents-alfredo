import pytest

from recipes import library

from .conftest import DISHES, WORDS


@pytest.mark.parametrize(
    "ingredients, expected",
    [
        (["lombos de bacalhau", "batatas"], "fish"),  # a cut, not meat
        (["chicken breast", "mashed potato"], "meat"),  # "potato" is not the squid "pota"
        (["peito de frango", "miolo de camarão"], "both"),
        (["grão", "espinafres"], "vegetarian"),
    ],
)
def test_protein(ingredients, expected):
    assert library.protein_of(ingredients) == expected


def test_declared_protein_wins():
    assert library.protein_of(["frango"], "fish") == "fish"


def test_a_food_the_words_miss_counts_by_its_aisle_section():
    sections = {"garoupa": "peixaria", "bifanas": "talho", "atum em lata": "mercearia"}
    assert library.protein_of(["garoupa", "arroz"], sections=sections) == "fish"
    assert library.protein_of(["bifanas"], sections=sections) == "meat"
    assert (
        library.protein_of(["atum em lata"], sections=sections) == "fish"
    )  # the words still hold where the shelf says nothing


def test_recipes_in_reads_a_folder():
    found, broken = library.recipes_in("Pratos")
    assert {r["name"]: r["protein"] for r in found} == {"Bacalhau com natas": "fish", "Frango assado": "meat"}
    assert found[0]["id"] == "Pratos/Bacalhau com natas" and broken == []


def test_an_unreadable_recipe_is_left_out(library_dir):
    (library_dir / "Pratos" / "Frango assado.cook").chmod(0)
    found, broken = library.recipes_in("Pratos")
    assert broken == ["Pratos/Frango assado"] and [r["name"] for r in found] == ["Bacalhau com natas"]


def test_page_links_the_site():
    assert library.page("Pratos/Bacalhau com natas") == "https://recipes.test/recipe/Pratos/Bacalhau%20com%20natas.html"


@pytest.mark.parametrize(
    "query, held",
    [
        ("salmão", True),
        ("SALMAO", True),
        ("salmon", True),
        ("salmões", True),
        ("salt", True),
        ("sal salmon", True),
        ("sal frango", False),
        ("lombo", True),
        ("lagosta", False),
    ],
)
def test_a_dish_holds_a_food_in_any_form_the_dictionary_knows(query, held):
    dish = {"name": "Peixe no forno", "ingredients": ["lombos de salmão", "sal grosso"]}
    assert library.holds(dish, query, WORDS) == held


@pytest.mark.parametrize(
    "query, fixed",
    [
        ("esparguette", "esparguete"),
        ("sallmão", "salmão"),
        ("salmon esparguette", "salmon esparguete"),
        ("salmão", None),
        ("salmâo", None),  # nothing to correct: accents are ignored anyway
        ("lagosta", None),  # nothing close: a food the library_dir lacks, not a typo
        ("esparguette lagosta", None),
    ],
)
def test_a_misspelt_word_is_corrected_to_the_closest_known_one(query, fixed):
    assert library.corrected(query, WORDS, DISHES) == fixed


def test_sal_is_not_salmao():
    assert not library.holds({"name": "Peixe", "ingredients": ["salmão"]}, "sal", WORDS)


def test_an_aisle_section_counts_whatever_its_case(library_dir):
    (library_dir / "config").mkdir(exist_ok=True)
    (library_dir / "config" / "aisle.conf").write_text("[Talho]\nbifanas\n")
    (library_dir / "Pratos" / "Bifanas no pão.cook").write_text("---\nservings: 2\n---\n\n@bifanas{2}.\n\nGrelhar.\n")
    found, _ = library.recipes_in("Pratos")
    assert next(d for d in found if d["name"] == "Bifanas no pão")["protein"] == "meat"
