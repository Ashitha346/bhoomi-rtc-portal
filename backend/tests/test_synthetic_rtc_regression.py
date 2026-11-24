import os
import json
import pytest

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "synthetic_rtc")
RESULTS_FILE = os.path.join(FIXTURES_DIR, "evaluation_results.json")

def test_synthetic_rtc_fixtures_exist():
    assert os.path.exists(FIXTURES_DIR)
    pdf_files = [f for f in os.listdir(FIXTURES_DIR) if f.endswith(".pdf")]
    assert len(pdf_files) == 10
    json_files = [f for f in os.listdir(FIXTURES_DIR) if f.endswith(".expected.json")]
    assert len(json_files) == 10

def test_synthetic_rtc_all_fixtures_accuracy():
    assert os.path.exists(RESULTS_FILE), "evaluation_results.json must exist"
    with open(RESULTS_FILE, "r", encoding="utf-8") as f:
        results = json.load(f)

    assert len(results) == 10
    for fname, data in results.items():
        assert data["status"] == "SUCCESS", f"{fname} failed or timed out"
        accuracy = data["accuracy"]
        assert accuracy["survey_hissa"] == "correct", f"{fname}: survey_hissa was not correct"
        assert accuracy["location"] == "correct", f"{fname}: location was not correct"
        assert accuracy["land_extent"] == "correct", f"{fname}: land_extent was not correct"
        assert accuracy["landowners"] == "correct", f"{fname}: landowners was not correct"
        assert accuracy["mutation_number"] == "correct", f"{fname}: mutation_number was not correct"
        assert accuracy["crops"] == "correct", f"{fname}: crops was not correct"
