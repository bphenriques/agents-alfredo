import pytest

from cookidoo import library

from .conftest import LASANHA


@pytest.mark.parametrize(
    "categories, folder",
    [  # combinations from the household's collection
        (["Pratos de peixe e marisco"], "Pratos"),
        (["Bolos e biscoitos"], "Sobremesas"),
        (["Molhos, temperos e patês", "Básicos"], "Molhos"),
        (["Sopas", "Pratos de carne"], "Sopas"),
        (["Salgados, tartes e pizas", "Snacks e aperitivos", "Para os mais novos"], "Pratos"),
        (["Snacks e aperitivos", "Acompanhamentos"], "Acompanhamentos"),
        (["Básicos", "Acompanhamentos"], "Acompanhamentos"),
        (["Básicos", "Pequeno-almoço"], "Bases"),
        (["Bebidas"], "Bebidas"),
        (["Pães"], "Pequeno-almoço"),
        (["Novidades"], None),
    ],
)
def test_a_new_copy_goes_to_its_category_s_folder(categories, folder):
    assert library.folder_of(categories) == folder


def test_two_cookidoo_recipes_of_one_name_both_get_a_copy(library_dir):
    other = {**LASANHA, "id": "r1"}
    assert library.apply([LASANHA, other], {}) == ["Pratos/Lasanha de atum: nova", "Pratos/Lasanha de atum (r1): nova"]
    assert library.apply([LASANHA, other], {}) == [
        "Pratos/Lasanha de atum: sem alterações",
        "Pratos/Lasanha de atum (r1): sem alterações",
    ]


def test_a_copy_of_an_unknown_category_goes_to_pratos_and_says_so(library_dir):
    assert library.apply([{**LASANHA, "categories": ["Novidades"]}], {}) == [
        "Pratos/Lasanha de atum: nova (categoria Novidades sem pasta, ficou em Pratos)"
    ]


def test_cookidoo_recipe_becomes_valid_cooklang():
    text = library.to_cook(LASANHA, ["cookidoo"])
    parsed = library.read(text=text)
    meta = parsed["metadata"]["map"]
    assert meta["tags"] == ["cookidoo"] and "course" not in meta and meta["servings"] == 6 and meta["time"] == 60
    assert meta["time.prep"] == 35 and meta["difficulty"] == "easy"
    assert meta["cookidoo"] == "r20307"
    assert [i["name"] for i in parsed["ingredients"]] == [
        "queijo da Ilha",
        "alho",
        "fermento p/ bolos",
        "sal",
        "atum em lata",
    ]
    assert "@alho{3%dentes}" in text and "@fermento p/ bolos{1.5%c. chá}" in text and "@sal{}(q.b.)" in text
    assert "<nobr>" not in text and "& sirva a 180°C" in text and "> Utensílios: forno, pirex" in text


def test_cookidoo_s_terms_become_the_library_s():
    meta = library.read(text=library.to_cook({**LASANHA, "difficulty": "advanced", "servings": 750, "active": 60}, []))[
        "metadata"
    ]["map"]
    assert (
        meta["difficulty"] == "hard" and "servings" not in meta and "time.prep" not in meta
    )  # a yield in grams, all active


def test_sync_creates_then_changes_nothing(library_dir):
    assert library.apply([LASANHA], {"r20307": b"jpeg"}) == ["Pratos/Lasanha de atum: nova"]
    before = {p: p.stat().st_mtime_ns for p in library_dir.rglob("*")}
    assert library.apply([LASANHA], {"r20307": b"jpeg"}) == ["Pratos/Lasanha de atum: sem alterações"]
    assert {p: p.stat().st_mtime_ns for p in library_dir.rglob("*")} == before
    assert (library_dir / "Pratos" / "Lasanha de atum.jpg").read_bytes() == b"jpeg"


def test_sync_follows_cookidoo_but_keeps_your_folder_and_tags(library_dir):
    library.apply([LASANHA], {})
    (library_dir / "Bebé").mkdir()
    path = (library_dir / "Pratos" / "Lasanha de atum.cook").rename(library_dir / "Bebé" / "Lasanha de atum.cook")
    path.write_text(path.read_text().replace('["cookidoo"]', '["cookidoo", "favorita"]'))
    assert library.apply([{**LASANHA, "servings": 4}], {}) == ["Bebé/Lasanha de atum: atualizada"]
    meta = library.read(path)["metadata"]["map"]
    assert meta["servings"] == 4 and meta["tags"] == ["cookidoo", "favorita"]
    assert not (library_dir / "Pratos" / "Lasanha de atum.cook").exists()


def test_a_copy_left_out_of_the_collection_stays_and_is_reported(library_dir):
    library.apply([LASANHA], {})
    assert library.apply([], {}) == ["Pratos/Lasanha de atum: já não está na coleção, a cópia ficou"]
    assert (library_dir / "Pratos" / "Lasanha de atum.cook").exists()


def test_a_copy_from_before_the_cookidoo_field_is_recognised_and_gets_it(library_dir):
    path = library_dir / "Pratos" / "Lasanha de atum.cook"
    path.write_text(library.to_cook(LASANHA, ["cookidoo"]).replace('cookidoo: "r20307"\n', ""))
    assert library.apply([LASANHA], {}) == ["Pratos/Lasanha de atum: atualizada"]
    assert library.read(path)["metadata"]["map"]["cookidoo"] == "r20307"


def test_sync_never_touches_a_file_of_yours(library_dir):
    mine = library_dir / "Sobremesas" / "lasanha de atum.cook"  # in any folder, in any case
    mine.write_text(
        "---\nservings: 2\nsource: https://cookidoo.pt/recipes/recipe/pt-PT/r20307\n---\n\n@atum{1%lata}.\n\nMisturar.\n"
    )
    before = mine.read_text()
    assert library.apply([LASANHA], {}) == ["Lasanha de atum: já existe uma receita tua com este nome, não foi tocada"]
    assert mine.read_text() == before  # a Cookidoo link alone, without the cookidoo tag, does not make it a copy


def test_clean_leaves_only_prose():
    nasty = "= Título > @sal e #panela ~{5%min} -- comentário [- bloco -] {x} <b>negrito</b> &amp; fim"
    parsed = library.read(text=library.to_cook({**LASANHA, "steps": [{"title": "", "texts": [nasty]}]}, []))
    assert {i["name"] for i in parsed["ingredients"]} == {library.parts(i)[0] for i in LASANHA["ingredients"]}
    assert parsed["cookware"] == [] and parsed["timers"] == []
    assert "Título" in library.clean(nasty) and "negrito & fim" in library.clean(nasty)


def test_thermomix_symbols_become_words():
    assert (
        library.clean("cozinhe <nobr>8 min/120°C/\ue003/vel \ue002</nobr>.")
        == "cozinhe 8 min/120°C/sentido inverso/vel colher."
    )
    assert library.clean("amasse <nobr>2 min/\ue001</nobr>.") == "amasse 2 min/Amassar."
    assert library.clean("inicie o modo Amassar \ue001/2 min.") == "inicie o modo Amassar/2 min."
    assert library.clean("inicie o modo Arroz \ue00d .") == "inicie o modo Arroz."


@pytest.mark.parametrize(
    "name, amount, expected",
    [
        ("Dente de alho", "1", ("alho", "1", "dentes", "")),
        ("folhas de gelatina neutra", "4", ("gelatina neutra", "4", "folhas", "")),
        ("folhas de tomilho", "1 c. chá", ("tomilho", "1", "c. chá", "")),
        ("dentes de alho", "150 g", ("alho", "150", "g", "")),
        ("açúcar", "1 Tbsp", ("açúcar", "1", "c. sopa", "")),
        ("Cubos de gelo", "q.b.", ("cubos de gelo", "", "", "q.b.")),
    ],
)
def test_ingredients_take_the_library_s_names_and_units(name, amount, expected):
    assert library.parts({"name": name, "amount": amount}) == expected


def test_a_dotted_name_gets_its_own_photo(library_dir):
    library.apply([{**LASANHA, "id": "r1", "name": "Bolo 1.5 kg"}], {"r1": b"jpeg"})
    assert (library_dir / "Pratos" / "Bolo 1.5 kg.jpg").read_bytes() == b"jpeg" and not (
        library_dir / "Pratos" / "Bolo 1.jpg"
    ).exists()


def test_a_photo_of_yours_is_never_replaced(library_dir):
    (library_dir / "Pratos" / "Lasanha de atum.jpg").write_bytes(b"mine")
    library.apply([LASANHA], {"r20307": b"theirs"})
    assert (library_dir / "Pratos" / "Lasanha de atum.jpg").read_bytes() == b"mine"
    assert "image" not in library.read(library_dir / "Pratos" / "Lasanha de atum.cook")["metadata"]["map"]


def test_an_unreadable_file_is_not_taken_for_a_copy(library_dir):
    (library_dir / "Pratos" / "Frango assado.cook").chmod(0)
    assert library.apply([LASANHA], {}) == ["Pratos/Lasanha de atum: nova"]
