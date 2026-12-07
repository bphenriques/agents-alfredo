from cookidoo_api.types import (
    CookidooAdditionalItem,
    CookidooCalendarDay,
    CookidooCalendarDayRecipe,
    CookidooCategory,
    CookidooIngredient,
    CookidooRecipeStep,
    CookidooRecipeStepGroup,
    CookidooShoppingRecipeDetails,
)

from cookidoo import adapter


def test_the_adapter_reads_cookidoo_api_s_real_types():
    """The contract with cookidoo-api: a renamed field in a new version fails this, not the daily sync."""
    details = CookidooShoppingRecipeDetails(
        id="r20307",
        name="Lasanha de atum",
        url="https://cookidoo.pt/recipes/recipe/pt-PT/r20307",
        thumbnail=None,
        image="https://assets.test/lasanha",
        difficulty="easy",
        notes=[],
        collections=[],
        nutrition_groups=[],
        categories=[CookidooCategory(id="c1", name="Pratos de peixe e marisco", notes="")],
        utensils=["forno"],
        serving_size=6,
        active_time=2100,
        total_time=3600,
        ingredients=[CookidooIngredient(id="i1", name="queijo da Ilha", description="100 g")],
        step_groups=[
            CookidooRecipeStepGroup(title="Molho", recipe_steps=[CookidooRecipeStep(title="", formatted_text="Rale.")])
        ],
    )
    assert adapter.recipe_of(details) == {
        "id": "r20307",
        "name": "Lasanha de atum",
        "url": "https://cookidoo.pt/recipes/recipe/pt-PT/r20307",
        "image": "https://assets.test/lasanha",
        "servings": 6,
        "minutes": 60,
        "active": 35,
        "difficulty": "easy",
        "categories": ["Pratos de peixe e marisco"],
        "ingredients": [{"name": "queijo da Ilha", "amount": "100 g"}],
        "steps": [{"title": "Molho", "texts": ["Rale."]}],
        "notes": [],
        "utensils": ["forno"],
    }
    day = CookidooCalendarDay(
        id="2026-10-26",
        title="",
        recipes=[
            CookidooCalendarDayRecipe(
                id="r20307",
                name="Lasanha de atum",
                total_time=3600,
                thumbnail=None,
                image=None,
                url="https://cookidoo.test/r20307",
            )
        ],
    )
    assert adapter.day_of(day) == (
        "2026-10-26",
        [{"id": "r20307", "name": "Lasanha de atum", "url": "https://cookidoo.test/r20307"}],
    )
    assert adapter.item_of(CookidooAdditionalItem(id="i1", name="cebola 3", is_owned=True)) == ("i1", "cebola 3", True)
