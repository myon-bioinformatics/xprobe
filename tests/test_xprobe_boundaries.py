"""Boundary inputs for search_text / search_files limits and run_cases case validation."""
import pytest
import xprobe


@pytest.mark.parametrize('text,pattern,count', [
    ('', 'x', 0), ('日本日本', '日本', 2), ('aaaa', 'aa', 2),
    ('\x00PH0\x00', '\x00', 2), ('x\r\nx\nx', 'x', 3), ('🙂🙂', '🙂', 2)])
def test_search_input_matrix(text, pattern, count):
    assert len(xprobe.search_text(text, pattern)) == count


@pytest.mark.parametrize('value', [0, -1, True, None, '10', 1.5])
def test_file_limits_reject_invalid_values(tmp_path, value):
    with pytest.raises(ValueError):
        xprobe.search_files(tmp_path, 'x', max_bytes=value)
    with pytest.raises(ValueError):
        xprobe.search_files(tmp_path, 'x', max_matches=value)


@pytest.mark.parametrize('size,skipped', [(3, False), (4, True)])
def test_exact_byte_boundary(tmp_path, size, skipped):
    (tmp_path / 'a').write_bytes(b'x' * size)
    report = xprobe.search_files(tmp_path, 'x', max_bytes=3)
    assert bool(report['skipped']) is skipped
    assert bool(report['matches']) is not skipped


@pytest.mark.parametrize('case', [None, {}, {'name': 'a', 'value': 1},
    {'name': 'a', 'value': 1, 'expected': 1, 'raises': ValueError}])
def test_malformed_cases_do_not_execute(case):
    def forbidden(value):
        pytest.fail('invalid cases executed the target')
    with pytest.raises(ValueError):
        xprobe.run_cases(forbidden, [case])


def test_duplicate_names_rejected():
    case = {'name': 'n', 'value': 1, 'expected': 1}
    with pytest.raises(ValueError):
        xprobe.run_cases(int, [case, case])


def test_empty_cases_and_exception_subclass():
    assert xprobe.run_cases(int, []) == {'passed': True, 'results': []}
    assert xprobe.run_cases(int, [{'name': 'bad', 'value': None,
                                  'raises': Exception}])['passed']
    with pytest.raises(TypeError):
        xprobe.run_cases(None, [])


def test_walk_error_is_not_silent(tmp_path, monkeypatch):
    def failed_walk(root, *, followlinks, onerror):
        onerror(PermissionError(13, 'denied', str(tmp_path / 'sub')))
        return iter(())
    monkeypatch.setattr(xprobe.os, 'walk', failed_walk)
    report = xprobe.search_files(tmp_path, 'hit')
    assert report['errors'][0]['reason'] == 'PermissionError'


def test_hidden_directory_and_symlink_directory(tmp_path):
    target = tmp_path / 'dir'
    target.mkdir()
    (target / 'a').write_text('hit', encoding='utf-8')
    link = tmp_path / 'alias'
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip('symlinks unavailable')
    assert [m['path'] for m in xprobe.search_files(tmp_path, 'hit')['matches']] == ['dir/a']


def test_encoding_and_text_type(tmp_path):
    (tmp_path / 'latin').write_bytes(b'caf\xe9')
    assert xprobe.search_files(tmp_path, 'café', encoding='latin-1')['matches']
    with pytest.raises(LookupError):
        xprobe.search_files(tmp_path, 'x', encoding='unknown-codec')
    with pytest.raises(TypeError):
        xprobe.search_text(b'x', 'x')


@pytest.mark.parametrize("before,after,semantic_equal", [
    ('{"k":"が"}', '{"k":"か\u3099"}', False),
    ('{"k":"カ"}', '{"k":"ｶ"}', False),
    ('{"k":"葛\U000e0100"}', '{"k":"葛"}', False),
    ('{"k":"👩\u200d💻"}', '{"k":"👩💻"}', False),
    ('{"k":"あ","n":1.0}', r'{"k":"\u3042","n":1.0}', True),
    ('{"k":"あ","n":1.0}', '{"k":"あ","n":1e0}', True),
    ('{"k":"あ","n":1.0}', '{"n":1.0, "k":"あ"}', True),
    ('{\r\n"k":"あ"\r\n}', '{"k":"あ"}', True),
])
def test_exact_wire_mutation_distinguishes_semantic_equivalence(before, after, semantic_equal):
    import json

    assert (json.loads(before) == json.loads(after)) is semantic_equal
    raw = before.encode("utf-8")
    exact = xprobe.probe_reference_mutations(
        before, replacements=[(before, after)], check=lambda value: value.encode("utf-8") == raw,
    )
    assert exact["passed"] and exact["detected"] == 1
    assert exact["all_candidates_selected"] and exact["errors"] == 0
    semantic = xprobe.probe_reference_mutations(
        before, replacements=[(before, after)], check=lambda value: json.loads(value) == json.loads(before),
    )
    assert semantic["passed"] is (not semantic_equal)
    assert semantic["survived"] == int(semantic_equal)
    assert semantic["errors"] == 0

def test_reference_mutation_reuses_rule_byte_lengths_with_overlapping_sites():
    source = "日日日"
    context = {"source": source, "replacements": [("日日", "😀😀")],
               "seed": 42, "count": 2, "max_bytes": 11}
    observations = []

    def check(value):
        observations.append(value)
        return value == source

    report = xprobe.probe_reference_mutations(**context, check=check)
    xprobe.verify_reference_mutation_receipt(report, context=context)
    assert report["passed"] and report["candidate_total"] == 2
    assert {trial["offset"] for trial in report["mutations"]} == {0, 1}
    assert observations[0] == source
    assert set(observations[1:]) == {"😀😀日", "日😀😀"}
    assert len(observations) == 3
    observations.clear()
    with pytest.raises(ValueError, match="mutant exceeds byte limit"):
        xprobe.probe_reference_mutations(**{**context, "max_bytes": 10}, check=check)
    assert not observations

    # An absent literal has no mutant, even if its hypothetical output
    # would exceed the byte limit. Do not turn missing evidence into an error.
    absent = {**context, "replacements": [("本", "😀😀")], "max_bytes": 9}
    report = xprobe.probe_reference_mutations(**absent, check=check)
    xprobe.verify_reference_mutation_receipt(report, context=absent)
    assert report["status"] == "missing_reference"
    assert report["candidate_total"] == report["selected_count"] == 0
    assert not report["passed"] and observations == [source]


def test_reference_mutation_rule_order_and_late_duplicates():
    source = "a 日"
    rules = [["a", "b"], ("日", "本"), ("a", "c")]
    context = {"source": source, "replacements": rules, "seed": 193, "count": 3}
    report = xprobe.probe_reference_mutations(**context, check=lambda value: value == source)
    xprobe.verify_reference_mutation_receipt(report, context=context)
    assert report["passed"]
    assert {(row["rule"], row["offset"]) for row in report["mutations"]} == {
        (0, 0), (1, 2), (2, 0)}
    missing = [(f"absent_{i}", "new") for i in range(1000)]
    absent = {**context, "replacements": missing + rules}
    observations = []

    def check(value):
        observations.append(value)
        return value == source

    report = xprobe.probe_reference_mutations(**absent, check=check)
    xprobe.verify_reference_mutation_receipt(report, context=absent)
    assert report["missing_rules"] == list(range(1000))
    assert report["candidate_total"] == 3 and report["selected_count"] == 0
    assert not report["passed"] and observations == [source]
    observations.clear()
    with pytest.raises(ValueError, match="invalid or duplicate replacement pair"):
        xprobe.probe_reference_mutations(
            **{**absent, "replacements": missing + rules + [list(missing[0])]}, check=check)
    assert not observations


def test_reference_mutation_accepts_unhashable_string_subclasses():
    class Text(str):
        __hash__ = None

    context = {"source": "ab", "replacements": [("a", "z"), (Text("b"), "y")],
               "seed": 193, "count": 2}
    report = xprobe.probe_reference_mutations(**context, check=lambda value: value == "ab")
    xprobe.verify_reference_mutation_receipt(report, context=context)
    assert report["passed"]
    with pytest.raises(ValueError, match="invalid or duplicate replacement pair"):
        xprobe.probe_reference_mutations(
            **{**context, "replacements": context["replacements"] + [("b", "y")]},
            check=lambda value: pytest.fail("invalid plan observed"))
