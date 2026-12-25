"""The AC-10 checker itself: it must reject wrong plans and accept right ones."""
from oc_brute import fewest_to_add, problems, strict_fewest_to_add
from oc_helpers import P, all_of, c, courses, credits_of, data, n_of
from oc_ways import Fill, lack_of, shorter_way, unnecessary


def two():
    return data(courses(4), [n_of(1, P(1, 2), True), n_of(1, P(1, 3), True)])


def test_ac10_checker_rejects_a_shared_course():
    assert problems(two(), [], P(1))
    assert problems(two(), [], P(1, 3)) == []
    assert problems(two(), P(1, 2), []) == []


def test_ac10_checker_rejects_double_use_hidden_behind_nothing_left():
    content = data(courses(4), [n_of(2, P(1, 2), True), n_of(2, P(1, 2, 3, 4), True)])
    assert problems(content, [], P(1, 2))
    assert problems(content, [], P(1, 2, 3, 4)) == []


def test_ac10_checker_accepts_nothing_left_to_add():
    content = data(courses(3), [n_of(2, P(1, 2, 3), True), n_of(2, P(1, 2, 3), True)])
    assert problems(content, [], P(1, 2, 3)) == []
    assert problems(content, [], P(1, 2))


def test_ac10_checker_keeps_all_of_courses():
    content = data(courses(3), [n_of(1, P(1, 2), True), all_of(P(1), True)])
    assert problems(content, [], P(1))
    assert problems(content, [], P(1, 2)) == []


def test_ac10_checker_overlaps():
    base = courses(6)
    base["P 1"]["overlaps"] = ["P 2"]
    content = data(base, [n_of(1, P(1, 4), True), n_of(1, P(2, 5), True)])
    assert problems(content, P(1, 2), [])
    assert problems(content, P(1, 2), P(5)) == []
    assert problems(content, [], P(1, 2))
    forced = data(base, [n_of(1, P(1), True), n_of(1, P(2), True)])
    assert problems(forced, [], P(1, 2)) == []


def test_ac10_checker_counts_the_fewest_courses():
    content = data(courses(8), [n_of(3, P(1, 2, 3, 4, 5), True),
                                n_of(2, P(1, 2, 3, 4, 5, 6, 7, 8), True)])
    assert fewest_to_add(content, []) == 5
    assert fewest_to_add(content, P(1, 2, 3, 6)) == 1
    assert fewest_to_add(data(courses(2), [n_of(2, P(1, 2), True),
                                           n_of(1, P(1), True)]), []) is None
    assert problems(data(courses(3), [credits_of(6, P(1, 2, 3), True)]), [], P(1))


def test_ac10_checker_counts_the_fewest_courses_with_overlaps():
    base = courses(5)
    base["P 1"]["overlaps"] = ["P 2", "P 3"]
    content = data(base, [n_of(3, P(1, 2, 3, 4), True), n_of(1, P(3, 5), True)])
    assert strict_fewest_to_add(content, P(1, 2, 3)) == 2
    assert strict_fewest_to_add(content, P(2, 3, 4, 5)) == 0
    forced = data(base, [n_of(2, P(1, 2), True)])
    assert strict_fewest_to_add(forced, []) is None
    # A choice that turns out badly: P 4 meets the first requirement but not the second.
    choice = data(courses(5), [n_of(1, P(4, 1), True), n_of(1, P(4), True)])
    assert strict_fewest_to_add(choice, []) == 2


def test_ac10_checker_wants_a_course_from_an_earlier_list_to_be_added():
    content = data(courses(3), [n_of(1, P(1, 2), True), n_of(1, P(1), True)])
    assert problems(content, [], P(1))
    assert problems(content, [], P(1, 2)) == []


# ---------------------------------------------------------------- the AC-26 model (oc_ways.py)

def test_ac26_model_finds_the_shorter_way():
    base = courses(5)
    base["P 1"] = c(5)
    content = data(base, [n_of(1, P(1, 2), True), credits_of(8, P(1, 3, 4, 5), True)])
    assert sorted(shorter_way(content, P(1), P(3, 4, 5))[1]) == P(2, 3)
    assert shorter_way(content, P(1), P(2, 3)) is None


def test_ac26_model_follows_today_s_order():
    base = {"S 1": c(1), "S 2": c(1), "S 3": c(1), "R 1": c(3)}
    content = data(base, [credits_of(3, ["R 1", "S 1", "S 2", "S 3"], True,
                                     suggested=["S 1", "S 2", "S 3"])])
    fill = Fill(content, [])
    assert [fill.longest(w)[0] for w in fill.ways()] == [("S 1", "S 2", "S 3")]
    content = data(courses(3), [n_of(1, P(1, 2), True), n_of(1, P(1), True)])
    fill = Fill(content, [])
    assert [list(fill.longest(w)[0]) for w in fill.ways()] == [P(1, 2)]


def test_ac26_model_names_unnecessary_courses():
    content = data(courses(4), [n_of(1, P(1, 2), True), n_of(1, P(3), True)])
    assert unnecessary(content, [], P(1, 2, 3)) == P(1, 2)
    assert unnecessary(content, [], P(1, 3)) == []
    assert unnecessary(content, [], P(1, 3, 4)) == P(4)
    base = courses(4)
    base["P 3"] = c(prereqs=[["P 4"]])
    assert unnecessary(data(base, content["degree"]["requirements"]), [], P(1, 3, 4)) == []
    same = data(courses(3), [n_of(2, P(1, 2, 3), True), n_of(2, P(1, 2, 3), True)])
    assert unnecessary(same, [], P(1, 2, 3)) == []


def short_major():
    """B wants 3 of P1, P3, P4, but the labeled all_of keeps P4, so B can get 2 at most."""
    return data(courses(5), [all_of(P(4), True), n_of(1, P(1, 2), True),
                             n_of(3, P(4, 1, 3), True)])


def test_ac26_model_compares_lack_before_the_number_of_courses():
    content = short_major()
    assert lack_of(content, P(1), P(3, 4)) == (0, 2)
    assert lack_of(content, P(1), P(2, 3, 4)) == (0, 1)
    assert shorter_way(content, P(1), P(3, 4))[1:] == (list(P(4, 2, 3)), (0, 1), (0, 2))
    assert shorter_way(content, P(1), P(2, 3, 4)) is None


def test_ac26_model_drops_unnecessary_courses_within_a_way():
    content = data(courses(4), [n_of(1, P(1, 2), True), n_of(1, P(3), True)])
    fill = Fill(content, [])
    every = fill.m.mask(P(1, 2, 3))
    assert fill.drop({}, every, frozenset(), tuple(P(1, 2, 3))) == tuple(P(1, 3))


def test_ac10_checker_wants_a_requirement_that_cannot_be_met_to_get_close():
    content = short_major()
    assert problems(content, [], P(4, 1, 2, 3)) == []
    # B could get 1 more: its own P3, or P1 once P2 is added for A.
    assert problems(content, [], P(4, 1))
    assert problems(content, [], P(4, 1, 3))
