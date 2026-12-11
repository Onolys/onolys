"""Upload preflight and exact private bucket layout, using synthetic assets only."""
import json
from copy import deepcopy

import pytest
from helpers.contract_data import gold_data, manifest_data

from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS
from onolys_eval.manifest import DatasetManifest
from onolys_eval.upload import upload_dataset


class FakeClient:
    def __init__(self, objects=None):
        self.objects = dict(objects or {})
        self.buckets = []

    def bucket(self, name):
        self.buckets.append(name)
        return self

    def blob(self, name):
        objects = self.objects

        class Blob:
            def exists(self):
                return name in objects

            def download_as_bytes(self):
                return objects[name][0]

            def upload_from_filename(self, filename, *, content_type):
                from pathlib import Path
                objects[name] = (Path(filename).read_bytes(), content_type)

            def upload_from_string(self, data, *, content_type):
                objects[name] = (data.encode(), content_type)
        return Blob()


def dataset(tmp_path, *, audio=False, second=False):
    data = manifest_data()
    if audio:
        data['sessions'][0]['audio_url'] = 'https://example.org/audio.mp3'
    if second:
        extra = deepcopy(data['sessions'][0])
        extra['session_id'] = 'two'
        data['sessions'].append(extra)
    manifest = DatasetManifest.model_validate(data)
    for session in manifest.sessions:
        converted = tmp_path / 'synthetic' / session.session_id
        converted.mkdir(parents=True)
        gold = gold_data()
        gold['session_id'] = session.session_id
        (converted / 'gold.json').write_text(json.dumps(gold))
        (converted / 'transcript.json').write_text('{"language":"en","turns":[]}')
        raw = tmp_path / 'synthetic/raw' / session.session_id
        raw.mkdir(parents=True)
        for name in ['coded.pdf', 'uncoded.pdf'] + (['audio.mp3'] if audio else []):
            (raw / name).write_bytes(b'synthetic')
    return manifest


@pytest.fixture(autouse=True)
def storage_env(monkeypatch):
    monkeypatch.setenv('GCP_PROJECT', 'eval-project')
    monkeypatch.setenv('DATASETS_BUCKET', 'eval-datasets')


def test_exact_layout_and_rendered_manifest(tmp_path):
    manifest = dataset(tmp_path, audio=True)
    client = FakeClient()
    assert upload_dataset(manifest, tmp_path, client=client) == 6
    prefix = 'datasets/synthetic/'
    assert client.buckets == ['eval-datasets']
    assert set(client.objects) == {prefix + name for name in [
        'manifest.json', 'one/transcript.json', 'one/gold.json',
        'one/raw/coded.pdf', 'one/raw/uncoded.pdf', 'one/raw/audio.mp3']}
    published = json.loads(client.objects[prefix + 'manifest.json'][0])
    extra = {'label_coverage', 'dataset_notes', 'gold_sha256', 'session_inputs'}
    assert {k: v for k, v in published.items() if k not in extra} == manifest.model_dump(mode='json')
    assert client.objects[prefix + 'one/raw/audio.mp3'][1] == 'audio/mpeg'


@pytest.mark.parametrize('problem', ['warnings', 'missing', 'wrong_identity', 'invalid_gold'])
def test_preflight_entire_dataset_before_any_cloud_write(tmp_path, problem):
    manifest = dataset(tmp_path, second=True)
    path = tmp_path / 'synthetic/two/gold.json'
    gold = json.loads(path.read_text())
    if problem == 'warnings':
        gold['parse']['warnings'] = ['unresolved token']
    elif problem == 'missing':
        (tmp_path / 'synthetic/raw/two/coded.pdf').unlink()
    elif problem == 'wrong_identity':
        gold['session_id'] = 'other'
    else:
        del gold['parse']
    path.write_text(json.dumps(gold))
    client = FakeClient()
    with pytest.raises((ValueError, OSError)):
        upload_dataset(manifest, tmp_path, client=client)
    assert client.objects == {}
    assert client.buckets == []


def test_upload_cli_dispatches(tmp_path, monkeypatch, capsys):
    from onolys_eval import cli, upload
    called = []
    monkeypatch.setattr(upload, 'upload_dataset', lambda manifest, cache: called.append(
        (manifest.dataset_id, cache)) or 33)
    assert cli.main(['upload', 'casaa-miti421-video2013', '--cache', str(tmp_path)]) == 0
    assert called == [('casaa-miti421-video2013', tmp_path)]
    assert '33 objects' in capsys.readouterr().out


@pytest.mark.parametrize('name', ['GCP_PROJECT', 'DATASETS_BUCKET'])
def test_storage_settings_are_required(tmp_path, monkeypatch, name):
    manifest = dataset(tmp_path)
    monkeypatch.delenv(name)
    with pytest.raises(ValueError, match=name):
        upload_dataset(manifest, tmp_path)


def test_upload_publishes_the_derived_session_list(tmp_path):
    from helpers.raw_welivita import CC, csv_text, dialogue

    from onolys_eval.convert import CONVERTERS
    from onolys_eval.manifest import DatasetManifest
    raw = tmp_path / 'welivita-mi' / 'raw'
    raw.mkdir(parents=True)
    (raw / 'MI Dataset.csv').write_text(csv_text(dialogue(CC)), encoding='utf-8')
    (raw / 'fetch.json').write_text(json.dumps({'dataset_id': 'welivita-mi', 'files': {'MI Dataset.csv': {
        'url': 'https://example.org/MI%20Dataset.csv', 'sha256': 'e' * 64,
        'retrieved_at': '2026-11-24T00:00:00+00:00'}}}))
    manifest = DatasetManifest.model_validate({
        'dataset_id': 'welivita-mi', 'title': 't', 'license_note': 'l',
        'source_page': 'https://example.org',
        'miti_version': None, 'source_media': ['transcript'], 'source_format': 'welivita_csv',
        'source_files': ['https://example.org/MI%20Dataset.csv'], 'sessions_from_source': True})
    assert CONVERTERS['welivita_csv']().convert(manifest, tmp_path)[0] == 0
    client = FakeClient()
    assert upload_dataset(manifest, tmp_path, client=client) == 3
    listed = json.loads(client.objects['datasets/welivita-mi/manifest.json'][0])
    assert [s['session_id'] for s in listed['sessions']] == ['counsel-chat-7']
    assert 'sessions_from_source' not in listed


def test_adc_client_and_bucket_follow_isolated_eval_configuration(tmp_path, monkeypatch):
    from google.cloud import storage

    manifest = dataset(tmp_path)
    client = FakeClient()
    projects = []

    def make_client(*, project):
        projects.append(project)
        return client

    monkeypatch.setattr(storage, 'Client', make_client)
    monkeypatch.setenv('GCP_PROJECT', 'onolys-eval')
    monkeypatch.setenv('DATASETS_BUCKET', 'onolys-eval-datasets')
    upload_dataset(manifest, tmp_path)
    assert projects == ['onolys-eval']
    assert client.buckets == ['onolys-eval-datasets']


def test_manifest_records_coverage_notes_and_gold_sha_per_session(tmp_path):
    from onolys_eval.canonical import canonical_sha256
    client = FakeClient()
    upload_dataset(dataset(tmp_path, second=True), tmp_path, client=client)
    published = json.loads(client.objects['datasets/synthetic/manifest.json'][0])
    # No mapping.yaml for this id: every count and global is labeled, with line labels.
    assert published['label_coverage'] == {
        'counts': list(COUNT_IDS), 'globals': list(GLOBAL_IDS), 'line_labels': True}
    assert published['dataset_notes'] == []
    gold = json.loads((tmp_path / 'synthetic/one/gold.json').read_text())
    assert published['gold_sha256']['one'] == canonical_sha256(gold)
    assert set(published['gold_sha256']) == {'one', 'two'}


def test_reupload_of_unchanged_gold_is_accepted(tmp_path):
    client = FakeClient()
    manifest = dataset(tmp_path)
    upload_dataset(manifest, tmp_path, client=client)
    upload_dataset(manifest, tmp_path, client=FakeClient(client.objects))


def test_changed_gold_under_an_existing_id_is_refused_before_any_write(tmp_path):
    manifest = dataset(tmp_path)
    first = FakeClient()
    upload_dataset(manifest, tmp_path, client=first)
    gold_path = tmp_path / 'synthetic/one/gold.json'
    gold = json.loads(gold_path.read_text())
    gold['source']['sha256'] = 'b' * 64
    gold_path.write_text(json.dumps(gold))
    second = FakeClient(first.objects)
    before = dict(second.objects)
    with pytest.raises(ValueError, match='one.*new session id'):
        upload_dataset(manifest, tmp_path, client=second)
    assert second.objects == before


def test_changed_gold_is_caught_for_a_manifest_published_without_shas(tmp_path):
    manifest = dataset(tmp_path)
    first = FakeClient()
    upload_dataset(manifest, tmp_path, client=first)
    old = json.loads(first.objects['datasets/synthetic/manifest.json'][0])
    del old['gold_sha256']
    first.objects['datasets/synthetic/manifest.json'] = (json.dumps(old).encode(), 'application/json')
    gold_path = tmp_path / 'synthetic/one/gold.json'
    gold = json.loads(gold_path.read_text())
    gold['source']['sha256'] = 'c' * 64
    gold_path.write_text(json.dumps(gold))
    with pytest.raises(ValueError, match='new session id'):
        upload_dataset(manifest, tmp_path, client=FakeClient(first.objects))



def test_publish_checks_coding_span_without_requiring_gold_labels(tmp_path):
    manifest = dataset(tmp_path, second=True)
    from onolys_engine import CodedSpan

    manifest.sessions[1].coded_span = CodedSpan(start_turn=0, end_turn=2)
    # Both sessions have the same substantial dialogue. The second codes just two turns.
    turns = [
        {
            "id": f"t{index}", "speaker": "I" if index % 2 == 0 else "P",
            "role": "clinician" if index % 2 == 0 else "client",
            "text": "We have enough words in this synthetic turn.",
        }
        for index in range(12)
    ]
    for session in manifest.sessions:
        path = tmp_path / "synthetic" / session.session_id
        (path / "transcript.json").write_text(json.dumps({"turns": turns}))
        reference_path = path / "gold.json"
        reference = json.loads(reference_path.read_text())
        reference.update(
            counts={}, globals=None, summaries=None,
            coded_span=session.coded_span.model_dump(exclude_none=True) if session.coded_span else None,
        )
        reference_path.write_text(json.dumps(reference))

    client = FakeClient()
    upload_dataset(manifest, tmp_path, client=client)
    published = json.loads(client.objects["datasets/synthetic/manifest.json"][0])
    assert published["session_inputs"]["one"]["tasks"] == ["coding", "clinician_detection"]
    assert published["session_inputs"]["two"]["tasks"] == ["clinician_detection"]
