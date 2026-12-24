"""Image cache paths preserve signed URLs; a manual retry is limited to the requested image."""
from unittest.mock import Mock, patch
from urllib.parse import quote

import pytest
from backend.managers import mgr_files


@pytest.mark.parametrize('encoded_twice', [True, False])
def test_signed_remote_query_round_trip(encoded_twice):
    src = 'https://images.steamusercontent.com/ugc/1234/abc/?q=a%2Fb&v=3'
    url = quote(src, safe='')
    h = mgr_files.LocalAssetHandler.__new__(mgr_files.LocalAssetHandler)
    h.path = '/remote?url='+(quote(url,safe='') if encoded_twice else url)
    h._resolve_remote_cache_path = Mock(return_value='')
    h._download_remote_to_cache = Mock(return_value=None)
    h._fallback_to_browser = Mock()
    h.do_GET()
    h._download_remote_to_cache.assert_called_once_with(src,'')


def test_manual_retry_ignores_previous_failure_and_replaces_bad_cached_file(tmp_path):
    src = 'https://images.steamusercontent.com/ugc/test/picture/'
    h = mgr_files.LocalAssetHandler.__new__(mgr_files.LocalAssetHandler)
    h.path = '/remote?url='+quote(src,safe='')+'&retry=1'
    h._mark_remote_failure(src)
    cache = tmp_path/'cache.png'
    cache.write_bytes(b'broken')
    h._resolve_remote_cache_path=Mock(return_value=str(cache))
    h._serve_local_file=Mock()
    with patch.object(mgr_files,'GALLERY_CACHE_DIR',tmp_path), patch.object(mgr_files,'build_retry_session') as session:
        resp=session.return_value.__enter__.return_value.get.return_value
        resp.headers={'Content-Type':'image/png'}
        resp.status_code=200
        resp.iter_content.return_value=[b'\x89PNG\r\n\x1a\n',b'data']
        h.do_GET()
        assert cache.read_bytes().startswith(b'\x89PNG')
        assert not h._is_remote_failure_cooled_down(src)
    h._serve_local_file.assert_called_once_with(str(cache))
