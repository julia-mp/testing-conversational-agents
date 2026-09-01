from pathlib import Path

from core.storage import derive_run_id_from_raw_path


def test_timestamped_raw_file_keeps_its_run_id() -> None:
    # The normal flow: raw and processed share a name, so the pair stays
    # traceable to the generation run that produced it.
    assert derive_run_id_from_raw_path(
        "f1_ledgercore", Path("storage/raw/f1_ledgercore_20260723_204524.jsonl")
    ) == "20260723_204524"


def test_consolidated_file_is_labelled_by_its_directory() -> None:
    # A merge of several raw files has no timestamp of its own.
    assert derive_run_id_from_raw_path(
        "f1_ledgercore", Path("storage/consolidated/f1_ledgercore.jsonl")
    ) == "consolidated"


def test_arbitrary_filename_becomes_the_label() -> None:
    assert derive_run_id_from_raw_path(
        "f1_ledgercore", Path("storage/raw/f1_ledgercore_gpt4o_tail_rerun.jsonl")
    ) == "gpt4o_tail_rerun"
    assert derive_run_id_from_raw_path(
        "f1_ledgercore", Path("/tmp/my_merge.jsonl")
    ) == "my_merge"


def test_never_raises_for_an_explicit_raw_path() -> None:
    # An explicitly supplied path is unambiguous about what is being scored;
    # it should never be rejected for failing to embed an id.
    assert derive_run_id_from_raw_path("exp", Path("consolidated/exp.jsonl"))
    assert derive_run_id_from_raw_path("exp", Path("exp_.jsonl")) == "exp_"
