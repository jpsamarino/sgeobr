import importlib
import io
import zipfile
from unittest.mock import MagicMock, patch

p01 = importlib.import_module("pipelines.01_download_sources")
check_sources_status = p01.check_sources_status
verify_all_sources_ready = p01.verify_all_sources_ready
download_and_extract_all = p01.download_and_extract_all
load_sources_config = p01.load_sources_config


def test_load_sources_config():
    sources = load_sources_config()
    assert isinstance(sources, list)
    assert len(sources) == 27
    assert all("file_name_final" in s and "url" in s for s in sources)


def test_check_sources_status_missing(tmp_path):
    status = check_sources_status(raw_dir=tmp_path)
    assert len(status) == 27
    assert all(val is False for val in status.values())


def test_check_sources_status_partial(tmp_path):
    f = tmp_path / "11_RO.csv"
    f.write_text("mock data")
    status = check_sources_status(raw_dir=tmp_path)
    assert status.get("11_RO.csv") is True
    assert status.get("14_RR.csv") is False


def test_verify_all_sources_ready(tmp_path):
    assert verify_all_sources_ready(raw_dir=tmp_path) is False
    sources = load_sources_config()
    for item in sources:
        (tmp_path / item["file_name_final"]).write_text("mock content")
    assert verify_all_sources_ready(raw_dir=tmp_path) is True


def test_download_and_extract_all_already_exists(tmp_path):
    ro_file = tmp_path / "11_RO.csv"
    ro_file.write_text("existing data")
    completed = download_and_extract_all(raw_dir=tmp_path, states=["RO"])
    assert len(completed) == 1
    assert completed[0] == str(ro_file)


def test_download_and_extract_all_with_mock_request(tmp_path):
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("test_RO.csv", "id,name\n1,Rondonia")
    zip_bytes = zip_buffer.getvalue()

    mock_response = MagicMock()
    mock_response.headers = {"content-length": str(len(zip_bytes))}
    mock_response.iter_content.return_value = [zip_bytes]

    with patch("requests.get", return_value=mock_response) as mock_get:
        completed = download_and_extract_all(raw_dir=tmp_path, states=["11_RO"])
        mock_get.assert_called_once()
        ro_file = tmp_path / "11_RO.csv"
        assert ro_file.exists()
        assert ro_file.read_text() == "id,name\n1,Rondonia"
        assert not (tmp_path / "11_RO.csv.zip").exists()
        assert completed == [str(ro_file)]
