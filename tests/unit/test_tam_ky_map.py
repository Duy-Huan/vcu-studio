"""One connected Tam Kỳ: every location has a zone, and places in a zone share landmarks that tie them together."""

from pathlib import Path

from vcu_studio.core.models import WorldBible
from vcu_studio.engines import image_gen
from vcu_studio.engines import tam_ky_map as tk

BIBLE = WorldBible.model_validate_json((Path(__file__).parents[2] / "data" / "world_bible.json").read_text("utf-8"))


def _scenes() -> dict[str, image_gen.ImageRequest]:
    return {r.id: r for r in image_gen.build_requests(BIBLE, only="scenes", season="winter")}


def test_every_location_of_the_universe_is_on_the_map() -> None:
    ids = {loc.id for loc in BIBLE.locations}
    assert set(image_gen.SCENE_PROMPTS) | set(tk.PLACES) == ids
    assert not set(image_gen.SCENE_PROMPTS) & set(tk.PLACES)  # approved pictures keep their prompts
    assert {tk.zone_of(i) for i in ids} == set(tk.ZONES)


def test_new_places_are_described_in_english_without_lettering() -> None:
    for loc_id, place in tk.PLACES.items():
        assert place.prompt.isascii(), loc_id
        assert len(place.prompt) > 150, loc_id
        assert '"' not in place.prompt, loc_id  # quoted words become garbled signs


def test_original_village_prompts_are_untouched() -> None:
    prompt = _scenes()["quan_tra_da_dau_ngo"].prompt
    assert image_gen.SCENE_PROMPTS["quan_tra_da_dau_ngo"] in prompt and image_gen.HUONG_TRA_LOOK in prompt


def test_each_zone_has_its_own_look_and_a_landmark_shared_across_zones() -> None:
    scenes = _scenes()
    for loc_id in tk.PLACES:
        zone = tk.ZONES[tk.zone_of(loc_id)]
        request = scenes[loc_id]
        assert zone.look in request.prompt and zone.negative == request.negative, loc_id
        assert image_gen.HUONG_TRA_LOOK not in request.prompt, loc_id
        assert ("sua" in request.prompt.lower()) or not zone.outdoor, loc_id  # the village grove is always in sight
        assert (image_gen.SEASON_LOOK["winter"] in request.prompt) == zone.village_season, loc_id
    for landmark in (tk.RIVER, tk.BRIDGE):
        assert len({tk.zone_of(i) for i in tk.PLACES if landmark in scenes[i].prompt}) >= 1, landmark
    shared = {tk.zone_of(i) for i in tk.PLACES if any(m in scenes[i].prompt for m in (tk.GROVE, tk.RIVER, tk.BRIDGE))}
    assert shared >= {"village_edge", "boundary_river", "new_city", "city_interior"}
    assert not any("tower" in scenes[i].prompt.split(tk.NO_TEXT)[0] for i in tk.PLACES)  # never drawn the same twice


def test_neighbours_are_real_places_and_the_map_is_connected() -> None:
    ids = {loc.id for loc in BIBLE.locations}
    graph: dict[str, set[str]] = {i: set() for i in ids}
    for a, b in tk.LINKS:
        assert a in ids and b in ids, (a, b)
        graph[a].add(b)
        graph[b].add(a)
    seen, queue = set(), ["quan_tra_da_dau_ngo"]
    while queue:
        node = queue.pop()
        if node not in seen:
            seen.add(node)
            queue.extend(graph[node])
    assert seen == ids, ids - seen


def test_map_document_lists_every_place() -> None:
    text = (Path(__file__).parents[2] / "docs" / "story" / "tam-ky-map.md").read_text("utf-8")
    assert all(f"`{loc.id}`" in text for loc in BIBLE.locations)
    assert text == tk.map_markdown({loc.id: loc.name for loc in BIBLE.locations})
