from codehealth.analysis import compare_file, matching_test_file
from codehealth.analyzer import PythonAnalyzer
from codehealth.config import Thresholds, load_settings
from codehealth.models import SmellKind
from codehealth.protocols import Commit, FileChange
from tests import samples
from tests.conftest import Repo
from tests.fakes import FakeCache, FakeHistory


def health(source: str, path: str = "pkg/mod.py"):
    return PythonAnalyzer().analyze(path, source, Thresholds())


# ---- compare_file: the delta rules ----------------------------------------------------------


def test_worse_score_fails_and_names_the_function():
    delta = compare_file(
        "pkg/mod.py",
        None,
        "modified",
        health(samples.NESTED),
        health(samples.NESTED_WORSE),
        Thresholds().model_dump(),
        detail=True,
    )
    assert delta.verdict == "fail"
    assert [(s.kind, s.function, s.value) for s in delta.smells_worse] == [(SmellKind.DEEP_NESTING, "parse", 6)]
    assert ("parse", "nesting", 5, 6) in {(f.function, f.metric, f.before, f.after) for f in delta.functions_worse}


def test_same_content_passes():
    h = health(samples.NESTED)
    assert compare_file("m.py", None, "modified", h, h, Thresholds().model_dump(), False).verdict == "pass"


def test_fixing_a_smell_passes_and_reports_the_fix():
    delta = compare_file(
        "m.py", None, "modified", health(samples.NESTED), health(samples.CLEAN), Thresholds().model_dump(), False
    )
    assert delta.verdict == "pass"
    assert [s.kind for s in delta.smells_fixed] == [SmellKind.DEEP_NESTING]


def test_existing_smell_worse_within_band_warns():
    t = Thresholds(nesting=3)  # nesting 5 -> red at 4.5, so compare 3 -> 4 (both warn)
    three = "def f(x):\n    for a in x:\n        for b in a:\n            if b:\n                pass\n"
    four = "def f(x):\n    for a in x:\n        for b in a:\n            if b:\n                while b:\n                    b -= 1\n"
    before = PythonAnalyzer().analyze("m.py", three, t)
    after = PythonAnalyzer().analyze("m.py", four, t)
    delta = compare_file("m.py", None, "modified", before, after, t.model_dump(), False)
    assert before.score == after.score
    assert delta.verdict == "warn"


def test_new_file_with_red_smell_fails_and_clean_new_file_passes():
    t = Thresholds().model_dump()
    assert compare_file("n.py", None, "added", None, health(samples.NESTED_WORSE), t, False).verdict == "fail"
    assert compare_file("n.py", None, "added", None, health(samples.NESTED), t, False).verdict == "warn"
    assert compare_file("n.py", None, "added", None, health(samples.CLEAN), t, False).verdict == "pass"


def test_deleted_file_passes():
    assert (
        compare_file(
            "m.py", None, "deleted", health(samples.NESTED_WORSE), None, Thresholds().model_dump(), False
        ).verdict
        == "pass"
    )


def test_new_syntax_error_fails():
    delta = compare_file(
        "m.py", None, "modified", health(samples.CLEAN), health("def x(:\n"), Thresholds().model_dump(), False
    )
    assert delta.verdict == "fail"


# ---- hotspots and coupling over a fake history ---------------------------------------------


def commit(sha: str, *paths: str, renames: dict[str, str] | None = None) -> Commit:
    renames = renames or {}
    return Commit(sha, 0, [FileChange(p, renames.get(p), 1, 1) for p in paths])


def service_over(history: FakeHistory, tmp_path, **overrides):
    from codehealth.analysis import CodeHealth

    return CodeHealth(
        repo="r",
        settings=load_settings(tmp_path, **overrides),
        history=history,
        analyzer=PythonAnalyzer(),
        cache=FakeCache(),
    )


def test_hotspot_rank_is_frequency_times_unhealth(tmp_path):
    files = {"hot.py": samples.NESTED_WORSE, "calm.py": samples.NESTED_WORSE, "clean.py": samples.CLEAN}
    commits = [commit(f"c{i}", "hot.py", "clean.py") for i in range(4)] + [commit("c9", "calm.py")]
    result = service_over(FakeHistory(files, commits), tmp_path).hotspots()
    ranks = {h.path: h.rank for h in result.hotspots}
    assert result.hotspots[0].path == "hot.py"
    assert ranks["clean.py"] == 0.0
    hot_unhealth = 10 - result.hotspots[0].health
    assert ranks["hot.py"] == round(hot_unhealth, 2)
    assert ranks["calm.py"] == round(0.25 * hot_unhealth, 2)


def test_hotspots_follow_renames_and_skip_bulk_commits(tmp_path):
    files = {"new.py": samples.NESTED}
    commits = [
        commit("c3", "new.py", renames={"new.py": "old.py"}),
        commit("c2", *[f"f{i}.py" for i in range(31)], "old.py"),
        commit("c1", "old.py"),
    ]
    result = service_over(FakeHistory(files, commits), tmp_path).hotspots()
    assert result.bulk_commits_skipped == 1
    assert [(h.path, h.commits) for h in result.hotspots] == [("new.py", 2)]


def test_hotspot_trend_compares_with_window_start(tmp_path):
    history = FakeHistory({"m.py": samples.NESTED_WORSE}, [commit("c1", "m.py")], start={"m.py": samples.CLEAN})
    (spot,) = service_over(history, tmp_path).hotspots().hotspots
    assert (spot.trend, spot.health_at_start) == ("down", 10.0)


def test_coupling_percent_and_threshold(tmp_path):
    files = {p: "x = 1\n" for p in ("src/pkg/a.py", "src/pkg/b.py", "src/pkg/c.py", "tests/test_a.py")}
    commits = [commit(f"ab{i}", "src/pkg/a.py", "src/pkg/b.py") for i in range(5)]
    commits += [commit(f"a{i}", "src/pkg/a.py", "tests/test_a.py") for i in range(5)]
    commits += [commit("c", "src/pkg/c.py", "src/pkg/a.py")]
    result = service_over(FakeHistory(files, commits), tmp_path).coupling()
    pair = {(p.a, p.b): p for p in result.pairs}
    ab = pair[("src/pkg/a.py", "src/pkg/b.py")]
    assert (ab.shared_commits, ab.commits_a, ab.commits_b, ab.percent) == (5, 11, 5, 62.5)
    assert ("src/pkg/a.py", "src/pkg/c.py") not in pair  # one shared commit, under min_shared
    missing = {m.source: m for m in result.changed_without_tests}
    assert (missing["src/pkg/a.py"].test, missing["src/pkg/a.py"].commits_without_test) == ("tests/test_a.py", 6)
    assert missing["src/pkg/b.py"].test is None


def test_matching_test_file_prefers_the_closest_folder():
    files = {"tests/unit/pkg/test_a.py", "tests/other/test_a.py"}
    assert matching_test_file("src/pkg/a.py", files) == "tests/unit/pkg/test_a.py"
    assert matching_test_file("src/pkg/zzz.py", files) is None
    assert matching_test_file("pkg/_a.py", files) is not None


# ---- against a real git repo ----------------------------------------------------------------


def test_delta_on_worktree_catches_a_worsened_function(repo: Repo):
    repo.commit({"pkg/mod.py": samples.NESTED, "pkg/ok.py": samples.CLEAN})
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("pkg/mod.py", samples.NESTED_WORSE)
    result = repo.service().delta()
    assert result.base_label == "merge-base of HEAD and main"
    assert result.verdict == "fail"
    assert [(f.path, f.verdict) for f in result.files] == [("pkg/mod.py", "fail")]


def test_delta_staged_ignores_unstaged_edits(repo: Repo):
    repo.commit({"pkg/mod.py": samples.NESTED, "pkg/b.py": samples.CLEAN})
    repo.write("pkg/b.py", samples.CLEAN + "\n\ndef extra():\n    return 1\n")
    repo.git("add", "pkg/b.py")
    repo.write("pkg/mod.py", samples.NESTED_WORSE)
    result = repo.service().delta(target="staged")
    assert [(f.path, f.verdict) for f in result.files] == [("pkg/b.py", "pass")]


def test_delta_between_refs_and_renames(repo: Repo):
    base = repo.commit({"pkg/mod.py": samples.NESTED})
    repo.git("mv", "pkg/mod.py", "pkg/parse.py")
    repo.write("pkg/parse.py", samples.NESTED_WORSE)
    head = repo.commit({})
    result = repo.service().delta(base=base, target=head)
    (f,) = result.files
    assert (f.status, f.old_path, f.path, f.verdict) == ("renamed", "pkg/mod.py", "pkg/parse.py", "fail")


def test_review_uses_cache_on_second_run(repo: Repo):
    repo.commit({"a.py": samples.NESTED, "b.py": samples.CLEAN})
    cache = FakeCache()
    service = repo.service(cache=cache)
    first = service.review()
    second = service.review()
    assert first.files[0].path == "a.py" and first.bands == {"green": 2, "yellow": 0, "red": 0}
    assert cache.hits == 2 and second == first


def test_review_paths_and_ref(repo: Repo):
    old = repo.commit({"src/pkg/a.py": samples.NESTED, "src/pkg/b.py": samples.CLEAN, "other.py": samples.CLEAN})
    repo.commit({"src/pkg/a.py": samples.CLEAN})
    service = repo.service()
    assert {f.path for f in service.review(["src/pkg"]).files} == {"src/pkg/a.py", "src/pkg/b.py"}
    assert {f.path for f in service.review(["**/b.py"]).files} == {"src/pkg/b.py"}
    then = {f.path: f.score for f in service.review(["src/pkg/a.py"], ref=old).files}
    assert then == {"src/pkg/a.py": 9.0}


def test_config_from_pyproject_changes_thresholds_and_exclude(repo: Repo):
    repo.commit(
        {
            "pyproject.toml": '[tool.codehealth]\nexclude = ["legacy/**"]\n[tool.codehealth.thresholds]\nnesting = 6\n',
            "pkg/mod.py": samples.NESTED,
            "legacy/old.py": samples.NESTED_WORSE,
        }
    )
    result = repo.service().review()
    assert [(f.path, f.score) for f in result.files] == [("pkg/mod.py", 10.0)]
    assert result.thresholds["nesting"] == 6


def test_real_repo_hotspots_and_coupling(repo: Repo):
    for _ in range(5):
        repo.commit({"src/app/core.py": samples.NESTED + f"\n# {repo.clock}\n", "src/app/io.py": f"x = {repo.clock}\n"})
    repo.commit({"src/app/io.py": "x = 0\n"})
    service = repo.service()
    spots = service.hotspots(since="10 years ago")
    assert spots.hotspots[0].path == "src/app/core.py" and spots.hotspots[0].commits == 5
    assert spots.commits_analysed == 6
    pairs = service.coupling(since="10 years ago").pairs
    assert [(p.a, p.b, p.shared_commits) for p in pairs] == [("src/app/core.py", "src/app/io.py", 5)]


# ---- duplicate blocks in the delta ------------------------------------------------------------

HELPER = """
def total(items, factor):
    acc = 0
    for item in items:
        acc += item
    acc = acc * factor
    print(acc)
    record(acc)
    return acc
"""

COPIED = """
def invoice_total(lines, rate):
    s = 0
    for line in lines:
        s += line
    s = s * rate
    print(s)
    record(s)
    return s
"""


def test_delta_warns_on_a_copied_helper_and_names_the_original(repo: Repo):
    repo.commit({"pkg/util.py": HELPER, "pkg/billing.py": samples.CLEAN})
    repo.write("pkg/billing.py", samples.CLEAN + COPIED)
    result = repo.service().delta(base="HEAD")
    (f,) = result.files
    assert f.verdict == "warn" and f.score_after == f.score_before == 10.0
    (dup,) = f.duplicates_added
    assert (dup.function, dup.other_path, dup.other_line) == ("invoice_total", "pkg/util.py", 3)
    assert "copy `pkg/util.py:3`" in result.summary


def test_delta_ignores_moved_and_existing_copies(repo: Repo):
    repo.commit({"pkg/util.py": HELPER, "pkg/old.py": COPIED, "pkg/billing.py": samples.CLEAN})
    repo.write("pkg/billing.py", samples.CLEAN + "\n\ndef extra():\n    return 1\n")  # old copies stay
    repo.git("mv", "pkg/old.py", "pkg/moved.py")
    repo.write("pkg/util.py", "")  # the helper moves to a new file
    repo.write("pkg/helpers.py", HELPER)
    result = repo.service().delta(base="HEAD")
    assert all(f.duplicates_added == [] for f in result.files)
    assert result.verdict == "pass"


def test_delta_duplicate_check_can_be_turned_off(repo: Repo):
    repo.commit({"pkg/util.py": HELPER, "pkg/billing.py": samples.CLEAN})
    repo.write("pkg/billing.py", samples.CLEAN + COPIED)
    result = repo.service(thresholds={"duplicate_statements": 0}).delta(base="HEAD")
    assert [(f.duplicates_added, f.verdict) for f in result.files] == [([], "pass")]


def test_a_copy_inside_the_same_file_reports_only_the_new_one(repo: Repo):
    repo.commit({"pkg/util.py": HELPER})
    repo.write("pkg/util.py", HELPER + COPIED)
    (f,) = repo.service().delta(base="HEAD").files
    assert [(d.function, d.other_line) for d in f.duplicates_added] == [("invoice_total", 3)]
