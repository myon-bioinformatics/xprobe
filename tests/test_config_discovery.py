"""Raw search filters, the regression corpus and JUnit import (0.2). Configuration discovery moved to nvd_nist_known_vulns."""
import json, random, sys
from pathlib import Path

import pytest
import xprobe


from scripts.xprobe_support import load_vendored, xml_root


_cli_args = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
Command = _cli_args.Command
pytest_command = _cli_args.pytest_command
run_cli = _cli_args.run_cli
run_command = _cli_args.run_command

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'xprobe.py'


def test_glob_validation_and_raw_search_filters(tmp_path):
    (tmp_path / 'a.py').write_text('hit', encoding='utf-8')
    (tmp_path / 'b.md').write_text('hit', encoding='utf-8')
    assert [r['path'] for r in xprobe.search_files(tmp_path, 'hit', include=('*.py',))['matches']] == ['a.py']
    for include in ('*.py', [1], ['']):
        with pytest.raises((TypeError, ValueError)):
            xprobe.search_files(tmp_path, 'hit', include=include)


def test_retired_discovery_cli_and_corpus_cli(tmp_path):
    (tmp_path / '.env').write_text('PASSWORD=sentinel-secret', encoding='utf-8')
    # 🚚 No default mode and no retired spellings: the owner is nvd_nist_known_vulns.
    for argv in (('--root', tmp_path), ('--scan-config', '--root', tmp_path), ('--env-report',)):
        proc = run_cli(CLI, *argv, timeout=20)
        assert proc.returncode == 2 and proc.stdout == ''
        assert 'sentinel-secret' not in proc.stderr
    assert 'nvd_nist_known_vulns' in run_cli(CLI, '--root', tmp_path, timeout=20).stderr
    for name in ('inspect_text', 'scan_config', 'inspect_environment'):
        assert not hasattr(xprobe, name) and name not in xprobe.__all__
    corpus = run_cli(CLI, '--corpus', '--count', '3', '--seed', '7', '--format', 'jsonl', timeout=20)
    assert corpus.returncode == 0
    assert len(xprobe.corpus_from_json(corpus.stdout, jsonl=True)) == 3


def test_recorded_regressions_round_trip_dedupe_and_independence():
    rows = xprobe.known_bad_cases()
    assert {'invalid_sha', 'nul_placeholder', 'nul_fenced_code', 'windows_device'} <= {r['id'] for r in rows}
    extra = {'id': 'pytest-repro-17', 'category': 'regression', 'value': {'input': [None, '\0']},
             'reason': 'Recorded target failure; expectations stay with its regression test.'}
    merged = xprobe.merge_cases(rows, [extra], [extra])
    assert len(merged) == len(rows) + 1
    extra['value']['input'].append('changed')
    assert len(next(r for r in merged if r['id'] == extra['id'])['value']['input']) == 2
    for jsonl in (False, True):
        encoded = xprobe.corpus_to_json(merged, jsonl=jsonl)
        assert '\0' not in encoded
        assert xprobe.corpus_from_json(encoded, jsonl=jsonl) == merged
    rows[0]['reason'] = 'changed'
    assert xprobe.known_bad_cases()[0]['reason'] != 'changed'


def test_generation_determinism_and_no_global_rng():
    state = random.getstate()
    first = xprobe.generate_cases(seed=42, count=25)
    assert first == xprobe.generate_cases(seed=42, count=25)
    assert first != xprobe.generate_cases(seed=43, count=25)
    assert random.getstate() == state
    assert len({r['id'] for r in first}) == 25
    assert all(r['category'] == 'git' for r in xprobe.generate_cases(category='git'))
    assert xprobe.generate_cases(count=0) == []


@pytest.mark.parametrize('case', [None, {}, {'id': '', 'category': 'x', 'value': 1, 'reason': 'x'},
    {'id': 'a', 'category': 'x', 'value': float('nan'), 'reason': 'x'},
    {'id': 'a', 'category': 'x', 'value': (1, 2), 'reason': 'x'},
    {'id': 'a', 'category': 'x', 'value': {1: 2}, 'reason': 'x'}])
def test_bad_recorded_cases(case):
    with pytest.raises(ValueError):
        xprobe.merge_cases([case])


def test_corpus_conflicts_categories_and_nonfinite_json():
    case = xprobe.known_bad_cases()[0]
    with pytest.raises(ValueError):
        xprobe.merge_cases([case], [{**case, 'reason': 'different'}])
    for text in ('{}', '[NaN]', '[{"id":"a","id":"b"}]', '[{"id":"x","category":"x","reason":"x","value":1e999}]'):
        with pytest.raises(ValueError):
            xprobe.corpus_from_json(text)
    with pytest.raises(ValueError):
        xprobe.known_bad_cases('missing')
    for args in ({'seed': True}, {'count': -1}, {'count': True}, {'count': 10001}):
        with pytest.raises(ValueError):
            xprobe.generate_cases(**args)


def test_junit_failure_import_omits_logs_parameter_values_and_entities():
    xml = '''<testsuites><testsuite><testcase name="pass" />
    <testcase name="test_config[sentinel-secret]" classname="tests.config">
      <failure message="sentinel-secret">traceback sentinel-secret</failure>
      <system-out>sentinel-secret</system-out></testcase>
    <testcase name="test_error"><error /></testcase>
    <testcase name="skip"><skipped /></testcase></testsuite></testsuites>'''
    root = xml_root(xml)
    report = xprobe.cases_from_junit(root)
    assert len(report['cases']) == 2 and not report['truncated']
    assert 'sentinel-secret' not in xprobe.corpus_to_json(report['cases'])
    assert report['cases'][0]['value']['test'] == 'test_config'
    assert xprobe.cases_from_junit(root, max_cases=1)['truncated']
    assert not xprobe.cases_from_junit(xml_root('<testsuite/>'))['cases']
    for text in ('<!DOCTYPE testsuite [<!ENTITY x "secret">]><testsuite/>', '<other/>'):
        with pytest.raises(ValueError):
            xprobe.cases_from_junit(xml_root(text))
    with pytest.raises(ValueError):
        xml_root(xml, max_bytes=1)
    for raw in (b'xml', xml):
        with pytest.raises(TypeError):
            xprobe.cases_from_junit(raw)


def test_case_key_validation():
    case = xprobe.known_bad_cases()[0]
    with pytest.raises(ValueError):
        xprobe.merge_cases([{**case, 1: 'bad key'}])


def test_new_apis_standalone_vendor(tmp_path):
    import shutil
    shutil.copy(ROOT / 'xprobe.py', tmp_path / 'standalone.py')
    proc = run_command(Command((sys.executable, '-B', '-c',
        "import standalone as p; "
        "assert p.corpus_from_json(p.corpus_to_json(p.known_bad_cases())); "
        "from xml.etree.ElementTree import Element; assert p.cases_from_junit(Element('testsuite'))['cases'] == []")),
        cwd=tmp_path, timeout=20)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == ''


def test_junit_cli_invalid_xml_reports_no_contents(tmp_path):
    path = tmp_path / 'result.xml'
    path.write_text('<testsuite>sentinel-secret', encoding='utf-8')
    proc = run_cli(CLI, '--junit', path, timeout=20)
    assert proc.returncode == 2 and proc.stdout == ''
    failure = json.loads(proc.stderr)
    assert failure['ok'] is False and failure['code'] == 'invalid_input' and failure['exit'] == 2
    assert 'sentinel-secret' not in proc.stderr


def test_cross_repository_junit_sources_do_not_collide():
    xml = '<testsuite><testcase name="test_shared"><failure/></testcase></testsuite>'
    root = xml_root(xml)
    first = xprobe.cases_from_junit(root, repository='myon-bioinformatics/markdown',
                                   commit_sha='A' * 40, report_id='linux-py310')['cases']
    second = xprobe.cases_from_junit(root, repository='myon-bioinformatics/ascii_artist',
                                    commit_sha='b' * 40, report_id='linux-py310')['cases']
    other_job = xprobe.cases_from_junit(root, repository='myon-bioinformatics/markdown',
                                       commit_sha='a' * 40, report_id='windows-py312')['cases']
    merged = xprobe.merge_cases(first, second, other_job, first)
    assert len(merged) == 3
    assert first[0]['context']['commit_sha'] == 'a' * 40
    assert {r['context']['repository'] for r in merged} == {
        'myon-bioinformatics/markdown', 'myon-bioinformatics/ascii_artist'}
    assert xprobe.corpus_from_json(xprobe.corpus_to_json(merged, jsonl=True), jsonl=True) == merged
    unmeasured = xprobe.cases_from_junit(root, repository='owner/repo')['cases'][0]
    assert unmeasured['context']['commit_sha'] is None


@pytest.mark.parametrize('options', [
    {'repository': 'not-a-repository'}, {'repository': 'owner/repo\nsecret'},
    {'commit_sha': 'a' * 40}, {'repository': 'owner/repo', 'commit_sha': 'short'},
    {'repository': 'owner/repo', 'commit_sha': 'G' * 40},
    {'report_id': '../escape'}, {'report_id': ''},
])
def test_junit_provenance_validation(options):
    with pytest.raises(ValueError):
        xprobe.cases_from_junit(xml_root('<testsuite/>'), **options)


def test_real_failed_pytest_run_imports_without_replaying_or_leaking(tmp_path):
    target = tmp_path / 'test_recorded.py'
    target.write_text("def test_regression():\n    assert False, 'sentinel-secret'\n", encoding='utf-8')
    config = tmp_path / 'pytest.ini'
    config.write_text('[pytest]\n', encoding='utf-8')
    report = tmp_path / 'junit.xml'
    proc = run_command(pytest_command(extra=['-c', str(config), str(target), '--junitxml=' + str(report)]),
                       cwd=tmp_path, timeout=30)
    assert proc.returncode == 1
    xml = report.read_text(encoding='utf-8')
    assert 'sentinel-secret' in xml
    result = xprobe.cases_from_junit(xml_root(xml), repository='owner/repo',
                                    report_id='linux-py312-run1')
    assert not result['truncated'] and len(result['cases']) == 1
    assert result['cases'][0]['value']['test'] == 'test_regression'
    assert 'sentinel-secret' not in xprobe.corpus_to_json(result['cases'])
