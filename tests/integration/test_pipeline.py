"""
File input and output helpers.
"""
import polars as pl
import pytest

from fraud_detection.io import DataReader, DataWriter


@pytest.mark.parametrize("name", ["t.parquet", "t.csv"])
def test_round_trip(tmp_path, name):
    frame = pl.DataFrame({"a": [1, 2], "b": [3.0, 4.0]})
    assert DataReader.read_file(DataWriter.export_batch(frame, tmp_path / "sub" / name)).equals(frame)


def test_unknown_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        DataReader.read_file(tmp_path / "none.csv")
    (tmp_path / "x.txt").write_text("x")
    with pytest.raises(ValueError):
        DataReader.read_file(tmp_path / "x.txt")
    with pytest.raises(ValueError):
        DataWriter.export_batch(pl.DataFrame({"a": [1]}), tmp_path / "x.txt")
